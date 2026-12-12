"""mypy over `scripts/`, as check 8.

`ci.yml.template` ships a `Type-check` step to every target repo; until this
check, the repository that ships it did not type-check its own scripts — the
one gap `.github/dogfood.yml` declared. The first run found nineteen errors,
none of them a bug at runtime, all of them narrowing that mypy could not follow.

TWO INVOCATIONS, BECAUSE THE CODE HAS TWO IMPORT MODELS. A plain `mypy
scripts` gets one of them wrong either way:

* The scripts run as `python scripts/x.py`. Python puts `scripts/` first on
  `sys.path`, and a script imports its siblings by bare name
  (`import probe_provenance`). mypy sees that only with `MYPYPATH=scripts`;
  without it, it reported 31 `import-not-found` on the first run.
* `scripts/checks` is a package, run as `python -m scripts.checks`, with
  relative imports (`from .. import check_ruff_pin`). With `MYPYPATH=scripts`
  in effect, mypy finds `check_ruff_pin` twice — as itself and as
  `scripts.check_ruff_pin` — and stops on the duplicate module.

So the standalone scripts run with `MYPYPATH`, the package without it and with
`--follow-imports=silent`: the scripts it reaches are checked in the first
run, not reported twice. A `MYPYPATH` from the caller's environment is dropped
for the package run, or it would bring the duplicate back.

THE CACHE GOES TO A TEMPORARY DIRECTORY. `tests/test_gates_cp1252.py` runs
this registry and holds that a gate writes nothing, a cache included. The
price is a cold run every time — about ten seconds, measured.

THE VERSION IS CHECKED FIRST. A verdict from a mypy nobody pinned is worth as
much as a lint finding from an unpinned Ruff (check 2): mypy adds error codes
and changes inference between releases. The pin lives in
`requirements-lint.txt`, next to the Ruff pin, so both workflows install it
with the file they already install.

THE VERDICT LOGIC IS SPLIT FROM THE SUBPROCESS (`version_verdict`, `verdict`),
as in `ruff_gate`: what can go wrong hangs on an exit code and a text.
"""

from __future__ import annotations

import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path

from ._core import CheckFailed, register

REQUIREMENTS = Path("requirements-lint.txt")
CONFIG = Path("mypy.ini")
PACKAGE = "scripts.checks"

MISSING = (
    "mypy does not run under {python} — this gate cannot run. FAIL rather "
    "than skip: reporting 'passed' where 'did not run' is correct is the one "
    "answer worse than none.\n  `pip install -r requirements-lint.txt` installs "
    "the pinned mypy and its stubs."
)

PIN = re.compile(r"^\s*mypy\s*==\s*([0-9][^\s;]*)")
VERSION = re.compile(r"^mypy (\S+)")


def mypy_pins(text: str) -> list[str]:
    """Every distinct `mypy==` version in requirements-lint.txt, comments ignored."""
    lines = (ln.split("#", 1)[0] for ln in text.splitlines())
    return sorted({m.group(1) for ln in lines if (m := PIN.match(ln))})


def version_verdict(pins: list[str], output: str, returncode: int) -> tuple[bool, str]:
    """Pure: `(green, message)` from the pins and `mypy --version`.

    No pin and two pins are both findings: in neither case is there a number
    to hold the running mypy against.
    """
    if not pins:
        return False, f"{REQUIREMENTS.as_posix()} pins no mypy (`mypy==<version>`)."
    if len(pins) > 1:
        return False, (
            f"{REQUIREMENTS.as_posix()} pins mypy more than once, at "
            f"{', '.join(pins)} — a contradiction, not a pin."
        )
    found = VERSION.match(output.strip()) if returncode == 0 else None
    if found is None:
        return False, MISSING.format(python=sys.executable) + f"\n  {output.strip()}"
    if found.group(1) != pins[0]:
        return False, (
            f"mypy {found.group(1)} runs, {REQUIREMENTS.as_posix()} pins "
            f"{pins[0]}. Not run: a verdict from a version nobody pinned is "
            "not worth having.\n  `pip install -r requirements-lint.txt` "
            "installs the pinned one."
        )
    return True, f"mypy {pins[0]}, as pinned"


def standalone_files(root: Path) -> list[str]:
    """The scripts run as `python scripts/x.py`: `scripts/*.py`, one level."""
    return sorted(
        p.relative_to(root).as_posix()
        for p in (root / "scripts").glob("*.py")
        if p.name != "__init__.py"
    )


def invocations(
    root: Path, files: list[str], cache: Path, environ: dict[str, str]
) -> list[tuple[str, list[str], dict[str, str]]]:
    """`(label, argv, env)` for the two runs — see the module docstring.

    The child writes UTF-8 whatever the caller's console encoding is, and the
    output is decoded as UTF-8: a message quoting a non-ASCII literal must not
    turn into an encoding error in the gate.
    """
    mypy = [sys.executable, "-m", "mypy", "--config-file", CONFIG.as_posix()]
    base = {k: v for k, v in environ.items() if k != "MYPYPATH"}
    base["PYTHONUTF8"] = "1"
    return [
        (
            f"{len(files)} standalone script(s), MYPYPATH=scripts",
            [*mypy, "--cache-dir", str(cache / "standalone"), *files],
            {**base, "MYPYPATH": str(root / "scripts")},
        ),
        (
            f"package {PACKAGE}",
            [
                *mypy,
                "--follow-imports=silent",
                "--cache-dir",
                str(cache / "package"),
                "-p",
                PACKAGE,
            ],
            base,
        ),
    ]


def verdict(results: list[tuple[str, int, str]]) -> tuple[bool, str]:
    """Pure: `(green, message)` from one `(label, returncode, output)` per run.

    Both runs are named when both fail. Exit code 2 is mypy itself failing — a
    bad flag, a duplicate module — and is red as well; only 0 is clean.
    """
    bad = [
        f"{label}:\n{output.strip()}" for label, code, output in results if code != 0
    ]
    if not bad:
        return True, "clean: " + "; ".join(label for label, _, _ in results)
    hint = ""
    if any("import-untyped" in output for _, _, output in results):
        hint += (
            "\n  Missing stubs: `pip install -r requirements-lint.txt` installs "
            "the pinned ones."
        )
    return False, "\n".join(bad) + hint


def _mypy(argv: list[str], root: Path, env: dict[str, str]) -> tuple[int, str]:
    done = subprocess.run(
        argv,
        cwd=root,
        env=env,
        capture_output=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    )
    return done.returncode, done.stdout + done.stderr


@register(8, "mypy, at the pinned version, passes over scripts/")
def mypy_clean(root: Path) -> str:
    source = root / REQUIREMENTS
    if not source.is_file():
        raise CheckFailed(f"not readable: {REQUIREMENTS.as_posix()}")
    if not (root / CONFIG).is_file():
        raise CheckFailed(
            f"{CONFIG.as_posix()} does not exist — without it mypy runs on its "
            "defaults, and a green run would describe a different check."
        )
    files = standalone_files(root)
    if not files:
        raise CheckFailed(
            "no scripts/*.py found — anchor gone. This check would otherwise "
            "pass by having nothing to look at."
        )

    env = {**os.environ, "PYTHONUTF8": "1"}
    code, output = _mypy([sys.executable, "-m", "mypy", "--version"], root, env)
    ok, version = version_verdict(
        mypy_pins(source.read_text(encoding="utf-8")), output, code
    )
    if not ok:
        raise CheckFailed(version)

    with tempfile.TemporaryDirectory(prefix="auditor-mypy-") as tmp:
        results = [
            (label, *_mypy(argv, root, run_env))
            for label, argv, run_env in invocations(
                root, files, Path(tmp), dict(os.environ)
            )
        ]
    ok, message = verdict(results)
    if not ok:
        raise CheckFailed(message)
    return f"{version}, {message}"
