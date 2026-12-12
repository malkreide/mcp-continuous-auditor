#!/usr/bin/env python3
"""No test skips because a file of this repository is missing.

The skip gate in `tests.yml` fails the run for a skip whose reason says "not
installed": a missing dependency is CI's to install. Any other skip counts as
a pass. Until B5 of docs/reviews/2026-12-05-ops-005-selbstaudit.md, four
classes skipped when the script they drive was missing, so renaming that
script would have made their tests vanish while CI stayed green.

The line this keeps: a tool missing on the host (bash, git, node) may skip;
a file missing from this repository may not. That is a finding, asserted next
to the tests that use the file.

PARSED, NOT GREPPED, for the reason `TheSuiteStaysStdlibOnly` in
test_audit_pin_drift.py gives: a regex also matches text inside strings. A
condition that names a variable is followed to the variable's assignments in
the same module, one step deep. A file check behind a helper function is not
followed. Nor can the scan tell a file of this repository from a host path
such as /dev/kvm: no skip checks one today, and the first that needs to is a
decision to make here, not a check to route around.
"""

from __future__ import annotations

import ast
import textwrap
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]

# Path.exists/is_file/is_dir and os.path.exists/isfile/isdir.
FILE_CHECKS = frozenset({"exists", "is_file", "is_dir", "isfile", "isdir"})


def _name(func: ast.expr) -> str:
    if isinstance(func, ast.Attribute):
        return func.attr
    if isinstance(func, ast.Name):
        return func.id
    return ""


def _skip_conditions(tree: ast.Module) -> list[ast.expr]:
    """Every expression that decides whether something skips.

    The first argument of `skipIf`/`skipUnless`, and the test of an `if`
    whose body calls `skipTest` or raises `SkipTest`.
    """
    found: list[ast.expr] = []
    for node in ast.walk(tree):
        if (
            isinstance(node, ast.Call)
            and _name(node.func) in {"skipIf", "skipUnless"}
            and node.args
        ):
            found.append(node.args[0])
        elif isinstance(node, ast.If):
            for stmt in node.body:
                call = stmt.value if isinstance(stmt, ast.Expr) else None
                exc = stmt.exc if isinstance(stmt, ast.Raise) else None
                if isinstance(call, ast.Call) and _name(call.func) == "skipTest":
                    found.append(node.test)
                    break
                if exc is not None and "SkipTest" in ast.unparse(exc):
                    found.append(node.test)
                    break
    return found


def _assignments(tree: ast.Module) -> dict[str, list[ast.expr]]:
    values: dict[str, list[ast.expr]] = {}
    for node in ast.walk(tree):
        if isinstance(node, ast.Assign):
            targets, value = node.targets, node.value
        elif isinstance(node, ast.AnnAssign) and node.value is not None:
            targets, value = [node.target], node.value
        else:
            continue
        for target in targets:
            if isinstance(target, ast.Name):
                values.setdefault(target.id, []).append(value)
    return values


def file_checks_in_skips(source: str) -> list[str]:
    """`line: condition` for each skip that hinges on a file existing."""
    tree = ast.parse(source)
    assigned = _assignments(tree)
    hits = []
    for condition in _skip_conditions(tree):
        reached = [condition]
        for node in ast.walk(condition):
            if isinstance(node, ast.Name):
                reached.extend(assigned.get(node.id, []))
        for expr in reached:
            if any(
                isinstance(n, ast.Call) and _name(n.func) in FILE_CHECKS
                for n in ast.walk(expr)
            ):
                hits.append(f"{condition.lineno}: {ast.unparse(condition)}")
                break
    return hits


class NoSkipHingesOnARepositoryFile(unittest.TestCase):
    def test_no_skip_condition_checks_for_a_file(self) -> None:
        offenders = []
        for path in sorted((REPO / "tests").glob("test_*.py")):
            for hit in file_checks_in_skips(path.read_text(encoding="utf-8")):
                offenders.append(f"{path.name}:{hit}")
        self.assertEqual(
            offenders,
            [],
            "these skips depend on a file existing. A file missing from this "
            "repository is a finding: assert it instead of skipping on it. Only "
            "a tool missing on the host may skip.",
        )

    def test_ANKER_the_scan_sees_the_suite_s_skips(self) -> None:
        """A scan that finds no skips at all passes and proves nothing."""
        count = 0
        for path in (REPO / "tests").glob("test_*.py"):
            tree = ast.parse(path.read_text(encoding="utf-8"))
            count += len(_skip_conditions(tree))
        self.assertGreaterEqual(count, 10, f"only {count} skip conditions found")


class TheScanBites(unittest.TestCase):
    """The shapes it must flag, and one it must leave alone."""

    def flags(self, source: str) -> list[str]:
        return file_checks_in_skips(textwrap.dedent(source))

    def test_the_shape_b5_found(self) -> None:
        hits = self.flags("""
            @unittest.skipUnless(
                CYCLE.exists() and shutil.which("bash"), "cycle script or bash missing"
            )
            class T(unittest.TestCase): ...
        """)
        self.assertEqual(len(hits), 1, hits)

    def test_a_check_stored_in_a_variable_first(self) -> None:
        hits = self.flags("""
            HAVE_HELPER = os.path.isfile(HELPER)

            @unittest.skipIf(not HAVE_HELPER, "helper missing")
            class T(unittest.TestCase): ...
        """)
        self.assertEqual(len(hits), 1, hits)

    def test_skip_test_and_raise_skip_test_inside_an_if(self) -> None:
        hits = self.flags("""
            class T(unittest.TestCase):
                @classmethod
                def setUpClass(cls):
                    if not LOOP.is_file():
                        raise unittest.SkipTest("loop missing")

                def test_x(self):
                    if not (REPO / "x.sh").exists():
                        self.skipTest("x missing")
        """)
        self.assertEqual(len(hits), 2, hits)

    def test_a_missing_tool_is_left_alone(self) -> None:
        hits = self.flags("""
            @unittest.skipUnless(shutil.which("bash"), "bash missing")
            class T(unittest.TestCase): ...

            @unittest.skipIf(yaml is None, "PyYAML not installed")
            class U(unittest.TestCase): ...
        """)
        self.assertEqual(hits, [])


if __name__ == "__main__":
    unittest.main()
