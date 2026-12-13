"""Check 8: mypy over every Python directory (`scripts/checks/typecheck.py`).

Two layers, as in `test_checks_registry.py`:

* the verdicts, the partition and the two invocations, as values. No mypy
  needed — what can go wrong hangs on exit codes, texts and an argv;
* one class that runs the real check against a throwaway tree. It needs mypy
  and says "not installed" when it is missing, so the skip gate in `tests.yml`
  turns that skip red: `tests.yml` installs `requirements-lint.txt`, so mypy is
  there, and a skip there would be a check that silently did not run.

The fixture tree is the point of the second class. It carries both import
models of the real repository — a script and a test importing by bare name
from `scripts/` and `schemas/`, and `scripts.checks` importing a script
relatively, imported in turn by a test. Each run is green only if its import
model is set up right: without `MYPYPATH` the bare imports are
`import-not-found`, with it the package run finds a module twice, and a test
that imports the package sorted into the wrong run finds it twice as well.

Stdlib `unittest` only, like the rest of this suite.
"""

from __future__ import annotations

import importlib.util
import os
import pathlib
import shutil
import subprocess
import sys
import tempfile
import textwrap
import unittest
from typing import ClassVar
from unittest import mock

REPO_ROOT = pathlib.Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from scripts.checks import CheckFailed  # noqa: E402
from scripts.checks.hygiene import COMPILED  # noqa: E402
from scripts.checks.typecheck import (  # noqa: E402
    CONFIG,
    DIRECTORIES,
    REQUIREMENTS,
    SILENCERS,
    STRICT_FLAGS,
    exact_pins,
    imports_the_package,
    installed_distributions,
    invocations,
    lock_verdict,
    mypy_clean,
    mypy_pins,
    needs,
    normalize,
    partition,
    strict_verdict,
    verdict,
    version_verdict,
)

HAVE_MYPY = importlib.util.find_spec("mypy") is not None


def _write(root: pathlib.Path, files: dict[str, str]) -> None:
    for rel, text in files.items():
        path = root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(textwrap.dedent(text), encoding="utf-8")


class PinTest(unittest.TestCase):
    def test_the_pin_is_read_among_the_other_pins(self) -> None:
        text = "# lint\nruff==0.16.9\nmypy==2.4.1\ntypes-PyYAML==6.0.12\n"
        self.assertEqual(mypy_pins(text), ["2.4.1"])

    def test_a_comment_is_not_a_pin(self) -> None:
        self.assertEqual(mypy_pins("# mypy==9.9.9\nmypy==2.4.1  # pinned\n"), ["2.4.1"])

    def test_a_package_that_merely_starts_with_mypy_is_not_the_pin(self) -> None:
        self.assertEqual(mypy_pins("mypy-extensions==1.2.0\nmypy_boto3==1\n"), [])

    def test_two_versions_are_both_reported(self) -> None:
        self.assertEqual(mypy_pins("mypy==2.4.1\nmypy==2.3.0\n"), ["2.3.0", "2.4.1"])

    def test_the_repository_pins_mypy_exactly_once(self) -> None:
        """The anchor: no pin and check 8 is red on every run."""
        text = (REPO_ROOT / REQUIREMENTS).read_text(encoding="utf-8")
        self.assertEqual(len(mypy_pins(text)), 1, text)


class VersionVerdictTest(unittest.TestCase):
    def test_the_pinned_version_passes(self) -> None:
        ok, message = version_verdict(["2.4.1"], "mypy 2.4.1 (compiled: yes)\n", 0)
        self.assertTrue(ok)
        self.assertIn("2.4.1", message)

    def test_another_version_fails_and_names_both(self) -> None:
        ok, message = version_verdict(["2.4.1"], "mypy 2.3.0 (compiled: yes)", 0)
        self.assertFalse(ok)
        self.assertIn("2.3.0 runs", message)
        self.assertIn("pins 2.4.1", message)

    def test_a_missing_mypy_fails_rather_than_skips(self) -> None:
        ok, message = version_verdict(["2.4.1"], "python: No module named mypy", 1)
        self.assertFalse(ok)
        self.assertIn("FAIL rather than skip", message)
        self.assertIn("No module named mypy", message)

    def test_no_pin_is_a_finding(self) -> None:
        ok, message = version_verdict([], "mypy 2.4.1", 0)
        self.assertFalse(ok)
        self.assertIn("pins no mypy", message)

    def test_two_pins_are_a_contradiction(self) -> None:
        ok, message = version_verdict(["2.3.0", "2.4.1"], "mypy 2.4.1", 0)
        self.assertFalse(ok)
        self.assertIn("contradiction", message)


# The requirements mypy 2.4.1 declares, as its metadata has them, and the
# packages they pull in — the chain `lock_verdict` follows.
MYPY_REQUIRES = [
    'typing_extensions>=4.6.0; python_version < "3.15"',
    'typing_extensions>=4.14.0; python_version >= "3.15"',
    "mypy_extensions>=1.0.0",
    "pathspec>=1.0.0",
    'tomli>=1.1.0; python_version < "3.11"',
    'librt>=0.16.0; platform_python_implementation != "PyPy"',
    "ast-serialize<1.0.0,>=0.12.1",
    'psutil>=4.0; extra == "dmypy"',
    'orjson; extra == "faster-cache"',
]
INSTALLED: dict[str, tuple[str, list[str]]] = {
    "mypy": ("2.4.1", MYPY_REQUIRES),
    "types-pyyaml": ("6.0.12.20261206", []),
    "ast-serialize": ("0.13.1", []),
    "librt": ("0.17.0", ["mypy_extensions>=1.2.0"]),
    "mypy-extensions": ("1.2.0", []),
    "pathspec": ("1.1.1", ['typing-extensions >=4 ; extra == "optional"']),
    "typing-extensions": ("4.16.0", []),
    "ruff": ("0.16.9", []),
}
LOCK = """\
ruff==0.16.9
mypy==2.4.1
types-PyYAML==6.0.12.20261206
ast-serialize==0.13.1  # via mypy
librt==0.17.0  # via mypy
mypy-extensions==1.2.0  # via librt, mypy
pathspec==1.1.1  # via mypy
typing-extensions==4.16.0  # via mypy
"""


def _installed(**override: tuple[str, list[str]]) -> dict[str, tuple[str, list[str]]]:
    return {**INSTALLED, **{normalize(k): v for k, v in override.items()}}


def _lock(*, drop: str = "", add: str = "") -> str:
    lines = [ln for ln in LOCK.splitlines() if not drop or not ln.startswith(drop)]
    return "\n".join([*lines, *([add] if add else [])]) + "\n"


class ExactPinsTest(unittest.TestCase):
    def test_pins_and_their_via_are_read_with_names_normalized(self) -> None:
        pinned, twice = exact_pins(LOCK)
        self.assertEqual(pinned["types-pyyaml"], ("6.0.12.20261206", frozenset()))
        self.assertEqual(
            pinned["mypy-extensions"], ("1.2.0", frozenset({"librt", "mypy"}))
        )
        self.assertEqual(twice, [])

    def test_a_hashed_pin_carries_its_via_after_the_hashes(self) -> None:
        """The format of the hash-locked file: the pin continues over its
        hashes, and `# via` follows them on a line of its own."""
        h = "sha256:" + "a" * 64
        text = f"librt==0.17.0 \\\n    --hash={h} \\\n    --hash={h}\n    # via mypy\n"
        pinned, _ = exact_pins(text)
        self.assertEqual(pinned, {"librt": ("0.17.0", frozenset({"mypy"}))})

    def test_only_exact_pins_count(self) -> None:
        pinned, _ = exact_pins(
            "# x==1\npathspec>=1.0\nlibrt==0.17.0 ; python_version<'4'\n"
        )
        self.assertEqual(pinned, {})

    def test_a_package_pinned_twice_is_reported(self) -> None:
        _, twice = exact_pins("librt==0.17.0\nLibRT==0.16.0  # via mypy\n")
        self.assertEqual(twice, ["librt"])

    def test_the_repository_pins_mypys_chain_with_via(self) -> None:
        pinned, twice = exact_pins(
            (REPO_ROOT / REQUIREMENTS).read_text(encoding="utf-8")
        )
        self.assertEqual(twice, [])
        self.assertEqual(
            sorted(n for n, (_, via) in pinned.items() if via),
            [
                "ast-serialize",
                "librt",
                "mypy-extensions",
                "pathspec",
                "typing-extensions",
            ],
        )


class NeedsTest(unittest.TestCase):
    def test_extras_are_not_dependencies(self) -> None:
        self.assertNotIn("psutil", needs(MYPY_REQUIRES))
        self.assertNotIn("orjson", needs(MYPY_REQUIRES))

    def test_other_markers_are_not_evaluated(self) -> None:
        """`tomli` is asked for on Pythons before 3.11 only; whether it counts
        is decided by whether it is installed (see the module docstring)."""
        self.assertIn("tomli", needs(MYPY_REQUIRES))
        self.assertIn("librt", needs(MYPY_REQUIRES))

    def test_names_are_normalized(self) -> None:
        self.assertEqual(
            needs(MYPY_REQUIRES),
            {
                "typing-extensions",
                "mypy-extensions",
                "pathspec",
                "tomli",
                "librt",
                "ast-serialize",
            },
        )


class LockVerdictTest(unittest.TestCase):
    def test_the_complete_lock_passes_and_counts_what_it_held(self) -> None:
        ok, message = lock_verdict(LOCK, INSTALLED)
        self.assertTrue(ok, message)
        self.assertEqual(message, "and the 6 package(s) it runs with")

    def test_a_dependency_mypy_gains_is_red_with_the_line_to_add(self) -> None:
        installed = _installed(
            mypy=("2.4.1", [*MYPY_REQUIRES, "fastparse>=1"]), fastparse=("1.3.0", [])
        )
        ok, message = lock_verdict(LOCK, installed)
        self.assertFalse(ok)
        self.assertIn("fastparse 1.3.0 runs unpinned", message)
        self.assertIn("`fastparse==1.3.0  # via mypy`", message)

    def test_a_dependency_of_a_dependency_counts_too(self) -> None:
        """`rtcore` is reached through `librt` only, two steps from mypy."""
        installed = _installed(
            librt=("0.17.0", ["mypy_extensions>=1.2.0", "rtcore>=2"]),
            rtcore=("2.0.1", []),
        )
        ok, message = lock_verdict(LOCK, installed)
        self.assertFalse(ok)
        self.assertIn("`rtcore==2.0.1  # via librt`", message)

    def test_a_line_dropped_names_every_package_asking_for_it(self) -> None:
        ok, message = lock_verdict(_lock(drop="mypy-extensions"), INSTALLED)
        self.assertFalse(ok)
        self.assertIn("`mypy-extensions==1.2.0  # via librt, mypy`", message)

    def test_each_version_is_held_against_the_installed_one(self) -> None:
        ok, message = lock_verdict(
            LOCK, _installed(**{"ast-serialize": ("0.14.0", [])})
        )
        self.assertFalse(ok)
        self.assertIn("ast-serialize 0.14.0 runs, pinned is 0.13.1", message)
        self.assertIn("pip install -r requirements-lint.txt", message)

    def test_the_stubs_are_held_as_well(self) -> None:
        """Before this, nothing compared the installed stubs with their pin."""
        ok, message = lock_verdict(
            LOCK, _installed(**{"types-PyYAML": ("6.0.12.2025", [])})
        )
        self.assertFalse(ok)
        self.assertIn(
            "types-pyyaml 6.0.12.2025 runs, pinned is 6.0.12.20261206", message
        )
        missing = {k: v for k, v in INSTALLED.items() if k != "types-pyyaml"}
        ok, message = lock_verdict(LOCK, missing)
        self.assertFalse(ok)
        self.assertIn(
            "types-pyyaml, pinned at 6.0.12.20261206, is not installed", message
        )

    def test_a_stub_package_s_own_dependencies_are_followed(self) -> None:
        installed = _installed(
            **{"types-requests": ("2.32.4", ["urllib3>=2"]), "urllib3": ("2.6.0", [])}
        )
        ok, message = lock_verdict(_lock(add="types-requests==2.32.4"), installed)
        self.assertFalse(ok)
        self.assertIn("`urllib3==2.6.0  # via types-requests`", message)

    def test_what_a_marker_kept_out_is_not_asked_for(self) -> None:
        """`tomli` is not installed: no pin is demanded for it."""
        ok, message = lock_verdict(LOCK, INSTALLED)
        self.assertTrue(ok, message)
        self.assertNotIn("tomli", message)

    def test_extras_are_not_asked_for_even_when_installed(self) -> None:
        ok, message = lock_verdict(LOCK, _installed(psutil=("7.0.0", [])))
        self.assertTrue(ok, message)

    def test_a_via_that_misses_a_parent_is_red(self) -> None:
        text = LOCK.replace("# via librt, mypy", "# via mypy")
        ok, message = lock_verdict(text, INSTALLED)
        self.assertFalse(ok)
        self.assertIn(
            "mypy-extensions: `# via mypy`, but asked for by librt, mypy", message
        )

    def test_a_via_that_names_the_wrong_parent_is_red(self) -> None:
        ok, message = lock_verdict(
            _lock(add="tomli==2.3.0  # via librt"), _installed(tomli=("2.3.0", []))
        )
        self.assertFalse(ok)
        self.assertIn("tomli: `# via librt`, but asked for by mypy", message)

    def test_a_line_nothing_asks_for_any_more_is_red(self) -> None:
        ok, message = lock_verdict(
            _lock(add="six==1.17.0  # via mypy"), _installed(six=("1.17.0", []))
        )
        self.assertFalse(ok)
        self.assertIn("six: `# via mypy`, but nothing pinned asks for it", message)

    def test_a_chain_member_without_via_is_red(self) -> None:
        text = LOCK.replace("pathspec==1.1.1  # via mypy", "pathspec==1.1.1")
        ok, message = lock_verdict(text, INSTALLED)
        self.assertFalse(ok)
        self.assertIn(
            "pathspec: no `# via` — it is here because mypy ask(s) for it", message
        )

    def test_a_package_pinned_twice_is_red(self) -> None:
        ok, message = lock_verdict(_lock(add="librt==0.16.0  # via mypy"), INSTALLED)
        self.assertFalse(ok)
        self.assertIn("pinned more than once: librt", message)

    def test_ruff_is_check_2s_and_not_looked_at(self) -> None:
        ok, message = lock_verdict(LOCK, _installed(ruff=("0.17.0", [])))
        self.assertTrue(ok, message)

    def test_names_are_matched_however_they_are_spelled(self) -> None:
        text = LOCK.replace("typing-extensions==", "Typing_Extensions==").replace(
            "# via librt, mypy", "# via LibRT , MyPy"
        )
        ok, message = lock_verdict(text, INSTALLED)
        self.assertTrue(ok, message)


class VerdictTest(unittest.TestCase):
    def test_green_when_both_runs_exit_zero(self) -> None:
        ok, message = verdict([("a", 0, "Success"), ("b", 0, "Success")])
        self.assertTrue(ok)
        self.assertEqual(message, "clean: a; b")

    def test_both_failing_runs_are_named(self) -> None:
        ok, message = verdict([("a", 1, "a.py:1: error"), ("b", 1, "b.py:2: error")])
        self.assertFalse(ok)
        self.assertIn("a:\na.py:1: error", message)
        self.assertIn("b:\nb.py:2: error", message)

    def test_a_healthy_run_is_not_blamed(self) -> None:
        ok, message = verdict([("a", 0, "Success"), ("b", 1, "b.py:2: error")])
        self.assertFalse(ok)
        self.assertNotIn("a:", message)

    def test_mypy_failing_itself_is_red_too(self) -> None:
        """Exit 2: a bad flag, a duplicate module. Not a type error, still red."""
        ok, _ = verdict([("b", 2, "error: Source file found twice")])
        self.assertFalse(ok)

    def test_missing_stubs_say_how_to_get_them(self) -> None:
        output = (
            'x.py:1: error: Library stubs not installed for "yaml"  [import-untyped]'
        )
        ok, message = verdict([("a", 1, output)])
        self.assertFalse(ok)
        self.assertIn("requirements-lint.txt", message)

    def test_a_duplicate_module_says_what_causes_it(self) -> None:
        output = (
            "scripts/x.py: error: Source file found twice under different module "
            'names: "x" and "scripts.x"'
        )
        ok, message = verdict([("a", 2, output)])
        self.assertFalse(ok)
        self.assertIn("both by bare name and through the package", message)


class StrictVerdictTest(unittest.TestCase):
    STRICT = "[mypy]\nstrict = True\n"

    def _verdict(self, extra: str = "") -> tuple[bool, str]:
        return strict_verdict(self.STRICT + extra)

    def test_the_repository_config_is_strict(self) -> None:
        ok, message = strict_verdict((REPO_ROOT / CONFIG).read_text(encoding="utf-8"))
        self.assertTrue(ok, message)

    def test_strict_is_the_switch(self) -> None:
        self.assertEqual(self._verdict(), (True, "strict"))
        for spelling in ("true", "1", "yes", "on"):
            with self.subTest(spelling=spelling):
                self.assertTrue(strict_verdict(f"[mypy]\nstrict = {spelling}\n")[0])

    def test_a_config_without_strict_fails_and_says_why(self) -> None:
        for config in ("[mypy]\n", "[mypy]\nstrict = False\n", "[other]\n"):
            with self.subTest(config=config):
                ok, message = strict_verdict(config)
                self.assertFalse(ok)
                self.assertIn("does not set `strict = True`", message)

    def test_the_flags_strict_already_sets_may_be_repeated(self) -> None:
        """Saying it twice takes nothing back."""
        self.assertTrue(self._verdict("check_untyped_defs = True\n")[0])
        self.assertTrue(self._verdict("implicit_reexport = False\n")[0])

    def test_each_flag_switched_back_off_is_named_with_its_section(self) -> None:
        for flag, weak in STRICT_FLAGS.items():
            with self.subTest(flag=flag):
                ok, message = self._verdict(f"\n[mypy-pkg.*]\n{flag} = {weak}\n")
                self.assertFalse(ok)
                self.assertIn(f"[mypy-pkg.*] {flag} = {weak}", message)

    def test_implicit_reexport_is_the_one_spelled_the_other_way_round(self) -> None:
        self.assertIs(STRICT_FLAGS["implicit_reexport"], True)
        ok, message = self._verdict("implicit_reexport = True\n")
        self.assertFalse(ok)
        self.assertIn("[mypy] implicit_reexport = True", message)

    def test_silencing_errors_wholesale_is_a_finding(self) -> None:
        for line in ("ignore_errors = True", "disable_error_code = no-untyped-def"):
            with self.subTest(line=line):
                ok, message = self._verdict(f"\n[mypy-pkg]\n{line}\n")
                self.assertFalse(ok)
                self.assertIn(f"[mypy-pkg] {line}", message)
                self.assertIn("# type: ignore[code]", message)
        self.assertTrue(self._verdict("\n[mypy-pkg]\nignore_errors = False\n")[0])
        self.assertEqual(SILENCERS, ("ignore_errors", "disable_error_code"))

    def test_sections_that_are_not_mypys_are_not_read(self) -> None:
        self.assertTrue(self._verdict("\n[tool]\nignore_errors = True\n")[0])

    def test_a_config_mypy_could_not_read_is_a_finding(self) -> None:
        for config in ("[mypy]\nstrict = maybe\n", "strict = True\n"):
            with self.subTest(config=config):
                ok, message = strict_verdict(config)
                self.assertFalse(ok)
                self.assertIn("could not be read", message)


class ImportsThePackageTest(unittest.TestCase):
    def test_absolute_imports_of_the_package_count(self) -> None:
        for source in (
            "import scripts",
            "import scripts.checks",
            "import scripts.audit_pin_drift as m",
            "from scripts import checks",
            "from scripts.checks.typecheck import verdict",
            "def f():\n    import scripts.checks\n",
        ):
            with self.subTest(source=source):
                self.assertTrue(imports_the_package(source))

    def test_everything_else_does_not(self) -> None:
        for source in (
            "import sibling",
            "import scriptsx",
            "from scripts_extra import y",
            "from . import sibling",
            "from .. import check_ruff_pin",
            "text = 'import scripts.checks'",
            "def broken(:\n",
        ):
            with self.subTest(source=source):
                self.assertFalse(imports_the_package(source))


class PartitionTest(unittest.TestCase):
    def _tree(self, files: dict[str, str]) -> pathlib.Path:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = pathlib.Path(tmp.name)
        _write(root, files)
        return root

    def test_each_file_goes_to_the_run_its_imports_need(self) -> None:
        root = self._tree(
            {
                "scripts/__init__.py": "",
                "scripts/a.py": "",
                "scripts/checks/__init__.py": "",
                "scripts/checks/c.py": "from .. import a\n",
                "tests/test_bare.py": "import a\n",
                "tests/test_pkg.py": "from scripts.checks import c\n",
                "tests/fixtures/server.py": "",
                "schemas/s.py": "",
                "promptfoo/providers/p.py": "",
            }
        )
        top, package, empty = partition(root)
        self.assertEqual(
            top,
            [
                "scripts/a.py",
                "tests/fixtures/server.py",
                "tests/test_bare.py",
                "schemas/s.py",
                "promptfoo/providers/p.py",
            ],
        )
        self.assertEqual(
            package,
            ["scripts/checks/__init__.py", "scripts/checks/c.py", "tests/test_pkg.py"],
        )
        self.assertEqual(empty, [])

    def test_a_directory_without_python_is_reported(self) -> None:
        root = self._tree({"scripts/a.py": "", "tests/test_x.py": ""})
        _, _, empty = partition(root)
        self.assertEqual(empty, ["schemas", "promptfoo/providers"])

    def test_the_directories_are_the_ones_check_7_compiles(self) -> None:
        """A directory added there cannot be parsed but not type-checked."""
        self.assertEqual(DIRECTORIES, COMPILED)

    def test_the_repository_has_tests_in_both_runs(self) -> None:
        """The anchor for the classification: if no test imported the package
        any more, the partition would still work — but this file would no
        longer prove it on the real tree."""
        top, package, _ = partition(REPO_ROOT)
        self.assertIn("tests/test_typecheck_gate.py", package)
        self.assertIn("tests/test_smoke_target.py", top)


class InvocationTest(unittest.TestCase):
    ROOT = pathlib.Path("/repo")
    CACHE = pathlib.Path("/tmp/cache")

    def _runs(
        self, environ: dict[str, str] | None = None
    ) -> list[tuple[str, list[str], dict[str, str]]]:
        runs = invocations(
            self.ROOT,
            ["scripts/a.py", "tests/test_bare.py"],
            ["scripts/checks/c.py", "tests/test_pkg.py"],
            self.CACHE,
            environ or {},
        )
        self.assertEqual(len(runs), 2)
        return runs

    def test_the_top_level_run_sees_every_directory_as_sys_path_does(self) -> None:
        (_, argv, env), _ = self._runs()
        expected = os.pathsep.join(str(self.ROOT / d) for d in DIRECTORIES)
        self.assertEqual(env["MYPYPATH"], expected)
        self.assertEqual(argv[-2:], ["scripts/a.py", "tests/test_bare.py"])

    def test_the_package_run_drops_a_mypypath_from_the_caller(self) -> None:
        """Kept, it would bring back the duplicate module (measured)."""
        _, (_, argv, env) = self._runs({"MYPYPATH": "/somewhere", "HOME": "/h"})
        self.assertNotIn("MYPYPATH", env)
        self.assertEqual(env["HOME"], "/h")
        self.assertEqual(argv[-2:], ["scripts/checks/c.py", "tests/test_pkg.py"])
        self.assertIn("--follow-imports=silent", argv)

    def test_the_top_level_run_does_not_silence_followed_imports(self) -> None:
        (_, argv, _), _ = self._runs()
        self.assertNotIn("--follow-imports=silent", argv)

    def test_both_runs_read_the_config_and_keep_separate_caches(self) -> None:
        caches = []
        for _, argv, env in self._runs():
            self.assertEqual(argv[:3], [sys.executable, "-m", "mypy"])
            self.assertEqual(argv[argv.index("--config-file") + 1], CONFIG.as_posix())
            cache = argv[argv.index("--cache-dir") + 1]
            self.assertTrue(cache.startswith(str(self.CACHE)), cache)
            caches.append(cache)
            self.assertEqual(env["PYTHONUTF8"], "1")
        self.assertEqual(len(set(caches)), 2)


class AnchorTest(unittest.TestCase):
    """Each anchor missing is a finding before mypy is ever started."""

    FILES: ClassVar[dict[str, str]] = {
        "scripts/a.py": "",
        "scripts/checks/c.py": "",
        "tests/test_x.py": "",
        "schemas/s.py": "",
        "promptfoo/providers/p.py": "",
    }

    def _tree(
        self,
        *,
        requirements: bool = True,
        config: str = "[mypy]\nstrict = True\n",
        drop: tuple[str, ...] = (),
    ) -> pathlib.Path:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = pathlib.Path(tmp.name)
        _write(root, {k: v for k, v in self.FILES.items() if k not in drop})
        if requirements:
            (root / REQUIREMENTS).write_text("mypy==2.4.1\n", encoding="utf-8")
        if config:
            (root / CONFIG).write_text(config, encoding="utf-8")
        return root

    def test_without_requirements(self) -> None:
        with self.assertRaisesRegex(CheckFailed, "not readable"):
            mypy_clean(self._tree(requirements=False))

    def test_without_config(self) -> None:
        with self.assertRaisesRegex(CheckFailed, "mypy.ini does not exist"):
            mypy_clean(self._tree(config=""))

    def test_a_config_that_is_not_strict(self) -> None:
        """Checked before mypy runs: a lenient config makes a green run a lie."""
        with self.assertRaisesRegex(CheckFailed, "does not set `strict = True`"):
            mypy_clean(self._tree(config="[mypy]\n"))

    def test_a_directory_without_python(self) -> None:
        with self.assertRaisesRegex(CheckFailed, "no Python under schemas"):
            mypy_clean(self._tree(drop=("schemas/s.py",)))

    def test_without_the_package(self) -> None:
        with self.assertRaisesRegex(CheckFailed, "no scripts/checks/"):
            mypy_clean(self._tree(drop=("scripts/checks/c.py",)))

    def test_the_repository_carries_the_config(self) -> None:
        self.assertTrue((REPO_ROOT / CONFIG).is_file())


@unittest.skipUnless(HAVE_MYPY, "mypy not installed")
class RealMypyTest(unittest.TestCase):
    """The real check, against a tree with both import models of the repo."""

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
    # Bare imports from two directories, as `test_smoke_target` imports
    # `generate_schemas` from `schemas/`.
    TEST_BARE = (
        "import schema_tool\nimport sibling\n\n"
        "value: int = sibling.answer() + schema_tool.width()\n"
    )
    # Through the package, as `test_checks_registry` imports `scripts.checks`.
    TEST_PACKAGE = "from scripts.checks import check\n\nvalue: int = check.value\n"

    def _tree(self, **override: str) -> pathlib.Path:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = pathlib.Path(tmp.name)
        shutil.copy(REPO_ROOT / REQUIREMENTS, root / REQUIREMENTS)
        shutil.copy(REPO_ROOT / CONFIG, root / CONFIG)
        _write(
            root,
            {
                "scripts/__init__.py": "",
                "scripts/sibling.py": self.SIBLING,
                "scripts/script.py": self.SCRIPT,
                "scripts/checks/__init__.py": "",
                "scripts/checks/check.py": self.CHECK,
                "tests/test_bare.py": self.TEST_BARE,
                "tests/test_package.py": self.TEST_PACKAGE,
                "schemas/schema_tool.py": "def width() -> int:\n    return 1\n",
                "promptfoo/providers/provider.py": "NAME: str = 'p'\n",
                **override,
            },
        )
        return root

    def test_both_import_models_pass(self) -> None:
        message = mypy_clean(self._tree())
        self.assertIn(
            "as pinned, and the 6 package(s) it runs with, strict, clean: "
            "5 top-level module(s)",
            message,
        )
        self.assertIn("3 file(s) of or importing the package", message)

    def test_the_installed_view_is_the_one_mypy_runs_in(self) -> None:
        """The impure half of `lock_verdict`: the distributions of the
        interpreter check 8 starts mypy with, mypy's requirements included."""
        view = installed_distributions()
        self.assertIn("mypy", view)
        self.assertIn("ast-serialize", needs(view["mypy"][1]))

    def test_a_lock_with_a_line_missing_stops_the_run(self) -> None:
        """The real requirements-lint.txt less one line of mypy's chain: check
        8 is red before mypy runs, and names the line to put back."""
        text = (REPO_ROOT / REQUIREMENTS).read_text(encoding="utf-8")
        lines = [ln for ln in text.splitlines() if not ln.startswith("librt==")]
        self.assertEqual(len(lines), len(text.splitlines()) - 1)
        root = self._tree(**{REQUIREMENTS.as_posix(): "\n".join(lines) + "\n"})
        with self.assertRaises(CheckFailed) as cm:
            mypy_clean(root)
        self.assertIn("librt", str(cm.exception))
        self.assertIn("runs unpinned", str(cm.exception))
        self.assertNotIn("clean", str(cm.exception))

    def test_a_type_error_in_a_script_is_found_and_located(self) -> None:
        root = self._tree(
            **{"scripts/sibling.py": "def answer() -> int:\n    return 'x'\n"}
        )
        with self.assertRaises(CheckFailed) as cm:
            mypy_clean(root)
        self.assertIn("scripts/sibling.py:2", str(cm.exception))
        self.assertIn("[return-value]", str(cm.exception))
        # The package run reaches the script too, and stays silent about it:
        # one error, reported once.
        self.assertNotIn("importing the package `scripts`:", str(cm.exception))

    def test_a_type_error_in_the_package_is_found(self) -> None:
        root = self._tree(**{"scripts/checks/check.py": "value: int = 'x'\n"})
        with self.assertRaises(CheckFailed) as cm:
            mypy_clean(root)
        self.assertIn("importing the package `scripts`:", str(cm.exception))
        self.assertIn("scripts/checks/check.py:1", str(cm.exception))

    def test_a_type_error_in_each_other_directory_is_found(self) -> None:
        for rel in (
            "tests/test_bare.py",
            "tests/test_package.py",
            "schemas/schema_tool.py",
            "promptfoo/providers/provider.py",
        ):
            with self.subTest(file=rel):
                root = self._tree(**{rel: "value: int = 'x'\n"})
                with self.assertRaises(CheckFailed) as cm:
                    mypy_clean(root)
                self.assertIn(f"{rel}:1", str(cm.exception))
                self.assertIn("[assignment]", str(cm.exception))

    def test_the_repository_config_makes_the_run_strict(self) -> None:
        """The tree runs on a copy of the real mypy.ini: what lenient mypy
        accepts — a def without annotations — is a finding here."""
        root = self._tree(**{"schemas/schema_tool.py": "def width():\n    return 1\n"})
        with self.assertRaises(CheckFailed) as cm:
            mypy_clean(root)
        self.assertIn("schemas/schema_tool.py:1", str(cm.exception))
        self.assertIn("[no-untyped-def]", str(cm.exception))

    def test_the_strict_flags_are_the_pinned_mypys_own(self) -> None:
        """`STRICT_FLAGS` against `mypy --help` of the mypy that runs (check 8
        refuses any but the pinned one). A wide terminal keeps argparse from
        wrapping the list mid-flag."""
        done = subprocess.run(
            [sys.executable, "-m", "mypy", "--help"],
            capture_output=True,
            text=True,
            check=True,
            env={**os.environ, "COLUMNS": "10000"},
        )
        line = next(
            ln for ln in done.stdout.splitlines() if ln.lstrip().startswith("--strict ")
        )
        listed = line.split("enables the following flags:", 1)[1]
        cli = {flag.strip() for flag in listed.split(",")}
        expected = {
            "--no-implicit-reexport"
            if name == "implicit_reexport"
            else "--" + name.replace("_", "-")
            for name in STRICT_FLAGS
        }
        self.assertEqual(cli, expected)

    def test_a_mypypath_in_the_environment_changes_nothing(self) -> None:
        root = self._tree()
        with mock.patch.dict(os.environ, {"MYPYPATH": str(root / "scripts")}):
            self.assertIn("clean", mypy_clean(root))

    def test_nothing_is_written_into_the_tree(self) -> None:
        root = self._tree()
        before = sorted(p.relative_to(root) for p in root.rglob("*"))
        mypy_clean(root)
        after = sorted(p.relative_to(root) for p in root.rglob("*"))
        self.assertEqual(before, after)


if __name__ == "__main__":
    unittest.main()
