from __future__ import annotations

from collections.abc import Mapping
import json

from asec.application import AsecApplication
from asec.interfaces.mcp.types import McpToolSpec
from asec.interfaces.mcp.utils import (
    json_mapping,
    json_string_list,
    mapping,
    now_iso,
    object_schema,
    optional_str,
    required_str,
    string_list,
    string_list_or_default,
)
from asec.ports import ApprovalDecision, TaskImplementationSpec
from asec.ports.contracts import JsonObject, JsonValue

TOOL_GAP_COLLECTION = "tool_gap_proposals"
CUSTOM_TOOL_CAPABILITY_COLLECTION = "custom_tool_capabilities"


def tool_gap_tools(app: AsecApplication) -> dict[str, McpToolSpec]:
    return {
        "asec.tool_gap.propose": McpToolSpec(
            name="asec.tool_gap.propose",
            description="Create a structured proposal for a missing ASEC tool that requires operator approval before implementation.",
            input_schema=object_schema(
                {
                    "project_id": "string",
                    "task_id": "string",
                    "tool_name": "string",
                    "reason": "string",
                    "capabilities": "array",
                    "risk_notes": "array",
                },
                required=["project_id", "tool_name", "reason"],
            ),
            handler=lambda args: _propose_tool_gap(app, args),
        ),
        "asec.tool_gap.list": McpToolSpec(
            name="asec.tool_gap.list",
            description="List tool-gap proposals with optional project and status filters.",
            input_schema=object_schema({"project_id": "string", "status": "string"}, required=[]),
            handler=lambda args: _list_tool_gaps(app, args),
        ),
        "asec.tool_gap.show": McpToolSpec(
            name="asec.tool_gap.show",
            description="Show a tool-gap proposal lifecycle record and proposal artifact content.",
            input_schema=object_schema({"proposal_artifact_id": "string"}, required=["proposal_artifact_id"]),
            handler=lambda args: _show_tool_gap(app, args),
        ),
        "asec.tool_gap.approve_implementation": McpToolSpec(
            name="asec.tool_gap.approve_implementation",
            description="Approve a tool-gap proposal and create a normal ASEC implementation task.",
            input_schema=object_schema(
                {
                    "proposal_artifact_id": "string",
                    "approved_by": "string",
                    "reason": "string",
                    "owned_paths": "array",
                    "acceptance_criteria": "array",
                    "test_expectations": "array",
                },
                required=["proposal_artifact_id", "approved_by"],
            ),
            handler=lambda args: _approve_tool_gap_implementation(app, args),
        ),
        "asec.tool_gap.reject": McpToolSpec(
            name="asec.tool_gap.reject",
            description="Reject a tool-gap proposal without creating an implementation task.",
            input_schema=object_schema(
                {
                    "proposal_artifact_id": "string",
                    "rejected_by": "string",
                    "reason": "string",
                },
                required=["proposal_artifact_id", "rejected_by", "reason"],
            ),
            handler=lambda args: _reject_tool_gap(app, args),
        ),
        "asec.tool_gap.mark_implemented": McpToolSpec(
            name="asec.tool_gap.mark_implemented",
            description="Mark an approved tool-gap implementation task as implemented without approving privileged execution.",
            input_schema=object_schema(
                {
                    "proposal_artifact_id": "string",
                    "implemented_by": "string",
                    "implementation_task_id": "string",
                    "notes": "string",
                },
                required=["proposal_artifact_id", "implemented_by"],
            ),
            handler=lambda args: _mark_tool_gap_implemented(app, args),
        ),
        "asec.tool_gap.enable": McpToolSpec(
            name="asec.tool_gap.enable",
            description="Mark an implemented custom tool capability as enabled in lifecycle state only.",
            input_schema=object_schema(
                {
                    "proposal_artifact_id": "string",
                    "enabled_by": "string",
                    "reason": "string",
                },
                required=["proposal_artifact_id", "enabled_by"],
            ),
            handler=lambda args: _enable_tool_gap(app, args),
        ),
        "asec.tool_gap.disable": McpToolSpec(
            name="asec.tool_gap.disable",
            description="Mark a custom tool capability as disabled in lifecycle state.",
            input_schema=object_schema(
                {
                    "proposal_artifact_id": "string",
                    "disabled_by": "string",
                    "reason": "string",
                },
                required=["proposal_artifact_id", "disabled_by"],
            ),
            handler=lambda args: _disable_tool_gap(app, args),
        ),
        "asec.tool_gap.registry.list": McpToolSpec(
            name="asec.tool_gap.registry.list",
            description="List custom tool capability registry records with optional filters.",
            input_schema=object_schema({"project_id": "string", "tool_name": "string", "lifecycle_status": "string"}, required=[]),
            handler=lambda args: _list_custom_tool_capabilities(app, args),
        ),
        "asec.tool_gap.registry.show": McpToolSpec(
            name="asec.tool_gap.registry.show",
            description="Show a custom tool capability registry record.",
            input_schema=object_schema({"registry_id": "string"}, required=["registry_id"]),
            handler=lambda args: _show_custom_tool_capability(app, args),
        ),
        "asec.tool_gap.registry.update": McpToolSpec(
            name="asec.tool_gap.registry.update",
            description="Update operator-maintained custom tool metadata without granting execution approval.",
            input_schema=object_schema(
                {
                    "registry_id": "string",
                    "updated_by": "string",
                    "entry_point": "string",
                    "input_schema_ref": "string",
                    "output_schema_ref": "string",
                    "implementation_version": "string",
                    "compatibility": "object",
                    "disable_reason": "string",
                },
                required=["registry_id", "updated_by"],
            ),
            handler=lambda args: _update_custom_tool_capability(app, args),
        ),
    }


def _propose_tool_gap(app: AsecApplication, args: Mapping[str, JsonValue]) -> JsonObject:
    project_id = required_str(args, "project_id")
    tool_name = required_str(args, "tool_name")
    task_id = optional_str(args, "task_id")
    existing = _find_open_tool_gap(app, project_id=project_id, task_id=task_id, tool_name=tool_name)
    if existing is not None:
        return {
            "artifact_id": existing["id"],
            "proposal": _proposal_from_record(existing),
            "duplicate": True,
        }
    proposal = {
        "schema_version": 1,
        "status": "needs_operator_approval",
        "project_id": project_id,
        "task_id": task_id,
        "tool_name": tool_name,
        "reason": required_str(args, "reason"),
        "capabilities": string_list(args.get("capabilities")),
        "risk_notes": string_list(args.get("risk_notes")),
        "required_operator_decision": "approve_tool_implementation",
    }
    artifact_id = app.write_artifact(
        kind="summary",
        content=json.dumps(proposal, sort_keys=True).encode("utf-8"),
        metadata={"proposal_type": "tool_gap", "status": "needs_operator_approval"},
    )
    now = now_iso(app)
    app.put_state(
        TOOL_GAP_COLLECTION,
        artifact_id,
        _record_from_proposal(proposal, artifact_id=artifact_id, created_at=now, updated_at=now),
    )
    app.emit_event(
        event_type="tool_gap.proposed",
        target_type="tool_gap",
        target_id=artifact_id,
        metadata={
            "project_id": proposal["project_id"],
            "task_id": proposal["task_id"],
            "tool_name": proposal["tool_name"],
            "status": proposal["status"],
        },
    )
    return {"artifact_id": artifact_id, "proposal": proposal, "duplicate": False}


def _list_tool_gaps(app: AsecApplication, args: Mapping[str, JsonValue]) -> JsonObject:
    filters: dict[str, JsonValue] = {}
    project_id = optional_str(args, "project_id")
    status = optional_str(args, "status")
    if project_id is not None:
        filters["project_id"] = project_id
    if status is not None:
        filters["status"] = status
    records = app.ports.state.fetch_many(TOOL_GAP_COLLECTION, filters=filters)
    return {"proposals": [_public_tool_gap_record(record) for record in records]}


def _show_tool_gap(app: AsecApplication, args: Mapping[str, JsonValue]) -> JsonObject:
    artifact_id = required_str(args, "proposal_artifact_id")
    record = _get_tool_gap_record(app, artifact_id)
    proposal = _load_tool_gap_proposal(app.read_artifact(artifact_id))
    return {"record": _public_tool_gap_record(record), "proposal": proposal}


def _approve_tool_gap_implementation(app: AsecApplication, args: Mapping[str, JsonValue]) -> JsonObject:
    proposal_artifact_id = required_str(args, "proposal_artifact_id")
    approved_by = required_str(args, "approved_by")
    proposal = _load_tool_gap_proposal(app.read_artifact(proposal_artifact_id))
    if proposal.get("required_operator_decision") != "approve_tool_implementation":
        raise ValueError("artifact is not an implementation approval proposal")
    if proposal.get("status") != "needs_operator_approval":
        raise ValueError("tool-gap proposal is not awaiting operator approval")
    existing_record = app.fetch_state(TOOL_GAP_COLLECTION, proposal_artifact_id)
    if existing_record is not None and existing_record.get("status") in {
        "implementation_task_created",
        "implemented",
        "enabled",
        "disabled",
    }:
        return _approved_tool_gap_response_from_record(existing_record)
    if existing_record is not None and existing_record.get("status") != "needs_operator_approval":
        raise ValueError("tool-gap proposal lifecycle record is not awaiting operator approval")

    lock = app.try_acquire_lock(
        f"tool_gap.approve:{proposal_artifact_id}",
        owner=approved_by,
        ttl_seconds=60,
    )
    if lock is None:
        raise ValueError("tool-gap proposal approval is already in progress")
    try:
        existing_record = app.fetch_state(TOOL_GAP_COLLECTION, proposal_artifact_id)
        if existing_record is not None and existing_record.get("status") in {
            "implementation_task_created",
            "implemented",
            "enabled",
            "disabled",
        }:
            return _approved_tool_gap_response_from_record(existing_record)
        if existing_record is not None and existing_record.get("status") != "needs_operator_approval":
            raise ValueError("tool-gap proposal lifecycle record is not awaiting operator approval")

        reason = optional_str(args, "reason") or f"Approved implementation for {proposal['tool_name']}"
        approval_record = app.record_approval(
            ApprovalDecision(
                target_type="tool_gap",
                target_id=proposal_artifact_id,
                decision="approved",
                actor=approved_by,
                project_id=str(proposal["project_id"]),
                task_id=proposal.get("task_id") if isinstance(proposal.get("task_id"), str) else None,
                reason=reason,
                metadata={"tool_name": str(proposal["tool_name"])},
            )
        )
        approval_id = str(approval_record.get("approval_id", ""))
        approval_artifact_id = str(approval_record.get("artifact_id", ""))
        app.emit_event(
            event_type="tool_gap.approved",
            target_type="tool_gap",
            target_id=proposal_artifact_id,
            metadata={
                "approval_artifact_id": approval_artifact_id,
                "project_id": proposal["project_id"],
                "task_id": proposal.get("task_id"),
                "tool_name": proposal["tool_name"],
                "approved_by": approved_by,
            },
        )
        task_id = app.create_implementation_task(
            TaskImplementationSpec(
                project_id=str(proposal["project_id"]),
                title=f"Implement tool: {proposal['tool_name']}",
                goal=_implementation_goal(proposal),
                owned_paths=string_list_or_default(args.get("owned_paths"), ["asec/tools", "asec/interfaces/mcp", "tests"]),
                acceptance_criteria=string_list_or_default(
                    args.get("acceptance_criteria"),
                    [
                        f"{proposal['tool_name']} is implemented behind an ASEC port or supervised tool boundary.",
                        "Operator approval remains required before the new tool can perform privileged actions.",
                        "Focused tests cover the tool schema, approval path, and failure handling.",
                    ],
                ),
                allowed_tools=["read_file", "edit_file", "write_file", "test_command"],
                required_capabilities=["tooling"],
                test_expectations=string_list_or_default(args.get("test_expectations"), ["pytest tests/interfaces/test_mcp_server.py tests/core/test_runtime_port_adapters.py"]),
                source_artifact_id=proposal_artifact_id,
                metadata={"tool_name": str(proposal["tool_name"]), "approval_artifact_id": approval_artifact_id},
            ),
            actor=approved_by,
        )
        approved_proposal = {
            **proposal,
            "status": "implementation_task_created",
            "approval_id": approval_id,
            "approval_artifact_id": approval_artifact_id,
            "implementation_task_id": task_id,
        }
        record = _record_from_proposal(
            approved_proposal,
            artifact_id=proposal_artifact_id,
            created_at=str((existing_record or {}).get("created_at") or now_iso(app)),
            updated_at=now_iso(app),
        )
        app.put_state(TOOL_GAP_COLLECTION, proposal_artifact_id, record)
        return {"approval_id": approval_id, "approval_artifact_id": approval_artifact_id, "task_id": task_id, "proposal": approved_proposal}
    finally:
        app.release_lock(lock)


def _reject_tool_gap(app: AsecApplication, args: Mapping[str, JsonValue]) -> JsonObject:
    proposal_artifact_id = required_str(args, "proposal_artifact_id")
    rejected_by = required_str(args, "rejected_by")
    reason = required_str(args, "reason")
    proposal = _load_tool_gap_proposal(app.read_artifact(proposal_artifact_id))
    if proposal.get("required_operator_decision") != "approve_tool_implementation":
        raise ValueError("artifact is not an implementation approval proposal")
    existing_record = app.fetch_state(TOOL_GAP_COLLECTION, proposal_artifact_id)
    if existing_record is not None and existing_record.get("status") != "needs_operator_approval":
        raise ValueError("tool-gap proposal lifecycle record is not awaiting operator approval")

    approval_record = app.record_approval(
        ApprovalDecision(
            target_type="tool_gap",
            target_id=proposal_artifact_id,
            decision="rejected",
            actor=rejected_by,
            project_id=str(proposal["project_id"]),
            task_id=proposal.get("task_id") if isinstance(proposal.get("task_id"), str) else None,
            reason=reason,
            metadata={"tool_name": str(proposal["tool_name"])},
        )
    )
    approval_id = str(approval_record.get("approval_id", ""))
    approval_artifact_id = str(approval_record.get("artifact_id", ""))
    rejected_proposal = {
        **proposal,
        "status": "rejected",
        "approval_id": approval_id,
        "approval_artifact_id": approval_artifact_id,
        "rejection_reason": reason,
    }
    app.put_state(
        TOOL_GAP_COLLECTION,
        proposal_artifact_id,
        _record_from_proposal(
            rejected_proposal,
            artifact_id=proposal_artifact_id,
            created_at=str((existing_record or {}).get("created_at") or now_iso(app)),
            updated_at=now_iso(app),
        ),
    )
    app.emit_event(
        event_type="tool_gap.rejected",
        target_type="tool_gap",
        target_id=proposal_artifact_id,
        metadata={
            "approval_artifact_id": approval_artifact_id,
            "project_id": proposal["project_id"],
            "task_id": proposal.get("task_id"),
            "tool_name": proposal["tool_name"],
            "rejected_by": rejected_by,
        },
    )
    return {"approval_id": approval_id, "approval_artifact_id": approval_artifact_id, "proposal": rejected_proposal}


def _mark_tool_gap_implemented(app: AsecApplication, args: Mapping[str, JsonValue]) -> JsonObject:
    artifact_id = required_str(args, "proposal_artifact_id")
    implemented_by = required_str(args, "implemented_by")
    record = _get_tool_gap_record(app, artifact_id)
    status = str(record.get("status"))
    if status not in {"implementation_task_created", "approved"}:
        raise ValueError(f"tool-gap proposal cannot be marked implemented from status: {status}")
    task_id = optional_str(args, "implementation_task_id") or optional_str(record, "implementation_task_id")
    updated = {
        **record,
        "status": "implemented",
        "implementation_task_id": task_id,
        "updated_at": now_iso(app),
    }
    app.put_state(TOOL_GAP_COLLECTION, artifact_id, updated)
    capability_id = _upsert_tool_gap_capability(app, updated, status="missing", configured_by=implemented_by)
    _upsert_custom_tool_capability(
        app,
        updated,
        capability_id=capability_id,
        lifecycle_status="implemented",
        actor=implemented_by,
    )
    app.emit_event(
        event_type="tool_gap.implemented",
        target_type="tool_gap",
        target_id=artifact_id,
        metadata={
            "project_id": record["project_id"],
            "task_id": record.get("task_id"),
            "tool_name": record["tool_name"],
            "implemented_by": implemented_by,
            "implementation_task_id": task_id,
            "notes": optional_str(args, "notes"),
        },
    )
    return {"record": _public_tool_gap_record(updated)}


def _enable_tool_gap(app: AsecApplication, args: Mapping[str, JsonValue]) -> JsonObject:
    artifact_id = required_str(args, "proposal_artifact_id")
    enabled_by = required_str(args, "enabled_by")
    record = _get_tool_gap_record(app, artifact_id)
    status = str(record.get("status"))
    if status not in {"implemented", "disabled"}:
        raise ValueError(f"tool-gap proposal cannot be enabled from status: {status}")
    updated = {**record, "status": "enabled", "updated_at": now_iso(app)}
    app.put_state(TOOL_GAP_COLLECTION, artifact_id, updated)
    capability_id = _upsert_tool_gap_capability(app, updated, status="available", configured_by=enabled_by)
    _upsert_custom_tool_capability(
        app,
        updated,
        capability_id=capability_id,
        lifecycle_status="enabled",
        actor=enabled_by,
    )
    app.emit_event(
        event_type="tool_gap.enabled",
        target_type="tool_gap",
        target_id=artifact_id,
        metadata={
            "project_id": record["project_id"],
            "task_id": record.get("task_id"),
            "tool_name": record["tool_name"],
            "enabled_by": enabled_by,
            "reason": optional_str(args, "reason"),
            "execution_approval": "not_granted",
        },
    )
    return {"record": _public_tool_gap_record(updated)}


def _disable_tool_gap(app: AsecApplication, args: Mapping[str, JsonValue]) -> JsonObject:
    artifact_id = required_str(args, "proposal_artifact_id")
    disabled_by = required_str(args, "disabled_by")
    record = _get_tool_gap_record(app, artifact_id)
    status = str(record.get("status"))
    if status not in {"implemented", "enabled"}:
        raise ValueError(f"tool-gap proposal cannot be disabled from status: {status}")
    updated = {**record, "status": "disabled", "updated_at": now_iso(app)}
    app.put_state(TOOL_GAP_COLLECTION, artifact_id, updated)
    capability_id = _upsert_tool_gap_capability(app, updated, status="missing", configured_by=disabled_by)
    _upsert_custom_tool_capability(
        app,
        updated,
        capability_id=capability_id,
        lifecycle_status="disabled",
        actor=disabled_by,
        disable_reason=optional_str(args, "reason"),
    )
    app.emit_event(
        event_type="tool_gap.disabled",
        target_type="tool_gap",
        target_id=artifact_id,
        metadata={
            "project_id": record["project_id"],
            "task_id": record.get("task_id"),
            "tool_name": record["tool_name"],
            "disabled_by": disabled_by,
            "reason": optional_str(args, "reason"),
        },
    )
    return {"record": _public_tool_gap_record(updated)}


def _list_custom_tool_capabilities(app: AsecApplication, args: Mapping[str, JsonValue]) -> JsonObject:
    filters: dict[str, JsonValue] = {}
    for name in ("project_id", "tool_name", "lifecycle_status"):
        value = optional_str(args, name)
        if value is not None:
            filters[name] = value
    records = app.ports.state.fetch_many(CUSTOM_TOOL_CAPABILITY_COLLECTION, filters=filters)
    return {"custom_tools": [_public_custom_tool_capability(record) for record in records]}


def _show_custom_tool_capability(app: AsecApplication, args: Mapping[str, JsonValue]) -> JsonObject:
    registry_id = required_str(args, "registry_id")
    record = app.fetch_state(CUSTOM_TOOL_CAPABILITY_COLLECTION, registry_id)
    if record is None:
        raise ValueError(f"custom tool capability not found: {registry_id}")
    return {"custom_tool": _public_custom_tool_capability(record)}


def _update_custom_tool_capability(app: AsecApplication, args: Mapping[str, JsonValue]) -> JsonObject:
    registry_id = required_str(args, "registry_id")
    updated_by = required_str(args, "updated_by")
    record = app.fetch_state(CUSTOM_TOOL_CAPABILITY_COLLECTION, registry_id)
    if record is None:
        raise ValueError(f"custom tool capability not found: {registry_id}")
    updated = dict(record)
    for name in ("entry_point", "input_schema_ref", "output_schema_ref", "implementation_version", "disable_reason"):
        if name in args:
            updated[name] = optional_str(args, name)
    if "compatibility" in args:
        updated["compatibility"] = json.dumps(mapping(args.get("compatibility")), sort_keys=True)
    provenance = json_mapping(updated.get("provenance"))
    provenance["last_updated_by"] = updated_by
    provenance["last_update_source"] = "operator_registry_update"
    updated["provenance"] = json.dumps(provenance, sort_keys=True)
    updated["execution_approval_status"] = "not_granted"
    updated["updated_at"] = now_iso(app)
    app.put_state(CUSTOM_TOOL_CAPABILITY_COLLECTION, registry_id, updated)
    app.emit_event(
        event_type="tool_gap.registry.updated",
        target_type="custom_tool_capability",
        target_id=registry_id,
        metadata={
            "project_id": updated.get("project_id"),
            "tool_name": updated.get("tool_name"),
            "updated_by": updated_by,
            "execution_approval": "not_granted",
        },
    )
    return {"custom_tool": _public_custom_tool_capability(updated)}


def _find_open_tool_gap(
    app: AsecApplication,
    *,
    project_id: str,
    task_id: str | None,
    tool_name: str,
) -> JsonObject | None:
    records = app.ports.state.fetch_many(
        TOOL_GAP_COLLECTION,
        filters={"project_id": project_id, "tool_name": tool_name, "status": "needs_operator_approval"},
    )
    for record in records:
        record_task_id = record.get("task_id")
        if task_id is None or record_task_id in (None, "", task_id):
            return record
    return None


def _upsert_tool_gap_capability(
    app: AsecApplication,
    record: Mapping[str, JsonValue],
    *,
    status: str,
    configured_by: str,
) -> str:
    project_id = str(record["project_id"])
    name = str(record["tool_name"])
    existing = app.ports.state.fetch_many("capabilities", filters={"project_id": project_id, "name": name})
    capability_id = str(existing[0]["id"]) if existing else f"tool-gap:{record['id']}"
    app.put_state(
        "capabilities",
        capability_id,
        {
            "id": capability_id,
            "project_id": project_id,
            "name": name,
            "kind": "tool_gap",
            "status": status,
            "scope": "custom_tool_capability",
            "risk_level": "medium" if json_string_list(record.get("risk_notes")) else "low",
            "approval_required": 1,
            "configured_by": configured_by,
            "last_checked_at": now_iso(app),
        },
    )
    return capability_id


def _upsert_custom_tool_capability(
    app: AsecApplication,
    record: Mapping[str, JsonValue],
    *,
    capability_id: str,
    lifecycle_status: str,
    actor: str,
    disable_reason: str | None = None,
) -> None:
    project_id = str(record["project_id"])
    tool_name = str(record["tool_name"])
    existing = app.ports.state.fetch_many(
        CUSTOM_TOOL_CAPABILITY_COLLECTION,
        filters={"project_id": project_id, "tool_name": tool_name},
    )
    registry_id = str(existing[0]["id"]) if existing else f"custom-tool:{record['id']}"
    created_at = str(existing[0]["created_at"]) if existing and isinstance(existing[0].get("created_at"), str) else now_iso(app)
    implementation_version = str(existing[0].get("implementation_version") or "0") if existing else "0"
    if lifecycle_status == "implemented" and not existing:
        implementation_version = "1"
    app.put_state(
        CUSTOM_TOOL_CAPABILITY_COLLECTION,
        registry_id,
        {
            "id": registry_id,
            "project_id": project_id,
            "capability_id": capability_id,
            "proposal_artifact_id": str(record["id"]),
            "tool_name": tool_name,
            "lifecycle_status": lifecycle_status,
            "entry_point": tool_name,
            "input_schema_ref": None,
            "output_schema_ref": None,
            "implementation_task_id": record.get("implementation_task_id") if isinstance(record.get("implementation_task_id"), str) else None,
            "implementation_version": implementation_version,
            "provenance": json.dumps(
                {
                    "source": "tool_gap",
                    "proposal_artifact_id": str(record["id"]),
                    "actor": actor,
                },
                sort_keys=True,
            ),
            "compatibility": json.dumps(
                {
                    "interface": "asec.application",
                    "execution_approval": "not_granted",
                    "mcp_tool": tool_name if tool_name.startswith("asec.") else None,
                },
                sort_keys=True,
            ),
            "disable_reason": disable_reason,
            "execution_approval_status": "not_granted",
            "created_at": created_at,
            "updated_at": now_iso(app),
        },
    )


def _get_tool_gap_record(app: AsecApplication, artifact_id: str) -> JsonObject:
    record = app.fetch_state(TOOL_GAP_COLLECTION, artifact_id)
    if record is None:
        proposal = _load_tool_gap_proposal(app.read_artifact(artifact_id))
        now = now_iso(app)
        record = _record_from_proposal(proposal, artifact_id=artifact_id, created_at=now, updated_at=now)
    return record


def _record_from_proposal(
    proposal: Mapping[str, JsonValue],
    *,
    artifact_id: str,
    created_at: str,
    updated_at: str,
) -> JsonObject:
    return {
        "id": artifact_id,
        "project_id": str(proposal["project_id"]),
        "task_id": proposal.get("task_id") if isinstance(proposal.get("task_id"), str) else None,
        "tool_name": str(proposal["tool_name"]),
        "status": str(proposal["status"]),
        "reason": str(proposal["reason"]),
        "capabilities": json.dumps(string_list(proposal.get("capabilities")), sort_keys=True),
        "risk_notes": json.dumps(string_list(proposal.get("risk_notes")), sort_keys=True),
        "required_operator_decision": str(proposal.get("required_operator_decision") or "approve_tool_implementation"),
        "approval_id": proposal.get("approval_id") if isinstance(proposal.get("approval_id"), str) else None,
        "approval_artifact_id": proposal.get("approval_artifact_id") if isinstance(proposal.get("approval_artifact_id"), str) else None,
        "implementation_task_id": proposal.get("implementation_task_id") if isinstance(proposal.get("implementation_task_id"), str) else None,
        "rejection_reason": proposal.get("rejection_reason") if isinstance(proposal.get("rejection_reason"), str) else None,
        "created_at": created_at,
        "updated_at": updated_at,
    }


def _proposal_from_record(record: Mapping[str, JsonValue]) -> JsonObject:
    return {
        "schema_version": 1,
        "status": str(record["status"]),
        "project_id": str(record["project_id"]),
        "task_id": record.get("task_id") if isinstance(record.get("task_id"), str) else None,
        "tool_name": str(record["tool_name"]),
        "reason": str(record["reason"]),
        "capabilities": json_string_list(record.get("capabilities")),
        "risk_notes": json_string_list(record.get("risk_notes")),
        "required_operator_decision": str(record.get("required_operator_decision") or "approve_tool_implementation"),
    }


def _approved_tool_gap_response_from_record(record: Mapping[str, JsonValue]) -> JsonObject:
    proposal = _proposal_from_record(record)
    proposal.update(
        {
            "approval_id": record.get("approval_id") if isinstance(record.get("approval_id"), str) else "",
            "approval_artifact_id": record.get("approval_artifact_id") if isinstance(record.get("approval_artifact_id"), str) else "",
            "implementation_task_id": record.get("implementation_task_id") if isinstance(record.get("implementation_task_id"), str) else "",
        }
    )
    return {
        "approval_id": proposal["approval_id"],
        "approval_artifact_id": proposal["approval_artifact_id"],
        "task_id": proposal["implementation_task_id"],
        "proposal": proposal,
        "idempotent": True,
    }


def _public_tool_gap_record(record: Mapping[str, JsonValue]) -> JsonObject:
    payload = dict(record)
    payload["capabilities"] = json_string_list(payload.get("capabilities"))
    payload["risk_notes"] = json_string_list(payload.get("risk_notes"))
    return payload


def _public_custom_tool_capability(record: Mapping[str, JsonValue]) -> JsonObject:
    payload = dict(record)
    payload["provenance"] = json_mapping(payload.get("provenance"))
    payload["compatibility"] = json_mapping(payload.get("compatibility"))
    return payload


def _load_tool_gap_proposal(content: bytes) -> JsonObject:
    payload = json.loads(content.decode("utf-8"))
    if isinstance(payload, Mapping) and isinstance(payload.get("content"), str):
        payload = json.loads(payload["content"])
    if not isinstance(payload, Mapping):
        raise ValueError("tool-gap proposal artifact must contain an object")
    proposal = dict(payload)
    for key in ("project_id", "tool_name", "reason"):
        if not isinstance(proposal.get(key), str) or not str(proposal[key]).strip():
            raise ValueError(f"tool-gap proposal is missing {key}")
    return proposal


def _implementation_goal(proposal: Mapping[str, JsonValue]) -> str:
    capabilities = string_list(proposal.get("capabilities"))
    risks = string_list(proposal.get("risk_notes"))
    sections = [
        f"Implement the approved ASEC tool capability `{proposal['tool_name']}`.",
        f"Original need: {proposal['reason']}",
    ]
    if capabilities:
        sections.append("Required capabilities: " + "; ".join(capabilities))
    if risks:
        sections.append("Risk notes to address: " + "; ".join(risks))
    return "\n".join(sections)
