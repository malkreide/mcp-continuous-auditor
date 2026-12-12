#!/usr/bin/env python3
"""The demo's lockfile locks Ruff at the repository's pin.

`examples/worker-tdd-demo` lists Ruff among its dev dependencies, so its
`uv.lock` carries a Ruff version of its own: a second copy of the number that
`requirements-lint.txt` holds for the whole repository (see
scripts/check_ruff_pin.py on why a second copy is a defect). uv cannot read
the pin from that file, so the copy cannot be removed; this test holds it
instead. A Ruff bump then has to move both, or this goes red and says how.

The demo's mypy and pytest themselves run in the `worker-tdd-demo` job of
`tests.yml`, from this lock (finding B4 of
docs/reviews/2026-12-05-ops-005-selbstaudit.md).
"""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

try:
    import tomllib

    _HAVE_TOMLLIB = True
except ModuleNotFoundError:  # pragma: no cover - Python 3.10
    _HAVE_TOMLLIB = False

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "scripts"))

import check_ruff_pin as crp  # noqa: E402

DEMO = REPO_ROOT / "examples" / "worker-tdd-demo"
LOCK = DEMO / "uv.lock"


def locked_versions(lock_text: str, name: str) -> list[str]:
    """Every version `uv.lock` records for a package (normally exactly one)."""
    packages = tomllib.loads(lock_text).get("package", [])
    return [p.get("version", "") for p in packages if p.get("name") == name]


class TheLockIsCommitted(unittest.TestCase):
    def test_the_demo_has_a_lockfile(self) -> None:
        self.assertTrue(LOCK.is_file(), f"{LOCK.relative_to(REPO_ROOT)} is missing")


@unittest.skipUnless(_HAVE_TOMLLIB, "tomllib requires Python 3.11+")
class TheDemoLocksTheRepositoryRuff(unittest.TestCase):
    def test_the_lock_names_ruff_at_the_pin(self) -> None:
        text = (REPO_ROOT / crp.REQUIREMENTS).read_text(encoding="utf-8")
        pin = crp.requirements_pin(text)
        self.assertIsNotNone(pin, f"{crp.REQUIREMENTS} carries no single pin")
        locked = locked_versions(LOCK.read_text(encoding="utf-8"), "ruff")
        self.assertEqual(
            locked,
            [pin],
            f"{LOCK.relative_to(REPO_ROOT)} locks ruff {locked}, "
            f"{crp.REQUIREMENTS} pins {pin!r}. In {DEMO.relative_to(REPO_ROOT)} "
            f"run: uv lock --upgrade-package ruff=={pin}",
        )

    def test_the_reader_sees_a_different_version(self) -> None:
        """The comparison above can fail: a lock at another version reads as such."""
        lock = (
            'version = 1\nrevision = 3\nrequires-python = ">=3.11"\n\n'
            '[[package]]\nname = "ruff"\nversion = "0.17.7"\n\n'
            '[[package]]\nname = "mypy"\nversion = "2.4.1"\n'
        )
        self.assertEqual(locked_versions(lock, "ruff"), ["0.17.7"])
        self.assertEqual(locked_versions(lock, "black"), [])


if __name__ == "__main__":
    unittest.main()
