"""Exercise the real installer with a recording CLI; no real schedules or messages."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
BASH = shutil.which("bash")


@unittest.skipUnless(BASH, "bash missing")
class OpenClawInstallTest(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = Path(self.tmp.name)
        cli = self.path / "openclaw"
        cli.write_text(
            "#!/usr/bin/env python3\n"
            "import json, os, sys\n"
            "a = sys.argv[1:]\n"
            'with open(os.environ["CALLS"], "a") as f: f.write(json.dumps(a)+"\\n")\n'
            'if a == ["--version"]: print(os.getenv("VERSION", "OpenClaw 2026.12.1 (fixture)")); sys.exit(0)\n'
            'if a[:2] == ["config", "validate"]: sys.exit(int(os.getenv("CONFIG_RC", "0")))\n'
            'if a[:2] == ["models", "list"]:\n'
            ' print(os.getenv("MODELS", \'{"models":[{"key":"test/good","available":true}]}\')); sys.exit(0)\n'
            'if a[:2] == ["cron", "list"]:\n'
            ' print(os.getenv("JOBS", \'{"jobs":[]}\')); sys.exit(int(os.getenv("LIST_RC", "0")))\n'
            'print(\'{"id":"new-job-id"}\')\n',
            encoding="utf-8",
        )
        cli.chmod(0o755)
        self.calls = self.path / "calls.jsonl"

    def run_installer(
        self, **extra: str
    ) -> tuple[subprocess.CompletedProcess[str], list[Any]]:
        assert BASH is not None  # the class skips without bash
        env = {
            **os.environ,
            "PATH": str(self.path) + os.pathsep + os.environ["PATH"],
            "CALLS": str(self.calls),
            "OPENCLAW_AUDIT_MODEL": "test/good",
            "TELEGRAM_ANNOUNCE_TO": "12345",
            **extra,
        }
        result = subprocess.run(
            [BASH, (ROOT / "openclaw/cron/install.sh").as_posix()],
            env=env,
            text=True,
            capture_output=True,
            timeout=30,
        )
        calls = (
            [json.loads(line) for line in self.calls.read_text().splitlines()]
            if self.calls.exists()
            else []
        )
        return result, calls

    def assert_no_mutation(self, calls: list[Any]) -> None:
        self.assertFalse(
            [
                a
                for a in calls
                if a[:2] in (["cron", "create"], ["cron", "edit"], ["cron", "remove"])
            ]
        )

    def test_listing_failure_stops_before_mutation(self) -> None:
        result, calls = self.run_installer(LIST_RC="1")
        self.assertNotEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assert_no_mutation(calls)

    def test_different_version_stops_before_rpc(self) -> None:
        for version in ("2026.12.2", "2026X12X1", "2026.12.10"):
            with self.subTest(version=version):
                self.calls.unlink(missing_ok=True)
                result, calls = self.run_installer(VERSION=version)
                self.assertNotEqual(result.returncode, 0)
                self.assertEqual(calls, [["--version"]])

    def test_malformed_listing_stops_before_mutation(self) -> None:
        result, calls = self.run_installer(JOBS="not JSON")
        self.assertNotEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assert_no_mutation(calls)

    def test_wrong_listing_shape_stops_before_mutation(self) -> None:
        result, calls = self.run_installer(JOBS='{"error":"unavailable"}')
        self.assertNotEqual(result.returncode, 0)
        self.assert_no_mutation(calls)

    def test_disabled_duplicates_are_included(self) -> None:
        result, calls = self.run_installer(
            JOBS='{"jobs":[{"name":"nightly-audit","id":"old","enabled":false}]}'
        )
        self.assertNotEqual(result.returncode, 0)
        self.assertIn(["cron", "list", "--all", "--json"], calls)
        self.assert_no_mutation(calls)

    def test_dry_run_does_not_contact_gateway(self) -> None:
        result, calls = self.run_installer(DRY_RUN="1", LIST_RC="1")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertFalse([a for a in calls if a[0] == "cron"])
        self.assertIn("--disabled", result.stdout)

    def test_invalid_config_stops_before_mutation(self) -> None:
        result, calls = self.run_installer(CONFIG_RC="1")
        self.assertNotEqual(result.returncode, 0)
        self.assert_no_mutation(calls)

    def test_unavailable_model_stops_before_mutation(self) -> None:
        result, calls = self.run_installer(
            MODELS='{"models":[{"key":"test/good","available":false}]}'
        )
        self.assertNotEqual(result.returncode, 0)
        self.assert_no_mutation(calls)

    def test_unknown_model_stops_before_mutation(self) -> None:
        result, calls = self.run_installer(OPENCLAW_AUDIT_MODEL="test/missing")
        self.assertNotEqual(result.returncode, 0)
        self.assert_no_mutation(calls)

    def test_create_is_disabled_and_strict(self) -> None:
        result, calls = self.run_installer()
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        create = next(a for a in calls if a[:2] == ["cron", "create"])
        self.assertIn("--disabled", create)
        self.assertEqual(create[create.index("--fallbacks") + 1], "")
        self.assertNotIn(["cron", "run", "nightly-audit"], calls)

    def test_replace_edits_in_place_without_removing(self) -> None:
        result, calls = self.run_installer(
            OPENCLAW_CRON_REPLACE="1",
            JOBS='{"jobs":[{"name":"nightly-audit","id":"old"}]}',
        )
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertFalse([a for a in calls if a[:2] == ["cron", "remove"]])
        edit = next(a for a in calls if a[:2] == ["cron", "edit"])
        self.assertEqual(edit[2], "old")
        self.assertIn("--disable", edit)

    def test_ambiguous_duplicates_stop_even_with_replace(self) -> None:
        result, calls = self.run_installer(
            OPENCLAW_CRON_REPLACE="1",
            JOBS='{"jobs":[{"name":"nightly-audit","id":"a"},{"name":"nightly-audit","id":"b"}]}',
        )
        self.assertNotEqual(result.returncode, 0)
        self.assert_no_mutation(calls)


if __name__ == "__main__":
    unittest.main()
