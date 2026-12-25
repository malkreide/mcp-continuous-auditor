"""`scripts/lint_hashes.py`: the hash locks of the lint and the test pins.

The parser has to read the files as pip does, or check 8 reads other pins than
pip installs and check 9 other hashes than pip checks. So the format cases are
pip's own: hashes continuing a pin's line, a `# via` on its own line after
them, a marker after the pin, and a comment before the backslash, which cuts
the hashes off.

The network half (`update`, `check`) runs against a fake fetch, and `compile`
against a stand-in for uv. The real files and the real workflows are read as
they are committed: both locks must be in the canonical format `update`
writes, so that the next `update` changes only what PyPI changed.

The wiring of check 9 is tested in `tests/test_checks_registry.py`: a test
that imports this module by bare name and the package `scripts` as well would
make mypy find the module twice.

Stdlib `unittest` only, like the rest of this suite.
"""

from __future__ import annotations

import io
import json
import pathlib
import subprocess
import sys
import unittest
from contextlib import redirect_stderr, redirect_stdout
from unittest import mock

REPO_ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "scripts"))

import lint_hashes as lh  # noqa: E402

H1 = "sha256:" + "1" * 64
H2 = "sha256:" + "2" * 64
H3 = "sha256:" + "3" * 64

HASHED = f"""\
# a comment that stays
ruff==0.16.9 \\
    --hash={H1} \\
    --hash={H2}
librt==0.17.0 \\
    --hash={H3}
    # via mypy
"""

WORKFLOW = """\
jobs:
  lint:
    steps:
      # `pip install -r requirements-lint.txt` in a comment is not an install.
      - run: pip install --require-hashes -r requirements-lint.txt
"""

TESTS = """\
jobs:
  unittest:
    steps:
      - run: pip install --require-hashes -r requirements-lint.txt -r requirements-test.txt
"""

TEST_LOCK = f"""\
fastmcp==4.2.9 \\
    --hash={H1}
    # via -r requirements-test.in
pywin32==312 ; sys_platform == 'win32' \\
    --hash={H2}
    # via mcp
"""


def _real(path: str) -> str:
    return (REPO_ROOT / path).read_text(encoding="utf-8")


def _workflows() -> dict[str, str]:
    return {
        p.relative_to(REPO_ROOT).as_posix(): p.read_text(encoding="utf-8")
        for p in sorted((REPO_ROOT / lh.WORKFLOWS).glob("*.yml"))
    }


class ParserTest(unittest.TestCase):
    def test_a_hashed_pin_and_its_via_line_are_one_requirement(self) -> None:
        ruff, librt = lh.requirements(HASHED)
        self.assertEqual(
            (ruff.name, ruff.version, ruff.hashes), ("ruff", "0.16.9", (H1, H2))
        )
        self.assertEqual(ruff.via, frozenset())
        self.assertEqual((librt.version, librt.hashes), ("0.17.0", (H3,)))
        self.assertEqual(librt.via, frozenset({"mypy"}))
        self.assertEqual((librt.first, librt.last), (4, 6))

    def test_an_inline_via_ends_an_unhashed_pin(self) -> None:
        (req,) = lh.requirements("mypy-extensions==1.2.0  # via librt, MyPy\n")
        self.assertEqual(req.via, frozenset({"librt", "mypy"}))
        self.assertEqual(req.hashes, ())

    def test_a_comment_before_the_backslash_cuts_the_hashes_off(self) -> None:
        """pip joins the lines and then strips the comment, hashes included —
        the reason `# via` goes after the last hash."""
        text = f"librt==0.17.0  # via mypy \\\n    --hash={H3}\n"
        (req,) = lh.requirements(text)
        self.assertEqual(req.version, "0.17.0")
        self.assertEqual(req.hashes, ())
        self.assertIn("carries no --hash", "\n".join(lh.findings(text)))

    def test_a_via_line_after_a_blank_line_belongs_to_nobody(self) -> None:
        (req,) = lh.requirements(f"librt==0.17.0 --hash={H3}\n\n    # via mypy\n")
        self.assertEqual(req.via, frozenset())

    def test_a_comment_line_ending_in_a_backslash_continues_nothing(self) -> None:
        """pip's rule: a comment line is never joined with the next one, or
        the pin after it would vanish into the comment."""
        (req,) = lh.requirements(f"# a note \\\nruff==0.16.9 --hash={H1}\n")
        self.assertEqual((req.name, req.hashes), ("ruff", (H1,)))

    def test_the_spaced_hash_option_is_read_too(self) -> None:
        (req,) = lh.requirements(f"librt==0.17.0 --hash {H3}\n")
        self.assertEqual(req.hashes, (H3,))
        self.assertEqual(req.options, ())

    def test_only_an_exact_pin_has_a_version(self) -> None:
        for spec in ("pathspec>=1.0", "librt", "librt==0.17.0;"):
            with self.subTest(spec=spec):
                (req,) = lh.requirements(f"{spec} --hash={H3}\n")
                self.assertIsNone(req.version)

    def test_an_exact_pin_keeps_its_marker(self) -> None:
        """uv's universal lock writes markers; pip evaluates them on install."""
        for spec, marker in (
            ("librt==0.17.0", ""),
            ("librt==0.17.0; python_version<'4'", "python_version<'4'"),
            ("pywin32==312 ; sys_platform == 'win32'", "sys_platform == 'win32'"),
        ):
            with self.subTest(spec=spec):
                (req,) = lh.requirements(f"{spec} --hash={H3}\n")
                self.assertEqual((req.version is not None, req.marker), (True, marker))

    def test_a_file_in_a_via_stays_as_written(self) -> None:
        """uv names the input file for a top-level package; it is no package
        name to normalize."""
        fastmcp, pywin32 = lh.requirements(TEST_LOCK)
        self.assertEqual(fastmcp.via, frozenset({"-r requirements-test.in"}))
        self.assertEqual(pywin32.via, frozenset({"mcp"}))

    def test_names_are_normalized(self) -> None:
        (req,) = lh.requirements(f"Typing_Extensions==4.16.0 --hash={H1}\n")
        self.assertEqual(req.name, "typing-extensions")


class FindingsTest(unittest.TestCase):
    def test_a_complete_lock_has_none(self) -> None:
        self.assertEqual(lh.findings(HASHED), [])

    def test_the_repository_file_is_a_complete_lock(self) -> None:
        text = _real("requirements-lint.txt")
        self.assertEqual(lh.findings(text), [])
        pins = {r.name for r in lh.requirements(text) if r.version}
        self.assertTrue(
            {"ruff", "mypy", "types-pyyaml", "pyyaml", "librt"} <= pins, pins
        )

    def test_a_pin_without_hashes_is_named_with_its_line(self) -> None:
        text = HASHED + "pathspec==1.1.1\n"
        self.assertEqual(
            lh.findings(text),
            ["requirements-lint.txt:8: pathspec==1.1.1 carries no --hash."],
        )

    def test_a_hash_that_is_not_sha256_is_a_finding(self) -> None:
        for bad in ("md5:" + "a" * 32, "sha256:" + "A" * 64, "sha256:" + "a" * 63):
            with self.subTest(hash=bad):
                problems = lh.findings(f"pathspec==1.1.1 --hash={bad}\n")
                self.assertIn("not a sha256 hash", "\n".join(problems))

    def test_a_hash_listed_twice_is_a_finding(self) -> None:
        problems = lh.findings(f"pathspec==1.1.1 --hash={H1} --hash={H1}\n")
        self.assertIn("lists a hash twice", "\n".join(problems))

    def test_a_package_pinned_twice_is_a_finding(self) -> None:
        problems = lh.findings(HASHED + f"LibRT==0.16.0 --hash={H1}\n")
        self.assertIn("librt is pinned more than once", "\n".join(problems))

    def test_two_markers_may_pin_one_package_twice(self) -> None:
        """How a universal lock pins one version per Python; one pin without a
        marker or the same marker twice is still a duplicate."""
        old = "numpy==1.26.4 ; python_version < '3.12' --hash=" + H1
        new = "numpy==2.3.0 ; python_version >= '3.12' --hash=" + H2
        self.assertEqual(lh.findings(f"{old}\n{new}\n"), [])
        for second in (f"numpy==2.3.0 --hash={H2}", old.replace(H1, H2)):
            with self.subTest(second=second):
                problems = lh.findings(f"{old}\n{second}\n")
                self.assertIn("numpy is pinned more than once", "\n".join(problems))

    def test_the_test_lock_is_named_in_its_findings(self) -> None:
        self.assertEqual(
            lh.findings("httpx==0.29.0\n", lh.TEST_REQUIREMENTS),
            ["requirements-test.txt:1: httpx==0.29.0 carries no --hash."],
        )

    def test_the_repository_test_lock_is_complete(self) -> None:
        text = _real("requirements-test.txt")
        self.assertEqual(lh.findings(text, lh.TEST_REQUIREMENTS), [])
        pins = {r.name: r for r in lh.requirements(text) if r.version}
        self.assertTrue({"fastmcp", "httpx", "mcp", "pydantic"} <= set(pins), pins)
        self.assertEqual(pins["pywin32"].marker, "sys_platform == 'win32'")

    def test_a_range_or_another_option_is_a_finding(self) -> None:
        text = (
            f"pathspec>=1.0 --hash={H1}\n"
            "--index-url https://example.invalid/simple\n"
            f"librt==0.17.0 --hash={H2} --no-binary=:all:\n"
        )
        problems = "\n".join(lh.findings(text))
        self.assertIn("`pathspec>=1.0` is not a plain `name==version` pin", problems)
        self.assertIn(
            "`--index-url https://example.invalid/simple` is not a plain", problems
        )
        self.assertIn("carries options besides --hash: --no-binary=:all:", problems)

    def test_an_empty_file_is_an_anchor_finding(self) -> None:
        self.assertIn("anchor gone", lh.findings("# nothing\n")[0])


class OverlapTest(unittest.TestCase):
    def test_disjoint_locks_have_none(self) -> None:
        self.assertEqual(lh.overlap(HASHED, TEST_LOCK), [])

    def test_a_package_in_both_locks_is_a_finding_with_its_line(self) -> None:
        both = TEST_LOCK + f"Ruff==0.16.9 \\\n    --hash={H1}\n"
        self.assertEqual(
            lh.overlap(HASHED, both),
            [
                "requirements-test.txt:7: ruff is pinned in requirements-lint.txt "
                "already — `python scripts/lint_hashes.py compile` leaves it out."
            ],
        )

    def test_the_repository_locks_share_no_package(self) -> None:
        lint, test = _real("requirements-lint.txt"), _real("requirements-test.txt")
        self.assertEqual(lh.overlap(lint, test), [])


class UnresolvedTest(unittest.TestCase):
    def test_every_name_of_the_input_is_pinned(self) -> None:
        self.assertEqual(lh.unresolved("# why\nfastmcp\npywin32\n", TEST_LOCK), [])

    def test_a_name_the_lock_lacks_is_a_finding_with_its_line(self) -> None:
        self.assertEqual(
            lh.unresolved("fastmcp\nHTTPX>=0.28\n", TEST_LOCK),
            [
                "requirements-test.in:2: httpx is not pinned in requirements-test.txt "
                "— run `python scripts/lint_hashes.py compile`."
            ],
        )

    def test_an_input_without_names_is_an_anchor_finding(self) -> None:
        self.assertIn("anchor gone", lh.unresolved("# nothing\n", TEST_LOCK)[0])

    def test_the_repository_lock_covers_its_input(self) -> None:
        text = _real("requirements-test.in")
        self.assertEqual(lh.unresolved(text, _real("requirements-test.txt")), [])
        names = {r.name for r in lh.requirements(text) if r.name}
        self.assertEqual(names, {"fastmcp", "httpx"})


CLEAN = {"lint.yml": WORKFLOW, "tests.yml": TESTS}


class InstallFindingsTest(unittest.TestCase):
    def _with(self, tests: str) -> list[str]:
        problems, _ = lh.install_findings({"lint.yml": WORKFLOW, "tests.yml": tests})
        return problems

    def test_the_repository_workflows_install_with_the_flag(self) -> None:
        problems, count = lh.install_findings(_workflows())
        self.assertEqual(problems, [])
        self.assertEqual(
            count, 3, "lint.yml, tests.yml and schedule-health.yml install the locks"
        )

    def test_both_locks_with_the_flag_and_a_comment_are_clean(self) -> None:
        self.assertEqual(lh.install_findings(CLEAN), ([], 2))

    def test_an_install_without_the_flag_is_a_finding(self) -> None:
        problems = self._with(TESTS.replace("--require-hashes ", ""))
        self.assertEqual(len(problems), 1)
        self.assertIn(
            "tests.yml: installs requirements-lint.txt, requirements-test.txt "
            "without --require-hashes",
            problems[0],
        )

    def test_a_package_on_the_line_of_a_lock_is_a_finding(self) -> None:
        problems = self._with(TESTS.replace(".txt\n", ".txt pyyaml\n"))
        self.assertEqual(len(problems), 1)
        self.assertIn("installs pyyaml by name on the line", problems[0])

    def test_any_other_install_in_a_locked_workflow_is_a_finding(self) -> None:
        """Even constrained: the second call of the earlier tests.yml."""
        for second in (
            "python -m pip install fastmcp httpx",
            'python -m pip install -c "$RUNNER_TEMP/c.txt" fastmcp httpx',
            "pip install --constraint=c.txt -e .",
        ):
            with self.subTest(second=second):
                problems = self._with(TESTS + f"      - run: {second}\n")
                self.assertEqual(len(problems), 1)
                self.assertIn("an install outside the locks, unverified", problems[0])

    def test_another_requirements_file_next_to_the_locks_is_a_finding(self) -> None:
        problems = self._with(TESTS.replace(".txt\n", ".txt -r dev.txt\n"))
        self.assertEqual(len(problems), 1)
        self.assertIn("reads dev.txt next to the locks", problems[0])

    def test_the_test_lock_needs_the_lint_lock_on_its_line(self) -> None:
        alone = TESTS.replace("-r requirements-lint.txt ", "")
        problems = self._with(alone)
        self.assertEqual(len(problems), 1)
        self.assertIn(
            "installs requirements-test.txt without requirements-lint.txt", problems[0]
        )

    def test_the_spellings_pip_accepts_are_read(self) -> None:
        line = (
            "python -m pip install --require-hashes "
            "--requirement=./requirements-lint.txt -r 'requirements-test.txt'"
        )
        self.assertEqual(self._with(f"      - run: {line}\n"), [])

    def test_a_continued_shell_line_is_read_whole(self) -> None:
        text = (
            "      - run: |\n          pip install \\\n"
            "            -r requirements-lint.txt -r requirements-test.txt\n"
        )
        problems, count = lh.install_findings({"t.yml": text})
        self.assertEqual(count, 1)
        self.assertEqual(len(problems), 1)
        self.assertIn("without --require-hashes", problems[0])

    def test_other_workflows_may_install_as_they_like(self) -> None:
        other = {"x.yml": "      - run: pip3 install build\n"}
        self.assertEqual(lh.install_findings({**CLEAN, **other}), ([], 2))

    def test_pip3_counts_as_pip(self) -> None:
        problems = self._with(
            TESTS.replace("pip install --require-hashes ", "pip3 install ")
        )
        self.assertIn("without --require-hashes", problems[0])

    def test_no_install_anywhere_is_an_anchor_finding_per_lock(self) -> None:
        problems, count = lh.install_findings({"x.yml": "jobs: {}\n"})
        self.assertEqual(count, 0)
        self.assertEqual(len(problems), 2)
        self.assertIn("no workflow installs requirements-lint.txt", problems[0])
        self.assertIn("no workflow installs requirements-test.txt", problems[1])

    def test_a_test_lock_nobody_installs_is_an_anchor_finding(self) -> None:
        problems, count = lh.install_findings({"lint.yml": WORKFLOW})
        self.assertEqual(count, 1)
        self.assertEqual(len(problems), 1)
        self.assertIn("no workflow installs requirements-test.txt", problems[0])


class CompileTest(unittest.TestCase):
    def test_the_lint_pins_constrain_and_are_left_out(self) -> None:
        command = lh.compile_command(HASHED)
        self.assertEqual(command[:4], ["uv", "pip", "compile", "requirements-test.in"])
        self.assertEqual(
            command[command.index("--constraint") + 1], "requirements-lint.txt"
        )
        left_out = [
            command[i + 1] for i, w in enumerate(command) if w == "--no-emit-package"
        ]
        self.assertEqual(left_out, ["ruff", "librt"])

    def test_universal_from_the_floor_with_hashes_and_a_via_line(self) -> None:
        command = lh.compile_command(HASHED)
        for option, value in (
            ("--python-version", "3.11"),
            ("--annotation-style", "line"),
            ("--custom-compile-command", "python scripts/lint_hashes.py compile"),
            ("--output-file", "requirements-test.txt"),
        ):
            with self.subTest(option=option):
                self.assertEqual(command[command.index(option) + 1], value)
        self.assertIn("--universal", command)
        self.assertIn("--generate-hashes", command)

    def test_uv_options_pass_through(self) -> None:
        command = lh.compile_command(HASHED, ["--upgrade-package", "fastmcp"])
        at = command.index("--upgrade-package")
        self.assertEqual(command[at + 1], "fastmcp")
        self.assertLess(at, command.index("--output-file"))

    def test_the_repository_test_lock_came_from_compile(self) -> None:
        head = _real("requirements-test.txt").splitlines()[:2]
        self.assertEqual(
            head,
            [
                "# This file was autogenerated by uv via the following command:",
                "#    python scripts/lint_hashes.py compile",
            ],
        )


class RenderTest(unittest.TestCase):
    def test_the_repository_locks_are_in_the_canonical_format(self) -> None:
        """`update` with the hashes the files already list changes nothing —
        so the next `update` changes only what PyPI changed, and uv's output
        is what `update` writes."""
        for lock in ("requirements-lint.txt", "requirements-test.txt"):
            with self.subTest(lock=lock):
                text = _real(lock)
                hashes = {r.name: r.hashes for r in lh.requirements(text) if r.version}
                self.assertEqual(lh.render(text, hashes), text)

    def test_a_marker_and_a_file_in_the_via_are_kept(self) -> None:
        rendered = lh.render(TEST_LOCK, {"fastmcp": [H3], "pywin32": [H1]})
        self.assertIn("pywin32==312 ; sys_platform == 'win32' \\\n", rendered)
        self.assertIn("    # via -r requirements-test.in\n", rendered)

    def test_an_unhashed_file_gets_its_hashes_and_keeps_its_comments(self) -> None:
        text = "# head\nruff==0.16.9\n\n# body\nlibrt==0.17.0  # via mypy\n"
        rendered = lh.render(text, {"ruff": [H2, H1, H1], "librt": [H3]})
        self.assertEqual(
            rendered,
            f"# head\nruff==0.16.9 \\\n    --hash={H1} \\\n    --hash={H2}\n\n"
            f"# body\nlibrt==0.17.0 \\\n    --hash={H3}\n    # via mypy\n",
        )
        self.assertEqual(lh.findings(rendered), [])
        self.assertEqual(
            lh.render(rendered, {"ruff": [H1, H2], "librt": [H3]}), rendered
        )

    def test_new_hashes_replace_the_old_ones(self) -> None:
        rendered = lh.render(HASHED, {"ruff": [H3], "librt": [H1, H2]})
        ruff, librt = lh.requirements(rendered)
        self.assertEqual((ruff.hashes, librt.hashes), ((H3,), (H1, H2)))
        self.assertEqual(librt.via, frozenset({"mypy"}))
        self.assertTrue(rendered.startswith("# a comment that stays\n"))


class PypiTest(unittest.TestCase):
    def _fetch(self, files: list[str]) -> tuple[list[str], list[str]]:
        """`(URLs asked for, hashes returned)` against a fake PyPI."""
        seen: list[str] = []
        body = json.dumps({"urls": [{"digests": {"sha256": f}} for f in files]})

        def fetch(url: str) -> bytes:
            seen.append(url)
            return body.encode()

        return seen, lh.pypi_hashes("librt", "0.17.0", fetch)

    def test_every_file_of_the_release_sorted_and_once(self) -> None:
        seen, hashes = self._fetch(["b" * 64, "a" * 64, "b" * 64])
        self.assertEqual(seen, ["https://pypi.org/pypi/librt/0.17.0/json"])
        self.assertEqual(hashes, ["sha256:" + "a" * 64, "sha256:" + "b" * 64])

    def test_a_release_without_files_is_an_error(self) -> None:
        with self.assertRaisesRegex(ValueError, "lists no file for librt==0.17.0"):
            self._fetch([])

    def test_diff_names_what_is_missing_and_what_is_extra(self) -> None:
        self.assertEqual(
            lh.diff(HASHED, {"ruff": [H1, H2], "librt": [H1, H2]}),
            ["librt==0.17.0: 2 hash(es) missing, 1 not on PyPI"],
        )
        self.assertEqual(lh.diff(HASHED, {"ruff": [H2, H1], "librt": [H3]}), [])


class MainTest(unittest.TestCase):
    def test_compile_runs_uv_and_counts_the_lock(self) -> None:
        done: subprocess.CompletedProcess[bytes] = subprocess.CompletedProcess([], 0)
        out = io.StringIO()
        with (
            mock.patch.object(subprocess, "run", return_value=done) as run,
            redirect_stdout(out),
        ):
            self.assertEqual(lh.main(["compile", "--upgrade"]), 0)
        expected = lh.compile_command(_real("requirements-lint.txt"), ["--upgrade"])
        self.assertEqual(run.call_args.args[0], expected)
        self.assertEqual(run.call_args.kwargs["cwd"], lh.REPO_ROOT)
        self.assertEqual(
            out.getvalue().strip(),
            lh.summary(lh.TEST_REQUIREMENTS, _real("requirements-test.txt")),
        )

    def test_compile_fails_with_uv(self) -> None:
        failed: subprocess.CompletedProcess[bytes] = subprocess.CompletedProcess([], 2)
        with mock.patch.object(subprocess, "run", return_value=failed):
            self.assertEqual(lh.main(["compile"]), 1)
        err = io.StringIO()
        missing = FileNotFoundError("uv")
        with (
            mock.patch.object(subprocess, "run", side_effect=missing),
            redirect_stderr(err),
        ):
            self.assertEqual(lh.main(["compile"]), 1)
        self.assertIn("uv is not on PATH", err.getvalue())

    def test_an_unknown_command_or_an_extra_argument_is_a_usage_error(self) -> None:
        for argv in (["upgrade"], ["constraints"], ["update", "--upgrade"], []):
            with self.subTest(argv=argv):
                err = io.StringIO()
                with redirect_stderr(err):
                    self.assertEqual(lh.main(argv), 2)
                self.assertIn("lint_hashes.py compile", err.getvalue())


if __name__ == "__main__":
    unittest.main()
