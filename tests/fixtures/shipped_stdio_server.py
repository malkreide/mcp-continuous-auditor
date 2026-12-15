#!/usr/bin/env python3
"""A stdio MCP server standing in for an INSTALLED entrypoint — stdlib only.

Behaviours via ``SHIPPED_FIXTURE_MODE``:

  ``ok``       lists two tools and answers ``tools/call`` with content.
  ``empty``    answers the call with an EMPTY content list — the incident's
               actual shape: the tool works, responds, and returns nothing.
  ``error``    answers with ``isError``.
  ``rpcerror`` answers with a JSON-RPC error object.
  ``needsargs`` every tool declares a required parameter, so there is nothing
               the probe may call blind.

``SHIPPED_FIXTURE_PAGES`` makes ``tools/list`` page, one tool per page, over
``search``, ``health`` and ``record_count`` in that order. The tool that needs
arguments comes first, so a reader that stops at the first page finds nothing
it may call blind, and never sees ``record_count``:

  ``ok``       a cursor per page until the last;
  ``error``    the first page names a cursor, and asking for it is an error.

Whatever the mode, the server knows one tool it never lists, ``hidden_count``,
and answers it like the listed ones. A tool it does not know at all gets what
fastmcp 4.2.9, fastmcp 3.4.15 and the SDK's MCPServer all answer: ``isError``
with "Unknown tool: …", not a JSON-RPC error.

Like ``boot_stdio_ok.py`` it exits on stdin EOF and delays the ``tools/call``
answer, so a probe that closes stdin after writing measures a failure that is
not there. That is the trap being made reproducible, not incidental.
"""

from __future__ import annotations

import json
import os
import sys
import time
from typing import Any

MODE = os.environ.get("SHIPPED_FIXTURE_MODE", "ok")
PAGES = os.environ.get("SHIPPED_FIXTURE_PAGES", "")

TOOLS_FREE = [
    {
        "name": "health",
        "description": "liveness",
        "inputSchema": {"type": "object", "properties": {}},
    },
    {
        "name": "record_count",
        "description": "count",
        "inputSchema": {"type": "object", "properties": {}},
    },
]
TOOLS_REQUIRED = [
    {
        "name": "search",
        "description": "search",
        "inputSchema": {
            "type": "object",
            "properties": {"q": {"type": "string"}},
            "required": ["q"],
        },
    },
]


HIDDEN = "hidden_count"
KNOWN = {t["name"] for t in TOOLS_FREE + TOOLS_REQUIRED} | {HIDDEN}


def send(msg: dict[str, Any]) -> None:
    sys.stdout.write(json.dumps(msg) + "\n")
    sys.stdout.flush()


def tools_page(params: dict[str, Any]) -> dict[str, Any]:
    """One `tools/list` answer: a result, or an error under the key "error"."""
    if not PAGES:
        return {
            "result": {"tools": TOOLS_REQUIRED if MODE == "needsargs" else TOOLS_FREE}
        }
    paged = TOOLS_REQUIRED + TOOLS_FREE
    cursor = params.get("cursor")
    if cursor is not None and PAGES == "error":
        return {"error": {"code": -32602, "message": f"unknown cursor {cursor!r}"}}
    start = int(cursor) if cursor is not None else 0
    result: dict[str, Any] = {"tools": paged[start : start + 1]}
    if start + 1 < len(paged):
        result["nextCursor"] = str(start + 1)
    return {"result": result}


def main() -> int:
    for line in sys.stdin:  # EOF on stdin ends the process
        line = line.strip()
        if not line:
            continue
        try:
            msg = json.loads(line)
        except json.JSONDecodeError:
            continue
        method, ident = msg.get("method"), msg.get("id")
        if method == "initialize":
            send(
                {
                    "jsonrpc": "2.0",
                    "id": ident,
                    "result": {
                        "protocolVersion": "2025-06-18",
                        "capabilities": {"tools": {}},
                        "serverInfo": {"name": "shipped-fixture", "version": "1"},
                    },
                }
            )
        elif method == "tools/list":
            send({"jsonrpc": "2.0", "id": ident, **tools_page(msg.get("params") or {})})
        elif method == "tools/call":
            # The delay is the point: a tool call is the most network-bound thing
            # a server does, so this is where closing stdin early hurts most.
            time.sleep(0.4)
            name = (msg.get("params") or {}).get("name")
            if name not in KNOWN:
                send(
                    {
                        "jsonrpc": "2.0",
                        "id": ident,
                        "result": {
                            "isError": True,
                            "content": [
                                {"type": "text", "text": f"Unknown tool: {name!r}"}
                            ],
                        },
                    }
                )
            elif MODE == "rpcerror":
                send(
                    {
                        "jsonrpc": "2.0",
                        "id": ident,
                        "error": {"code": -32602, "message": "bad arguments"},
                    }
                )
            elif MODE == "error":
                send(
                    {
                        "jsonrpc": "2.0",
                        "id": ident,
                        "result": {
                            "isError": True,
                            "content": [{"type": "text", "text": "upstream refused"}],
                        },
                    }
                )
            elif MODE == "empty":
                send({"jsonrpc": "2.0", "id": ident, "result": {"content": []}})
            else:
                send(
                    {
                        "jsonrpc": "2.0",
                        "id": ident,
                        "result": {"content": [{"type": "text", "text": "42 records"}]},
                    }
                )
        elif method and method.startswith("notifications/"):
            continue
        elif ident is not None:
            send(
                {
                    "jsonrpc": "2.0",
                    "id": ident,
                    "error": {"code": -32601, "message": f"unknown {method}"},
                }
            )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
