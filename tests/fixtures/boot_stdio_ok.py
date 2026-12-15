#!/usr/bin/env python3
"""A healthy stdio MCP server — stdlib only, no fastmcp.

Speaks just enough newline-delimited JSON-RPC for the transport boot gate:
``initialize``, the ``notifications/initialized`` notification, and ``tools/list``.

Two deliberate properties, both there to make the stdin trap testable:

  * it EXITS with code 3 the moment stdin reaches EOF. A probe that closes stdin
    after writing its request kills this server before the answer is out, and
    then measures a failure that does not exist;
  * ``tools/list`` sleeps ``BOOT_FIXTURE_LATENCY`` seconds first, standing in for
    the network-bound work a real server does there. Without a delay the trap
    could pass by luck.

``BOOT_FIXTURE_PAGES`` makes ``tools/list`` page, one tool per page:

  ``ok``     a cursor per page until the last, as fastmcp's ``list_page_size`` does;
  ``loop``   every page hands back the same cursor, so the listing never ends;
  ``error``  the first page names a cursor, and asking for it is an error.

Unset, the whole list comes in one answer.
"""

from __future__ import annotations

import json
import os
import sys
import time
from typing import Any

LATENCY = float(os.environ.get("BOOT_FIXTURE_LATENCY", "0.4"))
PAGES = os.environ.get("BOOT_FIXTURE_PAGES", "")

TOOLS = [
    {"name": "health", "description": "liveness", "inputSchema": {"type": "object"}},
    {"name": "record_count", "description": "count", "inputSchema": {"type": "object"}},
]


def reply(ident: object, result: dict[str, Any]) -> None:
    sys.stdout.write(
        json.dumps({"jsonrpc": "2.0", "id": ident, "result": result}) + "\n"
    )
    sys.stdout.flush()


def tools_page(params: dict[str, Any]) -> dict[str, Any]:
    """One `tools/list` answer: a result, or an error under the key "error"."""
    cursor = params.get("cursor")
    if not PAGES:
        return {"result": {"tools": TOOLS}}
    if cursor is None:
        start = 0
    elif PAGES == "error":
        return {"error": {"code": -32602, "message": f"unknown cursor {cursor!r}"}}
    elif PAGES == "loop":
        start = 1
    else:
        start = int(cursor)
    result: dict[str, Any] = {"tools": TOOLS[start : start + 1]}
    if PAGES == "loop":
        result["nextCursor"] = "again"
    elif start + 1 < len(TOOLS):
        result["nextCursor"] = str(start + 1)
    return {"result": result}


def main() -> int:
    while True:
        line = sys.stdin.readline()
        if line == "":
            # stdin closed: the client is gone (or closed it too early). A real
            # server shuts down here too — that is exactly the trap.
            return 3
        line = line.strip()
        if not line:
            continue
        try:
            msg = json.loads(line)
        except json.JSONDecodeError:
            continue

        method = msg.get("method")
        if method == "initialize":
            reply(
                msg.get("id"),
                {
                    "protocolVersion": "2025-06-18",
                    "capabilities": {"tools": {}},
                    "serverInfo": {"name": "boot-fixture", "version": "1"},
                },
            )
        elif method == "tools/list":
            time.sleep(LATENCY)  # stand-in for the network-bound work
            page = tools_page(msg.get("params") or {})
            sys.stdout.write(
                json.dumps({"jsonrpc": "2.0", "id": msg.get("id"), **page}) + "\n"
            )
            sys.stdout.flush()
        elif method and method.startswith("notifications/"):
            continue
        elif "id" in msg:
            sys.stdout.write(
                json.dumps(
                    {
                        "jsonrpc": "2.0",
                        "id": msg["id"],
                        "error": {
                            "code": -32601,
                            "message": f"unknown method {method}",
                        },
                    }
                )
                + "\n"
            )
            sys.stdout.flush()


if __name__ == "__main__":
    raise SystemExit(main())
