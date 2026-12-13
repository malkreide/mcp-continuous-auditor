#!/usr/bin/env python3
"""Find open pull requests that are not green — including the ones that look fine.

THE INCIDENT
------------
``mcp-continuous-auditor#50`` and ``#58`` both sat at ``mergeable_state:
dirty``. That is not "there will be conflicts when you merge": GitHub cannot
build a merge ref for such a pull request, so it starts **no workflows at all**.
Both pull requests had zero check runs. Neither showed a red mark, because
nothing had run to be red. A glance at "no failing checks" saw the same picture
it sees on a green pull request.

That is ``OPS-005`` ("skipped is not passed") one level up: not a skipped test,
a skipped pipeline. And it is the same shape as every other finding in this
repo — **absence of a report gets read as absence of a problem.**

WHAT THIS REPORTS
-----------------
``unbuildable``   ``mergeable_state`` is outside the buildable allow-list.
                  GitHub cannot build the merge ref, so CI cannot run.
``no_checks``     No workflow run at all on the head commit, and that commit is
                  older than ``--grace-minutes``. Below the grace period this
                  is indistinguishable from "the workflows are about to start",
                  and reporting it would make every fresh push a finding.

WHY WORKFLOW RUNS AND NOT CHECK RUNS
------------------------------------
This counted check runs until it could not. The Checks API is closed to
fine-grained personal access tokens — GitHub support: "it isn't possible to
assign Checks permissions to a Fine-grained PAT — only GitHub Apps can access
this API" (community/discussions#129512, open since 2024). There is no
repository permission to grant; ``/commits/{sha}/check-runs`` answers 403 no
matter how the token is configured, and the sweep would report every repository
as unreached.

``/actions/runs?head_sha=`` needs only ``Actions: Read``, which a fine-grained
token does offer — and it measures the incident more directly than check runs
did. What was observed was "GitHub started no workflows"; this asks that
question rather than inferring it from the reports workflows leave behind.

The narrowing is real and worth naming: a check run posted by something other
than GitHub Actions — an external CI app — no longer counts. In a repository
whose CI lives entirely outside Actions every open pull request would become a
``no_checks`` finding. The evidence line carries ``workflow_runs`` so that a
reader can tell that case from a genuine one without opening the pull request.

The summary line also carries how many open pull requests were inspected. Without
it "0 findings" out of 38 and "0 findings" out of none read identically, and the
second is not a clean portfolio — it is a sweep that examined nothing.

Every finding carries what was observed — ``mergeable_state``, head SHA, number
of workflow runs, age of the head commit. Without that a reader has to go and look
anyway, and a report you have to verify by hand is a report nobody reads. That
lesson cost a portfolio sweep a full round: 38 identically worded findings, none
of which said what the server had actually done.

TARGETS
-------
From the coverage manifest (``coverage_manifest.py --format json`` in the
portfolio repo), never from a list in this file. A hand-maintained target list
drifts exactly the way a hand-maintained version number drifts, and for the same
reason: nothing downstream disagrees with it. Archived repositories are skipped
**by name and with a reason** — they are read-only, so an open pull request
there is stuck by definition and a finding about it is noise.

Usage:
    python scripts/pr_health.py --manifest manifest.json
    python scripts/pr_health.py --manifest manifest.json --format json
    python scripts/pr_health.py --manifest manifest.json --allow-skip repo:grund

stdlib only (urllib), matching scripts/sync_findings_issues.py. Reads
GITHUB_TOKEN from the environment; the token is never logged.
"""

from __future__ import annotations

import argparse
import datetime as dt
import http.client
import json
import os
import random
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))

import coverage  # noqa: E402

_API = "https://api.github.com"

# States in which GitHub CAN build a merge ref, so workflows do run:
#   clean     mergeable, checks green
#   unstable  mergeable, a non-required check failed or is pending
#   blocked   mergeable, waiting on a required review or check
#   behind    mergeable, head is behind base (strict branch protection)
#   draft     documented value for a draft pull request
# Everything else — `dirty` and any value GitHub adds later — means no merge
# ref and therefore no CI. An allow-list rather than a deny-list on purpose: a
# future unbuildable state should surface, not pass silently.
#
# `draft` is in the list because a draft pull request DOES run workflows.
# Measured against live pull requests: swiss-public-data-mcp#31 and #32 both ran
# their full CI while still drafts. Nowadays the API reports their state as
# `clean`/`unstable` rather than `draft` at all — the value is kept here because
# it is documented, and guessing wrong in this direction would make every draft
# a finding, which is how a check stops being read.
BUILDABLE = frozenset({"clean", "unstable", "blocked", "behind", "draft"})

# `mergeable_state` is computed lazily. The first read after a push often
# returns "unknown"; treating that as unbuildable would report a finding for
# every fresh pull request. Ask again instead of guessing.
UNKNOWN = "unknown"


@dataclass
class Finding:
    repo: str
    number: int
    status: str
    title: str
    evidence: dict[str, Any] = field(default_factory=dict)

    def line(self) -> str:
        ev = ", ".join(f"{k}={v}" for k, v in self.evidence.items())
        return f"{self.repo}#{self.number} [{self.status}] {self.title[:60]} — {ev}"


ARCHIVED = "archiviert (read-only, PRs dort sind ohnehin fest)"


def read_manifest(
    path: Path,
) -> tuple[int, list[tuple[str, str]], list[tuple[str, str]]]:
    """Split the manifest into a total, targets, and justified omissions.

    The ``repositories``-shaped view of ``scripts/coverage.py``: that module
    owns the validation and the denominator, this function owns what a
    repository entry means. Both used to live here in full — and, separately,
    in ``published_probe.py``. One rule in two implementations is two chances
    to get the denominator wrong, and it had already gone wrong once (an
    all-green run exited 1 because ``2 swept + 1 skipped`` was compared against
    an expected 2).

    Archived repositories are the manifest's own justified omission: they are
    read-only, so an open pull request there is stuck by definition.
    """
    total, targets, omissions = coverage.read_manifest(
        path,
        field="repository",
        section=coverage.REPOSITORIES,
        value_of=coverage.github_slug(path),
        omit_when=lambda raw: ARCHIVED if raw.get("archived") else None,
    )
    return (
        total,
        [(e.value, e.id) for e in targets],
        [(o.name, o.reason) for o in omissions],
    )


def parse_allow_skip(values: list[str]) -> dict[str, str]:
    """``repo:grund`` — the reason is mandatory.

    A skip without a reason is not a skip, it is a gap with an alibi.
    Shared: ``scripts/coverage.py``.
    """
    return coverage.parse_allow_skip(values, noun="repo")


# --- thin GitHub REST layer (urllib) ----------------------------------------


class Unreachable(RuntimeError):
    """Every attempt at one URL failed. Carries the original error's type name.

    A bare ``RemoteDisconnected`` in the report reads like a single unlucky
    packet. It matters for the reader whether that happened once or whether the
    endpoint stayed shut across the whole backoff — the first is noise, the
    second is a repository this sweep genuinely did not see.
    """


# Retried: the transport gave up (reset, closed connection, DNS, timeout) and
# the two statuses that mean "ask again later". NOT retried: 4xx other than 429.
# A 404 or 403 answered three times is still a 404 or 403, and repeating it only
# buys the sweep three times the wall clock.
_RETRY_STATUS = frozenset({429, 500, 502, 503, 504})
# Five, not three. Run 43246726740 lost seven repositories to HTTP 503 that
# outlasted three attempts (about 3-6 s of waiting); the next day's run on the
# same commit was green. Five attempts wait 15-30 s in total, enough for a short
# GitHub hiccup, and an endpoint still shut after that still counts as unreached.
_ATTEMPTS = 5
_BACKOFF = 2.0
_MAX_SLEEP = 30.0
# `urlopen` without a timeout waits forever on a half-open socket. A sweep that
# hangs is worse than one that fails: nothing reports, and the job dies on the
# runner's own limit with no line saying which repository it stalled on.
_TIMEOUT = 30.0

# Bound at module level so a test can replace it and not actually wait. The same
# shape the portfolio's own backoff helpers use (`_sleep = asyncio.sleep`).
_sleep: Callable[[float], None] = time.sleep


def _retry_after(e: urllib.error.HTTPError) -> float | None:
    """GitHub's own hint, in seconds. Its own number beats a guessed one.

    Only the delta-seconds form is read. The HTTP-date form is legal and GitHub
    does not send it; parsing it wrong would produce a wait of decades, so an
    unparsable value falls back to the computed backoff instead.
    """
    raw = e.headers.get("Retry-After") if e.headers else None
    try:
        return max(0.0, float(raw)) if raw else None
    except (TypeError, ValueError):
        return None


def _get(url: str, token: str, attempts: int = _ATTEMPTS) -> Any:
    """One GET, retried through transient transport failures.

    THE INCIDENT
    ------------
    Run 34755776276 swept 44 of 47 repositories, found nothing wrong in 45 open
    pull requests, and exited 1. One repository — ``termdat-mcp`` — answered a
    single request with ``RemoteDisconnected: Remote end closed connection
    without response``, the sweep counted it as unreached, and coverage came out
    at 46/47. That is the coverage gate doing exactly its job: a repository that
    threw is not a repository that was clean. But the gap was a dropped TCP
    connection, not a fact about ``termdat-mcp``, and a red run that a re-run
    turns green teaches a reader to re-run rather than to look.

    So the repair belongs here and not at the gate. Widening the gate to tolerate
    one unreached repository would buy green runs by making "nobody looked" and
    "nothing found" indistinguishable again — the one substitution this whole
    script exists to prevent. Asking a second time costs two seconds and either
    gets the answer or proves the endpoint really is down.
    """
    req = urllib.request.Request(url, method="GET")
    req.add_header("Authorization", f"Bearer {token}")
    req.add_header("Accept", "application/vnd.github+json")
    req.add_header("User-Agent", "mcp-continuous-auditor/pr-health")
    for attempt in range(1, attempts + 1):
        try:
            with urllib.request.urlopen(  # noqa: S310 - fixed api.github.com host
                req, timeout=_TIMEOUT
            ) as resp:
                raw = resp.read().decode("utf-8")
            return json.loads(raw) if raw else {}
        except urllib.error.HTTPError as e:
            # HTTPError is a subclass of URLError, so it has to be caught first
            # or a 404 would be retried as if it were a dropped connection.
            if e.code not in _RETRY_STATUS or attempt == attempts:
                raise
            wait = _retry_after(e)
        except (urllib.error.URLError, http.client.HTTPException, OSError) as e:
            # `RemoteDisconnected` arrives raw: urllib wraps only what `request()`
            # raises, and this one comes out of `getresponse()`, one line later.
            if attempt == attempts:
                raise Unreachable(
                    f"{type(e).__name__} nach {attempts} Versuchen: {e}"
                ) from e
            wait = None
        if wait is None:
            # Jittered, so 47 repositories hitting the same rate limit do not all
            # come back in the same second and trip it again together.
            wait = _BACKOFF ** (attempt - 1) * (1.0 + random.random())
        _sleep(min(wait, _MAX_SLEEP))
    raise AssertionError("unreachable")  # pragma: no cover - loop always returns


def open_pulls(repo: str, token: str) -> list[dict[str, Any]]:
    url = f"{_API}/repos/{repo}/pulls?state=open&per_page=100"
    result = _get(url, token)
    return result if isinstance(result, list) else []


def pull_detail(repo: str, number: int, token: str) -> dict[str, Any]:
    """The list endpoint omits ``mergeable_state``; only the single-PR one has it."""
    detail: dict[str, Any] = _get(f"{_API}/repos/{repo}/pulls/{number}", token)
    return detail


def workflow_run_count(repo: str, sha: str, token: str) -> int:
    """How many Actions runs GitHub started for this commit.

    Not ``/commits/{sha}/check-runs``: that endpoint is unreachable for every
    fine-grained token there is (see the module docstring). ``per_page=1``
    because only ``total_count`` is read — the runs themselves are never
    inspected, and pulling 30 of them per pull request across 47 repositories
    would cost pages nobody looks at.
    """
    ref = urllib.parse.quote(sha, safe="")
    data = _get(f"{_API}/repos/{repo}/actions/runs?head_sha={ref}&per_page=1", token)
    return int(data.get("total_count", 0)) if isinstance(data, dict) else 0


def commit_age_minutes(repo: str, sha: str, token: str, now: dt.datetime) -> float:
    data = _get(
        f"{_API}/repos/{repo}/commits/{urllib.parse.quote(sha, safe='')}", token
    )
    when = data.get("commit", {}).get("committer", {}).get("date")
    if not when:
        # No timestamp is not "brand new". Treating it as fresh would suppress
        # the finding; treating it as old surfaces it for a human to dismiss.
        return float("inf")
    stamp = dt.datetime.fromisoformat(when.replace("Z", "+00:00"))
    return (now - stamp).total_seconds() / 60.0


def classify(
    pr: dict[str, Any],
    runs: int,
    age_minutes: float,
    grace_minutes: float,
) -> str | None:
    """``unbuildable`` / ``no_checks`` / None. Pure — the tests drive this.

    The status keeps the name ``no_checks`` although the number behind it is now
    workflow runs: it names the condition ("no CI ran"), which did not change,
    and it is the string the reports written so far already carry. What the
    probe measured DID change, so the evidence key did — ``workflow_runs``.
    """
    state = pr.get("mergeable_state")
    if state is not None and state != UNKNOWN and state not in BUILDABLE:
        return "unbuildable"
    if runs == 0 and age_minutes >= grace_minutes:
        return "no_checks"
    return None


@dataclass
class Sweep:
    """One repository's result: the findings AND how many pull requests produced them.

    Findings alone cannot say the difference between "this repository had no open
    pull requests" and "it had nine, all healthy". Both print zero, and a reader
    who takes the first for the second has read a probe that did not run as one
    that found nothing — the same substitution `#50` and `#58` cost a round on,
    one level further down.

    ``pulls`` counts only pull requests actually inspected. A repository that
    threw partway through never returns a Sweep at all: it lands in ``errors``,
    counts against the denominator, and contributes no coverage — an HTTP 404
    does not mean "there was nothing there".
    """

    findings: list[Finding] = field(default_factory=list)
    pulls: int = 0


def inspect(repo: str, token: str, grace: float, now: dt.datetime) -> Sweep:
    findings: list[Finding] = []
    pulls = 0
    for stub in open_pulls(repo, token):
        pulls += 1
        number = stub["number"]
        pr = pull_detail(repo, number, token)
        if pr.get("mergeable_state") == UNKNOWN:
            # Lazily computed; the first read after a push is often "unknown".
            pr = pull_detail(repo, number, token)
        sha = pr.get("head", {}).get("sha", "")
        runs = workflow_run_count(repo, sha, token) if sha else 0
        age = commit_age_minutes(repo, sha, token, now) if sha else float("inf")
        status = classify(pr, runs, age, grace)
        if status:
            findings.append(
                Finding(
                    repo=repo,
                    number=number,
                    status=status,
                    title=pr.get("title", ""),
                    evidence={
                        "mergeable_state": pr.get("mergeable_state"),
                        "draft": pr.get("draft"),
                        "head": sha[:7],
                        "workflow_runs": runs,
                        "head_age_min": round(age)
                        if age != float("inf")
                        else "unbekannt",
                    },
                )
            )
    return Sweep(findings=findings, pulls=pulls)


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="pr_health")
    p.add_argument(
        "--manifest",
        required=True,
        type=Path,
        help="coverage_manifest.py --format json",
    )
    p.add_argument(
        "--token-env", default="GITHUB_TOKEN", help="env var holding the PAT"
    )
    p.add_argument(
        "--grace-minutes",
        type=float,
        default=10.0,
        help="unterhalb dieses Alters ist 'keine Checks' nicht von 'startet gleich' zu trennen",
    )
    p.add_argument("--allow-skip", action="append", default=[], metavar="REPO:GRUND")
    p.add_argument("--format", choices=("text", "json"), default="text")
    p.add_argument(
        "--json-out",
        type=Path,
        metavar="PFAD",
        help=(
            "schreibt den JSON-Bericht zusaetzlich in eine Datei; --format steuert "
            "weiterhin nur stdout. Damit braucht ein Lauf, der die Datei aufhebt UND "
            "eine lesbare Zusammenfassung druckt, keinen zweiten Durchgang"
        ),
    )
    args = p.parse_args(argv)

    token = os.environ.get(args.token_env, "")
    if not token:
        raise SystemExit(f"{args.token_env} ist nicht gesetzt")

    total, entries, omissions = coverage.read_manifest(
        args.manifest,
        field="repository",
        section=coverage.REPOSITORIES,
        value_of=coverage.github_slug(args.manifest),
        omit_when=lambda raw: ARCHIVED if raw.get("archived") else None,
    )
    allowed = parse_allow_skip(args.allow_skip)
    # Ein `--allow-skip` auf einen Namen, den das Manifest nicht kennt, bewirkt
    # nichts und sieht wie eine Entscheidung aus. Der gefaehrliche Fall ist der
    # umbenannte Eintrag: der Operator glaubt, ein Ziel auszulassen, waehrend
    # ein anderes unbemerkt dazukam.
    stray = coverage.unknown_skips(allowed, entries, omissions)
    if stray:
        raise SystemExit(
            "--allow-skip nennt Namen, die im Manifest nicht vorkommen: "
            + ", ".join(stray)
            + ". Ein Skip, der nichts ueberspringt, ist keine Entscheidung"
        )
    kept, by_flag = coverage.split_allowed(entries, allowed)
    skipped = [(o.name, o.reason) for o in (*omissions, *by_flag)]
    swept = [(e.value, e.id) for e in kept]

    now = dt.datetime.now(dt.UTC)
    findings: list[Finding] = []
    pulls = 0
    errors: list[tuple[str, str]] = []
    for slug, _sid in swept:
        try:
            sweep = inspect(slug, token, args.grace_minutes, now)
            findings += sweep.findings
            pulls += sweep.pulls
        except urllib.error.HTTPError as e:
            errors.append((slug, f"HTTP {e.code}"))
        except Exception as e:  # noqa: BLE001 - ein Repo darf den Sweep nicht abbrechen
            # Ohne das endet ein Lauf beim ersten Ausrutscher und berichtet ueber
            # ein Praefix der Zielliste, als waere es die Liste.
            errors.append((slug, f"{type(e).__name__}: {e}"))

    # Ein Repo, das einen Fehler geworfen hat, steht in `swept` UND in `errors`.
    # Beide zu addieren zaehlt es doppelt — und meldet dann "2 von 1", also
    # mehr Deckung als es Ziele gibt. Genau die Sorte Nenner-Fehler, gegen die
    # dieser Block gebaut ist; einmal ausgeliefert habe ich sie schon.
    unreached = {r for r, _ in errors}
    measured = [slug for slug, _ in swept if slug not in unreached]
    # Ein Repo ohne Ergebnis waere ein stiller Ausfall — genau die Sorte, die
    # aussieht wie ein sauberer Lauf. Fehler zaehlen gegen dieselbe Soll-Zahl,
    # sind aber KEINE Deckung: ein HTTP 404 heisst nicht "dort ist nichts".
    cov = coverage.build(
        total,
        len(measured),
        [coverage.Omission(r, g) for r, g in skipped],
        sorted(unreached),
    )
    coverage_ok = cov.complete

    doc = {
        "schema": 1,
        "probe": "pr-health",
        "coverage": {
            **cov.as_dict(),
            # `measured`/`ok` bleiben als Alias erhalten: sie stehen in
            # den Berichten, die dieser Lauf schon geschrieben hat.
            "measured": len(measured),
            "ok": coverage_ok,
            "errors": [{"repo": r, "detail": d} for r, d in errors],
        },
        # Deliberately a sibling of `findings`, not a member of `coverage`: it
        # counts pull requests, and `coverage` counts repositories. Sitting
        # inside that block it would sooner or later be added to a denominator
        # that means something else.
        "pulls_examined": pulls,
        "findings": [f.__dict__ for f in findings],
    }

    # Die Datei kommt aus demselben Lauf wie die gedruckte Zusammenfassung.
    # Vorher hob der Workflow `--format json` in einer Datei auf und liess ein
    # zweites, INLINE geschriebenes Python daraus die Zusammenfassung bauen —
    # mit Schluesselnamen, die es nie gab (`swept`, `skipped[].repo`). Das flog
    # nicht auf: alle Laeufe davor starben schon an der Token-Gate, und als der
    # Reporter endlich lief, riss sein KeyError den Schritt nicht mit. Ein Lauf,
    # der nichts berichtet hat, sah aus wie ein sauberer (OPS-005).
    if args.json_out:
        args.json_out.write_text(
            json.dumps(doc, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
        )

    if args.format == "json":
        json.dump(doc, sys.stdout, indent=2, ensure_ascii=False)
        sys.stdout.write("\n")
    else:
        for f in findings:
            print(f.line())
        for r, d in errors:
            print(f"{r}: nicht erhoben ({d})", file=sys.stderr)
        # `pulls` steht VOR den Befunden, weil es sie qualifiziert: "0 Befunde"
        # aus 38 geprueften Pull Requests und "0 Befunde" aus keinem einzigen
        # sind verschiedene Aussagen, und ohne die Zahl sehen sie gleich aus.
        print(
            f"\n{len(measured)}/{total} Repos geprueft, {len(skipped)} uebersprungen, "
            f"{len(errors)} nicht erreichbar — {pulls} offene PRs geprueft, "
            f"{len(findings)} Befunde"
        )
        for r, g in skipped:
            print(f"  uebersprungen: {r} ({g})")
        print(cov.covered())

    if not coverage_ok:
        print(
            f"Deckung unvollstaendig: {cov.covered()} — "
            "'nicht hingesehen' und 'nichts gefunden' sind verschiedene Aussagen",
            file=sys.stderr,
        )
        return coverage.EXIT_INCOMPLETE
    return 2 if findings else 0


if __name__ == "__main__":
    raise SystemExit(main())
