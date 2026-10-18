from __future__ import annotations

import asyncio
import json

import asec.interfaces.api.routes as api_routes
from asec.interfaces.api import metadata
from asec.control.models import ProjectCreate
from asec.control.projects import create_project
from asec.interfaces.api import ApiRequest, handle_api_request_async
from asec.runtime.app import AppContext
from asec.worker.async_dispatch_jobs import (
    AsyncDispatchJobCreate,
    create_async_dispatch_job,
    get_async_dispatch_job,
    mark_async_dispatch_job_failed,
    mark_async_dispatch_job_started,
)


def handle_api_request(app: AppContext, request: ApiRequest):
    return asyncio.run(handle_api_request_async(app, request))


def test_api_health_returns_ok(config):
    response = handle_api_request(AppContext(config), ApiRequest(method="GET", target="/health"))

    assert response.status == 200
    assert response.body == {"status": "ok"}


def test_api_serves_openapi_document(config):
    response = handle_api_request(AppContext(config), ApiRequest(method="GET", target="/openapi.json"))

    assert response.status == 200
    assert response.body["openapi"] == "3.1.0"
    assert "/.well-known/agent.json" in response.body["paths"]
    assert "/a2a/v1/message:send" in response.body["paths"]
    assert "/api/parity" in response.body["paths"]
    assert "/control-plane/tool-gaps" in response.body["paths"]
    assert "/control-plane/tool-gaps/{proposal_artifact_id}/approve" in response.body["paths"]
    assert "/control-plane/projects/{project_id}/requirements" in response.body["paths"]
    assert response.body["paths"]["/control-plane/tasks"]["post"]["x-cli-command"] == ["task", "create"]
    requirements_params = response.body["paths"]["/control-plane/projects/{project_id}/requirements"]["get"]["parameters"]
    assert {"name": "project_id", "in": "path", "required": True, "schema": {"type": "string"}} in requirements_params
    async_job_params = response.body["paths"]["/control-plane/async-jobs"]["get"]["parameters"]
    assert {
        "name": "status",
        "in": "query",
        "required": False,
        "schema": {"type": "string", "enum": ["queued", "running", "completed", "failed", "abandoned"]},
    } in async_job_params
    queue_params = response.body["paths"]["/control-plane/queue"]["get"]["parameters"]
    assert {"name": "limit", "in": "query", "required": False, "schema": {"type": "integer", "minimum": 1, "maximum": 200}} in queue_params
    assert {"name": "async_job_status", "in": "query", "required": False, "schema": {"type": "string", "enum": ["queued", "running", "completed", "failed", "abandoned"]}} in queue_params
    graph_params = response.body["paths"]["/control-plane/graph"]["get"]["parameters"]
    assert {"name": "worker_team_id", "in": "query", "required": False, "schema": {"type": "string"}} in graph_params
    run_schema = response.body["paths"]["/control-plane/run"]["post"]["requestBody"]["content"]["application/json"]["schema"]
    assert "max_ticks" in run_schema["required"]
    assert "sync_worker_dispatch" not in run_schema["properties"]
    job_schema = response.body["paths"]["/control-plane/runs"]["post"]["requestBody"]["content"]["application/json"]["schema"]
    assert "required" not in job_schema
    assert "max_ticks" in job_schema["properties"]
    health_response = response.body["paths"]["/health"]["get"]["responses"]["200"]["content"]["application/json"]["schema"]
    assert health_response["required"] == ["status"]
    assert health_response["properties"]["status"] == {"type": "string"}
    project_responses = response.body["paths"]["/control-plane/projects"]["post"]["responses"]
    assert "201" in project_responses
    assert "200" not in project_responses
    project_response = project_responses["201"]["content"]["application/json"]["schema"]
    assert project_response["required"] == ["project_id"]
    run_create_responses = response.body["paths"]["/control-plane/runs"]["post"]["responses"]
    assert "201" in run_create_responses
    assert "202" in run_create_responses
    run_response = response.body["paths"]["/control-plane/runs/{run_id}/execute"]["post"]["responses"]["200"]["content"]["application/json"]["schema"]
    assert run_response["required"] == ["run"]
    assert run_response["properties"]["run"]["properties"]["status"]["enum"] == ["queued", "running", "completed", "failed", "cancelled"]
    drain_schema = response.body["paths"]["/control-plane/runs/execute-queued"]["post"]["requestBody"]["content"]["application/json"]["schema"]
    assert drain_schema["required"] == ["max_ticks"]
    assert drain_schema["properties"]["limit"] == {"type": "integer", "minimum": 1, "maximum": 50}
    drain_response = response.body["paths"]["/control-plane/runs/execute-queued"]["post"]["responses"]["200"]["content"]["application/json"]["schema"]
    assert drain_response["required"] == ["executed", "failed"]
    assert drain_response["properties"]["executed"]["items"]["properties"]["status"]["enum"] == ["queued", "running", "completed", "failed", "cancelled"]
    parity_response = response.body["paths"]["/api/parity"]["get"]["responses"]["200"]["content"]["application/json"]["schema"]
    assert parity_response["required"] == ["public_cli", "public_exceptions", "debug_cli"]
    requirements_response = response.body["paths"]["/control-plane/projects/{project_id}/requirements"]["post"]["responses"]["200"]["content"]["application/json"]["schema"]
    assert "project_id" in requirements_response["required"]
    assert "approval_status" in requirements_response["required"]
    assert requirements_response["properties"]["target_users"] == {"type": "array", "items": {"type": "string"}}
    architecture_package_response = response.body["paths"]["/control-plane/architecture/packages/{package_id}"]["get"]["responses"]["200"]["content"]["application/json"]["schema"]
    assert "api_boundaries" in architecture_package_response["required"]
    assert architecture_package_response["properties"]["api_boundaries"] == {"type": "array", "items": {"type": "string"}}
    architecture_decision_response = response.body["paths"]["/control-plane/architecture/decisions/{decision_id}"]["get"]["responses"]["200"]["content"]["application/json"]["schema"]
    assert architecture_decision_response["properties"]["alternatives_considered"] == {"type": "array", "items": {"type": "string"}}
    architecture_review_response = response.body["paths"]["/control-plane/architecture/packages/{package_id}/reviews"]["get"]["responses"]["200"]["content"]["application/json"]["schema"]
    assert architecture_review_response["properties"]["reviews"]["items"]["properties"]["findings"] == {"type": "array", "items": {"type": "string"}}
    queue_response = response.body["paths"]["/control-plane/queue"]["get"]["responses"]["200"]["content"]["application/json"]["schema"]
    assert queue_response["required"] == ["status", "tasks", "worker_runs", "worker_team_reviews", "async_dispatch_jobs", "workflow_gates", "pagination"]
    assert queue_response["properties"]["tasks"]["items"]["properties"]["has_context"] == {"type": "boolean"}
    assert queue_response["properties"]["workflow_gates"]["items"]["properties"]["allowed_actions"] == {"type": "array", "items": {"type": "string"}}
    graph_response = response.body["paths"]["/control-plane/graph"]["get"]["responses"]["200"]["content"]["application/json"]["schema"]
    assert graph_response["properties"]["graph"]["properties"]["nodes"]["items"]["properties"]["request_count"] == {"type": "integer"}
    team_response = response.body["paths"]["/control-plane/worker-teams/{team_id}/inspect"]["get"]["responses"]["200"]["content"]["application/json"]["schema"]
    assert team_response["properties"]["team"]["properties"]["max_internal_tasks"] == {"type": "integer"}
    assert team_response["properties"]["tasks"]["items"]["properties"]["sequence"] == {"type": "integer"}
    artifact_response = response.body["paths"]["/control-plane/artifacts/{artifact_id}"]["get"]["responses"]["200"]["content"]["application/json"]["schema"]
    assert "content_available" in artifact_response["required"]
    debug_response = response.body["paths"]["/debug/cli"]["post"]["responses"]["200"]["content"]["application/json"]["schema"]
    assert debug_response["required"] == ["argv", "exit_code", "stdout", "stderr"]
    tool_gap_create_schema = response.body["paths"]["/control-plane/tool-gaps"]["post"]["requestBody"]["content"]["application/json"]["schema"]
    assert tool_gap_create_schema["required"] == ["project_id", "tool_name", "reason"]
    tool_gap_list_schema = response.body["paths"]["/control-plane/tool-gaps"]["get"]["responses"]["200"]["content"]["application/json"]["schema"]
    assert tool_gap_list_schema["required"] == ["proposals"]
    tool_gap_approve_schema = response.body["paths"]["/control-plane/tool-gaps/{proposal_artifact_id}/approve"]["post"]["responses"]["200"]["content"]["application/json"]["schema"]
    assert tool_gap_approve_schema["required"] == ["approval_id", "approval_artifact_id", "task_id", "proposal"]
    error_schema = response.body["paths"]["/debug/cli"]["post"]["responses"]["400"]["content"]["application/json"]["schema"]
    assert error_schema["required"] == ["error"]
    assert error_schema["properties"]["error"]["required"] == ["code", "message"]
    assert error_schema["properties"]["error"]["properties"]["code"] == {"type": "string"}


def test_api_serves_cli_parity_manifest(config):
    response = handle_api_request(AppContext(config), ApiRequest(method="GET", target="/api/parity"))

    assert response.status == 200
    assert {"command": ["task", "create"], "route": "POST /control-plane/tasks"} in response.body["public_cli"]
    assert {"command": ["tool-gap", "propose"], "route": "POST /control-plane/tool-gaps"} in response.body["public_cli"]
    assert response.body["public_exceptions"] == [
        {"command": list(command), "reason": reason}
        for command, reason in sorted(metadata.PUBLIC_CLI_API_EXCEPTIONS.items())
    ]
    assert response.body["debug_cli"]["endpoint"] == "POST /debug/cli"


def test_api_projects_create_and_list(conn, config):
    app = AppContext(config)
    response = handle_api_request(
        app,
        ApiRequest(
            method="POST",
            target="/control-plane/projects",
            body=json.dumps({
                "name": "API Project",
                "description": "Created through the control plane",
                "repo_path": ".",
            }).encode(),
        ),
    )

    assert response.status == 201
    project_id = response.body["project_id"]
    listed = handle_api_request(app, ApiRequest(method="GET", target="/control-plane/projects"))
    assert listed.status == 200
    assert any(project["id"] == project_id for project in listed.body["projects"])


def test_api_init_matches_public_init_command(config):
    response = handle_api_request(AppContext(config), ApiRequest(method="POST", target="/control-plane/init"))

    assert response.status == 200
    assert response.body == {"state_dir": str(config.state_dir), "initialized": True}


def test_api_tasks_can_create_transition_and_replace_scope(conn, config):
    project_id = create_project(conn, config, ProjectCreate("API Tasks", "Desc", "."))
    conn.commit()
    app = AppContext(config)

    created = handle_api_request(
        app,
        ApiRequest(
            method="POST",
            target="/control-plane/tasks",
            body=json.dumps({
                "project_id": project_id,
                "title": "API-created task",
                "goal": "Exercise task mutation endpoints",
                "owner_role": "engineering_lead",
                "owned_paths": ["asec"],
                "acceptance_criteria": ["task can be mutated"],
                "actor": "api-test",
            }).encode(),
        ),
    )

    assert created.status == 201
    task_id = created.body["task_id"]
    transitioned = handle_api_request(
        app,
        ApiRequest(
            method="POST",
            target=f"/control-plane/tasks/{task_id}/transition",
            body=json.dumps({"status": "blocked", "actor": "api-test"}).encode(),
        ),
    )
    replaced = handle_api_request(
        app,
        ApiRequest(
            method="POST",
            target=f"/control-plane/tasks/{task_id}/replace-scope",
            body=json.dumps({"owned_paths": ["tests"], "actor": "api-test"}).encode(),
        ),
    )

    assert transitioned.status == 200
    assert transitioned.body["to"] == "blocked"
    assert replaced.status == 200
    assert replaced.body["owned_paths"] == ["tests"]


def test_api_requirements_can_update_check_and_read_history(conn, config):
    project_id = create_project(conn, config, ProjectCreate("API Requirements", "Desc", "."))
    conn.commit()
    app = AppContext(config)

    update = handle_api_request(
        app,
        ApiRequest(
            method="POST",
            target=f"/control-plane/projects/{project_id}/requirements",
            body=json.dumps({
                "target_users": ["operator"],
                "core_workflows": ["validate spreadsheet"],
                "data_model_expectations": ["schema"],
                "integrations": ["filesystem"],
                "assumptions": ["single organization"],
                "acceptance_criteria": ["reports invalid rows"],
                "non_functional_requirements": ["bounded latency"],
                "actor": "api-test",
            }).encode(),
        ),
    )

    assert update.status == 200
    assert update.body["target_users"] == ["operator"]
    assert update.body["summary"]
    check = handle_api_request(
        app,
        ApiRequest(method="GET", target=f"/control-plane/projects/{project_id}/requirements/check"),
    )
    assert check.status == 200
    assert check.body == {"complete": True, "missing": [], "approval_status": "pending"}
    history = handle_api_request(
        app,
        ApiRequest(method="GET", target=f"/control-plane/projects/{project_id}/requirements/history"),
    )
    assert history.status == 200
    assert history.body["history"]
    summarized = handle_api_request(
        app,
        ApiRequest(
            method="POST",
            target=f"/control-plane/projects/{project_id}/requirements/summarize",
            body=json.dumps({"actor": "api-test"}).encode(),
        ),
    )
    assert summarized.status == 200
    assert summarized.body["summary"] == update.body["summary"]


def test_api_debug_cli_runs_debug_commands_in_separate_namespace(conn, config):
    project_id = create_project(conn, config, ProjectCreate("API PM", "Desc", "."))
    conn.commit()
    app = AppContext(config)

    asked = handle_api_request(
        app,
        ApiRequest(
            method="POST",
            target="/debug/cli",
            body=json.dumps({"argv": ["pm", "ask", "--project-id", project_id, "--limit", "1"]}).encode(),
        ),
    )
    public_debug_route = handle_api_request(
        app,
        ApiRequest(method="POST", target=f"/control-plane/projects/{project_id}/pm/ask", body=json.dumps({"limit": 1}).encode()),
    )

    assert asked.status == 200
    assert asked.body["argv"] == ["debug", "pm", "ask", "--project-id", project_id, "--limit", "1"]
    assert "Who are the target users" in asked.body["stdout"]
    assert public_debug_route.status == 404


def test_api_debug_cli_rejects_public_style_debug_prefix(config):
    response = handle_api_request(
        AppContext(config),
        ApiRequest(method="POST", target="/debug/cli", body=json.dumps({"argv": ["debug", "pm", "list"]}).encode()),
    )

    assert response.status == 400
    assert response.body == {"error": {"code": "invalid_request", "message": "argv must omit the debug prefix"}}


def test_api_debug_cli_rejects_root_override(config):
    response = handle_api_request(
        AppContext(config),
        ApiRequest(method="POST", target="/debug/cli", body=json.dumps({"argv": ["--root", "/tmp", "pm", "list"]}).encode()),
    )

    assert response.status == 400
    assert response.body == {"error": {"code": "invalid_request", "message": "debug argv cannot override root"}}


def test_api_blocks_local_control_routes_when_disabled(config):
    app = AppContext(config, local_control_enabled=False)

    debug_response = handle_api_request(
        app,
        ApiRequest(method="POST", target="/debug/cli", body=json.dumps({"argv": ["pm", "list"]}).encode()),
    )
    completion_response = handle_api_request(
        app,
        ApiRequest(method="POST", target="/a2a/v1/tasks/a2a-task-1/complete", body=b"{}"),
    )
    claim_rpc = handle_api_request(
        app,
        ApiRequest(
            method="POST",
            target="/a2a/v1/rpc",
            body=json.dumps({
                "jsonrpc": "2.0",
                "id": 1,
                "method": "asec/tasks/claim",
                "params": {"id": "a2a-task-1", "owner": "worker-1"},
            }).encode(),
        ),
    )
    prepare_delivery_rpc = handle_api_request(
        app,
        ApiRequest(
            method="POST",
            target="/a2a/v1/rpc",
            body=json.dumps({
                "jsonrpc": "2.0",
                "id": 2,
                "method": "asec/pushNotifications/prepareDelivery",
                "params": {"id": "a2a-push-1"},
            }).encode(),
        ),
    )
    record_attempt_rpc = handle_api_request(
        app,
        ApiRequest(
            method="POST",
            target="/a2a/v1/rpc",
            body=json.dumps({
                "jsonrpc": "2.0",
                "id": 3,
                "method": "asec/pushNotifications/recordDeliveryAttempt",
                "params": {"id": "a2a-push-1", "delivered": False, "error": "blocked"},
            }).encode(),
        ),
    )

    assert debug_response.status == 403
    assert debug_response.body == {
        "error": {"code": "forbidden", "message": "local control route is disabled for this API server"}
    }
    assert completion_response.status == 403
    assert completion_response.body["error"]["code"] == "forbidden"
    assert claim_rpc.status == 403
    assert claim_rpc.body["error"]["code"] == "forbidden"
    assert prepare_delivery_rpc.status == 403
    assert prepare_delivery_rpc.body["error"]["code"] == "forbidden"
    assert record_attempt_rpc.status == 403
    assert record_attempt_rpc.body["error"]["code"] == "forbidden"


def test_api_auth_token_protects_mutating_control_plane_and_local_control_routes(conn, config):
    app = AppContext(config, api_auth_token="secret")

    listed = handle_api_request(app, ApiRequest(method="GET", target="/control-plane/projects"))
    public_a2a = handle_api_request(
        app,
        ApiRequest(
            method="POST",
            target="/a2a/v1/message:send",
            body=json.dumps({
                "message": {
                    "messageId": "message-auth",
                    "role": "user",
                    "parts": [{"kind": "text", "text": "Hello"}],
                    "kind": "message",
                }
            }).encode(),
        ),
    )
    missing = handle_api_request(
        app,
        ApiRequest(
            method="POST",
            target="/control-plane/projects",
            body=json.dumps({"name": "Auth Project", "description": "Desc", "repo_path": "."}).encode(),
        ),
    )
    wrong = handle_api_request(
        app,
        ApiRequest(
            method="POST",
            target="/control-plane/projects",
            body=json.dumps({"name": "Auth Project", "description": "Desc", "repo_path": "."}).encode(),
            headers={"Authorization": "Bearer wrong"},
        ),
    )
    authorized = handle_api_request(
        app,
        ApiRequest(
            method="POST",
            target="/control-plane/projects",
            body=json.dumps({"name": "Auth Project", "description": "Desc", "repo_path": "."}).encode(),
            headers={"Authorization": "Bearer secret"},
        ),
    )
    direct_token = handle_api_request(
        app,
        ApiRequest(
            method="POST",
            target="/control-plane/init",
            body=b"{}",
            headers={"X-ASEC-API-Token": "secret"},
        ),
    )
    local_completion = handle_api_request(
        app,
        ApiRequest(method="POST", target="/a2a/v1/tasks/a2a-task-1/complete", body=b"{}"),
    )

    assert listed.status == 200
    assert public_a2a.status == 200
    assert missing.status == 401
    assert missing.body == {
        "error": {"code": "unauthorized", "message": "API authorization token is required for this route"}
    }
    assert wrong.status == 401
    assert authorized.status == 201
    assert direct_token.status == 200
    assert local_completion.status == 401


def test_api_requirements_rejects_non_string_lists(config):
    app = AppContext(config)
    response = handle_api_request(
        app,
        ApiRequest(
            method="POST",
            target="/control-plane/projects/project-1/requirements",
            body=json.dumps({"target_users": ["operator", 3]}).encode(),
        ),
    )

    assert response.status == 400
    assert response.body == {"error": {"code": "invalid_request", "message": "target_users must be a list of strings"}}


def test_api_architecture_packages_create_list_latest_and_show(conn, config):
    project_id = create_project(conn, config, ProjectCreate("API Architecture", "Desc", "."))
    conn.commit()
    app = AppContext(config)
    requirements_path = f"/control-plane/projects/{project_id}/requirements"
    requirements_body = {
        "target_users": ["operator"],
        "core_workflows": ["review architecture"],
        "data_model_expectations": ["package"],
        "integrations": ["none"],
        "assumptions": ["supervised"],
        "acceptance_criteria": ["package is reviewable"],
        "non_functional_requirements": ["auditable"],
    }
    handle_api_request(app, ApiRequest(method="POST", target=requirements_path, body=json.dumps(requirements_body).encode()))
    approval = handle_api_request(
        app,
        ApiRequest(method="POST", target=f"{requirements_path}/approve", body=json.dumps({"actor": "api-test"}).encode()),
    )
    assert approval.status == 200

    created = handle_api_request(
        app,
        ApiRequest(
            method="POST",
            target="/control-plane/architecture/packages",
            body=json.dumps({
                "project_id": project_id,
                "summary": "API architecture package",
                "stack_direction": "Python service",
                "data_model_direction": "Domain repositories",
                "api_boundaries": ["control plane"],
                "testing_strategy": "pytest",
                "security_assumptions": ["local operator"],
            }).encode(),
        ),
    )

    assert created.status == 201
    package_id = created.body["package_id"]
    listed = handle_api_request(app, ApiRequest(method="GET", target=f"/control-plane/architecture/packages?project_id={project_id}"))
    latest = handle_api_request(app, ApiRequest(method="GET", target=f"/control-plane/architecture/packages/latest?project_id={project_id}"))
    shown = handle_api_request(app, ApiRequest(method="GET", target=f"/control-plane/architecture/packages/{package_id}"))
    assert listed.status == latest.status == shown.status == 200
    assert listed.body["packages"][0]["id"] == package_id
    assert latest.body["id"] == shown.body["id"] == package_id
    assert shown.body["api_boundaries"] == ["control plane"]

    decision = handle_api_request(
        app,
        ApiRequest(
            method="POST",
            target="/control-plane/architecture/decisions",
            body=json.dumps({
                "project_id": project_id,
                "title": "Use domain repositories",
                "context": "The API and CLI need a shared service boundary.",
                "decision": "Keep persistence behind domain repositories.",
                "consequences": "Each domain owns its storage contract.",
                "alternatives_considered": ["Central SQL module"],
            }).encode(),
        ),
    )
    assert decision.status == 201
    decision_id = decision.body["decision_id"]
    listed_decisions = handle_api_request(app, ApiRequest(method="GET", target=f"/control-plane/architecture/decisions?project_id={project_id}"))
    shown_decision = handle_api_request(app, ApiRequest(method="GET", target=f"/control-plane/architecture/decisions/{decision_id}"))
    assert listed_decisions.body["decisions"][0]["id"] == decision_id
    assert shown_decision.status == 200, shown_decision.body
    assert shown_decision.body["alternatives_considered"] == ["Central SQL module"]
    changed = handle_api_request(
        app,
        ApiRequest(method="POST", target=f"/control-plane/architecture/decisions/{decision_id}/status", body=json.dumps({"status": "approved"}).encode()),
    )
    assert changed.status == 200
    assert changed.body["changed"] is True

    review = handle_api_request(
        app,
        ApiRequest(
            method="POST",
            target=f"/control-plane/architecture/packages/{package_id}/reviews",
            body=json.dumps({
                "reviewer_role": "engineering_lead",
                "verdict": "approve",
                "findings": ["Boundaries are explicit"],
                "required_changes": [],
                "risks": ["Migration effort"],
            }).encode(),
        ),
    )
    boundary = handle_api_request(
        app,
        ApiRequest(
            method="POST",
            target=f"/control-plane/architecture/packages/{package_id}/boundaries",
            body=json.dumps({
                "name": "Control plane",
                "responsibilities": ["Expose operator actions"],
                "owned_paths": ["asec/interfaces"],
                "interfaces": ["HTTP API"],
            }).encode(),
        ),
    )
    assert review.status == 201
    assert boundary.status == 201
    reviews = handle_api_request(app, ApiRequest(method="GET", target=f"/control-plane/architecture/packages/{package_id}/reviews"))
    boundaries = handle_api_request(app, ApiRequest(method="GET", target=f"/control-plane/architecture/packages/{package_id}/boundaries"))
    assert reviews.body["reviews"][0]["findings"] == ["Boundaries are explicit"]
    assert boundaries.body["boundaries"][0]["owned_paths"] == ["asec/interfaces"]

    promoted = handle_api_request(
        app,
        ApiRequest(
            method="POST",
            target=f"/control-plane/architecture/packages/{package_id}/approve-for-sprint",
            body=json.dumps({"actor": "api-test"}).encode(),
        ),
    )
    assert promoted.status == 200
    revision_id = promoted.body["revision_id"]
    revisions = handle_api_request(app, ApiRequest(method="GET", target=f"/control-plane/architecture/revisions?package_id={package_id}"))
    revision = handle_api_request(app, ApiRequest(method="GET", target=f"/control-plane/architecture/revisions/{revision_id}"))
    assert revisions.body["revisions"][0]["id"] == revision_id
    assert revision.body["architecture_package_id"] == package_id


def test_api_debug_cli_exposes_debug_prompt_commands(conn, config):
    app = AppContext(config)

    registered = handle_api_request(
        app,
        ApiRequest(method="POST", target="/debug/cli", body=json.dumps({"argv": ["prompt", "register-seeds"]}).encode()),
    )
    listed = handle_api_request(app, ApiRequest(method="POST", target="/debug/cli", body=json.dumps({"argv": ["prompt", "list"]}).encode()))
    public_prompt_route = handle_api_request(app, ApiRequest(method="GET", target="/control-plane/prompts"))

    assert registered.status == 200
    assert registered.body["stdout"]
    assert listed.status == 200
    assert "project_manager" in listed.body["stdout"]
    assert public_prompt_route.status == 404


def test_api_converts_unexpected_service_failure_to_stable_error(monkeypatch, config):
    def fail(*args, **kwargs):
        raise RuntimeError("database details must stay internal")

    monkeypatch.setattr(api_routes, "_dispatch", fail)

    response = handle_api_request(AppContext(config), ApiRequest(method="GET", target="/health"))

    assert response.status == 500
    assert response.body == {
        "error": {"code": "internal_error", "message": "internal server error"}
    }


def test_api_retries_failed_async_dispatch_job(conn, config):
    project_id = create_project(conn, config, ProjectCreate("API Retry", "Desc", "."))
    job_id = create_async_dispatch_job(
        conn,
        config,
        AsyncDispatchJobCreate(project_id=project_id, dispatch_options={"task_ids": ["task-1"]}),
    )
    mark_async_dispatch_job_failed(conn, config, job_id, error="TimeoutError: model timed out")
    conn.commit()

    response = handle_api_request(
        AppContext(config),
        ApiRequest(
            method="POST",
            target=f"/control-plane/unblock/async-jobs/{job_id}/retry",
            body=json.dumps({"actor": "operator"}).encode("utf-8"),
        ),
    )

    assert response.status == 200
    assert response.body["action"] == "retry_async_dispatch_job"
    assert response.body["retry_of"] == job_id
    assert response.body["status"] == "queued"
    assert get_async_dispatch_job(conn, response.body["job_id"])["metadata"]["retry_of"] == job_id

    repeated = handle_api_request(
        AppContext(config),
        ApiRequest(
            method="POST",
            target=f"/control-plane/unblock/async-jobs/{job_id}/retry",
            body=json.dumps({"actor": "operator"}).encode("utf-8"),
        ),
    )
    assert repeated.status == 200
    assert repeated.body["job_id"] == response.body["job_id"]


def test_api_abandon_is_idempotent(conn, config):
    job_id = create_async_dispatch_job(conn, config, AsyncDispatchJobCreate())
    conn.commit()
    app = AppContext(config)
    request = ApiRequest(
        method="POST",
        target=f"/control-plane/unblock/async-jobs/{job_id}/abandon",
        body=json.dumps({"actor": "operator", "reason": "stale job"}).encode("utf-8"),
    )

    first = handle_api_request(app, request)
    repeated = handle_api_request(app, request)

    assert first.status == repeated.status == 200
    assert first.body["status"] == repeated.body["status"] == "abandoned"
    assert get_async_dispatch_job(conn, job_id)["status"] == "abandoned"


def test_api_recovery_is_idempotent(conn, config):
    job_id = create_async_dispatch_job(conn, config, AsyncDispatchJobCreate())
    mark_async_dispatch_job_started(conn, config, job_id)
    conn.commit()
    app = AppContext(config)
    request = ApiRequest(
        method="POST",
        target=f"/control-plane/unblock/async-jobs/{job_id}/recover",
        body=json.dumps({"actor": "operator", "reason": "worker disappeared"}).encode("utf-8"),
    )

    first = handle_api_request(app, request)
    repeated = handle_api_request(app, request)

    assert first.status == repeated.status == 200
    assert first.body["job_id"] == repeated.body["job_id"]
    assert get_async_dispatch_job(conn, first.body["job_id"])["status"] == "queued"


def test_api_rejects_missing_required_reason(conn, config):
    project_id = create_project(conn, config, ProjectCreate("API Abandon", "Desc", "."))
    job_id = create_async_dispatch_job(conn, config, AsyncDispatchJobCreate(project_id=project_id))
    conn.commit()

    response = handle_api_request(
        AppContext(config),
        ApiRequest(method="POST", target=f"/control-plane/unblock/async-jobs/{job_id}/abandon", body=b"{}"),
    )

    assert response.status == 400
    assert response.body == {"error": {"code": "invalid_request", "message": "reason is required"}}


def test_api_unblock_rejects_unknown_action_with_normalized_404(config):
    response = handle_api_request(
        AppContext(config),
        ApiRequest(method="POST", target="/control-plane/unblock/worker-runs/run-1/unknown", body=b"{}"),
    )

    assert response.status == 404
    assert response.body == {"error": {"code": "not_found", "message": "route not found"}}
