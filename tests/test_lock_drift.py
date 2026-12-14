#!/usr/bin/env python3
"""`scripts/lock_drift.py`: everything it decides once the index has answered.

The index itself is not faked as a network: the fakes here are project pages
in the PEP 691 shape `yank_probe.fetch_project` returns, injected through
`main(fetch=...)`. That keeps the part under test honest — the reading of a
page — without restating PyPI's behaviour as an assumption the test could
never contradict. The live half is the weekly run.

The five states are kept apart on purpose, and the tests are arranged along
them, because the next step differs for each and a summary that blurs two of
them sends someone the wrong way:

    OK         nothing to do
    DRIFT      resolve again, read what changed, run the suite
    BLOCKED    a decision about Python, not a bump
    WITHDRAWN  read why the pin was pulled before resolving again
    UNKNOWN    nothing was compared, and that is never a pass

`ANKER` marks the tests that hold the doctrine of `audit_pin_drift.py`: a
missing anchor is an error, not a default; an unmeasured package is not a pass.

Stdlib only, like the rest of the suite (`TheSuiteStaysStdlibOnly`). No network.
"""

from __future__ import annotations

import contextlib
import io
import json
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "scripts"))

import lint_hashes as lh  # noqa: E402
import lock_drift as ld  # noqa: E402
import shipped_probe as sp  # noqa: E402

WORKFLOW = REPO_ROOT / ".github" / "workflows" / "lock-drift.yml"
FLOOR = "3.11"

Fetched = tuple[dict[str, Any] | None, str, str]


def files(
    version: str,
    requires: str = ">=3.11",
    yanked: bool | str = False,
    name: str = "fastmcp",
) -> list[dict[str, Any]]:
    """A wheel and an sdist of one release, as the Simple API lists them."""
    return [
        {
            "filename": filename,
            "requires-python": requires or None,
            "yanked": yanked,
        }
        for filename in (
            f"{name}-{version}-py3-none-any.whl",
            f"{name}-{version}.tar.gz",
        )
    ]


def page(*releases: list[dict[str, Any]], name: str = "fastmcp") -> Fetched:
    """A project page that answered, with the given releases on it."""
    entries = [entry for release in releases for entry in release]
    versions = sorted(
        {
            v
            for e in entries
            if (v := sp.version_from_filename(e["filename"], name)) is not None
        }
    )
    return {"name": name, "versions": versions, "files": entries}, "ok", ""


def judge(pinned: str, fetched: Fetched, name: str = "fastmcp") -> ld.Verdict:
    return ld.judge(name, pinned, fetched, FLOOR)


class Watched(unittest.TestCase):
    """What is compared: the names of the input file, at the version locked."""

    def test_ANKER_the_real_files_name_fastmcp_and_httpx(self) -> None:
        """Against the files as they are — not a fixture of them."""
        found = ld.watched(
            (REPO_ROOT / lh.TEST_INPUT).read_text(encoding="utf-8"),
            (REPO_ROOT / lh.TEST_REQUIREMENTS).read_text(encoding="utf-8"),
        )
        self.assertIn("fastmcp", found)
        self.assertIn("httpx", found)
        for name, version in found.items():
            self.assertRegex(version, r"^\d+(\.\d+)+$", f"{name} pins {version!r}")

    def test_only_the_input_names_are_watched_not_the_whole_tree(self) -> None:
        """mcp, certifi and the rest follow what the input asks for."""
        found = ld.watched(
            "fastmcp\n",
            "fastmcp==4.2.9 \\\n    --hash=sha256:aa\nmcp==2.3.0 \\\n"
            "    --hash=sha256:bb\n    # via fastmcp\n",
        )
        self.assertEqual(found, {"fastmcp": "4.2.9"})

    def test_ANKER_an_input_without_names_is_an_error(self) -> None:
        with self.assertRaisesRegex(LookupError, "names no package"):
            ld.watched("# only a comment\n\n", "fastmcp==4.2.9\n")

    def test_ANKER_a_name_the_lock_does_not_pin_is_an_error(self) -> None:
        """Falling back to fewer names would read as a quiet week."""
        with self.assertRaisesRegex(LookupError, r"pins mcp 0 time.*compile"):
            ld.watched("fastmcp\nmcp\n", "fastmcp==4.2.9\n")

    def test_a_name_pinned_twice_is_an_error(self) -> None:
        with self.assertRaisesRegex(LookupError, "2 time"):
            ld.watched(
                "fastmcp\n",
                "fastmcp==4.2.9 ; python_version < '3.12'\n"
                "fastmcp==4.3.0 ; python_version >= '3.12'\n",
            )

    def test_a_range_in_the_lock_is_not_a_pin(self) -> None:
        with self.assertRaisesRegex(LookupError, "0 time"):
            ld.watched("fastmcp\n", "fastmcp>=4\n")


class Admits(unittest.TestCase):
    """`requires-python` against the floor the lock is resolved for."""

    def test_the_cases_that_decide(self) -> None:
        cases: dict[str | None, bool | None] = {
            ">=3.11": True,  # fastmcp 4.2.9, measured: exactly the floor
            ">=3.10": True,  # httpx 0.29.0, measured
            ">=3.11,<4": True,
            ">3.10": True,
            "~=3.10": True,
            ">=3.12": False,
            "<3.11": False,
            "!=3.11.*": False,
            ">=3.8, !=3.11.*": False,
            "": True,
            None: True,
            "garbage": None,
            ">=3.11, garbage": None,
        }
        for spec, expected in cases.items():
            with self.subTest(spec=spec):
                self.assertIs(ld.admits(spec, FLOOR), expected)


class Judge(unittest.TestCase):
    """One state per test, and the ones that must not be mistaken for another."""

    def test_in_sync(self) -> None:
        v = judge("4.2.9", page(files("4.2.8"), files("4.2.9")))
        self.assertEqual(v.state, "OK")
        self.assertEqual((v.newest, v.reachable), ("4.2.9", "4.2.9"))

    def test_drift(self) -> None:
        v = judge("4.2.9", page(files("4.2.9"), files("4.3.0")))
        self.assertEqual(v.state, "DRIFT")
        self.assertEqual((v.newest, v.reachable), ("4.3.0", "4.3.0"))
        self.assertIn("4.2.9", v.message)
        self.assertIn("4.3.0", v.message)

    def test_drift_names_the_newest_release_that_admits_the_floor(self) -> None:
        """Not the newest overall: compile would stop where the floor does."""
        v = judge(
            "4.2.9",
            page(files("4.2.9"), files("4.3.0"), files("5.0.0", ">=3.12")),
        )
        self.assertEqual(v.state, "DRIFT")
        self.assertEqual((v.newest, v.reachable), ("5.0.0", "4.3.0"))
        self.assertIn("5.0.0 is newer still", v.message)
        self.assertIn(">=3.12", v.message)

    def test_blocked_when_nothing_newer_admits_the_floor(self) -> None:
        v = judge("4.2.9", page(files("4.2.9"), files("5.0.0", ">=3.12")))
        self.assertEqual(v.state, "BLOCKED")
        self.assertEqual((v.newest, v.reachable), ("5.0.0", "4.2.9"))
        self.assertIn(">=3.12", v.message)
        self.assertIn(FLOOR, v.message)

    def test_a_release_admits_the_floor_when_one_of_its_files_does(self) -> None:
        """pip picks the file that fits; the release is reachable."""
        wheel, sdist = files("4.3.0", ">=3.12")
        sdist = {**sdist, "requires-python": ">=3.11"}
        v = judge("4.2.9", page(files("4.2.9"), [wheel, sdist]))
        self.assertEqual(v.state, "DRIFT")

    def test_withdrawn_when_the_pin_is_yanked_and_the_reason_is_kept(self) -> None:
        v = judge(
            "4.2.9",
            page(files("4.2.9", yanked="breaks stdio transport"), files("4.2.8")),
        )
        self.assertEqual(v.state, "WITHDRAWN")
        self.assertIn("yanked", v.message)
        self.assertIn("breaks stdio transport", v.message)

    def test_withdrawn_when_the_index_does_not_list_the_pin(self) -> None:
        v = judge("4.2.9", page(files("4.2.8"), files("4.3.0")))
        self.assertEqual(v.state, "WITHDRAWN")
        self.assertIn("does not list", v.message)

    def test_withdrawn_when_the_index_does_not_know_the_project(self) -> None:
        v = judge("4.2.9", (None, "not_published", "HTTP 404"))
        self.assertEqual(v.state, "WITHDRAWN")

    def test_ANKER_an_unreachable_index_is_unknown_and_never_a_pass(self) -> None:
        v = judge("4.2.9", (None, "unreachable", "timed out"))
        self.assertEqual(v.state, "UNKNOWN")
        self.assertIn("timed out", v.message)
        self.assertIn("NOT a pass", v.message)
        self.assertFalse(ld.report([v])["ok"])

    def test_an_unreadable_requires_python_is_unknown_not_drift(self) -> None:
        v = judge("4.2.9", page(files("4.2.9"), files("4.3.0", "garbage")))
        self.assertEqual(v.state, "UNKNOWN")
        self.assertIn("garbage", v.message)

    def test_pre_releases_are_not_drift(self) -> None:
        """Measured: PyPI lists httpx 1.0.dev3 beside 0.29.0."""
        v = judge(
            "0.29.0",
            page(
                files("0.28.1", name="httpx"),
                files("0.29.0", name="httpx"),
                files("1.0.dev3", name="httpx"),
                files("1.0.0rc1", name="httpx"),
                name="httpx",
            ),
            name="httpx",
        )
        self.assertEqual(v.state, "OK")
        self.assertEqual(v.newest, "0.29.0")

    def test_a_yanked_newer_release_is_not_drift(self) -> None:
        v = judge("4.2.9", page(files("4.2.9"), files("4.3.0", yanked=True)))
        self.assertEqual(v.state, "OK")

    def test_a_yanked_release_is_skipped_on_the_way_to_one_that_admits(self) -> None:
        v = judge(
            "4.2.9",
            page(
                files("4.2.9"),
                files("4.3.0"),
                files("4.3.1", yanked=True),
                files("5.0.0", ">=3.12"),
            ),
        )
        self.assertEqual((v.state, v.reachable), ("DRIFT", "4.3.0"))

    def test_a_pre_release_on_the_way_does_not_unblock(self) -> None:
        """The newest is out of reach; a release candidate below it is not a
        way in, because `compile` does not take pre-releases either."""
        v = judge(
            "4.2.9",
            page(files("4.2.9"), files("5.0.0rc1"), files("5.0.0", ">=3.12")),
        )
        self.assertEqual((v.state, v.reachable), ("BLOCKED", "4.2.9"))

    def test_a_lock_ahead_of_every_plain_release_is_in_sync(self) -> None:
        v = judge("4.3.0a1", page(files("4.2.9"), files("4.3.0a1")))
        self.assertEqual(v.state, "OK")
        self.assertEqual(v.newest, "4.2.9")

    def test_two_versions_it_cannot_order_are_unknown(self) -> None:
        """4.3.0 against 4.3.0rc1: same release segment, no guess."""
        v = judge("4.3.0rc1", page(files("4.3.0rc1"), files("4.3.0")))
        self.assertEqual(v.state, "UNKNOWN")
        self.assertIn("cannot order", v.message)

    def test_only_ok_is_ok(self) -> None:
        for state in ("DRIFT", "BLOCKED", "WITHDRAWN", "UNKNOWN"):
            with self.subTest(state=state):
                v = ld.Verdict("fastmcp", "4.2.9", state, None, None, "")
                self.assertFalse(ld.report([v])["ok"])


def tree(root: Path, input_text: str, lock_text: str) -> Path:
    (root / lh.TEST_INPUT).write_text(input_text, encoding="utf-8")
    (root / lh.TEST_REQUIREMENTS).write_text(lock_text, encoding="utf-8")
    return root


TWO = ("fastmcp\nhttpx\n", "fastmcp==4.2.9\nhttpx==0.29.0\n")

SCENARIOS: dict[str, dict[str, Fetched]] = {
    "OK": {
        "fastmcp": page(files("4.2.9")),
        "httpx": page(files("0.29.0", ">=3.10", name="httpx"), name="httpx"),
    },
    "DRIFT": {
        "fastmcp": page(files("4.2.9"), files("4.3.0")),
        "httpx": page(files("0.29.0", ">=3.10", name="httpx"), name="httpx"),
    },
    "BLOCKED": {
        "fastmcp": page(files("4.2.9"), files("5.0.0", ">=3.12")),
        "httpx": page(files("0.29.0", ">=3.10", name="httpx"), name="httpx"),
    },
    "WITHDRAWN": {
        "fastmcp": page(files("4.2.9", yanked="broken"), files("4.2.8")),
        "httpx": page(files("0.29.0", ">=3.10", name="httpx"), name="httpx"),
    },
    "UNKNOWN": {
        "fastmcp": (None, "unreachable", "timed out"),
        "httpx": page(files("0.29.0", ">=3.10", name="httpx"), name="httpx"),
    },
}

#: One line per piece of advice; each must appear for its state and no other.
ADVICE_MARKS = {
    "DRIFT": "Moving the lock",
    "BLOCKED": "cannot follow without a newer Python",
    "WITHDRAWN": "withdrawn or gone",
    "UNKNOWN": "Nothing was compared",
}


class TempTree(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)

    def run_main(
        self, argv: list[str], pages: dict[str, Fetched] | None = None
    ) -> tuple[int, str]:
        def fetch(name: str) -> Fetched:
            if pages is None:
                self.fail(f"reached the index for {name}, and should not have")
            return pages[name]

        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = ld.main(argv, fetch=fetch, root=self.tmp)
        return code, out.getvalue() + err.getvalue()


class TheScript(TempTree):
    """Exit codes and the report the workflow keeps."""

    def test_in_sync_exits_zero(self) -> None:
        tree(self.tmp, *TWO)
        code, out = self.run_main([], SCENARIOS["OK"])
        self.assertEqual(code, 0, out)
        self.assertIn("In sync: fastmcp 4.2.9", out)

    def test_every_other_state_exits_one(self) -> None:
        tree(self.tmp, *TWO)
        for state in ("DRIFT", "BLOCKED", "WITHDRAWN", "UNKNOWN"):
            with self.subTest(state=state):
                code, out = self.run_main([], SCENARIOS[state])
                self.assertEqual(code, 1, out)

    def test_the_json_report(self) -> None:
        tree(self.tmp, *TWO)
        code, out = self.run_main(["--format", "json"], SCENARIOS["DRIFT"])
        self.assertEqual(code, 1)
        data = json.loads(out)
        self.assertEqual(data["floor"], lh.PYTHON_FLOOR)
        self.assertEqual(data["input"], "requirements-test.in")
        self.assertEqual(data["lock"], "requirements-test.txt")
        self.assertIs(data["ok"], False)
        states = {p["name"]: p["state"] for p in data["packages"]}
        self.assertEqual(states, {"fastmcp": "DRIFT", "httpx": "OK"})
        self.assertEqual(
            set(data["packages"][0]),
            {"name", "pinned", "state", "newest", "reachable", "message"},
        )

    def test_ANKER_a_missing_input_exits_two_without_reaching_the_index(self) -> None:
        code, out = self.run_main([])
        self.assertEqual(code, 2)
        self.assertIn("requirements-test.in", out)

    def test_ANKER_an_unpinned_name_exits_two_without_reaching_the_index(self) -> None:
        tree(self.tmp, "fastmcp\nmcp\n", "fastmcp==4.2.9\n")
        code, out = self.run_main([])
        self.assertEqual(code, 2)
        self.assertIn("mcp", out)


class TheSummary(TempTree):
    """`--summary`, on a report `main()` really wrote, as the workflow runs it."""

    def summary_for(self, state: str) -> str:
        tree(self.tmp, *TWO)
        _, raw = self.run_main(["--format", "json"], SCENARIOS[state])
        report = self.tmp / "drift.json"
        report.write_text(raw, encoding="utf-8")
        code, out = self.run_main(["--summary", str(report)])
        self.assertEqual(code, 0, "--summary must never fail the step")
        return out

    def test_ANKER_in_sync_renders_without_advice(self) -> None:
        out = self.summary_for("OK")
        self.assertTrue(out.startswith(ld.TITLE + "\n"), out)
        self.assertNotIn("action needed", out)
        for mark in ADVICE_MARKS.values():
            self.assertNotIn(mark, out)

    def test_the_advice_follows_the_state(self) -> None:
        """The separation the script makes must survive into the summary."""
        for state, mark in ADVICE_MARKS.items():
            with self.subTest(state=state):
                out = self.summary_for(state)
                self.assertIn("action needed", out)
                self.assertIn(mark, out)
                for other, other_mark in ADVICE_MARKS.items():
                    if other != state:
                        self.assertNotIn(other_mark, out, f"{other} advice for {state}")

    def test_drift_names_the_package_to_move_and_only_that(self) -> None:
        out = self.summary_for("DRIFT")
        self.assertIn(
            "`python scripts/lint_hashes.py compile --upgrade-package fastmcp`", out
        )
        self.assertNotIn("--upgrade-package httpx", out)

    def test_only_drift_tells_anyone_to_resolve_again(self) -> None:
        """Resolving again is wrong advice when nothing was measured, when the
        pin was pulled, or when the floor stands in the way."""
        for state in ("BLOCKED", "WITHDRAWN", "UNKNOWN"):
            with self.subTest(state=state):
                self.assertNotIn("lint_hashes.py compile", self.summary_for(state))

    def test_the_table_names_every_package(self) -> None:
        out = self.summary_for("BLOCKED")
        self.assertIn("| `fastmcp` | `4.2.9` | `5.0.0` | `4.2.9` | BLOCKED |", out)
        self.assertIn("| `httpx` | `0.29.0` | `0.29.0` | `0.29.0` | OK |", out)
        self.assertIn(f"Python floor of the lock: `{lh.PYTHON_FLOOR}`", out)

    def test_a_missing_or_broken_report_does_not_kill_the_summary(self) -> None:
        for raw in ("", "   \n", "{", "[]", '{"packages": 3}', "null"):
            with self.subTest(raw=raw):
                self.assertIn("No result", ld.markdown(raw))
        code, out = self.run_main(["--summary", str(self.tmp / "absent.json")])
        self.assertEqual(code, 0)
        self.assertIn("No result", out)

    def test_the_command_line_the_workflow_runs(self) -> None:
        """A real process, so the `__main__` path and the imports are covered."""
        report = self.tmp / "drift.json"
        report.write_text("", encoding="utf-8")
        done = subprocess.run(
            [sys.executable, "scripts/lock_drift.py", "--summary", str(report)],
            cwd=REPO_ROOT,
            capture_output=True,
            text=True,
            encoding="utf-8",
            check=False,
        )
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertIn("No result", done.stdout)


class TheWorkflow(unittest.TestCase):
    """`lock-drift.yml` runs what is tested here, weekly, and goes red."""

    def setUp(self) -> None:
        self.text = WORKFLOW.read_text(encoding="utf-8")

    def test_ANKER_it_runs_this_script_and_keeps_the_report(self) -> None:
        self.assertIn(
            "python scripts/lock_drift.py --format json > drift.json \\\n"
            '            || echo "failed=true" >> "$GITHUB_OUTPUT"',
            self.text,
        )
        self.assertIn(
            'python scripts/lock_drift.py --summary drift.json >> "$GITHUB_STEP_SUMMARY"',
            self.text,
        )

    def test_the_summary_runs_always_and_the_red_step_reads_the_flag(self) -> None:
        summary = self.text.index("--summary drift.json")
        self.assertIn("if: always()", self.text[:summary].rsplit("- name:", 1)[1])
        self.assertIn("id: drift", self.text)
        red = self.text.rsplit("- name:", 1)[1]
        self.assertIn("if: steps.drift.outputs.failed == 'true'", red)
        self.assertIn("exit 1", red)

    def test_weekly_by_schedule_and_by_hand(self) -> None:
        crons = re.findall(r'^\s*- cron: "([^"]+)"', self.text, re.MULTILINE)
        self.assertEqual(len(crons), 1, crons)
        _minute, _hour, dom, month, dow = crons[0].split()
        self.assertEqual((dom, month), ("*", "*"))
        self.assertRegex(dow, r"^[0-6]$", "once a week, on one day")
        self.assertIn("workflow_dispatch:", self.text)

    def test_it_only_reads(self) -> None:
        self.assertIn("permissions:\n  contents: read\n", self.text)

    def test_the_floor_is_the_oldest_python_tests_yml_runs(self) -> None:
        """The BLOCKED advice names the floor as that, so it must be that."""
        tests = (REPO_ROOT / ".github" / "workflows" / "tests.yml").read_text(
            encoding="utf-8"
        )
        found = re.search(r"python-version: \[([^\]]+)\]", tests)
        assert found is not None, "tests.yml: no python-version matrix found"
        versions = [v.strip().strip("\"'") for v in found.group(1).split(",")]
        oldest = min(versions, key=lambda v: tuple(int(p) for p in v.split(".")))
        self.assertEqual(lh.PYTHON_FLOOR, oldest)


if __name__ == "__main__":
    unittest.main()
