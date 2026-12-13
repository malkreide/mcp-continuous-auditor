#!/usr/bin/env python3
"""Hash-lock the lint and the test pins: the parser, the resolver call, the updater.

TWO LOCKS. `requirements-lint.txt` pins the tools that decide whether this
repository is green, and `lint.yml` installs it alone. `tests.yml` needs more:
fastmcp, httpx and everything they pull in. Those are pinned in
`requirements-test.txt`, which leaves out what the lint file pins already, and
the test job installs both in one call:

    pip install --require-hashes -r requirements-lint.txt -r requirements-test.txt

So every package of that job is pinned with `==` and hashed, and each version
is written down once. pip would accept a package listed in both files with the
same pin (measured), but two copies of a version are one chance to drift.

WHY HASHES. A pin names a version; a hash names the bytes. With
`--require-hashes`, pip checks every file it installs against the hashes listed
with its pin and refuses one that does not match: a file replaced on the index,
a mirror that serves something else, a man in the middle. With hashes, the
jobs run only bytes that someone looked at when the hashes were written.

EVERY FILE OF A RELEASE IS LISTED, not only the wheels CI downloads. A
checkout on Windows or macOS installs from the same files, and pip refuses a
file whose hash is missing. `update` takes the list from PyPI's JSON API, which
names every file of a release with its SHA-256; uv lists the same files
(measured for all 63 pins of the test lock).

WHY ONE CALL. Once one requirement carries a hash, pip wants every requirement
of that call pinned and hashed. Before the test lock, fastmcp and httpx came in
a second call, constrained to the lint pins, and pip picked everything else
around them: older releases when a newer one asked for more than a pin
allowed. Now there is nothing left to pick. When the two files disagree, the
install stops with a conflict (measured: ResolutionImpossible with a
typing-extensions pin one release behind).

THE TEST LOCK IS RESOLVED, NOT WRITTEN BY HAND. `compile` runs
`uv pip compile` on `requirements-test.in`, measured with uv 0.11.32, the
version the demo job of `tests.yml` pins:
  * universal, for Python 3.11 and every later one on every platform, so the
    markers (`; sys_platform == 'win32'`) are in the file and pip evaluates
    them on the machine that installs;
  * against the lint pins as constraints, each left out of the output;
  * with the versions the file already has, unless uv is told otherwise:
    `compile --upgrade` or `compile --upgrade-package fastmcp` pass through.

THE FORMAT is pip-compile's, which uv writes as well:

    librt==0.17.0 \\
        --hash=sha256:... \\
        --hash=sha256:...
        # via mypy
    pywin32==312 ; sys_platform == 'win32' \\
        --hash=sha256:...

The `# via` goes on its own line after the last hash. pip ends a logical line at
a comment, so a comment before the backslash would cut the hashes off the pin.

THE PARSER FOLLOWS PIP: a line ending in a backslash continues, unless it is a
comment; a comment starts at `#` at the start of a line or after whitespace.
Check 8 reads the lint pins and their `# via` through it, check 9 both locks.

Stdlib only, like the rest of the tooling. `update` and `check` ask PyPI,
`compile` needs uv and the network; the parser and the findings are pure.

Exit codes:
  0  done; for `check`: both locks list exactly the files PyPI lists
  1  `check` found a difference, PyPI did not answer as expected, or uv failed
  2  usage error

Usage:
    python scripts/lint_hashes.py update                # rewrite the hashes from PyPI
    python scripts/lint_hashes.py check                 # compare them with PyPI
    python scripts/lint_hashes.py compile [uv options]  # resolve the test lock again
"""

from __future__ import annotations

import json
import re
import subprocess
import sys
import urllib.request
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, replace
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
REQUIREMENTS = Path("requirements-lint.txt")
TEST_REQUIREMENTS = Path("requirements-test.txt")
TEST_INPUT = Path("requirements-test.in")
LOCKS = (REQUIREMENTS, TEST_REQUIREMENTS)
WORKFLOWS = Path(".github") / "workflows"
PYPI = "https://pypi.org/pypi/{name}/{version}/json"
# The oldest Python in the matrix of tests.yml. The test lock holds for it and
# for every later one.
PYTHON_FLOOR = "3.11"
COMPILE = "python scripts/lint_hashes.py compile"

# pip's own two rules (`pip._internal.req.req_file`): a comment line, and a
# comment anywhere in a line.
COMMENT_LINE = re.compile(r"(^|\s+)#.*$")
COMMENT = re.compile(r"(^|\s+)#(.*)$")
NAME = re.compile(r"^([A-Za-z0-9][A-Za-z0-9._-]*)")
EXACT = re.compile(
    r"^([A-Za-z0-9][A-Za-z0-9._-]*)\s*==\s*([^\s;]+)\s*(?:;\s*(\S.*?))?\s*$"
)
VIA = re.compile(r"^\s*via\s+(\S.*)$")
HASH = re.compile(r"^sha256:[0-9a-f]{64}$")
PIP_INSTALL = re.compile(r"\bpip3?\b.*\binstall\b")
# Options of `pip install` that take the next word as their value.
TAKES_VALUE = ("-r", "--requirement", "-c", "--constraint")


def normalize(name: str) -> str:
    """PEP 503: `typing_extensions` and `Typing-Extensions` are one package."""
    return re.sub(r"[-_.]+", "-", name).lower()


@dataclass(frozen=True)
class Requirement:
    """One logical requirement line, with the `# via` line that follows it.

    `first` and `last` are 0-based physical line numbers; `last` includes the
    `# via` line when there is one. `version` is None unless the line pins
    exactly (`name==version`), with or without an environment marker.
    """

    first: int
    last: int
    spec: str
    name: str
    version: str | None
    hashes: tuple[str, ...]
    options: tuple[str, ...]
    via: frozenset[str]
    marker: str = ""


def _logical_lines(text: str) -> list[tuple[int, int, str]]:
    """`(first, last, line)` after pip's `join_lines`."""
    out: list[tuple[int, int, str]] = []
    pending: list[str] = []
    first = 0
    lines = text.splitlines()
    for number, line in enumerate(lines):
        if not line.endswith("\\") or COMMENT_LINE.match(line):
            if COMMENT_LINE.match(line):
                line = " " + line
            if pending:
                out.append((first, number, "".join([*pending, line])))
                pending = []
            else:
                out.append((number, number, line))
        else:
            if not pending:
                first = number
            pending.append(line.strip("\\"))
    if pending:
        out.append((first, len(lines) - 1, "".join(pending)))
    return out


def _vias(comment: str) -> frozenset[str]:
    """Package names, normalized; a file uv names (`-r requirements-test.in`)
    stays as written."""
    found = VIA.match(comment)
    if found is None:
        return frozenset()
    parts = [p.strip() for p in found.group(1).split(",") if p.strip()]
    return frozenset(p if p.startswith("-") else normalize(p) for p in parts)


def requirements(text: str) -> list[Requirement]:
    """Pure: every requirement of the file, in order, as pip reads it."""
    out: list[Requirement] = []
    for first, last, line in _logical_lines(text):
        found = COMMENT.search(line)
        code = line[: found.start()] if found else line
        comment = found.group(2) if found else ""
        if not code.strip():
            previous = out[-1] if out else None
            via = _vias(comment)
            if previous is not None and via and previous.last + 1 == first:
                out[-1] = replace(previous, last=last, via=previous.via | via)
            continue
        tokens = code.split()
        cut = next((i for i, t in enumerate(tokens) if t.startswith("-")), len(tokens))
        spec = " ".join(tokens[:cut])
        hashes: list[str] = []
        options: list[str] = []
        rest = iter(tokens[cut:])
        for token in rest:
            if token.startswith("--hash="):
                hashes.append(token.removeprefix("--hash="))
            elif token == "--hash":
                hashes.append(next(rest, ""))
            else:
                options.append(token)
        exact = EXACT.match(spec)
        named = NAME.match(spec)
        out.append(
            Requirement(
                first,
                last,
                spec,
                normalize(named.group(1)) if named else "",
                exact.group(2) if exact else None,
                tuple(hashes),
                tuple(options),
                _vias(comment),
                (exact.group(3) or "") if exact else "",
            )
        )
    return out


def findings(text: str, lock: Path = REQUIREMENTS) -> list[str]:
    """Pure: what keeps one file from being a complete hash lock.

    A package may appear twice only with two different markers: that is how a
    universal lock pins one version per Python, should a dependency ask for it.
    """
    source = lock.as_posix()
    found = requirements(text)
    if not found:
        return [f"{source} names no requirement — anchor gone."]
    problems: list[str] = []
    seen: dict[str, set[str]] = {}
    for req in found:
        where = f"{source}:{req.first + 1}"
        label = req.spec or " ".join(req.options)
        if req.version is None:
            problems.append(f"{where}: `{label}` is not a plain `name==version` pin.")
            continue
        markers = seen.setdefault(req.name, set())
        if markers and (not req.marker or "" in markers or req.marker in markers):
            problems.append(f"{where}: {req.name} is pinned more than once.")
        markers.add(req.marker)
        if req.options:
            listed = " ".join(req.options)
            problems.append(
                f"{where}: {req.spec} carries options besides --hash: {listed}"
            )
        if not req.hashes:
            problems.append(f"{where}: {req.spec} carries no --hash.")
        bad = [h for h in req.hashes if not HASH.match(h)]
        if bad:
            problems.append(f"{where}: {req.spec}: not a sha256 hash: {', '.join(bad)}")
        if len(set(req.hashes)) != len(req.hashes):
            problems.append(f"{where}: {req.spec} lists a hash twice.")
    return problems


def overlap(lint_text: str, test_text: str) -> list[str]:
    """Pure: a package the test lock pins although the lint lock pins it."""
    lint = {r.name for r in requirements(lint_text) if r.version is not None}
    return [
        f"{TEST_REQUIREMENTS.as_posix()}:{req.first + 1}: {req.name} is pinned "
        f"in {REQUIREMENTS.as_posix()} already — `{COMPILE}` leaves it out."
        for req in requirements(test_text)
        if req.version is not None and req.name in lint
    ]


def unresolved(input_text: str, test_text: str) -> list[str]:
    """Pure: what `requirements-test.in` asks for and the test lock does not pin.

    The other direction, a pin nobody asks for any more, needs the packages'
    metadata; uv drops such a pin the next time it resolves.
    """
    pinned = {r.name for r in requirements(test_text) if r.version is not None}
    asked = [r for r in requirements(input_text) if r.name]
    if not asked:
        return [f"{TEST_INPUT.as_posix()} asks for nothing — anchor gone."]
    return [
        f"{TEST_INPUT.as_posix()}:{req.first + 1}: {req.name} is not pinned in "
        f"{TEST_REQUIREMENTS.as_posix()} — run `{COMPILE}`."
        for req in asked
        if req.name not in pinned
    ]


def _shell_lines(text: str) -> list[str]:
    """A workflow's lines, YAML comments dropped, shell continuations joined."""
    out: list[str] = []
    pending = ""
    for line in text.splitlines():
        if not pending and line.lstrip().startswith("#"):
            continue
        if line.rstrip().endswith("\\"):
            pending += line.rstrip()[:-1] + " "
            continue
        out.append(pending + line)
        pending = ""
    if pending:
        out.append(pending)
    return out


def _arguments(line: str) -> tuple[list[str], list[str]]:
    """`(requirement files, packages)` that a pip install line names."""
    words = line.split()
    start = next((i for i, w in enumerate(words) if w == "install"), len(words))
    files: list[str] = []
    packages: list[str] = []
    option = ""
    for word in words[start + 1 :]:
        if option:
            if option in ("-r", "--requirement"):
                files.append(word.strip("'\"").removeprefix("./"))
            option = ""
        elif word in TAKES_VALUE:
            option = word
        elif word.startswith("--requirement="):
            files.append(word.split("=", 1)[1].strip("'\"").removeprefix("./"))
        elif not word.startswith("-"):
            packages.append(word)
    return files, packages


def install_findings(workflows: Mapping[str, str]) -> tuple[list[str], int]:
    """Pure: `(findings, installs of a lock found)` over workflow texts.

    In a workflow that installs a lock, every pip install reads locks only:
    * with `--require-hashes`: without it, a lock whose hashes were taken out
      installs unverified and nothing says so;
    * and nothing else: no package by name, which pip refuses unhashed, and no
      other requirements file, whose pins no check holds;
    * the test lock together with the lint lock, which pins what it leaves out.
    Another install in such a workflow would bring unverified files into a job
    that otherwise has none. Each lock must be installed somewhere.
    """
    locks = {lock.as_posix() for lock in LOCKS}
    lint, test = REQUIREMENTS.as_posix(), TEST_REQUIREMENTS.as_posix()
    problems: list[str] = []
    installed = dict.fromkeys(sorted(locks), 0)
    count = 0
    for name, text in sorted(workflows.items()):
        installs = [
            (ln.strip(), *_arguments(ln))
            for ln in _shell_lines(text)
            if PIP_INSTALL.search(ln)
        ]
        if not any(locks & set(files) for _, files, _ in installs):
            continue
        for line, files, packages in installs:
            read = [f for f in files if f in locks]
            if not read:
                problems.append(
                    f"{name}: an install outside the locks, unverified: `{line}`"
                )
                continue
            count += 1
            for lock in read:
                installed[lock] += 1
            if "--require-hashes" not in line.split():
                problems.append(
                    f"{name}: installs {', '.join(read)} without "
                    f"--require-hashes: `{line}`"
                )
            if packages:
                problems.append(
                    f"{name}: installs {', '.join(packages)} by name on the line "
                    f"of {', '.join(read)} — pip refuses them unhashed; pin them "
                    "in a lock instead."
                )
            other = [f for f in files if f not in locks]
            if other:
                problems.append(
                    f"{name}: reads {', '.join(other)} next to the locks — no "
                    "check holds its pins and hashes."
                )
            if test in read and lint not in read:
                problems.append(
                    f"{name}: installs {test} without {lint}, which pins what "
                    f"the test lock leaves out: `{line}`"
                )
    for lock, times in installed.items():
        if times == 0:
            problems.append(
                f"no workflow installs {lock} — anchor gone, nothing to hold to "
                "--require-hashes."
            )
    return problems, count


def render(text: str, hashes: Mapping[str, Sequence[str]]) -> str:
    """Pure: the file with each pin's hashes replaced, in the canonical format.

    `hashes` maps a normalized name to its `sha256:…` values. Comments and
    every line that is not a pin stay as they are.
    """
    lines = text.splitlines()
    out: list[str] = []
    position = 0
    for req in requirements(text):
        if req.version is None:
            continue
        out.extend(lines[position : req.first])
        exact = EXACT.match(req.spec)
        if exact is None:  # an exact pin always matches; keeps mypy informed
            continue
        listed = sorted(set(hashes[req.name]))
        marker = f" ; {req.marker}" if req.marker else ""
        block = [f"{exact.group(1)}=={req.version}{marker} \\"]
        block += [f"    --hash={h} \\" for h in listed[:-1]]
        block.append(f"    --hash={listed[-1]}")
        if req.via:
            block.append(f"    # via {', '.join(sorted(req.via))}")
        out.extend(block)
        position = req.last + 1
    out.extend(lines[position:])
    return "\n".join(out) + "\n"


def pypi_hashes(
    name: str,
    version: str,
    fetch: Callable[[str], bytes] | None = None,
) -> list[str]:
    """Every file PyPI lists for one release, as `sha256:…`, sorted."""
    url = PYPI.format(name=name, version=version)
    if fetch is None:
        with urllib.request.urlopen(url, timeout=30) as response:
            body: bytes = response.read()
    else:
        body = fetch(url)
    files = json.loads(body).get("urls") or []
    found = sorted({f"sha256:{f['digests']['sha256']}" for f in files})
    if not found:
        raise ValueError(f"PyPI lists no file for {name}=={version} ({url})")
    return found


def fetch_all(
    text: str, fetch: Callable[[str], bytes] | None = None
) -> dict[str, list[str]]:
    """The hashes PyPI lists for every exact pin of the file."""
    return {
        req.name: pypi_hashes(req.name, req.version, fetch)
        for req in requirements(text)
        if req.version is not None
    }


def diff(text: str, fetched: Mapping[str, Sequence[str]]) -> list[str]:
    """Pure: per pin, the hashes PyPI lists that the file does not, and back."""
    out: list[str] = []
    for req in requirements(text):
        if req.version is None:
            continue
        have, want = set(req.hashes), set(fetched[req.name])
        if have != want:
            out.append(
                f"{req.spec}: {len(want - have)} hash(es) missing, "
                f"{len(have - want)} not on PyPI"
            )
    return out


def compile_command(lint_text: str, extra: Sequence[str] = ()) -> list[str]:
    """Pure: the uv call that resolves the test lock against the lint pins."""
    leave_out = [
        word
        for req in requirements(lint_text)
        if req.version is not None
        for word in ("--no-emit-package", req.name)
    ]
    return [
        "uv",
        "pip",
        "compile",
        TEST_INPUT.as_posix(),
        "--universal",
        "--python-version",
        PYTHON_FLOOR,
        "--generate-hashes",
        "--annotation-style",
        "line",
        "--custom-compile-command",
        COMPILE,
        "--constraint",
        REQUIREMENTS.as_posix(),
        *leave_out,
        *extra,
        "--output-file",
        TEST_REQUIREMENTS.as_posix(),
        "--quiet",
    ]


def summary(lock: Path, text: str) -> str:
    """Pure: `requirements-….txt: N pin(s), M hash(es).`"""
    pins = [r for r in requirements(text) if r.version is not None]
    hashes = sum(len(r.hashes) for r in pins)
    return f"{lock.as_posix()}: {len(pins)} pin(s), {hashes} hash(es)."


def main(argv: Sequence[str]) -> int:
    command = argv[0] if argv else ""
    if command not in ("update", "check", "compile") or (
        command != "compile" and len(argv) != 1
    ):
        print(__doc__.split("Usage:", 1)[1].rstrip(), file=sys.stderr)
        return 2
    if command == "compile":
        lint = (REPO_ROOT / REQUIREMENTS).read_text(encoding="utf-8")
        try:
            done = subprocess.run(
                compile_command(lint, argv[1:]), cwd=REPO_ROOT, check=False
            )
        except FileNotFoundError:
            print("uv is not on PATH; `compile` resolves with uv.", file=sys.stderr)
            return 1
        if done.returncode != 0:
            return 1
        text = (REPO_ROOT / TEST_REQUIREMENTS).read_text(encoding="utf-8")
        print(summary(TEST_REQUIREMENTS, text))
        return 0
    texts = {lock: (REPO_ROOT / lock).read_text(encoding="utf-8") for lock in LOCKS}
    try:
        fetched = {lock: fetch_all(text) for lock, text in texts.items()}
    except (OSError, ValueError, KeyError) as exc:
        print(f"PyPI did not answer as expected: {exc}", file=sys.stderr)
        return 1
    if command == "check":
        differences = [
            f"{lock.as_posix()}: {line}"
            for lock, text in texts.items()
            for line in diff(text, fetched[lock])
        ]
        for line in differences:
            print(line)
        if not differences:
            print("Both locks list exactly PyPI's files for every pin.")
        return 1 if differences else 0
    for lock, text in texts.items():
        updated = render(text, fetched[lock])
        if updated != text:
            (REPO_ROOT / lock).write_text(updated, encoding="utf-8")
        print(summary(lock, updated))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
