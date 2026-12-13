"""mypy --strict over every directory that carries Python, as check 8.

`ci.yml.template` ships a `Type-check` step to every target repo; until this
check, the repository that ships it did not type-check its own code — the one
gap `.github/dogfood.yml` declared. The directories are the ones check 7
compiles (`hygiene.COMPILED`), so a directory added there cannot be parsed
but not type-checked. The first runs found 19 errors in `scripts/` and 113
in the rest, none of them a bug at runtime; 20 of the 113 were
`# type: ignore` comments that silenced nothing, because no mypy run had ever
looked at `tests/`.

STRICT, AND HELD THERE. `mypy.ini` sets `strict = True`, and this check
refuses a config that does not, or that takes part of it back in a section
(`strict_verdict`): green under a lenient config would claim a check that was
not made. The first strict run found 978 errors, 906 of them in `tests/` and
475 a missing `-> None`; the rest were helpers and stubs without types, bare
generics, a decoded JSON value returned as the type the signature promised,
and tests reaching a module through the module under test
(`tn.urllib.request`), which `--no-implicit-reexport` refuses.

TWO INVOCATIONS, BECAUSE THE CODE HAS TWO IMPORT MODELS. A plain `mypy .`
gets one of them wrong either way:

* Most files run as top-level modules. A script runs as `python scripts/x.py`
  and imports its siblings by bare name (`import probe_provenance`); a test
  puts `scripts/` — or `schemas/`, `promptfoo/providers/` — on `sys.path` and
  imports the same way. mypy sees that only with those directories on
  `MYPYPATH`; without it, 31 `import-not-found` in `scripts/` alone.
* `scripts/checks` is a package, run as `python -m scripts.checks`, with
  relative imports (`from .. import check_ruff_pin`), and three tests import
  it as `scripts.checks`. With `scripts` on `MYPYPATH`, mypy finds
  `check_ruff_pin` twice — as itself and as `scripts.check_ruff_pin` — and
  stops on the duplicate module.

So the top-level files run with `MYPYPATH`, the package and the files that
import it without, and with `--follow-imports=silent`: the scripts the package
reaches are checked in the first run, not reported twice. A `MYPYPATH` from the
caller's environment is dropped for the package run, or it would bring the
duplicate back.

WHICH FILE GOES WHERE IS READ FROM THE FILE, not from a list. A file outside
`scripts/checks` that imports `scripts` or `scripts.<anything>` belongs to the
package run (`imports_the_package`, parsed, not grepped). A hand-written list
would age the day a test starts importing the package, and the run would stop
on the duplicate module with nothing to say why.

THE CACHE GOES TO A TEMPORARY DIRECTORY. `tests/test_gates_cp1252.py` runs
this registry and holds that a gate writes nothing, a cache included. The
price is a cold run every time.

THE VERSIONS ARE CHECKED FIRST. A verdict from a mypy nobody pinned is worth as
much as a lint finding from an unpinned Ruff (check 2): mypy adds error codes
and changes inference between releases. The pin lives in
`requirements-lint.txt`, next to the Ruff pin, so both workflows install it
with the file they already install.

What mypy installs with it is held the same way (`lock_verdict`). mypy 2.4
parses with `ast-serialize` by default and runs its compiled code on `librt`,
and it accepts any `ast-serialize` below 1.0 and any `librt` from 0.16 on: a
release of either could change what mypy reports under an unchanged mypy pin.
So every package that mypy or a pinned stub package pulls in, as far as it is
installed, has its own `==` line, at the version that runs, with a `# via`
naming exactly the pinned packages that ask for it. A dependency a new mypy
gains turns the check red with the line to add; a line nothing asks for any
more turns it red as well. The stubs' own versions are compared here too;
before, nothing held them.

Markers are not evaluated — that would take `packaging`, and the registry is
stdlib only. A dependency counts when a package in the chain asks for it
outside an extra and it is installed; pip installed it because its marker held.
At worst the check asks for a pin of something mypy wants only on another
Python, because a different package installed it here. Ruff, pinned in the
same file, is check 2's and not looked at here.

THE VERDICT LOGIC IS SPLIT FROM THE SUBPROCESS (`version_verdict`,
`lock_verdict`, `verdict`), as in `ruff_gate`: what can go wrong hangs on an
exit code, a text and a mapping of what is installed.
"""

from __future__ import annotations

import ast
import configparser
import importlib.metadata
import os
import re
import subprocess
import sys
import tempfile
from collections.abc import Iterable, Mapping
from pathlib import Path

from ._core import CheckFailed, register
from .hygiene import COMPILED

REQUIREMENTS = Path("requirements-lint.txt")
CONFIG = Path("mypy.ini")
DIRECTORIES = COMPILED
PACKAGE = "scripts"
PACKAGE_DIR = "scripts/checks"
# Marks `scripts` as a package for the package run; it holds no code of its own.
SKIPPED = ("scripts/__init__.py",)

MISSING = (
    "mypy does not run under {python} — this gate cannot run. FAIL rather "
    "than skip: reporting 'passed' where 'did not run' is correct is the one "
    "answer worse than none.\n  `pip install -r requirements-lint.txt` installs "
    "the pinned mypy and its stubs."
)

# What `--strict` switches on in the pinned mypy, in mypy.ini spelling, each
# with the value that switches it back off. `implicit_reexport` is the one
# spelled the other way round (`--no-implicit-reexport`). The list is mypy's,
# not ours: `test_typecheck_gate` holds it against `mypy --help` of the
# pinned version, so a mypy that adds a flag to `--strict` fails the test
# instead of quietly widening the gap between this list and the real mode.
STRICT_FLAGS: dict[str, bool] = {
    "disallow_any_generics": False,
    "disallow_subclassing_any": False,
    "disallow_untyped_calls": False,
    "disallow_untyped_defs": False,
    "disallow_incomplete_defs": False,
    "check_untyped_defs": False,
    "disallow_untyped_decorators": False,
    "warn_redundant_casts": False,
    "warn_unused_ignores": False,
    "warn_return_any": False,
    "implicit_reexport": True,
    "strict_equality": False,
    "extra_checks": False,
}
# Not part of `--strict`, but each takes back what it gives: `ignore_errors`
# silences a module whole, `disable_error_code` an error code everywhere it
# is set. A single line that needs an exception says so where it is, with
# `# type: ignore[code]` — which `warn_unused_ignores` keeps honest.
SILENCERS = ("ignore_errors", "disable_error_code")

PIN = re.compile(r"^\s*mypy\s*==\s*([0-9][^\s;]*)")
VERSION = re.compile(r"^mypy (\S+)")

# A requirement line's name, and a line that pins exactly (`name==version`).
NAME = re.compile(r"^\s*([A-Za-z0-9][A-Za-z0-9._-]*)")
EXACT = re.compile(r"^\s*([A-Za-z0-9][A-Za-z0-9._-]*)\s*==\s*([^\s;]+)\s*$")
VIA = re.compile(r"^\s*via\s+(\S.*)$")
# Stub-only packages, by the two names PEP 561 and typeshed give them. mypy
# reads them, so they belong to the verdict as mypy itself does.
STUBS = re.compile(r"^types-|-stubs$")

# `{name: (version, requirements)}` of the installed distributions.
Installed = Mapping[str, tuple[str, list[str]]]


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


def normalize(name: str) -> str:
    """PEP 503: `typing_extensions` and `Typing-Extensions` are one package."""
    return re.sub(r"[-_.]+", "-", name).lower()


def exact_pins(text: str) -> tuple[dict[str, tuple[str, frozenset[str]]], list[str]]:
    """Pure: `({name: (version, via)}, names pinned more than once)`.

    Only `name==version` lines count as pins; `via` holds the names after a
    `# via` comment, empty for a package the file installs for itself.
    """
    pinned: dict[str, tuple[str, frozenset[str]]] = {}
    twice: list[str] = []
    for line in text.splitlines():
        spec, _, comment = line.partition("#")
        found = EXACT.match(spec)
        if found is None:
            continue
        name = normalize(found.group(1))
        via = VIA.match(comment)
        parents = via.group(1).split(",") if via else []
        if name in pinned:
            twice.append(name)
        pinned[name] = (
            found.group(2),
            frozenset(normalize(p.strip()) for p in parents if p.strip()),
        )
    return pinned, sorted(set(twice))


def needs(requires: Iterable[str]) -> set[str]:
    """Pure: what a distribution asks for outside an extra, by normalized name.

    Markers other than `extra` are not evaluated — see the module docstring.
    """
    names: set[str] = set()
    for requirement in requires:
        spec, _, marker = requirement.partition(";")
        if re.search(r"\bextra\b", marker):
            continue
        if found := NAME.match(spec):
            names.add(normalize(found.group(1)))
    return names


def lock_verdict(text: str, installed: Installed) -> tuple[bool, str]:
    """Pure: `(green, message)` — is what mypy runs with pinned, as it runs?

    The chain starts at mypy and at each pinned stub package and follows what
    each installed package asks for. Every package on it must be pinned with
    `==` at the installed version; each one but the starting points carries a
    `# via` that names exactly the pinned packages asking for it — anywhere
    in the file, so a line left behind after a bump is found as well.
    """
    pinned, twice = exact_pins(text)
    roots = ["mypy", *sorted(n for n in pinned if STUBS.search(n))]
    parents: dict[str, set[str]] = {}
    chain: list[str] = []
    queue = list(roots)
    while queue:
        name = queue.pop(0)
        if name in chain:
            continue
        chain.append(name)
        if name in installed:
            for dependency in sorted(needs(installed[name][1])):
                parents.setdefault(dependency, set()).add(name)
                queue.append(dependency)

    findings = [f"pinned more than once: {name}" for name in twice]
    held = 0
    for name in chain:
        pin = pinned.get(name)
        if name not in installed:
            # A finding if the file pins it or the chain starts there;
            # otherwise its marker kept it out of this environment.
            if pin is not None or name in roots:
                pinned_at = f", pinned at {pin[0]}," if pin else ""
                findings.append(f"{name}{pinned_at} is not installed")
            continue
        version = installed[name][0]
        if pin is None:
            asked_by = ", ".join(sorted(parents.get(name, ())))
            findings.append(
                f"{name} {version} runs unpinned — add "
                f"`{name}=={version}  # via {asked_by}`"
            )
        elif pin[0] != version:
            findings.append(f"{name} {version} runs, pinned is {pin[0]}")
        else:
            held += 1
    for name, (_, via) in sorted(pinned.items()):
        asked = {p for p in pinned if p in installed and name in needs(installed[p][1])}
        if via and via != asked:
            findings.append(
                f"{name}: `# via {', '.join(sorted(via))}`, but "
                + (
                    f"asked for by {', '.join(sorted(asked))}"
                    if asked
                    else "nothing pinned asks for it — the line can go"
                )
            )
        elif not via and name in chain and name not in roots:
            findings.append(
                f"{name}: no `# via` — it is here because "
                f"{', '.join(sorted(parents[name]))} ask(s) for it"
            )
    if findings:
        return False, (
            f"{REQUIREMENTS.as_posix()} does not hold what mypy runs with:\n  "
            + "\n  ".join(findings)
            + "\n  Not run: mypy's verdict hangs on these as much as on mypy. "
            "`pip install -r requirements-lint.txt` installs the pinned set; a "
            "package mypy newly pulls in gets its own line there, as the others "
            "have."
        )
    return True, f"and the {held - 1} package(s) it runs with"


def installed_distributions() -> dict[str, tuple[str, list[str]]]:
    """What the running interpreter has installed — the one mypy runs under.

    The first of two same-named distributions wins, as on `sys.path`.
    """
    view: dict[str, tuple[str, list[str]]] = {}
    for dist in importlib.metadata.distributions():
        view.setdefault(normalize(dist.name), (dist.version, list(dist.requires or [])))
    return view


def strict_verdict(config: str) -> tuple[bool, str]:
    """Pure: `(green, message)` — does mypy.ini run mypy strict, everywhere?

    `strict = True` in `[mypy]` is the switch. A section that turns one of
    its flags back off, or silences errors wholesale, is a finding even with
    the switch on: a green run would then describe a weaker check than its
    label claims, the failure mode the config-file check above guards against.
    """
    name = CONFIG.as_posix()
    parser = configparser.ConfigParser()
    try:
        parser.read_string(config)
        if not parser.getboolean("mypy", "strict", fallback=False):
            return False, (
                f"{name} does not set `strict = True` in [mypy] — this check "
                "would pass on mypy's lenient defaults and read as the strict one."
            )
        loosened = [
            f"[{section}] {key} = {parser.get(section, key)}"
            for section in parser.sections()
            if section == "mypy" or section.startswith("mypy-")
            for key, weak in STRICT_FLAGS.items()
            if parser.has_option(section, key)
            and parser.getboolean(section, key) is weak
        ]
    except (configparser.Error, ValueError) as exc:
        return False, f"{name} could not be read as mypy reads it: {exc}"
    silenced = [
        f"[{section}] {key} = {parser.get(section, key)}"
        for section in parser.sections()
        if section == "mypy" or section.startswith("mypy-")
        for key in SILENCERS
        if parser.has_option(section, key)
        and parser.get(section, key).strip().lower()
        not in ("", "false", "0", "no", "off")
    ]
    if loosened or silenced:
        return False, (
            f"{name} sets `strict = True` and takes part of it back:\n  "
            + "\n  ".join(loosened + silenced)
            + "\n  A line that needs an exception says so where it is, with "
            "`# type: ignore[code]`."
        )
    return True, "strict"


def imports_the_package(source: str) -> bool:
    """Pure: whether a module imports `scripts` or anything below it.

    Absolute imports only — a relative import inside `scripts/checks` is the
    package's own business. A file that does not parse is left to the
    top-level run, where mypy reports the syntax error itself.
    """
    try:
        tree = ast.parse(source)
    except SyntaxError:
        return False
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            names = [alias.name for alias in node.names]
        elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
            names = [node.module]
        else:
            continue
        if any(n == PACKAGE or n.startswith(f"{PACKAGE}.") for n in names):
            return True
    return False


def partition(root: Path) -> tuple[list[str], list[str], list[str]]:
    """`(top-level files, package files, directories without Python)`."""
    top: list[str] = []
    package: list[str] = []
    empty: list[str] = []
    for directory in DIRECTORIES:
        files = sorted((root / directory).rglob("*.py"))
        if not files:
            empty.append(directory)
        for path in files:
            rel = path.relative_to(root).as_posix()
            if rel in SKIPPED:
                continue
            in_package = rel.startswith(f"{PACKAGE_DIR}/") or imports_the_package(
                path.read_text(encoding="utf-8")
            )
            (package if in_package else top).append(rel)
    return top, package, empty


def invocations(
    root: Path,
    top: list[str],
    package: list[str],
    cache: Path,
    environ: dict[str, str],
) -> list[tuple[str, list[str], dict[str, str]]]:
    """`(label, argv, env)` for the two runs — see the module docstring.

    `MYPYPATH` mirrors the `sys.path` the code runs with: each directory whose
    files a script or a test imports by bare name.

    The child writes UTF-8 whatever the caller's console encoding is, and the
    output is decoded as UTF-8: a message quoting a non-ASCII literal must not
    turn into an encoding error in the gate.
    """
    mypy = [sys.executable, "-m", "mypy", "--config-file", CONFIG.as_posix()]
    base = {k: v for k, v in environ.items() if k != "MYPYPATH"}
    base["PYTHONUTF8"] = "1"
    mypypath = os.pathsep.join(str(root / d) for d in DIRECTORIES)
    return [
        (
            f"{len(top)} top-level module(s), MYPYPATH={', '.join(DIRECTORIES)}",
            [*mypy, "--cache-dir", str(cache / "top-level"), *top],
            {**base, "MYPYPATH": mypypath},
        ),
        (
            f"{len(package)} file(s) of or importing the package `{PACKAGE}`",
            [
                *mypy,
                "--follow-imports=silent",
                "--cache-dir",
                str(cache / "package"),
                *package,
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
    if any("found twice under different module names" in o for _, _, o in results):
        hint += (
            "\n  A file imports a module both by bare name and through the "
            f"package `{PACKAGE}`. The two runs of this check keep those apart; "
            "one file cannot do both."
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


@register(
    8, "mypy --strict, at the pinned versions, passes over every Python directory"
)
def mypy_clean(root: Path) -> str:
    source = root / REQUIREMENTS
    if not source.is_file():
        raise CheckFailed(f"not readable: {REQUIREMENTS.as_posix()}")
    if not (root / CONFIG).is_file():
        raise CheckFailed(
            f"{CONFIG.as_posix()} does not exist — without it mypy runs on its "
            "defaults, and a green run would describe a different check."
        )
    ok, strict = strict_verdict((root / CONFIG).read_text(encoding="utf-8"))
    if not ok:
        raise CheckFailed(strict)
    top, package, empty = partition(root)
    if empty:
        raise CheckFailed(
            f"no Python under {', '.join(empty)} — anchor gone. This check "
            "would otherwise pass by having nothing to look at."
        )
    if not any(rel.startswith(f"{PACKAGE_DIR}/") for rel in package):
        raise CheckFailed(f"no {PACKAGE_DIR}/*.py found — anchor gone.")

    env = {**os.environ, "PYTHONUTF8": "1"}
    code, output = _mypy([sys.executable, "-m", "mypy", "--version"], root, env)
    pins = source.read_text(encoding="utf-8")
    ok, version = version_verdict(mypy_pins(pins), output, code)
    if not ok:
        raise CheckFailed(version)
    ok, lock = lock_verdict(pins, installed_distributions())
    if not ok:
        raise CheckFailed(lock)

    with tempfile.TemporaryDirectory(prefix="auditor-mypy-") as tmp:
        results = [
            (label, *_mypy(argv, root, run_env))
            for label, argv, run_env in invocations(
                root, top, package, Path(tmp), dict(os.environ)
            )
        ]
    ok, message = verdict(results)
    if not ok:
        raise CheckFailed(message)
    return f"{version}, {lock}, {strict}, {message}"
