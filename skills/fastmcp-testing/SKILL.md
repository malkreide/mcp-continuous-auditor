---
name: fastmcp-testing
description: Write and run async tests for an MCP server (official `mcp` SDK or the standalone `fastmcp` package) using pytest-asyncio and recorded fixtures (AsyncMock over httpx) instead of live network calls.
requires:
  bins: [uv, pytest]
---

# MCP server testing (in-memory client + recorded fixtures)

> **The name is ambiguous — read this before you rename anything.** Two
> different projects are called FastMCP:
>
> | | package | server class | in-memory client |
> |---|---|---|---|
> | **(a)** the official SDK | `mcp` | `mcp.server.mcpserver.MCPServer` — **renamed** from `mcp.server.fastmcp.FastMCP` in the 2.0 break, which removed the old module with no shim | `mcp.client.client.Client` |
> | **(b)** a separate project | `fastmcp` | `fastmcp.FastMCP` — **not** renamed, still current, on its own major line | `fastmcp.Client` |
>
> Every `fastmcp` brings the SDK with it, and its major decides which: every 3.x
> release requires `mcp<2`, every 4.x release `mcp>=2,<3`, and pip refuses the
> other pairings. Beside fastmcp 4 both imports work, so an import that succeeds
> does not tell you which project a server is built on. Find out which one the
> repo in front of you uses — `pyproject.toml` settles it — before touching an
> import. A blind search-and-replace across the two does damage.
>
> This skill's name is kept for continuity; it covers both.

- Use `pytest-asyncio`; mark async tests with `@pytest.mark.asyncio`.
- NEVER hit live municipal APIs in tests. Intercept outbound `httpx` requests
  with `unittest.mock.AsyncMock` and inject recorded JSON fixtures from
  `tests/fixtures/`.
- Prefer the **in-memory client of whichever SDK the server belongs to** for
  calling tools directly — `mcp.client.client.Client` for (a),
  `fastmcp.Client` for (b). Both take the server object and are used the same
  way; two shapes differ:
  - `list_tools()` returns a `ListToolsResult` in (a) and a plain list in (b) —
    read `getattr(listing, "tools", listing)`.
  - the schemas follow the SDK major, not the project: `input_schema` and
    `output_schema` on `mcp` 2.x (fastmcp 4 runs on it), only `inputSchema`
    and `outputSchema` on `mcp` 1.x (every fastmcp 3.x). fastmcp 4 puts the
    camelCase names back as an alias that warns — read the snake_case name
    first and the camelCase one only when the first is absent, both with a
    default so a pydantic model's `__getattr__` cannot raise.
- A test that depends on the network is a bug — make it deterministic.

## Pattern
1. Record a real response once into `tests/fixtures/<tool>.json`.
2. Mock `httpx` to return it.
3. Assert the tool output validates against the generated schema in `schemas/`.
   A schema mismatch is upstream drift — open an issue, do not silently adapt.
