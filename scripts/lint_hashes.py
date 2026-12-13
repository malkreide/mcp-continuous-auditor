#!/usr/bin/env python3
"""Hash-lock `requirements-lint.txt`: its parser, its constraints view, its updater.

WHY HASHES. A pin names a version; a hash names the bytes. With
`--require-hashes`, pip checks every file it installs against the hashes listed
with its pin and refuses one that does not match: a file replaced on the index,
a mirror that serves something else, a man in the middle. The lint job installs
the tools that decide whether this repository is green; with hashes, it runs
only bytes that someone looked at when the hashes were written.

EVERY FILE OF A RELEASE IS LISTED, not only the wheels CI downloads. A
checkout on Windows or macOS installs from the same file, and pip refuses a
file whose hash is missing. `update` takes the list from PyPI's JSON API, which
names every file of a release with its SHA-256.

ONE INSTALL CALL CANNOT MIX hashed and unhashed requirements. Once one
requirement carries a hash, pip wants every requirement of that call pinned and
hashed, and a hashed file given as constraints (`-c`) switches that mode on as
well — measured with pip 24.0 and 26.2. So `tests.yml` installs this file on its
own, then the unpinned fastmcp and httpx in a second call constrained by
`constraints`: the same pins without their hashes. The second call cannot move
a verified package; pip picks the other packages around the pins instead, older
ones if a newer release asks for more than a pin allows.

THE FORMAT is pip-compile's:

    librt==0.17.0 \\
        --hash=sha256:... \\
        --hash=sha256:...
        # via mypy

The `# via` goes on its own line after the last hash. pip ends a logical line at
a comment, so a comment before the backslash would cut the hashes off the pin.

THE PARSER FOLLOWS PIP: a line ending in a backslash continues, unless it is a
comment; a comment starts at `#` at the start of a line or after whitespace.
Check 8 reads the pins and their `# via` through it, check 9 the hashes.

Stdlib only, like the rest of the tooling. Only `update` and `check` touch the
network; the parser, the constraints view and the findings are pure.

Exit codes:
  0  done; for `check`: the file lists exactly the files PyPI lists
  1  `check` found a difference, or PyPI did not answer as expected
  2  usage error

Usage:
    python scripts/lint_hashes.py update        # rewrite the hashes from PyPI
    python scripts/lint_hashes.py check         # compare them with PyPI
    python scripts/lint_hashes.py constraints   # the pins, without hashes
"""

from __future__ import annotations

import json
import re
import sys
import urllib.request
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
REQUIREMENTS = Path("requirements-lint.txt")
WORKFLOWS = Path(".github") / "workflows"
PYPI = "https://pypi.org/pypi/{name}/{version}/json"

# pip's own two rules (`pip._internal.req.req_file`): a comment line, and a
# comment anywhere in a line.
COMMENT_LINE = re.compile(r"(^|\s+)#.*$")
COMMENT = re.compile(r"(^|\s+)#(.*)$")
NAME = re.compile(r"^([A-Za-z0-9][A-Za-z0-9._-]*)")
EXACT = re.compile(r"^([A-Za-z0-9][A-Za-z0-9._-]*)\s*==\s*([^\s;]+)$")
VIA = re.compile(r"^\s*via\s+(\S.*)$")
HASH = re.compile(r"^sha256:[0-9a-f]{64}$")
# `pip install … -r requirements-lint.txt`, also `--requirement`.
READS_FILE = re.compile(r"(?:-r|--requirement)[\s=]+\S*requirements-lint\.txt")
PIP_INSTALL = re.compile(r"\bpip3?\b.*\binstall\b")
CONSTRAINED = re.compile(r"(?:^|\s)(?:-c|--constraint)(?:[\s=]|$)")


def normalize(name: str) -> str:
    """PEP 503: `typing_extensions` and `Typing-Extensions` are one package."""
    return re.sub(r"[-_.]+", "-", name).lower()


@dataclass(frozen=True)
class Requirement:
    """One logical requirement line, with the `# via` line that follows it.

    `first` and `last` are 0-based physical line numbers; `last` includes the
    `# via` line when there is one. `version` is None unless the line pins
    exactly (`name==version`, no marker).
    """

    first: int
    last: int
    spec: str
    name: str
    version: str | None
    hashes: tuple[str, ...]
    options: tuple[str, ...]
    via: frozenset[str]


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
    found = VIA.match(comment)
    if found is None:
        return frozenset()
    return frozenset(
        normalize(p.strip()) for p in found.group(1).split(",") if p.strip()
    )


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
                out[-1] = Requirement(
                    previous.first,
                    last,
                    previous.spec,
                    previous.name,
                    previous.version,
                    previous.hashes,
                    previous.options,
                    previous.via | via,
                )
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
            )
        )
    return out


def constraints(text: str) -> str:
    """Pure: the exact pins, one per line, without hashes — for `pip -c`."""
    pins = [r.spec for r in requirements(text) if r.version is not None]
    head = f"# Generated from {REQUIREMENTS.as_posix()} by scripts/lint_hashes.py.\n"
    return head + "".join(f"{pin}\n" for pin in pins)


def findings(text: str) -> list[str]:
    """Pure: what keeps the file from being a complete hash lock."""
    source = REQUIREMENTS.as_posix()
    found = requirements(text)
    if not found:
        return [f"{source} names no requirement — anchor gone."]
    problems: list[str] = []
    seen: set[str] = set()
    for req in found:
        where = f"{source}:{req.first + 1}"
        label = req.spec or " ".join(req.options)
        if req.version is None:
            problems.append(f"{where}: `{label}` is not a plain `name==version` pin.")
            continue
        if req.name in seen:
            problems.append(f"{where}: {req.name} is pinned more than once.")
        seen.add(req.name)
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


def _packages(line: str) -> list[str]:
    """The packages a pip install line names by itself, options and files aside."""
    words = line.split()
    start = next(i for i, w in enumerate(words) if w == "install") + 1
    out: list[str] = []
    takes_value = False
    for word in words[start:]:
        if takes_value:
            takes_value = False
        elif word in ("-r", "--requirement", "-c", "--constraint"):
            takes_value = True
        elif not word.startswith("-"):
            out.append(word)
    return out


def install_findings(workflows: Mapping[str, str]) -> tuple[list[str], int]:
    """Pure: `(findings, installs of the file found)` over workflow texts.

    Every pip install that reads the file must pass `--require-hashes`: without
    it, a file whose hashes were taken out installs unverified and nothing
    says so. It must name no package besides the file, which pip would refuse
    unhashed. In a workflow that installs the file, every other pip install
    must be constrained (`-c`), or it could replace a verified package.
    """
    problems: list[str] = []
    count = 0
    for name, text in sorted(workflows.items()):
        installs = [ln for ln in _shell_lines(text) if PIP_INSTALL.search(ln)]
        reading = [ln for ln in installs if READS_FILE.search(ln)]
        count += len(reading)
        for line in reading:
            if "--require-hashes" not in line.split():
                problems.append(
                    f"{name}: installs {REQUIREMENTS.as_posix()} without "
                    f"--require-hashes: `{line.strip()}`"
                )
            extra = _packages(line)
            if extra:
                problems.append(
                    f"{name}: installs {', '.join(extra)} on the same line as "
                    f"{REQUIREMENTS.as_posix()} — pip refuses them unhashed; "
                    "a second, constrained call installs them."
                )
        if not reading:
            continue
        for line in installs:
            if line not in reading and not CONSTRAINED.search(line):
                problems.append(
                    f"{name}: a second install, not constrained to the pins: "
                    f"`{line.strip()}`"
                )
    if count == 0:
        problems.append(
            f"no workflow installs {REQUIREMENTS.as_posix()} — anchor gone, nothing "
            "to hold to --require-hashes."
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
        block = [f"{exact.group(1)}=={req.version} \\"]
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


def main(argv: Sequence[str]) -> int:
    if len(argv) != 1 or argv[0] not in ("update", "check", "constraints"):
        print(__doc__.split("Usage:", 1)[1].rstrip(), file=sys.stderr)
        return 2
    path = REPO_ROOT / REQUIREMENTS
    text = path.read_text(encoding="utf-8")
    if argv[0] == "constraints":
        sys.stdout.write(constraints(text))
        return 0
    try:
        fetched = fetch_all(text)
    except (OSError, ValueError, KeyError) as exc:
        print(f"PyPI did not answer as expected: {exc}", file=sys.stderr)
        return 1
    if argv[0] == "check":
        differences = diff(text, fetched)
        for line in differences:
            print(line)
        if not differences:
            print(f"{REQUIREMENTS.as_posix()}: every pin lists exactly PyPI's files.")
        return 1 if differences else 0
    updated = render(text, fetched)
    if updated != text:
        path.write_text(updated, encoding="utf-8")
    total = sum(len(v) for v in fetched.values())
    print(f"{REQUIREMENTS.as_posix()}: {len(fetched)} pin(s), {total} hash(es).")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
