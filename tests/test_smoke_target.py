#!/usr/bin/env python3
"""End-to-end smoke test of the two target-only code paths against a local FastMCP
fixture (review finding U-B).

``schemas/generate_schemas.py`` (the drift detector) and
``promptfoo/providers/call_tool.py`` (the promptfoo provider) normally only run in
the external target repo. Here they are driven against ``tests/fixtures/
smoke_server.py`` so the auditor's own pipeline is verifiable locally, green.

This test needs ``fastmcp``. The rest of the suite is stdlib-only, so it SKIPS
cleanly when fastmcp is absent. To run it, provide fastmcp, e.g.:

    uv run --with fastmcp python -m unittest tests.test_smoke_target
"""

from __future__ import annotations

import asyncio
import importlib.metadata
import inspect
import json
import os
import re
import sys
import unittest
from pathlib import Path
from typing import Any

REPO = Path(__file__).resolve().parents[1]
FIXTURES = Path(__file__).resolve().parent / "fixtures"
SMOKE_FIXTURES = Path(__file__).resolve().parent / "smoke_fixtures"

try:
    import fastmcp  # noqa: F401

    _HAVE_FASTMCP = True
except Exception:  # pragma: no cover - environment dependent
    _HAVE_FASTMCP = False


@unittest.skipUnless(
    _HAVE_FASTMCP, "fastmcp not installed (uv run --with fastmcp to enable)"
)
class SmokeTargetTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        # Point the scripts at the smoke server + its fixtures BEFORE importing
        # them (both read MCP_SERVER_IMPORT / MCP_FIXTURES_DIR at import time).
        os.environ["MCP_SERVER_IMPORT"] = "smoke_server:mcp"
        os.environ["MCP_FIXTURES_DIR"] = str(SMOKE_FIXTURES)
        for p in (FIXTURES, REPO / "schemas", REPO / "promptfoo" / "providers"):
            sys.path.insert(0, str(p))

    def test_schema_gate_derives_output_schemas(self) -> None:
        import generate_schemas as gs

        schemas = asyncio.run(gs._collect())
        # Every tool with a return type hint gets an output schema — the drift
        # detector has something to pin.
        self.assertIn("health", schemas)
        self.assertIn("record_count", schemas)
        self.assertIsInstance(schemas["health"], dict)
        # A tool without one gets nothing pinned: no empty schema, and no None
        # that would be written out as `null`.
        self.assertNotIn("echo", schemas)

    def test_provider_replays_fixture_and_returns_is_json(self) -> None:
        import call_tool as ct

        out = ct.call_api(
            "",
            {},
            {
                "vars": {
                    "tool": "record_count",
                    "fixture": "records",
                    "args": "{}",
                }
            },
        )
        self.assertIn("output", out, msg=out)
        parsed = json.loads(out["output"])  # is-json would pass
        self.assertEqual(parsed["count"], 3)  # records.json has 3 entries

    def test_provider_reads_resource(self) -> None:
        import call_tool as ct

        out = ct.call_api("", {}, {"vars": {"resource": "smoke://info"}})
        self.assertIn("output", out, msg=out)
        self.assertEqual(json.loads(out["output"])["name"], "smoke")

    # --- what the determ/graded profiles now lean on -----------------------
    # Each of these closes a way the profiles passed without measuring: a test
    # whose arguments never reached the tool, a "not forwarded" read off the
    # output, one fixture answering two different requests, and a determinism
    # check that looked at one listing.

    def test_upstream_requests_are_recorded_for_the_assertions(self) -> None:
        import call_tool as ct

        out = ct.call_api(
            "", {}, {"vars": {"tool": "record_count", "fixture": "records"}}
        )
        reqs = out["metadata"]["requests"]
        self.assertEqual(len(reqs), 1, msg=reqs)
        self.assertEqual(reqs[0]["method"], "GET")
        self.assertEqual(reqs[0]["url"], "https://smoke.invalid/api/records")

    def test_a_tool_that_makes_no_request_records_none(self) -> None:
        """An empty list is a measurement; a missing one would not be."""
        import call_tool as ct

        out = ct.call_api("", {}, {"vars": {"tool": "health"}})
        self.assertEqual(out["metadata"]["requests"], [], msg=out)

    def test_a_tool_without_structured_output_answers_with_its_text(self) -> None:
        """The provider promises JSON for a tool that returns structured data
        and the text for one that does not. `echo` declares no return type, so
        its result has no structured part: the output is the bare text, not a
        JSON string of it."""
        import call_tool as ct

        out = ct.call_api(
            "", {}, {"vars": {"tool": "echo", "args": '{"text": "grüezi"}'}}
        )
        self.assertEqual(out.get("output"), "grüezi", msg=out)
        self.assertEqual(out["metadata"]["requests"], [], msg=out)

    def test_arguments_the_tool_does_not_declare_are_refused(self) -> None:
        """The state both profiles were in: flat arguments for a `params` tool.
        It has to be a provider ERROR — no assertion can turn that into a pass."""
        import call_tool as ct

        out = ct.call_api(
            "",
            {},
            {"vars": {"tool": "record_count", "args": '{"sql": "DELETE FROM x"}'}},
        )
        self.assertNotIn("output", out, msg=out)
        self.assertIn("do not match its input schema", out["error"])
        self.assertIn("'sql'", out["error"])
        # The wrapper the SDK puts around it is gone; the cause is what is shown.
        self.assertNotIn("TaskGroup", out["error"])

    def test_a_tool_the_server_does_not_offer_is_an_error(self) -> None:
        import call_tool as ct

        out = ct.call_api("", {}, {"vars": {"tool": "no_such_tool"}})
        self.assertIn("offers no tool 'no_such_tool'", out["error"])

    def test_a_route_answers_the_request_it_matches(self) -> None:
        import tempfile

        import call_tool as ct

        with tempfile.TemporaryDirectory() as d:
            (Path(d) / "routed.json").write_text(
                json.dumps(
                    {
                        "_routes": [
                            {"match": "smoke.invalid", "payload": {"result": [1, 2]}}
                        ],
                        "result": ["only", "the", "default", "has", "five"],
                    }
                ),
                encoding="utf-8",
            )
            old = os.environ["MCP_FIXTURES_DIR"]
            os.environ["MCP_FIXTURES_DIR"] = d
            try:
                out = ct.call_api(
                    "", {}, {"vars": {"tool": "record_count", "fixture": "routed"}}
                )
            finally:
                os.environ["MCP_FIXTURES_DIR"] = old
        self.assertEqual(json.loads(out["output"])["count"], 2, msg=out)

    def test_list_is_asked_twice_and_compared(self) -> None:
        import call_tool as ct

        out = ct.call_api("", {}, {"vars": {"list": "tools"}})
        listing = json.loads(out["output"])
        self.assertIs(listing["repeat_identical"], True)
        self.assertEqual(sorted(listing["names"]), ["echo", "health", "record_count"])

    def test_neither_script_reads_the_deprecated_schema_alias(self) -> None:
        """fastmcp 4 puts `inputSchema` and `outputSchema` back onto the SDK's
        Tool class as properties that warn. The warning comes once per process,
        so an earlier read anywhere in the suite would hide a later one; the
        reads are counted here instead, on the real objects the client returns."""
        import call_tool as ct
        import generate_schemas as gs

        async def the_listed_tools() -> list[Any]:
            async with gs.in_memory_client(gs._load_server()) as client:  # type: ignore[attr-defined]
                return gs._tools_of(await client.list_tools())

        tools = asyncio.run(the_listed_tools())
        # `echo` declares no return type, so its `output_schema` is None — the
        # read where asking the alias as well would still draw the warning.
        # Without such a tool the gate's None branch would not run here.
        self.assertIn(None, [gs.output_schema_of(t) for t in tools])
        tool_class = type(tools[0])
        installed = importlib.metadata.version("fastmcp")
        pinned = re.search(
            r"^fastmcp==(\S+)",
            (REPO / "requirements-test.txt").read_text(encoding="utf-8"),
            re.MULTILINE,
        )
        assert pinned is not None, "requirements-test.txt pins no fastmcp"
        reads: list[str] = []
        shims: dict[str, property] = {}
        for alias in ("inputSchema", "outputSchema"):
            shim = inspect.getattr_static(tool_class, alias, None)
            if not isinstance(shim, property):
                # No alias, nothing to count. A fastmcp 3.x installed by hand
                # is like that: on `mcp` 1.x the camelCase names are the real
                # fields. On the locked fastmcp, which CI installs, a green
                # without the alias would mean nothing — so there it fails.
                if installed == pinned.group(1):
                    self.fail(
                        f"the locked fastmcp {installed} puts no {alias} alias on "
                        f"{tool_class.__module__}.{tool_class.__name__}; this "
                        "test counts reads of it and has nothing left to count"
                    )
                self.skipTest(
                    f"fastmcp {installed} puts no {alias} alias on the Tool class; "
                    f"the locked {pinned.group(1)} does"
                )
            assert shim.fget is not None
            shims[alias] = shim
        # Swapped only once both are known to be there, so a skip or a failure
        # above cannot leave one of them swapped for the rest of the run.
        for alias, shim in shims.items():

            def counted(obj: object, alias: str = alias, read: Any = shim.fget) -> Any:
                reads.append(alias)
                return read(obj)

            setattr(tool_class, alias, property(counted))
        try:
            schemas = asyncio.run(gs._collect())
            outs = [
                ct.call_api("", {}, {"vars": calls})
                for calls in (
                    {"tool": "record_count", "fixture": "records"},
                    {"tool": "echo", "args": '{"text": "hi"}'},
                )
            ]
        finally:
            for alias, shim in shims.items():
                setattr(tool_class, alias, shim)
        # Both scripts did their work — the schemas and the argument checks
        # came from the current names — and neither touched the alias.
        self.assertIn("record_count", schemas)
        self.assertNotIn("echo", schemas)
        for out in outs:
            self.assertIn("output", out, msg=out)
        self.assertEqual(reads, [])


if __name__ == "__main__":
    unittest.main()
