from __future__ import annotations

import asyncio
import json
from typing import Any

from asec.control.models import ProjectCreate, TaskCreate
from asec.control.projects import create_project
from asec.control.tasks import create_task
from asec.interfaces.api import ApiRequest, handle_api_request_async
from asec.monitoring.artifacts import write_artifact
from asec.runtime.app import AppContext
from asec.tracing import TraceContext, TraceEventCreate, record_trace_event
from asec.worker.team_specs import WorkerTeamTaskSpec
from asec.worker.worker_teams import create_worker_team, create_worker_team_tasks


def handle_api_request(app: AppContext, request: ApiRequest):
    return asyncio.run(handle_api_request_async(app, request))


def test_declared_success_schemas_match_stable_runtime_responses(conn, config):
    app = AppContext(config)

    health = handle_api_request(app, ApiRequest(method="GET", target="/health"))
    _assert_response_matches_openapi(app, "GET", "/health", health.status, health.body)

    parity = handle_api_request(app, ApiRequest(method="GET", target="/api/parity"))
    _assert_response_matches_openapi(app, "GET", "/api/parity", parity.status, parity.body)

    a2a_card = handle_api_request(app, ApiRequest(method="GET", target="/.well-known/agent.json"))
    _assert_response_matches_openapi(app, "GET", "/.well-known/agent.json", a2a_card.status, a2a_card.body)
    a2a_message = handle_api_request(
        app,
        ApiRequest(
            method="POST",
            target="/a2a/v1/message:send",
            body=json.dumps({
                "message": {
                    "messageId": "a2a-contract-message",
                    "role": "user",
                    "parts": [{"kind": "text", "text": "Hello ASEC"}],
                    "kind": "message",
                }
            }).encode("utf-8"),
        ),
    )
    _assert_response_matches_openapi(app, "POST", "/a2a/v1/message:send", a2a_message.status, a2a_message.body)
    a2a_tasks = handle_api_request(app, ApiRequest(method="GET", target="/a2a/v1/tasks?status=submitted"))
    _assert_response_matches_openapi(app, "GET", "/a2a/v1/tasks", a2a_tasks.status, a2a_tasks.body)

    project = handle_api_request(
        app,
        ApiRequest(
            method="POST",
            target="/control-plane/projects",
            body=json.dumps({
                "name": "Contract Project",
                "description": "Checks declared response schema",
                "repo_path": ".",
            }).encode("utf-8"),
        ),
    )
    assert project.status == 201
    _assert_response_matches_openapi(app, "POST", "/control-plane/projects", project.status, project.body)

    projects = handle_api_request(app, ApiRequest(method="GET", target="/control-plane/projects"))
    assert projects.status == 200
    _assert_response_matches_openapi(app, "GET", "/control-plane/projects", projects.status, projects.body)

    tool_gap = handle_api_request(
        app,
        ApiRequest(
            method="POST",
            target="/control-plane/tool-gaps",
            body=json.dumps({
                "project_id": project.body["project_id"],
                "tool_name": "asec.custom.contract_probe",
                "reason": "Exercise tool-gap response contracts",
                "capabilities": ["contract_probe"],
                "risk_notes": ["test-only"],
            }).encode("utf-8"),
        ),
    )
    assert tool_gap.status == 201
    tool_gap_id = tool_gap.body["artifact_id"]
    _assert_response_matches_openapi(app, "POST", "/control-plane/tool-gaps", tool_gap.status, tool_gap.body)
    tool_gaps = handle_api_request(app, ApiRequest(method="GET", target=f"/control-plane/tool-gaps?project_id={project.body['project_id']}"))
    _assert_response_matches_openapi(app, "GET", "/control-plane/tool-gaps", tool_gaps.status, tool_gaps.body)
    shown_tool_gap = handle_api_request(app, ApiRequest(method="GET", target=f"/control-plane/tool-gaps/{tool_gap_id}"))
    _assert_response_matches_openapi(app, "GET", "/control-plane/tool-gaps/{proposal_artifact_id}", shown_tool_gap.status, shown_tool_gap.body)
    approved_tool_gap = handle_api_request(
        app,
        ApiRequest(
            method="POST",
            target=f"/control-plane/tool-gaps/{tool_gap_id}/approve",
            body=json.dumps({"actor": "contract-test", "owned_paths": ["asec/tools"]}).encode("utf-8"),
        ),
    )
    _assert_response_matches_openapi(
        app,
        "POST",
        "/control-plane/tool-gaps/{proposal_artifact_id}/approve",
        approved_tool_gap.status,
        approved_tool_gap.body,
    )
    implemented_tool_gap = handle_api_request(
        app,
        ApiRequest(
            method="POST",
            target=f"/control-plane/tool-gaps/{tool_gap_id}/mark-implemented",
            body=json.dumps({"actor": "contract-test"}).encode("utf-8"),
        ),
    )
    assert implemented_tool_gap.status == 200
    enabled_tool_gap = handle_api_request(
        app,
        ApiRequest(
            method="POST",
            target=f"/control-plane/tool-gaps/{tool_gap_id}/enable",
            body=json.dumps({"actor": "contract-test"}).encode("utf-8"),
        ),
    )
    assert enabled_tool_gap.status == 200
    registry = handle_api_request(
        app,
        ApiRequest(method="GET", target=f"/control-plane/custom-tool-capabilities?project_id={project.body['project_id']}"),
    )
    assert registry.status == 200
    registry_id = registry.body["custom_tools"][0]["id"]
    _assert_response_matches_openapi(app, "GET", "/control-plane/custom-tool-capabilities", registry.status, registry.body)
    shown_registry = handle_api_request(app, ApiRequest(method="GET", target=f"/control-plane/custom-tool-capabilities/{registry_id}"))
    _assert_response_matches_openapi(
        app,
        "GET",
        "/control-plane/custom-tool-capabilities/{registry_id}",
        shown_registry.status,
        shown_registry.body,
    )
    updated_registry = handle_api_request(
        app,
        ApiRequest(
            method="POST",
            target=f"/control-plane/custom-tool-capabilities/{registry_id}",
            body=json.dumps({"actor": "contract-test", "entry_point": "asec.custom.contract_probe.v2"}).encode("utf-8"),
        ),
    )
    _assert_response_matches_openapi(
        app,
        "POST",
        "/control-plane/custom-tool-capabilities/{registry_id}",
        updated_registry.status,
        updated_registry.body,
    )

    requirements = handle_api_request(
        app,
        ApiRequest(
            method="POST",
            target=f"/control-plane/projects/{project.body['project_id']}/requirements",
            body=json.dumps({
                "target_users": ["operator"],
                "core_workflows": ["manage work"],
                "data_model_expectations": ["projects"],
                "integrations": ["filesystem"],
                "assumptions": ["local state"],
                "acceptance_criteria": ["requirements can be updated"],
                "non_functional_requirements": ["traceable changes"],
            }).encode("utf-8"),
        ),
    )
    assert requirements.status == 200
    _assert_response_matches_openapi(
        app,
        "POST",
        "/control-plane/projects/{project_id}/requirements",
        requirements.status,
        requirements.body,
    )

    shown_requirements = handle_api_request(
        app,
        ApiRequest(method="GET", target=f"/control-plane/projects/{project.body['project_id']}/requirements"),
    )
    assert shown_requirements.status == 200
    _assert_response_matches_openapi(
        app,
        "GET",
        "/control-plane/projects/{project_id}/requirements",
        shown_requirements.status,
        shown_requirements.body,
    )

    summary = handle_api_request(
        app,
        ApiRequest(method="POST", target=f"/control-plane/projects/{project.body['project_id']}/requirements/summarize", body=b"{}"),
    )
    assert summary.status == 200
    _assert_response_matches_openapi(
        app,
        "POST",
        "/control-plane/projects/{project_id}/requirements/summarize",
        summary.status,
        summary.body,
    )

    run = handle_api_request(
        app,
        ApiRequest(
            method="POST",
            target="/control-plane/runs",
            body=json.dumps({"project_id": project.body["project_id"]}).encode("utf-8"),
        ),
    )
    assert run.status == 202
    _assert_response_matches_openapi(app, "POST", "/control-plane/runs", run.status, run.body)

    shown = handle_api_request(app, ApiRequest(method="GET", target=f"/control-plane/runs/{run.body['run']['id']}"))
    assert shown.status == 200
    _assert_response_matches_openapi(app, "GET", "/control-plane/runs/{run_id}", shown.status, shown.body)

    drained = handle_api_request(
        app,
        ApiRequest(method="POST", target="/control-plane/runs/execute-queued", body=json.dumps({"max_ticks": 1}).encode("utf-8")),
    )
    assert drained.status == 200
    _assert_response_matches_openapi(app, "POST", "/control-plane/runs/execute-queued", drained.status, drained.body)


def test_declared_error_schema_matches_runtime_errors(config):
    app = AppContext(config)

    response = handle_api_request(app, ApiRequest(method="GET", target="/missing"))

    assert response.status == 404
    _assert_schema(response.body, _openapi_response_schema(app, "GET", "/health", 404))


def test_declared_architecture_schemas_match_stable_runtime_responses(conn, config):
    app = AppContext(config)
    project = handle_api_request(
        app,
        ApiRequest(
            method="POST",
            target="/control-plane/projects",
            body=json.dumps({"name": "Architecture Contract", "description": "Schema coverage", "repo_path": "."}).encode("utf-8"),
        ),
    )
    project_id = project.body["project_id"]
    requirements_path = f"/control-plane/projects/{project_id}/requirements"
    handle_api_request(
        app,
        ApiRequest(
            method="POST",
            target=requirements_path,
            body=json.dumps({
                "target_users": ["operator"],
                "core_workflows": ["review architecture"],
                "data_model_expectations": ["packages"],
                "integrations": ["filesystem"],
                "assumptions": ["local state"],
                "acceptance_criteria": ["package is created"],
                "non_functional_requirements": ["auditable"],
            }).encode("utf-8"),
        ),
    )
    handle_api_request(app, ApiRequest(method="POST", target=f"{requirements_path}/approve", body=b"{}"))

    created_package = handle_api_request(
        app,
        ApiRequest(
            method="POST",
            target="/control-plane/architecture/packages",
            body=json.dumps({
                "project_id": project_id,
                "summary": "Architecture response contract",
                "stack_direction": "Python",
                "data_model_direction": "SQLite repositories",
                "api_boundaries": ["control plane"],
                "testing_strategy": "pytest",
                "security_assumptions": ["local operator"],
            }).encode("utf-8"),
        ),
    )
    package_id = created_package.body["package_id"]
    _assert_response_matches_openapi(app, "POST", "/control-plane/architecture/packages", created_package.status, created_package.body)

    packages = handle_api_request(app, ApiRequest(method="GET", target=f"/control-plane/architecture/packages?project_id={project_id}"))
    latest = handle_api_request(app, ApiRequest(method="GET", target=f"/control-plane/architecture/packages/latest?project_id={project_id}"))
    shown_package = handle_api_request(app, ApiRequest(method="GET", target=f"/control-plane/architecture/packages/{package_id}"))
    _assert_response_matches_openapi(app, "GET", "/control-plane/architecture/packages", packages.status, packages.body)
    _assert_response_matches_openapi(app, "GET", "/control-plane/architecture/packages/latest", latest.status, latest.body)
    _assert_response_matches_openapi(app, "GET", "/control-plane/architecture/packages/{package_id}", shown_package.status, shown_package.body)

    created_decision = handle_api_request(
        app,
        ApiRequest(
            method="POST",
            target="/control-plane/architecture/decisions",
            body=json.dumps({
                "project_id": project_id,
                "title": "Keep schemas explicit",
                "context": "Clients consume OpenAPI",
                "decision": "Document stable architecture records",
                "consequences": "Contract tests can catch drift",
                "alternatives_considered": ["Generic objects"],
            }).encode("utf-8"),
        ),
    )
    decision_id = created_decision.body["decision_id"]
    _assert_response_matches_openapi(app, "POST", "/control-plane/architecture/decisions", created_decision.status, created_decision.body)
    decisions = handle_api_request(app, ApiRequest(method="GET", target=f"/control-plane/architecture/decisions?project_id={project_id}"))
    shown_decision = handle_api_request(app, ApiRequest(method="GET", target=f"/control-plane/architecture/decisions/{decision_id}"))
    decision_status = handle_api_request(
        app,
        ApiRequest(method="POST", target=f"/control-plane/architecture/decisions/{decision_id}/status", body=json.dumps({"status": "approved"}).encode("utf-8")),
    )
    _assert_response_matches_openapi(app, "GET", "/control-plane/architecture/decisions", decisions.status, decisions.body)
    _assert_response_matches_openapi(app, "GET", "/control-plane/architecture/decisions/{decision_id}", shown_decision.status, shown_decision.body)
    _assert_response_matches_openapi(app, "POST", "/control-plane/architecture/decisions/{decision_id}/status", decision_status.status, decision_status.body)

    created_review = handle_api_request(
        app,
        ApiRequest(
            method="POST",
            target=f"/control-plane/architecture/packages/{package_id}/reviews",
            body=json.dumps({"reviewer_role": "engineering_lead", "verdict": "approve", "findings": ["clear"], "required_changes": [], "risks": []}).encode("utf-8"),
        ),
    )
    reviews = handle_api_request(app, ApiRequest(method="GET", target=f"/control-plane/architecture/packages/{package_id}/reviews"))
    _assert_response_matches_openapi(app, "POST", "/control-plane/architecture/packages/{package_id}/reviews", created_review.status, created_review.body)
    _assert_response_matches_openapi(app, "GET", "/control-plane/architecture/packages/{package_id}/reviews", reviews.status, reviews.body)

    created_boundary = handle_api_request(
        app,
        ApiRequest(
            method="POST",
            target=f"/control-plane/architecture/packages/{package_id}/boundaries",
            body=json.dumps({"name": "Control plane", "responsibilities": ["operate"], "owned_paths": ["asec"], "interfaces": ["api"]}).encode("utf-8"),
        ),
    )
    boundaries = handle_api_request(app, ApiRequest(method="GET", target=f"/control-plane/architecture/packages/{package_id}/boundaries"))
    _assert_response_matches_openapi(app, "POST", "/control-plane/architecture/packages/{package_id}/boundaries", created_boundary.status, created_boundary.body)
    _assert_response_matches_openapi(app, "GET", "/control-plane/architecture/packages/{package_id}/boundaries", boundaries.status, boundaries.body)


def test_declared_inspection_schemas_match_stable_runtime_responses(conn, config):
    project_id = create_project(conn, config, ProjectCreate("Inspection Contract", "Schema coverage", "."))
    task_id = create_task(
        conn,
        config,
        TaskCreate(
            project_id=project_id,
            title="Inspectable task",
            goal="Exercise inspection schemas",
            owner_role="engineering_lead",
            owned_paths=["asec"],
            acceptance_criteria=["inspection works"],
        ),
    )
    team_id = create_worker_team(conn, config, task_id=task_id)
    create_worker_team_tasks(
        conn,
        config,
        worker_team_id=team_id,
        specs=[
            WorkerTeamTaskSpec(
                title="Inspect internals",
                goal="Exercise worker-team task schema",
                owned_paths=["asec/interfaces/api"],
                acceptance_criteria=["task schema is validated"],
                test_expectations=["contract test covers nested task"],
            )
        ],
    )
    artifact_id = write_artifact(conn, config, "summary", "artifact details", created_by="contract-test", project_id=project_id)
    event_id = record_trace_event(
        conn,
        TraceEventCreate(
            event_type="contract.event",
            context=TraceContext.new_graph_run(project_id=project_id, task_id=task_id),
            actor="contract-test",
            source="test",
            summary="trace details",
            metadata={"kind": "contract"},
        ),
    )
    conn.commit()
    app = AppContext(config)

    responses = [
        ("GET", "/control-plane/queue", f"/control-plane/queue?project_id={project_id}&limit=5"),
        ("GET", "/control-plane/evidence", f"/control-plane/evidence?project_id={project_id}&limit=5"),
        ("GET", "/control-plane/graph", f"/control-plane/graph?project_id={project_id}"),
        ("GET", "/control-plane/benchmarks", f"/control-plane/benchmarks?project_id={project_id}"),
        ("GET", "/control-plane/tasks/{task_id}", f"/control-plane/tasks/{task_id}?project_id={project_id}"),
        ("GET", "/control-plane/worker-teams/{team_id}/inspect", f"/control-plane/worker-teams/{team_id}/inspect?project_id={project_id}"),
        ("GET", "/control-plane/artifacts/{artifact_id}", f"/control-plane/artifacts/{artifact_id}?project_id={project_id}&include_preview=true"),
        ("GET", "/control-plane/traces/{event_id}", f"/control-plane/traces/{event_id}?project_id={project_id}"),
    ]

    for method, openapi_path, target in responses:
        response = handle_api_request(app, ApiRequest(method=method, target=target))
        assert response.status == 200, response.body
        _assert_response_matches_openapi(app, method, openapi_path, response.status, response.body)


def _assert_response_matches_openapi(app: AppContext, method: str, path: str, status: int, body: dict[str, Any]) -> None:
    _assert_schema(body, _openapi_response_schema(app, method, path, status))


def _openapi_response_schema(app: AppContext, method: str, path: str, status: int) -> dict[str, Any]:
    openapi = handle_api_request(app, ApiRequest(method="GET", target="/openapi.json")).body
    return openapi["paths"][path][method.lower()]["responses"][str(status)]["content"]["application/json"]["schema"]


def _assert_schema(value: Any, schema: dict[str, Any], path: str = "$") -> None:
    schema_type = schema.get("type")
    if schema_type == "object":
        assert isinstance(value, dict), f"{path} must be object"
        for field in schema.get("required", []):
            assert field in value, f"{path}.{field} is required"
        for field, field_schema in schema.get("properties", {}).items():
            if field in value and value[field] is not None:
                _assert_schema(value[field], field_schema, f"{path}.{field}")
        return
    if schema_type == "array":
        assert isinstance(value, list), f"{path} must be array"
        item_schema = schema.get("items", {})
        for index, item in enumerate(value):
            _assert_schema(item, item_schema, f"{path}[{index}]")
        return
    if schema_type == "string":
        assert isinstance(value, str), f"{path} must be string"
    elif schema_type == "integer":
        assert isinstance(value, int) and not isinstance(value, bool), f"{path} must be integer"
    elif schema_type == "boolean":
        assert isinstance(value, bool), f"{path} must be boolean"
    if "enum" in schema:
        assert value in schema["enum"], f"{path} must be one of {schema['enum']}"
