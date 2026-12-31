"""Compare expected schedules with actual Actions runs. GET only by default."""

from __future__ import annotations

import argparse
import base64
import json
import os
import re
import sys
import tomllib
import urllib.parse
from collections.abc import Callable
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

import yaml

sys.path.insert(0, str(Path(__file__).resolve().parent))
import pr_health  # noqa: E402

Row = dict[str, Any]
Fetch = Callable[[str], Any]
API = "https://api.github.com/repos/"
POLICY = ".github/live-monitor.json"
DIR = ".github/workflows/"
BAD = {
    "failure",
    "timed_out",
    "startup_failure",
    "action_required",
    "cancelled",
    "stale",
}
# What a source outage can cause. Every other alert is about the workflow itself.
OUTAGE_ALERTS = {"last_not_successful", "repeated_failure"}
OUTAGE_MAX_DAYS = 14
OUTAGE_FIELDS = {"repo", "workflow", "reason", "issue", "reviewed", "until"}


def age(stamp: str, now: datetime) -> float:
    return (now - datetime.fromisoformat(stamp)).total_seconds() / 3600


def running_workflow(ref: str | None) -> tuple[str, str] | None:
    """Repository and file of the workflow this runs in, from GITHUB_WORKFLOW_REF."""
    match = re.fullmatch(r"([^/]+/[^/]+)/\.github/workflows/([^/@]+)@.+", ref or "")
    return (match[1], match[2]) if match else None


def evaluate(
    state: str, runs: list[Row], limit: int, now: datetime, own: bool = False
) -> Row:
    """A manual run cannot cover a missing schedule. A skipped run is not success.

    `own` marks the workflow doing the asking. Its `failure` only says that an
    earlier sweep found something, and this sweep has just looked again. Counted,
    it would be a finding by itself and keep the job red for good. A missing,
    late, cancelled or timed-out run of its own still counts.
    """
    ignored = {"failure"} if own else set()
    alerts: list[str] = []
    if state != "active":
        alerts.append(state)
    scheduled = [x for x in runs if x["event"] == "schedule"]
    done = [x for x in scheduled if x["status"] == "completed"]
    latest = scheduled[0] if scheduled else {}
    if not scheduled:
        alerts.append("no_schedule_run")
    elif age(latest["created_at"], now) > limit:
        alerts.append("overdue")
    if scheduled and not done:
        alerts.append("no_completed_run")
    elif done:
        if age(done[0]["created_at"], now) > limit and "overdue" not in alerts:
            alerts.append("completion_overdue")
        if done[0]["conclusion"] not in {"success"} | ignored:
            alerts.append("last_not_successful")
        if len(done) >= 2 and all(x["conclusion"] in BAD - ignored for x in done[:2]):
            alerts.append("repeated_failure")
    return {
        "state": state,
        "alerts": alerts,
        "max_age_hours": limit,
        "latest": latest.get("created_at"),
        "last_result": done[0]["conclusion"] if done else None,
        "last_completed_url": done[0]["html_url"] if done else None,
    }


def budget(cron: str) -> int:
    if re.fullmatch(r"\d+ \d+ \* \* [0-7]", cron):
        return 192
    if re.fullmatch(r"\d+ \d+ \* \* \*", cron):
        return 36
    if cron == "*/10 * * * *":
        # GitHub drops most ten-minute slots: 2.8 to 25 h between real starts
        # (telegram-intake, 99 gaps up to 2026-12-28). A tighter limit never clears.
        return 36
    raise ValueError(f"unsupported frequency: {cron}")


def validate_repo(repo: str) -> None:
    if not re.fullmatch(r"[\w-]+/[\w.-]+", repo) or repo.split("/")[1] in {".", ".."}:
        raise ValueError("invalid repository")


def read_outages(path: Path, today: date) -> list[Row]:
    """Outages somebody has looked at. A faulty list is an error, never ignored."""
    data = tomllib.loads(path.read_text(encoding="utf-8"))
    entries = data.get("outage", [])
    if set(data) - {"outage"} or not isinstance(entries, list):
        raise ValueError("known outages: only [[outage]] entries are allowed")
    seen: set[tuple[str, str]] = set()
    for item in entries:
        if not isinstance(item, dict) or set(item) != OUTAGE_FIELDS:
            raise ValueError(f"known outages: need exactly {sorted(OUTAGE_FIELDS)}")
        texts = [item[k] for k in ("repo", "workflow", "reason", "issue")]
        if not all(isinstance(x, str) and x.strip() for x in texts):
            raise ValueError("known outages: empty or non-text field")
        validate_repo(item["repo"])
        key = (item["repo"], item["workflow"])
        where = f"known outages: {' '.join(key)}: "
        if key in seen:
            raise ValueError(where + "listed twice")
        seen.add(key)
        prefix = re.escape(f"https://github.com/{item['repo']}/issues/")
        if not re.fullmatch(prefix + r"\d+", item["issue"]):
            raise ValueError(where + "issue must be one of the same repository")
        reviewed, until = item["reviewed"], item["until"]
        # A TOML date-time is a `datetime`, which is also a `date`.
        if type(reviewed) is not date or type(until) is not date:
            raise ValueError(where + "reviewed and until must be dates")
        if reviewed > today:
            raise ValueError(where + "reviewed lies in the future")
        if not 0 <= (until - reviewed).days <= OUTAGE_MAX_DAYS:
            raise ValueError(where + f"until exceeds {OUTAGE_MAX_DAYS} days")
    return entries


def apply_outages(report: Row, outages: list[Row], today: date) -> None:
    """Move what a known outage explains from `alerts` to `known`.

    Only a plain `failure` is explained: the suite ran and its tests were red.
    An entry past `until` explains nothing, so the alert comes back by itself.
    An entry that names no inspected workflow makes the sweep incomplete.
    """
    checks = {
        (row["repo"], name): check
        for row in report["repositories"]
        for name, check in row.get("checks", {}).items()
    }
    unmatched = []
    for item in outages:
        check = checks.get((item["repo"], item["workflow"]))
        if check is None:
            unmatched.append(f"{item['repo']} {item['workflow']}")
            continue
        expired = today > item["until"]
        explained = (
            [x for x in check["alerts"] if x in OUTAGE_ALERTS]
            if check["last_result"] == "failure" and not expired
            else []
        )
        check["alerts"] = [x for x in check["alerts"] if x not in explained]
        check["known"] = explained
        check["outage"] = {
            "reason": item["reason"],
            "issue": item["issue"],
            "until": item["until"].isoformat(),
            "expired": expired,
        }
    report["unmatched_outages"] = unmatched
    report["incomplete"] = report["incomplete"] or bool(unmatched)
    report["findings"] = sum(bool(x["alerts"]) for x in checks.values())
    report["known"] = sum(bool(x.get("known")) for x in checks.values())


def outage_line(check: Row) -> str | None:
    """What the report says about a listed workflow, red or not."""
    outage = check.get("outage")
    if outage is None:
        return None
    if check["known"]:
        return (
            f"KNOWN OUTAGE until {outage['until']}: {', '.join(check['known'])}; "
            f"{outage['reason']} {outage['issue']}"
        )
    if check["last_result"] == "success":
        return f"successful again, remove its entry from the known outages {outage['issue']}"
    if outage["expired"]:
        return f"known outage expired on {outage['until']}, review {outage['issue']}"
    return None


def inspect_repo(
    repo: str, get: Fetch, now: datetime, own: tuple[str, str] | None = None
) -> Row:
    validate_repo(repo)
    root = API + repo
    info = get(root)
    if info["archived"]:
        return {"repo": repo, "skip": "archived"}
    days = int(age(info["pushed_at"], now) // 24)
    tree = get(root + "/git/trees/HEAD?recursive=1")
    if tree["truncated"]:
        raise ValueError("incomplete Git tree")
    files = {x["path"]: x["sha"] for x in tree["tree"] if x["type"] == "blob"}

    def read(path: str) -> bytes:
        blob = get(root + "/git/blobs/" + files[path])
        if blob["encoding"] != "base64":
            raise ValueError("unsupported encoding")
        return base64.b64decode(blob["content"])

    policy = json.loads(read(POLICY)) if POLICY in files else None
    expected = None
    if POLICY in files:
        if not isinstance(policy, dict) or not isinstance(policy.get("workflow"), str):
            raise ValueError("invalid live-monitor policy")
        expected = policy["workflow"]
        if (
            not policy.get("sources")
            or not isinstance(policy["sources"], list)
            or not all(isinstance(x, str) and x.strip() for x in policy["sources"])
        ):
            raise ValueError("missing sources")
    checks: dict[str, Row] = {}
    errors: dict[str, str] = {}
    for path in sorted(files):
        if not re.fullmatch(r"\.github/workflows/[^/]+\.ya?ml", path):
            continue
        name = path.removeprefix(DIR)
        try:
            doc = yaml.safe_load(read(path))
            # PyYAML interprets the unquoted YAML 1.1 key "on" as True.
            events = doc.get("on", doc.get(True))
            if not isinstance(events, dict) or "schedule" not in events:
                continue
            (slot,) = events["schedule"]
            cron = slot["cron"]
            limit = budget(cron)
            if (
                name == expected
                and policy is not None
                and (
                    cron != policy["expected_cron"] or limit != policy["max_age_hours"]
                )
            ):
                raise ValueError("schedule differs from approved policy")
            url = root + "/actions/workflows/" + urllib.parse.quote(name, safe="")
            wf = get(url)
            runs = get(url + "/runs?event=schedule&per_page=10")["workflow_runs"]
            result = evaluate(wf["state"], runs, limit, now, own=(repo, name) == own)
            result.update(
                cron=cron,
                dispatch="workflow_dispatch" in events,
                url=f"https://github.com/{repo}/actions/workflows/{name}",
            )
            if name == expected and policy is not None:
                result["sources"] = policy["sources"]
            checks[name] = result
        except Exception as exc:
            errors[name] = type(exc).__name__ + ": " + str(exc)[:180]
    if expected is not None and expected not in checks:
        errors.setdefault(expected, "required live schedule missing")
    warning = None
    if checks and not info["private"] and days >= 45:
        warning = "review_53d" if days >= 53 else "watch_45d"
    return {
        "repo": repo,
        "push_age_days": days,
        "warning": warning,
        "checks": checks,
        "errors": errors,
    }


def sweep(
    repos: list[str],
    get: Fetch,
    now: datetime,
    own: tuple[str, str] | None = None,
) -> Row:
    if not repos:
        raise ValueError("no targets")
    rows: list[Row] = []
    for repo in sorted(set(repos)):
        try:
            rows.append(inspect_repo(repo, get, now, own))
        except Exception as exc:
            rows.append(
                {
                    "repo": repo,
                    "errors": {
                        "repository": type(exc).__name__ + ": " + str(exc)[:180]
                    },
                }
            )
    incomplete = any(row.get("errors") for row in rows)
    findings = sum(
        bool(item["alerts"]) for r in rows for item in r.get("checks", {}).values()
    )
    return {
        "at": now.isoformat(),
        "repositories": rows,
        "findings": findings,
        "workflows": sum(len(r.get("checks", {})) for r in rows),
        "incomplete": incomplete,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", type=Path, required=True)
    parser.add_argument("--include", action="append", default=[])
    parser.add_argument("--json-out", type=Path, required=True)
    parser.add_argument("--known-outages", type=Path)
    args = parser.parse_args()
    total, targets, omissions = pr_health.read_manifest(args.manifest)
    token = os.environ.get("GITHUB_TOKEN")
    if not token or not targets or total != len(targets) + len(omissions):
        parser.error("missing token or incomplete manifest")
    now = datetime.now(UTC)
    # Read before the sweep: a faulty list should not cost a full run first.
    outages = []
    if args.known_outages:
        try:
            outages = read_outages(args.known_outages, now.date())
        except (OSError, ValueError) as exc:
            parser.error(str(exc))
    report = sweep(
        [r for r, _ in targets] + args.include,
        lambda url: pr_health._get(url, token),
        now,
        running_workflow(os.environ.get("GITHUB_WORKFLOW_REF")),
    )
    apply_outages(report, outages, now.date())
    report.update(manifest_total=total, omitted=omissions)
    args.json_out.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    lines = [
        f"Scheduled workflows: {report['workflows']}, alerts: {report['findings']}, known outages: {report['known']}, incomplete: {report['incomplete']}"
    ]
    for row in report["repositories"]:
        repo = row["repo"]
        if row.get("warning"):
            lines.append(f"{repo} {row['warning']} (push age only)")
        for name in row.get("errors", {}):
            lines.append(f"{repo} {name} UNVERIFIED")
        for name, check in row.get("checks", {}).items():
            if check["alerts"]:
                lines.append(
                    f"{repo} {name} {', '.join(check['alerts'])} {check['url']}"
                )
            note = outage_line(check)
            if note:
                lines.append(f"{repo} {name} {note}")
    for name in report["unmatched_outages"]:
        lines.append(f"{name} KNOWN OUTAGE names no inspected workflow")
    print("\n".join(lines))
    if report["incomplete"] or not report["workflows"]:
        return 2
    return int(bool(report["findings"]))


if __name__ == "__main__":
    raise SystemExit(main())
