from __future__ import annotations

import inspect
from collections.abc import Mapping
from typing import Any

from asec.application import AsecApplication
from asec.interfaces.json_rpc import JsonRpcClientError, JsonRpcMethodNotFound, JsonRpcNotFound, json_rpc_error
from asec.ports.contracts import JsonObject, JsonValue
from asec.interfaces.mcp.resources import default_resources
from asec.interfaces.mcp.types import McpToolSpec
from asec.interfaces.mcp.tools.a2a import a2a_tools
from asec.interfaces.mcp.tools.cases import case_tools
from asec.interfaces.mcp.tools.project_task import project_task_tools
from asec.interfaces.mcp.tools.state_runtime import runtime_operation_tools, state_artifact_bundle_tools
from asec.interfaces.mcp.tools.tool_gap import tool_gap_tools
from asec.interfaces.mcp.utils import (
    mapping as _mapping,
    required_str as _required_str,
    tool_error as _tool_error,
    tool_result as _tool_result,
)

DEFAULT_GENERIC_STATE_COLLECTIONS = frozenset(
    {
        "capabilities",
        "worker_runs",
        "workflow_gates",
        "api_run_jobs",
    }
)


class AsecMcpServer:
    """MCP-compatible facade over the importable ASEC application boundary.

    The class intentionally has no SDK dependency. It exposes MCP-shaped tool
    metadata and JSON-RPC handling so a real transport can wrap it later without
    moving ASEC behavior out of AsecApplication.
    """

    def __init__(
        self,
        app: AsecApplication,
        *,
        allow_generic_mutation_tools: bool = False,
        generic_state_collections: tuple[str, ...] = (),
    ):
        self.app = app
        self._generic_state_collections = _generic_state_collection_policy(generic_state_collections)
        self._tools = _default_tools(
            app,
            allow_generic_mutation_tools=allow_generic_mutation_tools,
            generic_state_collections=self._generic_state_collections,
        )
        self._resources = default_resources()

    def list_tools(self) -> JsonObject:
        return {"tools": [tool.as_mcp_tool() for tool in self._tools.values()]}

    async def call_tool(self, name: str, arguments: Mapping[str, JsonValue] | None = None) -> JsonObject:
        tool = self._tools.get(name)
        if tool is None:
            return _tool_error(f"unknown MCP tool: {name}")
        try:
            payload = tool.handler(arguments or {})
            if inspect.isawaitable(payload):
                payload = await payload
        except Exception as exc:
            return _tool_error(str(exc), error_class=type(exc).__name__)
        return _tool_result(payload)

    def list_resources(self) -> JsonObject:
        return {"resources": [resource.as_mcp_resource() for resource in self._resources.values()]}

    def read_resource(self, uri: str) -> JsonObject:
        resource = self._resources.get(uri)
        if resource is None:
            raise JsonRpcNotFound(f"unknown MCP resource: {uri}")
        return {"contents": [resource.as_mcp_content()]}

    async def handle_json_rpc(self, request: Mapping[str, Any]) -> JsonObject:
        request_id = request.get("id")
        method = request.get("method")
        try:
            if method == "initialize":
                result = {
                    "protocolVersion": "2024-11-05",
                    "capabilities": {"tools": {}, "resources": {}},
                    "serverInfo": {"name": "asec", "version": "0.1.0"},
                }
            elif method == "tools/list":
                result = self.list_tools()
            elif method == "tools/call":
                params = request.get("params") if isinstance(request.get("params"), Mapping) else {}
                result = await self.call_tool(str(params.get("name", "")), _mapping(params.get("arguments")))
            elif method == "resources/list":
                result = self.list_resources()
            elif method == "resources/read":
                params = request.get("params") if isinstance(request.get("params"), Mapping) else {}
                result = self.read_resource(_required_str(_mapping(params), "uri"))
            else:
                raise JsonRpcMethodNotFound(f"method not found: {method}")
            return {"jsonrpc": "2.0", "id": request_id, "result": result}
        except JsonRpcClientError as exc:
            return json_rpc_error(request_id, exc)
        except Exception:
            return {"jsonrpc": "2.0", "id": request_id, "error": {"code": -32000, "message": "internal MCP server error"}}


def create_mcp_server(
    app: AsecApplication,
    *,
    allow_generic_mutation_tools: bool = False,
    generic_state_collections: tuple[str, ...] = (),
) -> AsecMcpServer:
    return AsecMcpServer(
        app,
        allow_generic_mutation_tools=allow_generic_mutation_tools,
        generic_state_collections=generic_state_collections,
    )


def _default_tools(
    app: AsecApplication,
    *,
    allow_generic_mutation_tools: bool,
    generic_state_collections: frozenset[str],
) -> dict[str, McpToolSpec]:
    tools: dict[str, McpToolSpec] = {}
    tools.update(
        state_artifact_bundle_tools(
            app,
            allow_generic_mutation_tools=allow_generic_mutation_tools,
            generic_state_collections=generic_state_collections,
        )
    )
    tools.update(runtime_operation_tools(app))
    tools.update(project_task_tools(app))
    tools.update(tool_gap_tools(app))
    tools.update(a2a_tools(app))
    tools.update(case_tools(app))
    return tools


def _generic_state_collection_policy(configured: tuple[str, ...]) -> frozenset[str]:
    extras = {item.strip() for item in configured if item.strip()}
    return frozenset(DEFAULT_GENERIC_STATE_COLLECTIONS | extras)
