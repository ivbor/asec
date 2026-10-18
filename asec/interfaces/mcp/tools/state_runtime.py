from __future__ import annotations

from collections.abc import Mapping

from asec.application import AsecApplication
from asec.interfaces.json_rpc import JsonRpcInvalidParams
from asec.interfaces.mcp.types import McpToolSpec
from asec.interfaces.mcp.utils import (
    lock_dict,
    mapping,
    object_schema,
    optional_int,
    optional_str,
    required_str,
    string_list,
)
from asec.ports import LockHandle, ToolExecutionRequest
from asec.ports.contracts import JsonObject, JsonValue


def state_artifact_bundle_tools(
    app: AsecApplication,
    *,
    allow_generic_mutation_tools: bool,
    generic_state_collections: frozenset[str],
) -> dict[str, McpToolSpec]:
    tools = {
        "asec.state.fetch_one": McpToolSpec(
            name="asec.state.fetch_one",
            description="Fetch one ASEC state record from a collection by id.",
            input_schema=object_schema({"collection": "string", "key": "string"}, required=["collection", "key"]),
            handler=lambda args: {
                "record": app.fetch_state(_generic_state_collection(args, generic_state_collections), required_str(args, "key"))
            },
        ),
        "asec.state.fetch_many": McpToolSpec(
            name="asec.state.fetch_many",
            description="Fetch ASEC state records from a collection with optional equality filters.",
            input_schema=object_schema({"collection": "string", "filters": "object"}, required=["collection"]),
            handler=lambda args: {
                "records": app.ports.state.fetch_many(
                    _generic_state_collection(args, generic_state_collections),
                    filters=mapping(args.get("filters")),
                )
            },
        ),
        "asec.artifact.read": McpToolSpec(
            name="asec.artifact.read",
            description="Read an ASEC artifact by id.",
            input_schema=object_schema({"artifact_id": "string"}, required=["artifact_id"]),
            handler=lambda args: {
                "content": app.read_artifact(required_str(args, "artifact_id")).decode("utf-8", errors="replace")
            },
        ),
        "asec.bundle.export": McpToolSpec(
            name="asec.bundle.export",
            description="Export a validateable portable ASEC project-state bundle.",
            input_schema=object_schema({"project_id": "string", "collections": "array"}, required=["project_id"]),
            handler=lambda args: _export_bundle(app, args),
        ),
        "asec.bundle.validate_import": McpToolSpec(
            name="asec.bundle.validate_import",
            description="Validate a portable ASEC bundle without restoring state.",
            input_schema=object_schema({"content": "string"}, required=["content"]),
            handler=lambda args: _validate_bundle_import(app, args),
        ),
    }
    if allow_generic_mutation_tools:
        tools["asec.state.put"] = McpToolSpec(
            name="asec.state.put",
            description="Insert or update one ASEC state record by id through the configured state port.",
            input_schema=object_schema(
                {"collection": "string", "key": "string", "value": "object"},
                required=["collection", "key", "value"],
            ),
            handler=lambda args: _put_state(
                app,
                args,
                generic_state_collections=generic_state_collections,
            ),
        )
        tools["asec.artifact.write"] = McpToolSpec(
            name="asec.artifact.write",
            description="Write an ASEC artifact through the configured artifact port.",
            input_schema=object_schema({"kind": "string", "content": "string", "metadata": "object"}, required=["kind", "content"]),
            handler=lambda args: {
                "artifact_id": app.write_artifact(
                    kind=required_str(args, "kind"),
                    content=required_str(args, "content").encode("utf-8"),
                    metadata=mapping(args.get("metadata")),
                )
            },
        )
    return tools


def runtime_operation_tools(app: AsecApplication) -> dict[str, McpToolSpec]:
    return {
        "asec.workspace.open": McpToolSpec(
            name="asec.workspace.open",
            description="Open the configured workspace for a project and optional task.",
            input_schema=object_schema({"project_id": "string", "task_id": "string", "writable": "boolean"}, required=["project_id"]),
            handler=lambda args: _workspace_payload(app, args),
        ),
        "asec.lock.try_acquire": McpToolSpec(
            name="asec.lock.try_acquire",
            description="Try to acquire a non-blocking ASEC lock.",
            input_schema=object_schema({"name": "string", "owner": "string", "ttl_seconds": "integer"}, required=["name", "owner"]),
            handler=lambda args: _lock_payload(app, args),
        ),
        "asec.lock.release": McpToolSpec(
            name="asec.lock.release",
            description="Release an ASEC lock from a previously returned lock handle.",
            input_schema=object_schema({"name": "string", "token": "string"}, required=["name", "token"]),
            handler=lambda args: _release_lock(app, args),
        ),
        "asec.tool.execute_existing_request": McpToolSpec(
            name="asec.tool.execute_existing_request",
            description="Execute an already-created and policy-validated ASEC tool request.",
            input_schema=object_schema({"request_id": "string", "timeout_seconds": "integer"}, required=["request_id"]),
            handler=lambda args: _execute_tool_request(app, args),
        ),
    }


def _generic_state_collection(args: Mapping[str, JsonValue], allowed_collections: frozenset[str]) -> str:
    collection = required_str(args, "collection")
    if collection not in allowed_collections:
        raise JsonRpcInvalidParams(f"generic MCP state access is not allowed for collection: {collection}")
    return collection


def _put_state(
    app: AsecApplication,
    args: Mapping[str, JsonValue],
    *,
    generic_state_collections: frozenset[str],
) -> JsonObject:
    app.put_state(_generic_state_collection(args, generic_state_collections), required_str(args, "key"), mapping(args.get("value")))
    return {"ok": True}


def _workspace_payload(app: AsecApplication, args: Mapping[str, JsonValue]) -> JsonObject:
    handle = app.open_workspace(
        required_str(args, "project_id"),
        task_id=optional_str(args, "task_id"),
        writable=bool(args.get("writable", False)),
    )
    return {"root": str(handle.root), "metadata": handle.metadata}


def _lock_payload(app: AsecApplication, args: Mapping[str, JsonValue]) -> JsonObject:
    handle = app.try_acquire_lock(
        required_str(args, "name"),
        owner=required_str(args, "owner"),
        ttl_seconds=optional_int(args, "ttl_seconds"),
    )
    return {"acquired": handle is not None, "handle": lock_dict(handle) if handle is not None else None}


def _release_lock(app: AsecApplication, args: Mapping[str, JsonValue]) -> JsonObject:
    app.release_lock(LockHandle(name=required_str(args, "name"), token=required_str(args, "token")))
    return {"ok": True}


async def _execute_tool_request(app: AsecApplication, args: Mapping[str, JsonValue]) -> JsonObject:
    request = ToolExecutionRequest(tool_name="run_existing_request", arguments=dict(args))
    result = await app.execute_tool(request)
    return {
        "exit_code": result.exit_code,
        "stdout": result.stdout,
        "stderr": result.stderr,
        "error_class": result.error_class,
        "metadata": result.metadata,
    }


def _export_bundle(app: AsecApplication, args: Mapping[str, JsonValue]) -> JsonObject:
    content = app.export_bundle(
        project_id=required_str(args, "project_id"),
        collections=tuple(string_list(args.get("collections"))),
    )
    return {"content": content.decode("utf-8")}


def _validate_bundle_import(app: AsecApplication, args: Mapping[str, JsonValue]) -> JsonObject:
    return app.import_bundle(required_str(args, "content").encode("utf-8"), mode="validate")
