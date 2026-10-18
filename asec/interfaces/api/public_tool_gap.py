from __future__ import annotations

from typing import Any
import json

from asec.application import AsecApplication, runtime_ports_from_context
from asec.interfaces.mcp import create_mcp_server
from asec.runtime.app import AppContext
from asec.storage.db import connection_scope

from .types import ApiResponse


async def list_tool_gaps(app: AppContext, query: dict[str, list[str]]) -> ApiResponse:
    return await _call_tool(
        app,
        "asec.tool_gap.list",
        {
            "project_id": _query_one(query, "project_id"),
            "status": _query_one(query, "status"),
        },
    )


async def show_tool_gap(app: AppContext, proposal_artifact_id: str) -> ApiResponse:
    return await _call_tool(app, "asec.tool_gap.show", {"proposal_artifact_id": proposal_artifact_id})


async def propose_tool_gap(app: AppContext, body: dict[str, Any]) -> ApiResponse:
    return await _call_tool(
        app,
        "asec.tool_gap.propose",
        {
            "project_id": body.get("project_id"),
            "task_id": body.get("task_id"),
            "tool_name": body.get("tool_name"),
            "reason": body.get("reason"),
            "capabilities": body.get("capabilities", []),
            "risk_notes": body.get("risk_notes", []),
        },
        success_status=201,
    )


async def approve_tool_gap(app: AppContext, proposal_artifact_id: str, body: dict[str, Any]) -> ApiResponse:
    return await _call_tool(
        app,
        "asec.tool_gap.approve_implementation",
        {
            "proposal_artifact_id": proposal_artifact_id,
            "approved_by": body.get("approved_by") or body.get("actor") or "operator",
            "reason": body.get("reason"),
            "owned_paths": body.get("owned_paths", []),
            "acceptance_criteria": body.get("acceptance_criteria", []),
            "test_expectations": body.get("test_expectations", []),
        },
    )


async def reject_tool_gap(app: AppContext, proposal_artifact_id: str, body: dict[str, Any]) -> ApiResponse:
    return await _call_tool(
        app,
        "asec.tool_gap.reject",
        {
            "proposal_artifact_id": proposal_artifact_id,
            "rejected_by": body.get("rejected_by") or body.get("actor") or "operator",
            "reason": body.get("reason"),
        },
    )


async def mark_tool_gap_implemented(app: AppContext, proposal_artifact_id: str, body: dict[str, Any]) -> ApiResponse:
    return await _call_tool(
        app,
        "asec.tool_gap.mark_implemented",
        {
            "proposal_artifact_id": proposal_artifact_id,
            "implemented_by": body.get("implemented_by") or body.get("actor") or "operator",
            "implementation_task_id": body.get("implementation_task_id"),
            "notes": body.get("notes"),
        },
    )


async def enable_tool_gap(app: AppContext, proposal_artifact_id: str, body: dict[str, Any]) -> ApiResponse:
    return await _call_tool(
        app,
        "asec.tool_gap.enable",
        {
            "proposal_artifact_id": proposal_artifact_id,
            "enabled_by": body.get("enabled_by") or body.get("actor") or "operator",
            "reason": body.get("reason"),
        },
    )


async def disable_tool_gap(app: AppContext, proposal_artifact_id: str, body: dict[str, Any]) -> ApiResponse:
    return await _call_tool(
        app,
        "asec.tool_gap.disable",
        {
            "proposal_artifact_id": proposal_artifact_id,
            "disabled_by": body.get("disabled_by") or body.get("actor") or "operator",
            "reason": body.get("reason"),
        },
    )


async def list_custom_tool_capabilities(app: AppContext, query: dict[str, list[str]]) -> ApiResponse:
    return await _call_tool(
        app,
        "asec.tool_gap.registry.list",
        {
            "project_id": _query_one(query, "project_id"),
            "tool_name": _query_one(query, "tool_name"),
            "lifecycle_status": _query_one(query, "lifecycle_status"),
        },
    )


async def show_custom_tool_capability(app: AppContext, registry_id: str) -> ApiResponse:
    return await _call_tool(app, "asec.tool_gap.registry.show", {"registry_id": registry_id})


async def update_custom_tool_capability(app: AppContext, registry_id: str, body: dict[str, Any]) -> ApiResponse:
    return await _call_tool(
        app,
        "asec.tool_gap.registry.update",
        {
            "registry_id": registry_id,
            "updated_by": body.get("updated_by") or body.get("actor") or "operator",
            "entry_point": body.get("entry_point"),
            "input_schema_ref": body.get("input_schema_ref"),
            "output_schema_ref": body.get("output_schema_ref"),
            "implementation_version": body.get("implementation_version"),
            "compatibility": body.get("compatibility", {}),
            "disable_reason": body.get("disable_reason"),
        },
    )


async def _call_tool(
    app: AppContext,
    tool_name: str,
    arguments: dict[str, Any],
    *,
    success_status: int = 200,
) -> ApiResponse:
    with connection_scope(app.config) as conn:
        ports = runtime_ports_from_context(app, conn, actor=str(arguments.get("actor") or "api"))
        server = create_mcp_server(AsecApplication(ports))
        result = await server.call_tool(tool_name, {key: value for key, value in arguments.items() if value is not None})
    payload = json.loads(result["content"][0]["text"])
    if result.get("isError"):
        return ApiResponse(400, payload)
    return ApiResponse(success_status, payload)


def _query_one(query: dict[str, list[str]], name: str) -> str | None:
    values = query.get(name) or []
    return values[0] if values else None
