#!/usr/bin/env python3
"""Tests for scripts/make_mutants.py — the mutant pool D3 measures against."""

from __future__ import annotations

import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import make_mutants as mm  # noqa: E402


def mutated(source: str) -> list[str]:
    """Every mutant of `source`, as full text."""
    raw = source.encode()
    return [(raw[:lo] + new + raw[hi:]).decode() for lo, hi, new in mm.edits(raw)]


class EditsTest(unittest.TestCase):
    def test_each_operator_is_flipped_in_place(self) -> None:
        for old, new in (
            ("a == b", "a != b"),
            ("a != b", "a == b"),
            ("a < b", "a >= b"),
            ("a >= b", "a < b"),
            ("a > b", "a <= b"),
            ("a <= b", "a > b"),
            ("a in b", "a not in b"),
            ("a not in b", "a in b"),
            ("a is b", "a is not b"),
            ("a is not b", "a is b"),
            ("a and b", "a or b"),
            ("a or b", "a and b"),
            ("not a", "a"),
        ):
            with self.subTest(old):
                self.assertEqual(
                    mutated(f"def f(a, b):\n    return {old}\n"),
                    [f"def f(a, b):\n    return {new}\n"],
                )

    def test_offsets_are_bytes_not_characters(self) -> None:
        # ast counts UTF-8 bytes; the target's source is full of umlauts.
        self.assertEqual(
            mutated('def f(a):\n    return "Zürich – Käse" == a\n'),
            ['def f(a):\n    return "Zürich – Käse" != a\n'],
        )

    def test_module_level_and_while_are_left_alone(self) -> None:
        self.assertEqual(mutated("X = 1 == 2\n"), [])
        self.assertEqual(
            mutated("def f(a):\n    while a < 3:\n        a += a == 1\n"), []
        )


class PoolTest(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name) / "target"
        (self.root / "src").mkdir(parents=True)
        many = "".join(f"def f{i}(a):\n    return a == {i}\n\n\n" for i in range(9))
        (self.root / "src/a.py").write_text(many)
        (self.root / "src/b.py").write_text("def g(a):\n    return a < 1\n")
        subprocess.run(["git", "init", "-q", str(self.root)], check=True)

    def test_every_patch_applies(self) -> None:
        pool = mm.generate(self.root, "src", 99)
        self.assertEqual(len(pool), 10)
        for diff in pool.values():
            subprocess.run(
                ["git", "-C", str(self.root), "apply", "--check", "-"],
                input=diff,
                text=True,
                check=True,
            )

    def test_the_pool_is_deterministic_and_spread_over_files(self) -> None:
        pool = mm.generate(self.root, "src", 2)
        self.assertEqual(pool, mm.generate(self.root, "src", 2))
        self.assertEqual(
            sorted(d.splitlines()[0] for d in pool.values()),
            ["--- a/src/a.py", "--- a/src/b.py"],
        )

    def test_a_smaller_pool_replaces_the_old_one(self) -> None:
        out = self.root / "pool"
        for limit in ("5", "2"):
            argv = ["--target-dir", str(self.root), "--out", str(out), "--max", limit]
            self.assertEqual(mm.main(argv), 0)
            self.assertEqual(len(list(out.glob("*.patch"))), int(limit))

    def test_nothing_to_mutate_fails(self) -> None:
        argv = ["--target-dir", str(self.root), "--src", "none", "--out", "x"]
        self.assertEqual(mm.main(argv), 1)


if __name__ == "__main__":
    unittest.main()
