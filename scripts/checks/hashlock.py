"""Every lint pin is hash-locked, and every install of the file demands it (9).

`requirements-lint.txt` lists, with each pin, the SHA-256 of every file PyPI
holds for that version (`scripts/lint_hashes.py`). Two things keep that from
being decoration, and this check holds both:

* EVERY PIN CARRIES HASHES. pip switches to hash-checking as soon as one
  requirement has a hash and then refuses the whole file if another has none,
  so a missing hash is not a gap in the lock but a broken install. Found here
  first, with the line to fix, instead of by pip in CI.
* EVERY INSTALL PASSES `--require-hashes`. The hashes in the file switch the
  mode on by themselves, but only while they are there: take them out and pip
  installs whatever the index serves, without a word. With the flag, pip
  refuses an unhashed pin instead. In a workflow that installs the file, every
  other pip install must be constrained (`-c`): the unpinned fastmcp could
  otherwise replace a verified package with an unverified one.

Whether the hashes match PyPI is not checked here: that takes the network, and
pip checks it on every install anyway. `python scripts/lint_hashes.py check`
does it on demand.

The pure logic lives in `scripts/lint_hashes.py`, next to the updater that
writes the hashes, and is imported in the check, as `toolchain` does with the
Ruff modules: one implementation, two entry points.
"""

from __future__ import annotations

from pathlib import Path

from ._core import CheckFailed, register


@register(9, "the lint pins are hash-locked, and every install demands the hashes")
def lint_pins_hashed(root: Path) -> str:
    from .. import lint_hashes as lh

    source = root / lh.REQUIREMENTS
    if not source.is_file():
        raise CheckFailed(f"not readable: {lh.REQUIREMENTS.as_posix()}")
    text = source.read_text(encoding="utf-8")
    workflows = {
        path.relative_to(root).as_posix(): path.read_text(encoding="utf-8")
        for path in sorted((root / lh.WORKFLOWS).glob("*.yml"))
    }
    installs, count = lh.install_findings(workflows)
    problems = lh.findings(text) + installs
    if problems:
        raise CheckFailed(
            "\n".join(problems) + "\n  A version is bumped in the file, then `python "
            "scripts/lint_hashes.py update` writes its hashes. A workflow "
            "installs the file with `pip install --require-hashes -r "
            f"{lh.REQUIREMENTS.as_posix()}` and anything else after it with "
            "`-c`, against `python scripts/lint_hashes.py constraints`."
        )
    pins = [r for r in lh.requirements(text) if r.version is not None]
    hashes = sum(len(r.hashes) for r in pins)
    return (
        f"{len(pins)} pin(s), {hashes} hash(es); {count} install(s) of the file, "
        "each with --require-hashes"
    )
