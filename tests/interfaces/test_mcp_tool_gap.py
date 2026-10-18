from __future__ import annotations

import json

from asec.ports import LockHandle

from tests.interfaces.test_mcp_server import call_tool, make_server, tool_payload


def test_tool_gap_proposal_creates_artifact_and_event_for_operator_review():
    server, _, artifacts, _, _, events = make_server()

    result = tool_payload(call_tool(server, 
        "asec.tool_gap.propose",
        {
            "project_id": "project-1",
            "task_id": "task-1",
            "tool_name": "asec.custom.browser_probe",
            "reason": "Need browser state inspection for acceptance evidence",
            "capabilities": ["browser_state"],
            "risk_notes": ["requires operator approval"],
        },
    ))

    assert result["artifact_id"] == "summary-1"
    assert result["duplicate"] is False
    assert result["proposal"]["status"] == "needs_operator_approval"
    assert result["proposal"]["required_operator_decision"] == "approve_tool_implementation"
    assert artifacts.rows["summary-1"]
    assert events.events == [
        {
            "event_type": "tool_gap.proposed",
            "target_type": "tool_gap",
            "target_id": "summary-1",
            "metadata": {
                "project_id": "project-1",
                "task_id": "task-1",
                "tool_name": "asec.custom.browser_probe",
                "status": "needs_operator_approval",
            },
        }
    ]


def test_tool_gap_duplicate_proposal_reuses_open_lifecycle_record():
    server, state, _, _, _, _ = make_server()
    state.put(
        "tool_gap_proposals",
        "summary-1",
        {
            "id": "summary-1",
            "project_id": "project-1",
            "task_id": "task-1",
            "tool_name": "asec.custom.browser_probe",
            "status": "needs_operator_approval",
            "reason": "Need browser state inspection for acceptance evidence",
            "capabilities": json.dumps(["browser_state"]),
            "risk_notes": json.dumps(["requires operator approval"]),
            "required_operator_decision": "approve_tool_implementation",
            "created_at": "2026-09-13T00:00:00+00:00",
            "updated_at": "2026-09-13T00:00:00+00:00",
        },
    )

    result = tool_payload(call_tool(server, 
        "asec.tool_gap.propose",
        {
            "project_id": "project-1",
            "task_id": "task-1",
            "tool_name": "asec.custom.browser_probe",
            "reason": "Need the same capability",
        },
    ))

    assert result["duplicate"] is True
    assert result["artifact_id"] == "summary-1"
    assert result["proposal"]["capabilities"] == ["browser_state"]


def test_tool_gap_list_and_show_return_lifecycle_and_artifact_payloads():
    server, state, artifacts, _, _, _ = make_server()
    proposal = {
        "schema_version": 1,
        "status": "needs_operator_approval",
        "project_id": "project-1",
        "task_id": "task-1",
        "tool_name": "asec.custom.browser_probe",
        "reason": "Need browser state inspection for acceptance evidence",
        "capabilities": ["browser_state"],
        "risk_notes": ["requires operator approval"],
        "required_operator_decision": "approve_tool_implementation",
    }
    artifacts.rows["summary-1"] = json.dumps(proposal).encode("utf-8")
    state.put(
        "tool_gap_proposals",
        "summary-1",
        {
            "id": "summary-1",
            "project_id": "project-1",
            "task_id": "task-1",
            "tool_name": "asec.custom.browser_probe",
            "status": "needs_operator_approval",
            "reason": "Need browser state inspection for acceptance evidence",
            "capabilities": json.dumps(["browser_state"]),
            "risk_notes": json.dumps(["requires operator approval"]),
            "required_operator_decision": "approve_tool_implementation",
            "created_at": "2026-09-13T00:00:00+00:00",
            "updated_at": "2026-09-13T00:00:00+00:00",
        },
    )

    listed = tool_payload(call_tool(server, "asec.tool_gap.list", {"project_id": "project-1", "status": "needs_operator_approval"}))
    shown = tool_payload(call_tool(server, "asec.tool_gap.show", {"proposal_artifact_id": "summary-1"}))

    assert listed["proposals"][0]["id"] == "summary-1"
    assert listed["proposals"][0]["capabilities"] == ["browser_state"]
    assert shown["record"]["tool_name"] == "asec.custom.browser_probe"
    assert shown["proposal"] == proposal


def test_tool_gap_approval_creates_approval_record_and_implementation_task():
    server, _, artifacts, _, locks, events = make_server()
    proposal = {
        "schema_version": 1,
        "status": "needs_operator_approval",
        "project_id": "project-1",
        "task_id": "task-1",
        "tool_name": "asec.custom.browser_probe",
        "reason": "Need browser state inspection for acceptance evidence",
        "capabilities": ["browser_state"],
        "risk_notes": ["requires operator approval"],
        "required_operator_decision": "approve_tool_implementation",
    }
    artifacts.rows["summary-1"] = json.dumps(proposal).encode("utf-8")

    result = tool_payload(call_tool(server, 
        "asec.tool_gap.approve_implementation",
        {
            "proposal_artifact_id": "summary-1",
            "approved_by": "operator",
            "owned_paths": ["asec/tools", "tests/tools"],
        },
    ))
    repeated = tool_payload(call_tool(server, 
        "asec.tool_gap.approve_implementation",
        {
            "proposal_artifact_id": "summary-1",
            "approved_by": "operator",
            "owned_paths": ["asec/tools", "tests/tools"],
        },
    ))

    assert result["approval_id"] == "approval-1"
    assert result["approval_artifact_id"] == "approval-artifact-1"
    assert result["task_id"] == "task-1"
    assert result["proposal"]["status"] == "implementation_task_created"
    assert repeated["idempotent"] is True
    assert repeated["task_id"] == "task-1"
    assert len(server.app.ports.tasks.specs) == 1
    assert len(server.app.ports.approvals.approvals) == 1
    assert locks.released == [LockHandle(name="tool_gap.approve:summary-1", token="operator", metadata={"ttl_seconds": 60})]
    assert events.events == [
        {
            "event_type": "tool_gap.approved",
            "target_type": "tool_gap",
            "target_id": "summary-1",
            "metadata": {
                "approval_artifact_id": "approval-artifact-1",
                "project_id": "project-1",
                "task_id": "task-1",
                "tool_name": "asec.custom.browser_probe",
                "approved_by": "operator",
            },
        }
    ]


def test_tool_gap_approval_reports_in_progress_when_lifecycle_lock_is_held():
    server, _, artifacts, _, _, _ = make_server(held_locks={"tool_gap.approve:summary-1"})
    proposal = {
        "schema_version": 1,
        "status": "needs_operator_approval",
        "project_id": "project-1",
        "task_id": "task-1",
        "tool_name": "asec.custom.browser_probe",
        "reason": "Need browser state inspection for acceptance evidence",
        "capabilities": ["browser_state"],
        "risk_notes": ["requires operator approval"],
        "required_operator_decision": "approve_tool_implementation",
    }
    artifacts.rows["summary-1"] = json.dumps(proposal).encode("utf-8")

    result = call_tool(server, 
        "asec.tool_gap.approve_implementation",
        {
            "proposal_artifact_id": "summary-1",
            "approved_by": "operator",
        },
    )

    assert result["isError"] is True
    assert "approval is already in progress" in tool_payload(result)["error"]["message"]
    assert server.app.ports.tasks.specs == []
    assert server.app.ports.approvals.approvals == []


def test_tool_gap_reject_records_operator_decision_without_implementation_task():
    server, _, artifacts, _, _, events = make_server()
    proposal = {
        "schema_version": 1,
        "status": "needs_operator_approval",
        "project_id": "project-1",
        "task_id": "task-1",
        "tool_name": "asec.custom.browser_probe",
        "reason": "Need browser state inspection for acceptance evidence",
        "capabilities": ["browser_state"],
        "risk_notes": ["requires operator approval"],
        "required_operator_decision": "approve_tool_implementation",
    }
    artifacts.rows["summary-1"] = json.dumps(proposal).encode("utf-8")

    result = tool_payload(call_tool(server, 
        "asec.tool_gap.reject",
        {
            "proposal_artifact_id": "summary-1",
            "rejected_by": "operator",
            "reason": "Use the existing artifact view instead.",
        },
    ))

    assert result["approval_id"] == "approval-1"
    assert result["proposal"]["status"] == "rejected"
    assert result["proposal"]["rejection_reason"] == "Use the existing artifact view instead."
    assert events.events == [
        {
            "event_type": "tool_gap.rejected",
            "target_type": "tool_gap",
            "target_id": "summary-1",
            "metadata": {
                "approval_artifact_id": "approval-artifact-1",
                "project_id": "project-1",
                "task_id": "task-1",
                "tool_name": "asec.custom.browser_probe",
                "rejected_by": "operator",
            },
        }
    ]


def test_tool_gap_lifecycle_marks_implemented_enabled_and_disabled():
    server, state, _, _, _, events = make_server()
    state.put(
        "tool_gap_proposals",
        "summary-1",
        {
            "id": "summary-1",
            "project_id": "project-1",
            "task_id": "task-1",
            "tool_name": "asec.custom.browser_probe",
            "status": "implementation_task_created",
            "reason": "Need browser state inspection for acceptance evidence",
            "capabilities": json.dumps(["browser_state"]),
            "risk_notes": json.dumps(["requires operator approval"]),
            "required_operator_decision": "approve_tool_implementation",
            "approval_id": "approval-1",
            "approval_artifact_id": "approval-artifact-1",
            "implementation_task_id": "task-implementation",
            "created_at": "2026-09-13T00:00:00+00:00",
            "updated_at": "2026-09-13T00:00:00+00:00",
        },
    )

    implemented = tool_payload(call_tool(server, 
        "asec.tool_gap.mark_implemented",
        {
            "proposal_artifact_id": "summary-1",
            "implemented_by": "operator",
            "notes": "Implementation task passed focused tests.",
        },
    ))
    enabled = tool_payload(call_tool(server, 
        "asec.tool_gap.enable",
        {
            "proposal_artifact_id": "summary-1",
            "enabled_by": "operator",
            "reason": "Ready for supervised availability.",
        },
    ))
    disabled = tool_payload(call_tool(server, 
        "asec.tool_gap.disable",
        {
            "proposal_artifact_id": "summary-1",
            "disabled_by": "operator",
            "reason": "Temporarily unavailable.",
        },
    ))
    listed_registry = tool_payload(call_tool(server, 
        "asec.tool_gap.registry.list",
        {"project_id": "project-1", "lifecycle_status": "disabled"},
    ))
    shown_registry = tool_payload(call_tool(server, 
        "asec.tool_gap.registry.show",
        {"registry_id": "custom-tool:summary-1"},
    ))
    updated_registry = tool_payload(call_tool(server, 
        "asec.tool_gap.registry.update",
        {
            "registry_id": "custom-tool:summary-1",
            "updated_by": "operator",
            "entry_point": "asec.custom.browser_probe.v2",
            "input_schema_ref": "artifact-input-schema",
            "output_schema_ref": "artifact-output-schema",
            "implementation_version": "2",
            "compatibility": {"mcp_tool": "asec.custom.browser_probe.v2"},
            "disable_reason": "Awaiting schema review.",
        },
    ))

    assert implemented["record"]["status"] == "implemented"
    assert enabled["record"]["status"] == "enabled"
    assert disabled["record"]["status"] == "disabled"
    assert listed_registry["custom_tools"][0]["id"] == "custom-tool:summary-1"
    assert shown_registry["custom_tool"]["tool_name"] == "asec.custom.browser_probe"
    assert updated_registry["custom_tool"]["entry_point"] == "asec.custom.browser_probe.v2"
    assert updated_registry["custom_tool"]["input_schema_ref"] == "artifact-input-schema"
    assert updated_registry["custom_tool"]["output_schema_ref"] == "artifact-output-schema"
    assert updated_registry["custom_tool"]["implementation_version"] == "2"
    assert updated_registry["custom_tool"]["compatibility"] == {"mcp_tool": "asec.custom.browser_probe.v2"}
    assert updated_registry["custom_tool"]["execution_approval_status"] == "not_granted"
    capability = state.fetch_one("capabilities", "tool-gap:summary-1")
    assert capability == {
        "id": "tool-gap:summary-1",
        "project_id": "project-1",
        "name": "asec.custom.browser_probe",
        "kind": "tool_gap",
        "status": "missing",
        "scope": "custom_tool_capability",
        "risk_level": "medium",
        "approval_required": 1,
        "configured_by": "operator",
        "last_checked_at": "2026-09-13T00:00:00+00:00",
    }
    custom_tool = state.fetch_one("custom_tool_capabilities", "custom-tool:summary-1")
    assert custom_tool == {
        "id": "custom-tool:summary-1",
        "project_id": "project-1",
        "capability_id": "tool-gap:summary-1",
        "proposal_artifact_id": "summary-1",
        "tool_name": "asec.custom.browser_probe",
        "lifecycle_status": "disabled",
        "entry_point": "asec.custom.browser_probe.v2",
        "input_schema_ref": "artifact-input-schema",
        "output_schema_ref": "artifact-output-schema",
        "implementation_task_id": "task-implementation",
        "implementation_version": "2",
        "provenance": json.dumps(
            {
                "actor": "operator",
                "last_update_source": "operator_registry_update",
                "last_updated_by": "operator",
                "proposal_artifact_id": "summary-1",
                "source": "tool_gap",
            },
            sort_keys=True,
        ),
        "compatibility": json.dumps({"mcp_tool": "asec.custom.browser_probe.v2"}, sort_keys=True),
        "disable_reason": "Awaiting schema review.",
        "execution_approval_status": "not_granted",
        "created_at": "2026-09-13T00:00:00+00:00",
        "updated_at": "2026-09-13T00:00:00+00:00",
    }
    assert events.events == [
        {
            "event_type": "tool_gap.implemented",
            "target_type": "tool_gap",
            "target_id": "summary-1",
            "metadata": {
                "project_id": "project-1",
                "task_id": "task-1",
                "tool_name": "asec.custom.browser_probe",
                "implemented_by": "operator",
                "implementation_task_id": "task-implementation",
                "notes": "Implementation task passed focused tests.",
            },
        },
        {
            "event_type": "tool_gap.enabled",
            "target_type": "tool_gap",
            "target_id": "summary-1",
            "metadata": {
                "project_id": "project-1",
                "task_id": "task-1",
                "tool_name": "asec.custom.browser_probe",
                "enabled_by": "operator",
                "reason": "Ready for supervised availability.",
                "execution_approval": "not_granted",
            },
        },
        {
            "event_type": "tool_gap.disabled",
            "target_type": "tool_gap",
            "target_id": "summary-1",
            "metadata": {
                "project_id": "project-1",
                "task_id": "task-1",
                "tool_name": "asec.custom.browser_probe",
                "disabled_by": "operator",
                "reason": "Temporarily unavailable.",
            },
        },
        {
            "event_type": "tool_gap.registry.updated",
            "target_type": "custom_tool_capability",
            "target_id": "custom-tool:summary-1",
            "metadata": {
                "project_id": "project-1",
                "tool_name": "asec.custom.browser_probe",
                "updated_by": "operator",
                "execution_approval": "not_granted",
            },
        },
    ]


def test_tool_gap_lifecycle_rejects_invalid_enable_transition():
    server, state, _, _, _, _ = make_server()
    state.put(
        "tool_gap_proposals",
        "summary-1",
        {
            "id": "summary-1",
            "project_id": "project-1",
            "task_id": "task-1",
            "tool_name": "asec.custom.browser_probe",
            "status": "needs_operator_approval",
            "reason": "Need browser state inspection for acceptance evidence",
            "capabilities": json.dumps(["browser_state"]),
            "risk_notes": json.dumps(["requires operator approval"]),
            "required_operator_decision": "approve_tool_implementation",
            "created_at": "2026-09-13T00:00:00+00:00",
            "updated_at": "2026-09-13T00:00:00+00:00",
        },
    )

    result = call_tool(server, 
        "asec.tool_gap.enable",
        {
            "proposal_artifact_id": "summary-1",
            "enabled_by": "operator",
        },
    )

    assert result["isError"] is True
    assert "cannot be enabled from status" in tool_payload(result)["error"]["message"]

