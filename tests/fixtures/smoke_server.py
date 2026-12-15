"""Minimal FastMCP smoke target — a self-contained fixture for the auditor's own
pipeline tests (Iteration 0 / review finding U-B).

The real target (``zurich-opendata-mcp``) is an external repo, so the two code
paths that only make sense against a live server — the schema-drift gate
(``schemas/generate_schemas.py``) and the promptfoo provider
(``promptfoo/providers/call_tool.py``) — can normally not be exercised from this
repo at all. This tiny server closes that gap without any network:

  * ``health`` and ``record_count`` declare return type hints, so FastMCP derives
    an output schema for each — the drift detector then has something to check.
  * ``echo`` declares none, so it has no output schema: the tool lists
    ``output_schema`` as None. The drift detector must pin nothing for it, and
    must not ask fastmcp 4's deprecated ``outputSchema`` alias instead. Its
    result has no structured part either, so the provider returns its text.
  * ``record_count`` performs a single ``httpx`` GET, so the provider's fixture
    replay (``httpx.AsyncClient.request`` mocked against ``tests/smoke_fixtures/``)
    is driven exactly as it is for the real tools.
  * ``smoke://info`` exercises the resource read path.
  * ``list_page_size=2`` makes ``tools/list`` come in two pages for three tools,
    the way a larger real server pages. Whoever counts or reads the tools of
    this server over the wire has to follow ``nextCursor``: a reader that stops
    at the first page sees two tools, not three.

Import path follows the ``MCP_SERVER_IMPORT`` convention: ``smoke_server:mcp``.

WHICH "FASTMCP" THIS IS — deliberately (b), and deliberately left that way
----------------------------------------------------------------------------
Two different projects carry the name:

  (a) ``mcp`` — the official SDK. Its server class is
      ``mcp.server.mcpserver.MCPServer``, RENAMED from ``mcp.server.fastmcp.FastMCP``
      in the 2.0 break (the old module was removed with no shim).
  (b) ``fastmcp`` — a SEPARATE PyPI project on its own major line. That is what
      the import below is. ``from fastmcp import FastMCP`` is still correct here
      and must NOT be rewritten to ``MCPServer``.

Whether the two share an environment depends on fastmcp's major line, not on
the name. From PyPI's metadata, on 14 December 2026: every fastmcp 3.x release
requires ``mcp<2``; every 4.x release, from 4.0.0, requires ``mcp>=2,<3``. The
test lock (``requirements-test.txt``) holds a fastmcp 4.x with an mcp 2.x, so
here the two do share one, and the SDK's client imports beside this server.
``tests/test_sdk_dispatch.py`` holds that sentence to the lock.

This fixture exercises the (b) branch of the tooling's in-memory client
dispatch all the same. The dispatch goes by the server object's own module
(``fastmcp.server.server`` here), not by what is importable, so this server gets
``fastmcp.Client`` with the SDK installed next to it. The (b) branch is a real
one: the portfolio contains servers on both. This fixture does NOT stand in for
a server built on ``MCPServer``. No fixture of this suite is, so nothing here
drives the (a) path end to end, and a green run is not evidence that it works.
See ``schemas/generate_schemas.py``'s ``in_memory_client`` for the dispatch, and
the target repos' own ``pyproject.toml`` for which side any given server is on.
"""

from __future__ import annotations

import httpx
from fastmcp import FastMCP  # (b) — the standalone package, NOT the renamed SDK class

mcp = FastMCP("smoke", list_page_size=2)

# Deliberately unroutable — every call in the tests goes through the provider's
# httpx mock, never the real network.
UPSTREAM = "https://smoke.invalid/api/records"
HTTP_TIMEOUT = 5.0

# mypy.ini skips FastMCP (`follow_imports = skip`), so to mypy its decorators
# are untyped. The four `untyped-decorator` ignores below are that, and nothing
# else: were FastMCP ever followed, `warn_unused_ignores` would name each one as
# stale. The `no-untyped-def` on `echo` is that tool's point.


@mcp.tool  # type: ignore[untyped-decorator]
async def health() -> dict[str, str]:
    """Liveness probe — no network, always the same shape."""
    return {"status": "ok"}


@mcp.tool  # type: ignore[untyped-decorator]
async def record_count() -> dict[str, int]:
    """Count records from the (mocked) upstream — drives the fixture-replay path."""
    async with httpx.AsyncClient(timeout=HTTP_TIMEOUT) as client:
        resp = await client.get(UPSTREAM)
        resp.raise_for_status()
        payload = resp.json()
    return {"count": len(payload.get("result", []))}


@mcp.tool  # type: ignore[untyped-decorator]
async def echo(text: str):  # type: ignore[no-untyped-def]
    """No return type on purpose — the tool without an output schema."""
    return text


@mcp.resource("smoke://info")  # type: ignore[untyped-decorator]
def info() -> str:
    """A static JSON resource body for the read_resource path."""
    return '{"name": "smoke", "kind": "fixture"}'
