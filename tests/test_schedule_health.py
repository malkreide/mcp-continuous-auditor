"""Offline regression tests for workflow health."""

from __future__ import annotations

import base64
import json
import sys
import tempfile
import unittest
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import pr_health  # noqa: E402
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


TODAY = NOW.date()


def outage(**changes: Any) -> dict[str, Any]:
    entry: dict[str, Any] = {
        "repo": REPO,
        "workflow": "test.yml",
        "reason": "source is down",
        "issue": f"https://github.com/{REPO}/issues/1",
        "reviewed": TODAY,
        "until": TODAY + timedelta(days=14),
    }
    return {**entry, **changes}


def toml(*entries: dict[str, Any]) -> str:
    return "".join(
        "[[outage]]\n"
        + "".join(
            f"{k} = {json.dumps(v) if isinstance(v, str) else v}\n"
            for k, v in entry.items()
        )
        for entry in entries
    )


class KnownOutages(unittest.TestCase):
    def report(
        self, runs: list[dict[str, Any]], state: str = "active", **changes: Any
    ) -> dict[str, Any]:
        check = sh.evaluate(state, runs, 36, NOW)
        report: dict[str, Any] = {
            "repositories": [{"repo": REPO, "checks": {"test.yml": check}}],
            "findings": int(bool(check["alerts"])),
            "incomplete": False,
        }
        sh.apply_outages(report, [outage(**changes)], TODAY)
        return report

    def check(self, report: dict[str, Any]) -> dict[str, Any]:
        found: dict[str, Any] = report["repositories"][0]["checks"]["test.yml"]
        return found

    def read(self, text: str) -> list[dict[str, Any]]:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "outages.toml"
            path.write_text(text, encoding="utf-8")
            found: list[dict[str, Any]] = sh.read_outages(path, TODAY)
            return found

    def test_listed_failure_is_shown_but_not_a_finding(self) -> None:
        report = self.report([run(1, "failure"), run(25, "failure")])
        self.assertEqual((report["findings"], report["known"]), (0, 1))
        self.assertFalse(report["incomplete"])
        self.assertEqual(
            self.check(report)["known"], ["last_not_successful", "repeated_failure"]
        )
        line = sh.outage_line(self.check(report)) or ""
        for part in ["KNOWN OUTAGE", "2027-01-08", "source is down", "/issues/1"]:
            self.assertIn(part, line)

    def test_alert_returns_the_day_after(self) -> None:
        failed = [run(1, "failure")]
        last_day = self.report(failed, until=TODAY)
        self.assertEqual(last_day["findings"], 0)
        after = self.report(failed, until=TODAY - timedelta(days=1))
        self.assertEqual((after["findings"], after["known"]), (1, 0))
        self.assertIn("expired", sh.outage_line(self.check(after)) or "")

    def test_only_a_plain_failure_is_excused(self) -> None:
        for alert, state, runs in [
            ("overdue", "active", [run(50, "failure")]),
            ("no_schedule_run", "active", []),
            ("disabled_manually", "disabled_manually", [run(1, "failure")]),
            ("last_not_successful", "active", [run(1, "timed_out")]),
            ("last_not_successful", "active", [run(1, "cancelled")]),
        ]:
            with self.subTest(alert=alert, runs=runs):
                report = self.report(runs, state)
                self.assertEqual(report["findings"], 1)
                self.assertEqual(self.check(report)["alerts"], [alert])

    def test_other_workflow_stays_red(self) -> None:
        report = self.report([run(1, "failure")], workflow="other.yml")
        self.assertEqual((report["findings"], report["known"]), (1, 0))
        self.assertTrue(report["incomplete"])
        self.assertEqual(report["unmatched_outages"], [f"{REPO} other.yml"])

    def test_recovered_source_asks_for_removal(self) -> None:
        report = self.report([run(1)])
        self.assertEqual((report["findings"], report["known"]), (0, 0))
        self.assertIn("remove its entry", sh.outage_line(self.check(report)) or "")

    def test_faulty_list_is_refused(self) -> None:
        self.assertEqual(self.read(toml(outage())), [outage()])
        self.assertEqual(self.read(""), [])
        missing = outage()
        del missing["issue"]
        for name, text in {
            "too long": toml(outage(until=TODAY + timedelta(days=15))),
            "backwards": toml(outage(until=TODAY - timedelta(days=1))),
            "future review": toml(
                outage(
                    reviewed=TODAY + timedelta(days=1),
                    until=TODAY + timedelta(days=2),
                )
            ),
            "text date": toml(outage(until="2027-01-01")),
            "date-time": toml(outage()).replace(
                f"until = {TODAY + timedelta(days=14)}", "until = 2027-01-08T00:00:00"
            ),
            "missing issue": toml(missing),
            "foreign issue": toml(outage(issue="https://github.com/a/b/issues/1")),
            "empty reason": toml(outage(reason=" ")),
            "twice": toml(outage(), outage()),
            "wrong table": toml(outage()).replace("[[outage]]", "[[outages]]"),
            "broken TOML": "[[outage",
        }.items():
            with self.subTest(name), self.assertRaises(ValueError):
                self.read(text)

    def test_committed_list_and_its_use(self) -> None:
        """The dates are judged by the job each day, not by this test."""
        root = Path(__file__).resolve().parents[1]
        path = root / "known-outages.toml"
        sh.read_outages(path, date(9999, 1, 1))
        workflow = (root / ".github/workflows/schedule-health.yml").read_text("utf-8")
        self.assertIn("--known-outages known-outages.toml", workflow)

    def test_exit_code(self) -> None:
        def main(*extra: str) -> int:
            check = sh.evaluate("active", [run(1, "failure")], 36, NOW)
            check["url"] = "https://github.com/example"
            swept = {
                "repositories": [{"repo": REPO, "checks": {"test.yml": check}}],
                "findings": 1,
                "workflows": 1,
                "incomplete": False,
            }
            argv = ["x", "--manifest", "m", "--json-out", str(tmp / "o"), *extra]
            with (
                mock.patch.object(sys, "argv", argv),
                mock.patch.dict("os.environ", {"GITHUB_TOKEN": "test"}),
                mock.patch.object(
                    pr_health, "read_manifest", return_value=(1, [(REPO, "")], [])
                ),
                mock.patch.object(sh, "sweep", return_value=swept),
                mock.patch("sys.stdout"),
                mock.patch("sys.stderr"),
            ):
                code: int = sh.main()
                return code

        with tempfile.TemporaryDirectory() as folder:
            tmp = Path(folder)
            today = datetime.now(UTC).date()
            listed = tmp / "listed.toml"
            listed.write_text(
                toml(outage(reviewed=today, until=today + timedelta(days=1))), "utf-8"
            )
            self.assertEqual(main(), 1)
            self.assertEqual(main("--known-outages", str(listed)), 0)
            listed.write_text(toml(outage(workflow="gone.yml")), "utf-8")
            self.assertEqual(main("--known-outages", str(listed)), 2)
            with self.assertRaises(SystemExit) as faulty:
                main("--known-outages", str(tmp / "absent.toml"))
            self.assertEqual(faulty.exception.code, 2)
