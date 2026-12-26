"""Keep the connector's offline contract in unittest discovery."""

from __future__ import annotations

import shutil
import subprocess
import unittest
from pathlib import Path


class NotionCockpitTests(unittest.TestCase):
    def test_connector_contract(self) -> None:
        node = shutil.which("node")
        if not node:
            self.skipTest("Node.js not installed")
        root = Path(__file__).resolve().parents[1]
        result = subprocess.run(
            [
                node,
                "--test",
                "relay/notion-cockpit.test.js",
                "relay/notion-licenses.test.js",
            ],
            cwd=root,
            capture_output=True,
            encoding="utf-8",
            errors="replace",
            timeout=60,
        )
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
