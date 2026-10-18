from __future__ import annotations

from typing import TextIO
import json

from .server import AsecMcpServer


async def serve_stdio_async(server: AsecMcpServer, *, stdin: TextIO, stdout: TextIO) -> None:
    """Serve MCP JSON-RPC messages over newline-delimited stdio.

    This keeps the transport dependency-free while preserving the MCP message
    shape. Blank lines are ignored; malformed JSON receives a JSON-RPC parse
    error and the loop continues.
    """

    for line in stdin:
        raw = line.strip()
        if not raw:
            continue
        try:
            request = json.loads(raw)
        except json.JSONDecodeError as exc:
            response = {
                "jsonrpc": "2.0",
                "id": None,
                "error": {"code": -32700, "message": f"parse error: {exc.msg}"},
            }
        else:
            if not isinstance(request, dict):
                response = {
                    "jsonrpc": "2.0",
                    "id": None,
                    "error": {"code": -32600, "message": "invalid request"},
                }
            else:
                response = await server.handle_json_rpc(request)
        stdout.write(json.dumps(response, sort_keys=True) + "\n")
        stdout.flush()

