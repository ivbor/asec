from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
import asyncio
import json

from asec.control.models import ProjectCreate
from asec.control.projects import create_project
from asec.interfaces.api import ApiRequest, handle_api_request_async
from asec.runtime.app import AppContext


def handle_api_request(app: AppContext, request: ApiRequest):
    return asyncio.run(handle_api_request_async(app, request))


def test_api_tool_gap_routes_manage_proposal_lifecycle(conn, config):
    project_id = create_project(conn, config, ProjectCreate("API Tool Gaps", "Desc", "."))
    conn.commit()
    app = AppContext(config)

    proposed = handle_api_request(
        app,
        ApiRequest(
            method="POST",
            target="/control-plane/tool-gaps",
            body=json.dumps({
                "project_id": project_id,
                "task_id": "task-1",
                "tool_name": "asec.custom.browser_probe",
                "reason": "Need browser state inspection for acceptance evidence",
                "capabilities": ["browser_state"],
                "risk_notes": ["requires operator approval"],
            }).encode(),
        ),
    )

    assert proposed.status == 201
    proposal_id = proposed.body["artifact_id"]
    listed = handle_api_request(
        app,
        ApiRequest(method="GET", target=f"/control-plane/tool-gaps?project_id={project_id}&status=needs_operator_approval"),
    )
    shown = handle_api_request(app, ApiRequest(method="GET", target=f"/control-plane/tool-gaps/{proposal_id}"))
    approved = handle_api_request(
        app,
        ApiRequest(
            method="POST",
            target=f"/control-plane/tool-gaps/{proposal_id}/approve",
            body=json.dumps({"actor": "api-test", "owned_paths": ["asec/tools"]}).encode(),
        ),
    )
    repeated = handle_api_request(
        app,
        ApiRequest(
            method="POST",
            target=f"/control-plane/tool-gaps/{proposal_id}/approve",
            body=json.dumps({"actor": "api-test", "owned_paths": ["asec/tools"]}).encode(),
        ),
    )
    implemented = handle_api_request(
        app,
        ApiRequest(
            method="POST",
            target=f"/control-plane/tool-gaps/{proposal_id}/mark-implemented",
            body=json.dumps({"actor": "api-test", "notes": "Focused tests passed."}).encode(),
        ),
    )
    implemented_capability = conn.execute(
        "SELECT name, kind, status, scope, approval_required FROM capabilities WHERE project_id = ? AND name = ?",
        (project_id, "asec.custom.browser_probe"),
    ).fetchone()
    enabled = handle_api_request(
        app,
        ApiRequest(
            method="POST",
            target=f"/control-plane/tool-gaps/{proposal_id}/enable",
            body=json.dumps({"actor": "api-test", "reason": "Ready for supervised availability."}).encode(),
        ),
    )
    enabled_capability = conn.execute(
        "SELECT name, kind, status, scope, approval_required FROM capabilities WHERE project_id = ? AND name = ?",
        (project_id, "asec.custom.browser_probe"),
    ).fetchone()
    disabled = handle_api_request(
        app,
        ApiRequest(
            method="POST",
            target=f"/control-plane/tool-gaps/{proposal_id}/disable",
            body=json.dumps({"actor": "api-test", "reason": "Temporarily unavailable."}).encode(),
        ),
    )
    disabled_capability = conn.execute(
        "SELECT name, kind, status, scope, approval_required FROM capabilities WHERE project_id = ? AND name = ?",
        (project_id, "asec.custom.browser_probe"),
    ).fetchone()
    custom_tool = conn.execute(
        """
        SELECT tool_name, lifecycle_status, entry_point, implementation_task_id,
               implementation_version, execution_approval_status, disable_reason
        FROM custom_tool_capabilities
        WHERE project_id = ? AND tool_name = ?
        """,
        (project_id, "asec.custom.browser_probe"),
    ).fetchone()
    registry_list = handle_api_request(
        app,
        ApiRequest(method="GET", target=f"/control-plane/custom-tool-capabilities?project_id={project_id}&lifecycle_status=disabled"),
    )
    registry_id = registry_list.body["custom_tools"][0]["id"]
    registry_show = handle_api_request(
        app,
        ApiRequest(method="GET", target=f"/control-plane/custom-tool-capabilities/{registry_id}"),
    )
    registry_update = handle_api_request(
        app,
        ApiRequest(
            method="POST",
            target=f"/control-plane/custom-tool-capabilities/{registry_id}",
            body=json.dumps({
                "actor": "api-test",
                "entry_point": "asec.custom.browser_probe.v2",
                "input_schema_ref": "artifact-input-schema",
                "output_schema_ref": "artifact-output-schema",
                "implementation_version": "2",
                "compatibility": {"mcp_tool": "asec.custom.browser_probe.v2"},
                "disable_reason": "Awaiting schema review.",
            }).encode(),
        ),
    )

    assert listed.status == 200
    assert listed.body["proposals"][0]["id"] == proposal_id
    assert shown.status == 200
    assert shown.body["proposal"]["tool_name"] == "asec.custom.browser_probe"
    assert approved.status == 200
    assert approved.body["proposal"]["status"] == "implementation_task_created"
    assert repeated.status == 200
    assert repeated.body["idempotent"] is True
    assert repeated.body["task_id"] == approved.body["task_id"]
    assert implemented.status == 200
    assert implemented.body["record"]["status"] == "implemented"
    assert dict(implemented_capability) == {
        "name": "asec.custom.browser_probe",
        "kind": "tool_gap",
        "status": "missing",
        "scope": "custom_tool_capability",
        "approval_required": 1,
    }
    assert enabled.status == 200
    assert enabled.body["record"]["status"] == "enabled"
    assert dict(enabled_capability) == {
        "name": "asec.custom.browser_probe",
        "kind": "tool_gap",
        "status": "available",
        "scope": "custom_tool_capability",
        "approval_required": 1,
    }
    assert disabled.status == 200
    assert disabled.body["record"]["status"] == "disabled"
    assert dict(disabled_capability) == {
        "name": "asec.custom.browser_probe",
        "kind": "tool_gap",
        "status": "missing",
        "scope": "custom_tool_capability",
        "approval_required": 1,
    }
    assert dict(custom_tool) == {
        "tool_name": "asec.custom.browser_probe",
        "lifecycle_status": "disabled",
        "entry_point": "asec.custom.browser_probe",
        "implementation_task_id": approved.body["task_id"],
        "implementation_version": "1",
        "execution_approval_status": "not_granted",
        "disable_reason": "Temporarily unavailable.",
    }
    assert registry_list.status == 200
    assert registry_list.body["custom_tools"][0]["tool_name"] == "asec.custom.browser_probe"
    assert registry_show.status == 200
    assert registry_show.body["custom_tool"]["id"] == registry_id
    assert registry_update.status == 200
    assert registry_update.body["custom_tool"]["entry_point"] == "asec.custom.browser_probe.v2"
    assert registry_update.body["custom_tool"]["input_schema_ref"] == "artifact-input-schema"
    assert registry_update.body["custom_tool"]["output_schema_ref"] == "artifact-output-schema"
    assert registry_update.body["custom_tool"]["implementation_version"] == "2"
    assert registry_update.body["custom_tool"]["compatibility"] == {"mcp_tool": "asec.custom.browser_probe.v2"}
    assert registry_update.body["custom_tool"]["execution_approval_status"] == "not_granted"


def test_api_tool_gap_approval_is_idempotent_under_concurrent_calls(conn, config):
    project_id = create_project(conn, config, ProjectCreate("API Tool Gap Race", "Desc", "."))
    conn.commit()
    app = AppContext(config)
    proposed = handle_api_request(
        app,
        ApiRequest(
            method="POST",
            target="/control-plane/tool-gaps",
            body=json.dumps({
                "project_id": project_id,
                "tool_name": "asec.custom.race_probe",
                "reason": "Need race-safe approval",
            }).encode(),
        ),
    )
    proposal_id = proposed.body["artifact_id"]

    def approve_once(index: int):
        return handle_api_request(
            AppContext(config),
            ApiRequest(
                method="POST",
                target=f"/control-plane/tool-gaps/{proposal_id}/approve",
                body=json.dumps({"actor": f"api-test-{index}", "owned_paths": ["asec/tools"]}).encode(),
            ),
        )

    request_count = 32
    with ThreadPoolExecutor(max_workers=16) as executor:
        responses = list(executor.map(approve_once, range(request_count)))

    assert {response.status for response in responses} == {200}, [response.body for response in responses]
    assert len(responses) == request_count
    task_ids = {response.body["task_id"] for response in responses}
    assert len(task_ids) == 1
    task_count = conn.execute(
        "SELECT COUNT(*) AS count FROM tasks WHERE title = ?",
        ("Implement tool: asec.custom.race_probe",),
    ).fetchone()["count"]
    approval_count = conn.execute(
        "SELECT COUNT(*) AS count FROM approvals WHERE target_type = ? AND target_id = ? AND decision = ?",
        ("tool_gap", proposal_id, "approved"),
    ).fetchone()["count"]

    assert task_count == 1
    assert approval_count == 1
