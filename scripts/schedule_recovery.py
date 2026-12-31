"""Operator-only recovery, never invoked by the read-only scheduled job."""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
import urllib.request
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))
import pr_health  # noqa: E402
import schedule_health as health  # noqa: E402


def plan(
    repo: str, workflow: str, action: str, get: health.Fetch, now: datetime
) -> tuple[str, str, bytes | None]:
    """Only an exact CLI target can be written. No batch action from a report."""
    health.validate_repo(repo)
    if not re.fullmatch(r"[\w.-]+\.ya?ml", workflow):
        raise ValueError("invalid workflow filename")
    root = health.API + repo
    info = get(root)
    if info["archived"] or info["fork"]:
        raise ValueError("archived repository or fork")
    url = root + "/actions/workflows/" + workflow
    wf = get(url)
    if wf["path"] != health.DIR + workflow:
        raise ValueError("unexpected workflow")
    if action == "enable" and wf["state"] == "disabled_inactivity":
        return "PUT", url + "/enable", None
    if action != "dispatch" or wf["state"] != "active":
        raise ValueError("refusing action in current state")
    row = health.inspect_repo(repo, get, now)
    check = row["checks"].get(workflow)
    if row["errors"] or not check or not check.get("sources") or not check["dispatch"]:
        raise ValueError("requires verified live policy and workflow_dispatch")
    if not {"overdue", "no_schedule_run"}.intersection(check["alerts"]):
        raise ValueError("schedule is current")
    recent = get(url + "/runs?per_page=10")["workflow_runs"]
    if any(
        x["status"] != "completed"
        # A rerun keeps created_at; run_started_at is the latest attempt's start.
        # Not updated_at: GitHub moves that months later, without a new attempt.
        or health.age(x.get("run_started_at") or x["created_at"], now)
        < check["max_age_hours"]
        for x in recent
    ):
        raise ValueError("recent or unfinished run")
    return (
        "POST",
        url + "/dispatches",
        json.dumps({"ref": info["default_branch"]}).encode(),
    )


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["enable", "dispatch"])
    parser.add_argument("repo")
    parser.add_argument("workflow")
    parser.add_argument(
        "--apply", action="store_true", help="write once after explicit approval"
    )
    args = parser.parse_args()
    token = os.environ["GITHUB_TOKEN"]

    def fetch(url: str) -> Any:
        return pr_health._get(url, token)

    method, url, body = plan(
        args.repo, args.workflow, args.action, fetch, datetime.now(UTC)
    )
    print(method, url)
    if not args.apply:
        print("dry run")
        return 0
    request = urllib.request.Request(
        url,
        data=body,
        method=method,
        headers={
            "Authorization": "Bearer " + os.environ["SCHEDULE_WRITE_TOKEN"],
            "Content-Type": "application/json",
        },
    )
    with urllib.request.urlopen(request, timeout=30) as response:
        print("GitHub HTTP", response.status)
    if method == "PUT" and fetch(url.removesuffix("/enable"))["state"] != "active":
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
