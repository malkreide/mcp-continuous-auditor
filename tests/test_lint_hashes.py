"""`scripts/lint_hashes.py`: the hash lock of `requirements-lint.txt`.

The parser has to read the file as pip does, or check 8 reads other pins than
pip installs and check 9 other hashes than pip checks. So the format cases are
pip's own: hashes continuing a pin's line, a `# via` on its own line after
them, and a comment before the backslash, which cuts the hashes off.

The network half (`update`, `check`) runs against a fake fetch. The real file
and the real workflows are read as they are committed: the file must be in
the canonical format `update` writes, so that the next `update` changes only
what PyPI changed.

The wiring of check 9 is tested in `tests/test_checks_registry.py`: a test
that imports this module by bare name and the package `scripts` as well would
make mypy find the module twice.

Stdlib `unittest` only, like the rest of this suite.
"""

from __future__ import annotations

import io
import json
import pathlib
import sys
import unittest
from contextlib import redirect_stderr, redirect_stdout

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

    def test_only_a_plain_exact_pin_has_a_version(self) -> None:
        for spec in ("pathspec>=1.0", "librt==0.17.0; python_version<'4'", "librt"):
            with self.subTest(spec=spec):
                (req,) = lh.requirements(f"{spec} --hash={H3}\n")
                self.assertIsNone(req.version)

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


class InstallFindingsTest(unittest.TestCase):
    def test_the_repository_workflows_install_with_the_flag(self) -> None:
        problems, count = lh.install_findings(_workflows())
        self.assertEqual(problems, [])
        self.assertEqual(count, 2, "lint.yml and tests.yml install the file")

    def test_an_install_with_the_flag_and_a_comment_is_clean(self) -> None:
        self.assertEqual(lh.install_findings({"lint.yml": WORKFLOW}), ([], 1))

    def test_an_install_without_the_flag_is_a_finding(self) -> None:
        text = WORKFLOW.replace("--require-hashes ", "")
        problems, _ = lh.install_findings({"lint.yml": text})
        self.assertEqual(len(problems), 1)
        self.assertIn("lint.yml: installs requirements-lint.txt without", problems[0])

    def test_a_package_on_the_line_of_the_file_is_a_finding(self) -> None:
        text = WORKFLOW.replace(
            "requirements-lint.txt\n", "requirements-lint.txt pyyaml\n"
        )
        problems, _ = lh.install_findings({"lint.yml": text})
        self.assertEqual(len(problems), 1)
        self.assertIn("installs pyyaml on the same line", problems[0])

    def test_a_continued_shell_line_is_read_whole(self) -> None:
        text = "      - run: |\n          pip install \\\n            -r requirements-lint.txt\n"
        problems, count = lh.install_findings({"t.yml": text})
        self.assertEqual(count, 1)
        self.assertIn("without --require-hashes", problems[0])

    def test_a_second_install_must_be_constrained(self) -> None:
        loose = WORKFLOW + "      - run: python -m pip install fastmcp httpx\n"
        problems, _ = lh.install_findings({"tests.yml": loose})
        self.assertEqual(len(problems), 1)
        self.assertIn("a second install, not constrained", problems[0])
        for flag in (
            '-c "$RUNNER_TEMP/c.txt"',
            "--constraint=c.txt",
            "--constraint c.txt",
        ):
            with self.subTest(flag=flag):
                bound = loose.replace("install fastmcp", f"install {flag} fastmcp")
                self.assertEqual(lh.install_findings({"tests.yml": bound}), ([], 1))

    def test_other_workflows_may_install_as_they_like(self) -> None:
        other = "      - run: pip3 install build\n"
        self.assertEqual(
            lh.install_findings({"lint.yml": WORKFLOW, "x.yml": other}), ([], 1)
        )

    def test_pip3_counts_as_pip(self) -> None:
        text = WORKFLOW.replace("pip install --require-hashes ", "pip3 install ")
        problems, _ = lh.install_findings({"lint.yml": text})
        self.assertIn("without --require-hashes", problems[0])

    def test_no_install_anywhere_is_an_anchor_finding(self) -> None:
        problems, count = lh.install_findings({"x.yml": "jobs: {}\n"})
        self.assertEqual(count, 0)
        self.assertIn("anchor gone", problems[0])


class ConstraintsTest(unittest.TestCase):
    def test_the_pins_without_hashes_in_file_order(self) -> None:
        self.assertEqual(
            lh.constraints(HASHED).splitlines()[1:], ["ruff==0.16.9", "librt==0.17.0"]
        )

    def test_the_repository_view_holds_every_pin_and_no_hash(self) -> None:
        text = _real("requirements-lint.txt")
        view = lh.constraints(text)
        self.assertNotIn("--hash", view)
        pins = [ln for ln in view.splitlines() if not ln.startswith("#")]
        self.assertEqual(
            len(pins), len([r for r in lh.requirements(text) if r.version])
        )
        self.assertTrue(all("==" in pin and " " not in pin for pin in pins), pins)


class RenderTest(unittest.TestCase):
    def test_the_repository_file_is_in_the_canonical_format(self) -> None:
        """`update` with the hashes the file already lists changes nothing — so
        the next `update` changes only what PyPI changed."""
        text = _real("requirements-lint.txt")
        hashes = {r.name: r.hashes for r in lh.requirements(text) if r.version}
        self.assertEqual(lh.render(text, hashes), text)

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
    def test_constraints_prints_the_view_of_the_repository_file(self) -> None:
        out = io.StringIO()
        with redirect_stdout(out):
            self.assertEqual(lh.main(["constraints"]), 0)
        self.assertEqual(out.getvalue(), lh.constraints(_real("requirements-lint.txt")))

    def test_an_unknown_command_is_a_usage_error(self) -> None:
        err = io.StringIO()
        with redirect_stderr(err):
            self.assertEqual(lh.main(["upgrade"]), 2)
        self.assertIn("lint_hashes.py update", err.getvalue())


if __name__ == "__main__":
    unittest.main()
