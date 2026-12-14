#!/usr/bin/env python3
"""Has fastmcp, or anything else `requirements-test.in` names, moved past the lock?

WHAT THIS COMPLETES
-------------------
`requirements-test.txt` pins fastmcp, httpx and everything they pull in, with
hashes, so the test job installs the same bytes every time. That makes it
reproducible, and it makes it blind: nothing in the lock says when fastmcp
ships a release the tests have never seen. For a tool that audits MCP servers,
many of them built on fastmcp, that is the release that matters most.

So this is the other half, in the shape of `audit_pin_drift.py`: the lock stays
pinned, so the tests stay reproducible, and a weekly run
(`.github/workflows/lock-drift.yml`) makes the drift visible anyway. **A red
result is not a defect of this repository and no reason to block a pull
request.** It is the prompt to resolve the lock again, on purpose.

WHAT IS COMPARED
----------------
For every name in `requirements-test.in` (fastmcp and httpx today), the version
`requirements-test.txt` pins, against the index:

* the newest release a plain `pip install` would take: neither yanked nor a
  pre-release. Measured: PyPI lists httpx 1.0.dev3 beside 0.29.0, and the last
  entry of the list would have named a development release;
* the newest of those that admits the Python the lock is resolved for
  (`lint_hashes.PYTHON_FLOOR`, 3.11). Measured: fastmcp 4.2.9 asks for
  `>=3.11`, exactly that floor. Should the next release ask for more,
  `compile` would leave the lock where it is, and the advice to run it would
  be wrong.

The names of the input file, not all 63 pins: those are the choices made on
purpose, the rest follows them, and a weekly list of certifi releases stops
being read. To watch another package — `mcp`, say — name it in
`requirements-test.in`; it is then also resolved as a choice of its own.

FIVE STATES, because the next step differs for each
---------------------------------------------------
OK         the pin is the newest release.
DRIFT      a newer release admits the floor. `compile --upgrade-package NAME`
           moves the lock; read what changed, then run the suite.
BLOCKED    newer releases exist, but none admits the floor. The lock cannot
           move without raising it: a decision about Python, not a bump.
WITHDRAWN  the pinned release is yanked, or not on the index at all. Read why
           before resolving again.
UNKNOWN    the index did not answer, a `requires-python` could not be
           decided, or two versions could not be ordered (4.3.0 against
           4.3.0rc1). Nothing was compared, and that is never a pass.

THE DOCTRINE, as in `audit_pin_drift.py`: an unreachable index is not a pass;
a missing anchor (the input file, a name the lock does not pin) is an error,
not a default; and this script does not write. Resolving the lock again means
reading what changed between two releases, and that belongs to a person.

The index is read through `yank_probe` and `shipped_probe`: the Simple API in
its PEP 691 shape, yank flags per file, pre-releases. `requires-python` comes
from the same response; PyPI serves the JSON flavour, which carries it.

Exit codes:
  0  every name is at its newest release; `--summary` always
  1  drift, blocked, withdrawn, or not measured
  2  usage error (an anchor is missing)

Usage:
    python scripts/lock_drift.py
    python scripts/lock_drift.py --format json > drift.json
    python scripts/lock_drift.py --summary drift.json   # Markdown for CI
"""

from __future__ import annotations

import argparse
import json
import sys
from collections.abc import Callable, Mapping, Sequence
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))

import lint_hashes as lh  # noqa: E402
import shipped_probe as sp  # noqa: E402
import yank_probe as yp  # noqa: E402

#: `(payload, status, detail)` for one project page, as `yank_probe` answers.
Fetch = Callable[[str], tuple[dict[str, Any] | None, str, str]]

TITLE = "## Test lock drift"


@dataclass(frozen=True)
class Verdict:
    """One watched package: what the lock pins, what the index offers."""

    name: str
    pinned: str
    state: str
    newest: str | None
    reachable: str | None
    message: str


def watched(input_text: str, lock_text: str) -> dict[str, str]:
    """Pure: `{name: pinned version}` for every name the input asks for.

    Raises `LookupError` when there is nothing to compare: an input without
    names, or a name the lock does not pin exactly once. Falling back to
    fewer names would make a broken lock read as a quiet week.
    """
    names = [r.name for r in lh.requirements(input_text) if r.name]
    if not names:
        raise LookupError(
            f"{lh.TEST_INPUT.as_posix()} names no package — the anchor is gone."
        )
    pins: dict[str, list[str]] = {}
    for req in lh.requirements(lock_text):
        if req.version is not None:
            pins.setdefault(req.name, []).append(req.version)
    out: dict[str, str] = {}
    for name in names:
        versions = pins.get(name, [])
        if len(versions) != 1:
            raise LookupError(
                f"{lh.TEST_REQUIREMENTS.as_posix()} pins {name} "
                f"{len(versions)} time(s), not once — run `{lh.COMPILE}`."
            )
        out[name] = versions[0]
    return out


def admits(requires_python: str | None, floor: str) -> bool | None:
    """Pure: does a `requires-python` accept the floor? None when undecidable."""
    if requires_python is None or not requires_python.strip():
        return True
    clauses: list[tuple[str, str]] = []
    for part in requires_python.split(","):
        found = yp._CLAUSE.fullmatch(part.strip())
        if found is None:
            return None
        clauses.append((found.group(1), found.group(2)))
    return yp.Requirement(name="python", clauses=tuple(clauses)).admits(floor)


def _requires_python(payload: Mapping[str, Any], name: str) -> dict[str, set[str]]:
    """Per version, the `requires-python` of its files ("" for none)."""
    out: dict[str, set[str]] = {}
    for entry in payload.get("files") or []:
        if not isinstance(entry, dict):
            continue
        version = sp.version_from_filename(str(entry.get("filename", "")), name)
        if version:
            out.setdefault(version, set()).add(str(entry.get("requires-python") or ""))
    return out


def _admitted(specs: set[str], floor: str) -> bool | None:
    """A release admits the floor when one of its files does: pip picks it."""
    verdicts = [admits(spec, floor) for spec in specs] or [True]
    if any(verdicts):
        return True
    return None if None in verdicts else False


def judge(
    name: str,
    pinned: str,
    fetched: tuple[Mapping[str, Any] | None, str, str],
    floor: str = lh.PYTHON_FLOOR,
) -> Verdict:
    """Pure: the state of one watched package, from its project page."""
    payload, status, detail = fetched

    def verdict(
        state: str,
        message: str,
        newest: str | None = None,
        reachable: str | None = None,
    ) -> Verdict:
        return Verdict(name, pinned, state, newest, reachable, message)

    if status == "not_published":
        return verdict(
            "WITHDRAWN",
            f"WITHDRAWN: the lock pins {name} {pinned}, and the index does not "
            "know the project at all.",
        )
    if payload is None:
        return verdict(
            "UNKNOWN",
            f"UNKNOWN: {name}: the index did not answer ({detail or status}). "
            "Nothing was compared, so this is NOT a pass.",
        )
    releases = yp.collect_releases(dict(payload), name)
    mine = next((r for r in releases if r.version == pinned), None)
    if mine is None:
        return verdict(
            "WITHDRAWN",
            f"WITHDRAWN: the lock pins {name} {pinned}, which the index does not list.",
        )
    if mine.yanked:
        reason = f" Reason given: {mine.yank_reason}" if mine.yank_reason else ""
        return verdict(
            "WITHDRAWN",
            f"WITHDRAWN: the lock pins {name} {pinned}, which is yanked.{reason}",
        )
    newest = yp.choose_reference(releases)
    pinned_key = sp.release_key(pinned)
    if newest is None or pinned_key is None:
        return verdict(
            "UNKNOWN",
            f"UNKNOWN: {name}: no plain release to compare {pinned} with.",
            newest,
        )
    if newest == pinned:
        return verdict(
            "OK", f"In sync: {name} {pinned} is the newest release.", newest, pinned
        )
    ahead = yp._cmp(sp.release_key(newest) or (), pinned_key)
    if ahead < 0:
        # The lock is ahead of every plain release: a pre-release the input
        # asked for, or a newer release yanked since. Nothing to move to.
        return verdict(
            "OK",
            f"In sync: {name} {pinned}; no plain release is newer "
            f"(the newest is {newest}).",
            newest,
            pinned,
        )
    if ahead == 0:
        # Same release segment, different version: 4.3.0 against 4.3.0rc1, or
        # a post-release. `release_key` does not order those, and `yank_probe`
        # reports what it cannot order instead of guessing; so does this.
        return verdict(
            "UNKNOWN",
            f"UNKNOWN: {name}: the lock pins {pinned}, the newest release is "
            f"{newest}, and this script cannot order the two.",
            newest,
        )
    requires = _requires_python(payload, name)
    newer = sorted(
        (
            r.version
            for r in releases
            if not r.yanked
            and not sp.is_prerelease(r.version)
            and (key := sp.release_key(r.version)) is not None
            and yp._cmp(key, pinned_key) > 0
        ),
        key=lambda v: sp.release_key(v) or (),
        reverse=True,
    )
    asks = ", ".join(sorted(requires.get(newest, set()) - {""})) or "nothing"
    for version in newer:
        ok = _admitted(requires.get(version, set()), floor)
        if ok is None:
            return verdict(
                "UNKNOWN",
                f"UNKNOWN: {name} {version} asks for Python "
                f"{', '.join(sorted(requires.get(version, set())))}, which this "
                f"script cannot hold against {floor}.",
                newest,
            )
        if ok:
            beyond = (
                f" {newest} is newer still, but asks for Python {asks}."
                if version != newest
                else ""
            )
            return verdict(
                "DRIFT",
                f"DRIFT: the lock pins {name} {pinned}; {version} is out and "
                f"admits Python {floor}.{beyond}",
                newest,
                version,
            )
    return verdict(
        "BLOCKED",
        f"BLOCKED: {name} {newest} is out, but asks for Python {asks}. Nothing "
        f"newer than the pinned {pinned} admits {floor}, the Python the lock is "
        "resolved for.",
        newest,
        pinned,
    )


#: What to do, per state. The advice follows the state, as in
#: `audit-pin-drift.yml`: telling someone to resolve again when nothing was
#: measured, or when the pin was withdrawn, sends them the wrong way.
ADVICE = {
    "DRIFT": (
        "**Moving the lock, in one pull request:**\n\n"
        "1. `python scripts/lint_hashes.py compile {upgrade}`\n"
        "2. read what changed between the two releases\n"
        "3. run the suite as `tests.yml` does\n\n"
        "The second step is the reason this is not automated."
    ),
    "BLOCKED": (
        "**The lock cannot follow without a newer Python.** The floor is "
        "`PYTHON_FLOOR` in `scripts/lint_hashes.py`, the oldest Python of "
        "`tests.yml`. Raising it is a decision about the Pythons this "
        "repository supports, not a version bump."
    ),
    "WITHDRAWN": (
        "**The pinned release is withdrawn or gone.** Read why before "
        "resolving again: a yank usually names the defect, and the next "
        "release may or may not fix it."
    ),
    "UNKNOWN": (
        "**Nothing was compared.** The index did not answer, a "
        "`requires-python` could not be read, or two versions could not be "
        "ordered; the message above says which. Re-run, or compare by hand; "
        "the lock itself is not implicated."
    ),
}


def report(verdicts: list[Verdict], floor: str = lh.PYTHON_FLOOR) -> dict[str, Any]:
    """Pure: the JSON report the workflow keeps."""
    return {
        "input": lh.TEST_INPUT.as_posix(),
        "lock": lh.TEST_REQUIREMENTS.as_posix(),
        "floor": floor,
        "ok": all(v.state == "OK" for v in verdicts),
        "packages": [asdict(v) for v in verdicts],
    }


def markdown(raw: str) -> str:
    """Pure: the job summary for a report `--format json` wrote.

    An empty or unreadable report still renders: the summary step runs
    `if: always()`, and a summary that dies takes the explanation with it.
    """
    try:
        data = json.loads(raw) if raw.strip() else None
    except ValueError:
        data = None
    if not isinstance(data, dict) or not isinstance(data.get("packages"), list):
        return f"{TITLE}\n\nNo result — see the log of the previous step.\n"
    packages = [p for p in data["packages"] if isinstance(p, dict)]
    lines = [TITLE + ("" if data.get("ok") else " — action needed"), ""]
    lines += ["| package | pinned | newest | admits the floor | state |"]
    lines += ["|---|---|---|---|---|"]
    for p in packages:
        cells = [p.get(k) or "—" for k in ("name", "pinned", "newest", "reachable")]
        lines.append(f"| {' | '.join(f'`{c}`' for c in cells)} | {p.get('state')} |")
    lines += ["", f"Python floor of the lock: `{data.get('floor')}`.", ""]
    lines += [f"- {p.get('message')}" for p in packages]
    states = {p.get("state") for p in packages}
    upgrade = " ".join(
        f"--upgrade-package {p.get('name')}"
        for p in packages
        if p.get("state") == "DRIFT"
    )
    for state in ("WITHDRAWN", "UNKNOWN", "BLOCKED", "DRIFT"):
        if state in states:
            lines += ["", ADVICE[state].replace("{upgrade}", upgrade)]
    return "\n".join(lines) + "\n"


def main(
    argv: Sequence[str] | None = None,
    fetch: Fetch | None = None,
    root: Path | None = None,
) -> int:
    parser = argparse.ArgumentParser(
        prog="lock_drift",
        description="Compare what requirements-test.in names against the index.",
    )
    parser.add_argument("--format", choices=("text", "json"), default="text")
    parser.add_argument("--summary", metavar="REPORT", type=Path)
    parser.add_argument("--index-url", default=sp.DEFAULT_INDEX)
    parser.add_argument("--timeout", type=float, default=30.0)
    args = parser.parse_args(argv)

    if args.summary is not None:
        path: Path = args.summary
        raw = path.read_text(encoding="utf-8") if path.is_file() else ""
        sys.stdout.write(markdown(raw))
        return 0

    base = lh.REPO_ROOT if root is None else root
    try:
        texts = [
            (base / source).read_text(encoding="utf-8")
            for source in (lh.TEST_INPUT, lh.TEST_REQUIREMENTS)
        ]
        pins = watched(*texts)
    except (OSError, LookupError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 2

    def from_index(name: str) -> tuple[dict[str, Any] | None, str, str]:
        return yp.fetch_project(name, args.index_url, args.timeout)

    ask = from_index if fetch is None else fetch
    verdicts = [judge(name, pinned, ask(name)) for name, pinned in pins.items()]
    result = report(verdicts)
    if args.format == "json":
        print(json.dumps(result, indent=2))
    else:
        for v in verdicts:
            print(v.message)
    return 0 if result["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
