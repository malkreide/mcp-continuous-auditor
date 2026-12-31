"""Offline regression tests for workflow health."""

from __future__ import annotations

import base64
import json
import sys
import unittest
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import schedule_health as sh  # noqa: E402
import schedule_recovery as recovery  # noqa: E402

NOW = datetime(2026, 12, 25, 12, tzinfo=UTC)
REPO = "example/test-mcp"


def run(hours: int, result: str = "success", event: str = "schedule") -> dict[str, Any]:
    return {
        "created_at": (NOW - timedelta(hours=hours)).isoformat(),
        "event": event,
        "conclusion": result,
        "html_url": "https://github.com/example",
        "status": "completed",
    }


class Health(unittest.TestCase):
    def setUp(self) -> None:
        self.files = {
            sh.DIR
            + "test.yml": 'on:\n  schedule:\n    - cron: "17 4 * * *"\n  workflow_dispatch: {}\n',
            sh.POLICY: json.dumps(
                {
                    "workflow": "test.yml",
                    "expected_cron": "17 4 * * *",
                    "max_age_hours": 36,
                    "sources": ["example"],
                }
            ),
        }
        self.days = 53

    def fetch(self, url: str) -> Any:
        path = url.removeprefix(sh.API + REPO)
        if not path:
            return {
                "archived": False,
                "private": False,
                "pushed_at": run(self.days * 24)["created_at"],
            }
        if path == "/git/trees/HEAD?recursive=1":
            return {
                "truncated": False,
                "tree": [{"type": "blob", "path": p, "sha": p} for p in self.files],
            }
        if path.startswith("/git/blobs/"):
            data = self.files[path.removeprefix("/git/blobs/")]
            return {
                "encoding": "base64",
                "content": base64.b64encode(data.encode()).decode(),
            }
        if path == "/actions/workflows/test.yml":
            return {"state": "active"}
        if path == "/actions/workflows/test.yml/runs?event=schedule&per_page=10":
            return {"workflow_runs": [run(1)]}
        raise AssertionError(path)

    def test_policy_and_push_warning(self) -> None:
        for days, warning in [(44, None), (45, "watch_45d"), (53, "review_53d")]:
            self.days = days
            info = sh.inspect_repo(REPO, self.fetch, NOW)
            self.assertEqual(info["warning"], warning)
            self.assertEqual(info["checks"]["test.yml"]["sources"], ["example"])
            self.assertTrue(info["checks"]["test.yml"]["dispatch"])

    def test_missing_schedule(self) -> None:
        self.files[sh.DIR + "test.yml"] = "on: [push]"
        self.assertTrue(sh.sweep([REPO], self.fetch, NOW)["incomplete"])

    def test_changed_cron(self) -> None:
        self.files[sh.DIR + "test.yml"] = self.files[sh.DIR + "test.yml"].replace(
            "17 4", "21 4"
        )
        self.assertTrue(sh.sweep([REPO], self.fetch, NOW)["incomplete"])

    def test_api_error(self) -> None:
        def fail(url: str) -> Any:
            raise OSError(url)

        self.assertTrue(sh.sweep([REPO], fail, NOW)["incomplete"])

    def test_archived(self) -> None:
        self.assertEqual(
            sh.inspect_repo(REPO, lambda _: {"archived": True}, NOW)["skip"], "archived"
        )

    def test_disabled(self) -> None:
        for state in ["disabled_manually", "disabled_inactivity"]:
            self.assertIn(state, sh.evaluate(state, [], 36, NOW)["alerts"])

    def test_no_false_green(self) -> None:
        self.assertIn(
            "no_schedule_run",
            sh.evaluate("active", [run(1, event="workflow_dispatch")], 36, NOW)[
                "alerts"
            ],
        )
        self.assertIn(
            "last_not_successful",
            sh.evaluate("active", [run(1, "skipped")], 36, NOW)["alerts"],
        )

    def test_boundaries(self) -> None:
        for cron, limit in [
            ("17 3 * * *", 36),
            ("13 4 * * 1", 192),
            ("*/10 * * * *", 36),
        ]:
            self.assertEqual(sh.budget(cron), limit)
            self.assertFalse(sh.evaluate("active", [run(limit)], limit, NOW)["alerts"])
            self.assertIn(
                "overdue", sh.evaluate("active", [run(limit + 1)], limit, NOW)["alerts"]
            )

    def test_streak(self) -> None:
        runs = [run(1, "failure"), run(25, "timed_out")]
        self.assertIn(
            "repeated_failure", sh.evaluate("active", runs, 36, NOW)["alerts"]
        )
        self.assertFalse(sh.evaluate("active", [run(0), *runs], 36, NOW)["alerts"])

    def test_own_failure_is_not_a_finding(self) -> None:
        """Counted, the job's own red would keep it red after all else is green."""
        failed = [run(1, "failure"), run(25, "failure")]

        def fetch(url: str) -> Any:
            return {"workflow_runs": failed} if "/runs?" in url else self.fetch(url)

        for own, findings in [
            ((REPO, "test.yml"), 0),
            ((REPO, "other.yml"), 1),
            (("example/other", "test.yml"), 1),
            (None, 1),
        ]:
            with self.subTest(own=own):
                report = sh.sweep([REPO], fetch, NOW, own)
                self.assertEqual(report["findings"], findings)
                self.assertFalse(report["incomplete"])

    def test_own_workflow_is_still_watched(self) -> None:
        def alerts(state: str, runs: list[dict[str, Any]]) -> list[str]:
            found: list[str] = sh.evaluate(state, runs, 36, NOW, own=True)["alerts"]
            return found

        self.assertEqual(alerts("active", [run(50, "failure")]), ["overdue"])
        self.assertEqual(alerts("active", []), ["no_schedule_run"])
        self.assertIn("disabled_manually", alerts("disabled_manually", [run(1)]))
        for result in ["timed_out", "cancelled", "skipped"]:
            with self.subTest(result=result):
                self.assertIn("last_not_successful", alerts("active", [run(1, result)]))
        self.assertIn(
            "repeated_failure",
            alerts("active", [run(1, "timed_out"), run(25, "timed_out")]),
        )

    def test_running_workflow(self) -> None:
        self.assertEqual(
            sh.running_workflow(f"{REPO}/.github/workflows/test.yml@refs/heads/main"),
            (REPO, "test.yml"),
        )
        for ref in [None, "", "test.yml", f"{REPO}/.github/workflows/test.yml"]:
            with self.subTest(ref=ref):
                self.assertIsNone(sh.running_workflow(ref))

    def test_in_progress_cannot_hide_stalled_run(self) -> None:
        active = {**run(1), "status": "in_progress"}
        self.assertIn(
            "completion_overdue",
            sh.evaluate("active", [active, run(50)], 36, NOW)["alerts"],
        )

    def test_recovery(self) -> None:
        def fetch(url: str) -> Any:
            if url.endswith(REPO):
                return {**self.fetch(url), "fork": False, "default_branch": "main"}
            if url.endswith("test.yml") and "/actions/" in url:
                return {"state": state, "path": ".github/workflows/test.yml"}
            if "/runs?" in url:
                row = run(hours)
                if rerun is not None:
                    row["run_started_at"] = run(rerun)["created_at"]
                return {"workflow_runs": [row]}
            return self.fetch(url)

        state = "disabled_manually"
        hours = 40
        rerun: int | None = None
        with self.assertRaises(ValueError):
            recovery.plan(REPO, "test.yml", "enable", fetch, NOW)
        state = "disabled_inactivity"
        self.assertEqual(
            recovery.plan(REPO, "test.yml", "enable", fetch, NOW)[0], "PUT"
        )
        state = "active"
        self.assertEqual(
            recovery.plan(REPO, "test.yml", "dispatch", fetch, NOW)[0], "POST"
        )
        # A rerun keeps created_at and moves run_started_at (Codex, PR #138).
        rerun = 1
        with self.assertRaisesRegex(ValueError, "recent or unfinished run"):
            recovery.plan(REPO, "test.yml", "dispatch", fetch, NOW)
        rerun = 40
        self.assertEqual(
            recovery.plan(REPO, "test.yml", "dispatch", fetch, NOW)[0], "POST"
        )
        hours = 1
        with self.assertRaises(ValueError):
            recovery.plan(REPO, "test.yml", "dispatch", fetch, NOW)
        with self.assertRaises(ValueError):
            recovery.plan(REPO, "../x.yml", "dispatch", fetch, NOW)
