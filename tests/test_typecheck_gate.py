"""Check 8: mypy over `scripts/` (`scripts/checks/typecheck.py`).

Two layers, as in `test_checks_registry.py`:

* the verdicts and the two invocations, as values. No mypy needed — what can
  go wrong hangs on exit codes, texts and an argv;
* one class that runs the real check against a throwaway tree. It needs mypy
  and says "not installed" when it is missing, so the skip gate in `tests.yml`
  turns that skip red: `tests.yml` installs `requirements-lint.txt`, so mypy is
  there, and a skip there would be a check that silently did not run.

The fixture tree is the point of the second class. It carries both import
models of the real `scripts/` — a script importing its sibling by bare name,
and `scripts.checks` importing a script relatively. Each run is green only if
its import model is set up right: without `MYPYPATH` the sibling import is
`import-not-found`, with it the package run finds a module twice.

Stdlib `unittest` only, like the rest of this suite.
"""

from __future__ import annotations

import importlib.util
import os
import pathlib
import shutil
import sys
import tempfile
import textwrap
import unittest
from unittest import mock

REPO_ROOT = pathlib.Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from scripts.checks import CheckFailed  # noqa: E402
from scripts.checks.typecheck import (  # noqa: E402
    CONFIG,
    PACKAGE,
    REQUIREMENTS,
    invocations,
    mypy_clean,
    mypy_pins,
    standalone_files,
    verdict,
    version_verdict,
)

HAVE_MYPY = importlib.util.find_spec("mypy") is not None


class PinTest(unittest.TestCase):
    def test_the_pin_is_read_among_the_other_pins(self):
        text = "# lint\nruff==0.16.9\nmypy==2.4.1\ntypes-PyYAML==6.0.12\n"
        self.assertEqual(mypy_pins(text), ["2.4.1"])

    def test_a_comment_is_not_a_pin(self):
        self.assertEqual(mypy_pins("# mypy==9.9.9\nmypy==2.4.1  # pinned\n"), ["2.4.1"])

    def test_a_package_that_merely_starts_with_mypy_is_not_the_pin(self):
        self.assertEqual(mypy_pins("mypy-extensions==1.2.0\nmypy_boto3==1\n"), [])

    def test_two_versions_are_both_reported(self):
        self.assertEqual(mypy_pins("mypy==2.4.1\nmypy==2.3.0\n"), ["2.3.0", "2.4.1"])

    def test_the_repository_pins_mypy_exactly_once(self):
        """The anchor: no pin and check 8 is red on every run."""
        text = (REPO_ROOT / REQUIREMENTS).read_text(encoding="utf-8")
        self.assertEqual(len(mypy_pins(text)), 1, text)


class VersionVerdictTest(unittest.TestCase):
    def test_the_pinned_version_passes(self):
        ok, message = version_verdict(["2.4.1"], "mypy 2.4.1 (compiled: yes)\n", 0)
        self.assertTrue(ok)
        self.assertIn("2.4.1", message)

    def test_another_version_fails_and_names_both(self):
        ok, message = version_verdict(["2.4.1"], "mypy 2.3.0 (compiled: yes)", 0)
        self.assertFalse(ok)
        self.assertIn("2.3.0 runs", message)
        self.assertIn("pins 2.4.1", message)

    def test_a_missing_mypy_fails_rather_than_skips(self):
        ok, message = version_verdict(["2.4.1"], "python: No module named mypy", 1)
        self.assertFalse(ok)
        self.assertIn("FAIL rather than skip", message)
        self.assertIn("No module named mypy", message)

    def test_no_pin_is_a_finding(self):
        ok, message = version_verdict([], "mypy 2.4.1", 0)
        self.assertFalse(ok)
        self.assertIn("pins no mypy", message)

    def test_two_pins_are_a_contradiction(self):
        ok, message = version_verdict(["2.3.0", "2.4.1"], "mypy 2.4.1", 0)
        self.assertFalse(ok)
        self.assertIn("contradiction", message)


class VerdictTest(unittest.TestCase):
    def test_green_when_both_runs_exit_zero(self):
        ok, message = verdict([("a", 0, "Success"), ("b", 0, "Success")])
        self.assertTrue(ok)
        self.assertEqual(message, "clean: a; b")

    def test_both_failing_runs_are_named(self):
        ok, message = verdict([("a", 1, "a.py:1: error"), ("b", 1, "b.py:2: error")])
        self.assertFalse(ok)
        self.assertIn("a:\na.py:1: error", message)
        self.assertIn("b:\nb.py:2: error", message)

    def test_a_healthy_run_is_not_blamed(self):
        ok, message = verdict([("a", 0, "Success"), ("b", 1, "b.py:2: error")])
        self.assertFalse(ok)
        self.assertNotIn("a:", message)

    def test_mypy_failing_itself_is_red_too(self):
        """Exit 2: a bad flag, a duplicate module. Not a type error, still red."""
        ok, _ = verdict([("b", 2, "error: Source file found twice")])
        self.assertFalse(ok)

    def test_missing_stubs_say_how_to_get_them(self):
        output = (
            'x.py:1: error: Library stubs not installed for "yaml"  [import-untyped]'
        )
        ok, message = verdict([("a", 1, output)])
        self.assertFalse(ok)
        self.assertIn("requirements-lint.txt", message)


class InvocationTest(unittest.TestCase):
    ROOT = pathlib.Path("/repo")
    CACHE = pathlib.Path("/tmp/cache")

    def _runs(self, environ=None):
        runs = invocations(self.ROOT, ["scripts/a.py"], self.CACHE, environ or {})
        self.assertEqual(len(runs), 2)
        return runs

    def test_the_scripts_see_their_siblings(self):
        (_, argv, env), _ = self._runs()
        self.assertEqual(env["MYPYPATH"], str(self.ROOT / "scripts"))
        self.assertIn("scripts/a.py", argv)

    def test_the_package_run_drops_a_mypypath_from_the_caller(self):
        """Kept, it would bring back the duplicate module (measured)."""
        _, (_, argv, env) = self._runs({"MYPYPATH": "/somewhere", "HOME": "/h"})
        self.assertNotIn("MYPYPATH", env)
        self.assertEqual(env["HOME"], "/h")
        self.assertEqual(argv[-2:], ["-p", PACKAGE])
        self.assertIn("--follow-imports=silent", argv)

    def test_the_scripts_run_does_not_silence_followed_imports(self):
        (_, argv, _), _ = self._runs()
        self.assertNotIn("--follow-imports=silent", argv)

    def test_both_runs_read_the_config_and_keep_separate_caches(self):
        caches = []
        for _, argv, env in self._runs():
            self.assertEqual(argv[:3], [sys.executable, "-m", "mypy"])
            self.assertEqual(argv[argv.index("--config-file") + 1], CONFIG.as_posix())
            cache = argv[argv.index("--cache-dir") + 1]
            self.assertTrue(cache.startswith(str(self.CACHE)), cache)
            caches.append(cache)
            self.assertEqual(env["PYTHONUTF8"], "1")
        self.assertEqual(len(set(caches)), 2)

    def test_standalone_files_are_one_level_and_skip_the_package_marker(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            (root / "scripts" / "checks").mkdir(parents=True)
            for rel in ("__init__.py", "b.py", "a.py", "checks/__init__.py"):
                (root / "scripts" / rel).write_text("", encoding="utf-8")
            self.assertEqual(standalone_files(root), ["scripts/a.py", "scripts/b.py"])


class AnchorTest(unittest.TestCase):
    """Each anchor missing is a finding before mypy is ever started."""

    def _tree(self, *, requirements=True, config=True, script=True):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = pathlib.Path(tmp.name)
        (root / "scripts").mkdir()
        if requirements:
            (root / REQUIREMENTS).write_text("mypy==2.4.1\n", encoding="utf-8")
        if config:
            (root / CONFIG).write_text("[mypy]\n", encoding="utf-8")
        if script:
            (root / "scripts" / "a.py").write_text("", encoding="utf-8")
        return root

    def test_without_requirements(self):
        with self.assertRaisesRegex(CheckFailed, "not readable"):
            mypy_clean(self._tree(requirements=False))

    def test_without_config(self):
        with self.assertRaisesRegex(CheckFailed, "mypy.ini does not exist"):
            mypy_clean(self._tree(config=False))

    def test_without_scripts(self):
        with self.assertRaisesRegex(CheckFailed, "anchor gone"):
            mypy_clean(self._tree(script=False))

    def test_the_repository_carries_the_config(self):
        self.assertTrue((REPO_ROOT / CONFIG).is_file())


@unittest.skipUnless(HAVE_MYPY, "mypy not installed")
class RealMypyTest(unittest.TestCase):
    """The real check, against a tree with both import models of `scripts/`."""

    SIBLING = "def answer() -> int:\n    return 42\n"
    SCRIPT = (
        "import sys\nfrom pathlib import Path\n\n"
        "sys.path.insert(0, str(Path(__file__).resolve().parent))\n"
        "import sibling  # noqa: E402\n\n"
        "value: int = sibling.answer()\n"
    )
    # Reaches `sibling` twice: relatively, and through `script`'s bare import
    # — as `check_ruff_version` reaches `check_ruff_pin` in the real package.
    CHECK = (
        "from .. import script, sibling\n\n"
        "value: int = sibling.answer() + script.value\n"
    )

    def _tree(self, **override):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = pathlib.Path(tmp.name)
        shutil.copy(REPO_ROOT / REQUIREMENTS, root / REQUIREMENTS)
        shutil.copy(REPO_ROOT / CONFIG, root / CONFIG)
        files = {
            "scripts/__init__.py": "",
            "scripts/sibling.py": self.SIBLING,
            "scripts/script.py": self.SCRIPT,
            "scripts/checks/__init__.py": "",
            "scripts/checks/check.py": self.CHECK,
            **override,
        }
        for rel, text in files.items():
            path = root / rel
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(textwrap.dedent(text), encoding="utf-8")
        return root

    def test_both_import_models_pass(self):
        message = mypy_clean(self._tree())
        self.assertIn("clean: 2 standalone script(s)", message)
        self.assertIn(f"package {PACKAGE}", message)

    def test_a_type_error_in_a_script_is_found_and_located(self):
        root = self._tree(
            **{"scripts/sibling.py": "def answer() -> int:\n    return 'x'\n"}
        )
        with self.assertRaises(CheckFailed) as cm:
            mypy_clean(root)
        self.assertIn("scripts/sibling.py:2", str(cm.exception))
        self.assertIn("[return-value]", str(cm.exception))
        # The package run reaches the script too, and stays silent about it:
        # one error, reported once.
        self.assertNotIn(f"package {PACKAGE}:", str(cm.exception))

    def test_a_type_error_in_the_package_is_found(self):
        root = self._tree(**{"scripts/checks/check.py": "value: int = 'x'\n"})
        with self.assertRaises(CheckFailed) as cm:
            mypy_clean(root)
        self.assertIn(f"package {PACKAGE}", str(cm.exception))
        self.assertIn("scripts/checks/check.py:1", str(cm.exception))

    def test_a_mypypath_in_the_environment_changes_nothing(self):
        root = self._tree()
        with mock.patch.dict(os.environ, {"MYPYPATH": str(root / "scripts")}):
            self.assertIn("clean", mypy_clean(root))

    def test_nothing_is_written_into_the_tree(self):
        root = self._tree()
        before = sorted(p.relative_to(root) for p in root.rglob("*"))
        mypy_clean(root)
        after = sorted(p.relative_to(root) for p in root.rglob("*"))
        self.assertEqual(before, after)


if __name__ == "__main__":
    unittest.main()
