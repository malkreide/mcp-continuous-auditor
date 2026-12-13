"""The lint and test pins are hash-locked, and every install demands it (9).

`requirements-lint.txt` and `requirements-test.txt` list, with each pin, the
SHA-256 of every file PyPI holds for that version (`scripts/lint_hashes.py`).
Three things keep that from being decoration, and this check holds them:

* EVERY PIN CARRIES HASHES. pip switches to hash-checking as soon as one
  requirement has a hash and then refuses the whole call if another has none,
  so a missing hash is not a gap in the lock but a broken install. Found here
  first, with the line to fix, instead of by pip in CI.
* EACH VERSION IS WRITTEN DOWN ONCE. The test lock leaves out what the lint
  lock pins, and pins everything `requirements-test.in` asks for. A package in
  both files would be two versions free to drift apart; a name in the input
  that the lock lacks means it was not resolved again.
* EVERY INSTALL PASSES `--require-hashes` AND READS LOCKS ONLY. The hashes in
  the files switch the mode on by themselves, but only while they are there:
  take them out and pip installs whatever the index serves, without a word.
  With the flag, pip refuses an unhashed pin instead. In a workflow that
  installs a lock, any other install would bring unverified files into a job
  that has none, and the test lock installs only next to the lint lock.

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


@register(9, "the lint and test pins are hash-locked, and every install demands it")
def lint_pins_hashed(root: Path) -> str:
    from .. import lint_hashes as lh

    texts: dict[Path, str] = {}
    for source in (*lh.LOCKS, lh.TEST_INPUT):
        if not (root / source).is_file():
            raise CheckFailed(f"not readable: {source.as_posix()}")
        texts[source] = (root / source).read_text(encoding="utf-8")
    lint, test = texts[lh.REQUIREMENTS], texts[lh.TEST_REQUIREMENTS]
    workflows = {
        path.relative_to(root).as_posix(): path.read_text(encoding="utf-8")
        for path in sorted((root / lh.WORKFLOWS).glob("*.yml"))
    }
    installs, count = lh.install_findings(workflows)
    problems = [
        *lh.findings(lint, lh.REQUIREMENTS),
        *lh.findings(test, lh.TEST_REQUIREMENTS),
        *lh.overlap(lint, test),
        *lh.unresolved(texts[lh.TEST_INPUT], test),
        *installs,
    ]
    if problems:
        raise CheckFailed(
            "\n".join(problems) + "\n  A version is bumped in "
            f"{lh.REQUIREMENTS.as_posix()}, then `python scripts/lint_hashes.py "
            "update` writes its hashes; the test lock is resolved from "
            f"{lh.TEST_INPUT.as_posix()} with `{lh.COMPILE}`. A workflow "
            "installs them with `pip install --require-hashes -r "
            f"{lh.REQUIREMENTS.as_posix()} [-r {lh.TEST_REQUIREMENTS.as_posix()}]` "
            "and nothing else."
        )
    counts = "; ".join(lh.summary(lock, texts[lock]).rstrip(".") for lock in lh.LOCKS)
    return f"{counts}; none in both; {count} install(s), each with --require-hashes"
