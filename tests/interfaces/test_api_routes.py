from __future__ import annotations

import json

import asec.interfaces.api.routes as api_routes
from asec.interfaces.api import public_server
from asec.interfaces.api import run_job_executor
from asec.interfaces.api import metadata
from asec.control.models import ProjectCreate, TaskCreate
from asec.control.projects import create_project
from asec.interfaces.api import ApiRequest, handle_api_request
from asec.runtime.app import AppContext
from asec.worker.async_dispatch_jobs import (
    AsyncDispatchJobCreate,
    create_async_dispatch_job,
    get_async_dispatch_job,
    mark_async_dispatch_job_failed,
    mark_async_dispatch_job_started,
)
from asec.worker.worker_teams import create_worker_team
from asec.monitoring.artifacts import write_artifact
from asec.tracing import TraceContext, TraceEventCreate, record_trace_event


def test_api_health_returns_ok(config):
    response = handle_api_request(AppContext(config), ApiRequest(method="GET", target="/health"))

    assert response.status == 200
    assert response.body == {"status": "ok"}


def test_api_serves_openapi_document(config):
    response = handle_api_request(AppContext(config), ApiRequest(method="GET", target="/openapi.json"))

    assert response.status == 200
    assert response.body["openapi"] == "3.1.0"
    assert "/api/parity" in response.body["paths"]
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
    assert "sync_worker_dispatch" in run_schema["properties"]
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
    error_schema = response.body["paths"]["/debug/cli"]["post"]["responses"]["400"]["content"]["application/json"]["schema"]
    assert error_schema["required"] == ["error"]
    assert error_schema["properties"]["error"]["required"] == ["code", "message"]
    assert error_schema["properties"]["error"]["properties"]["code"] == {"type": "string"}


def test_api_serves_cli_parity_manifest(config):
    response = handle_api_request(AppContext(config), ApiRequest(method="GET", target="/api/parity"))

    assert response.status == 200
    assert {"command": ["task", "create"], "route": "POST /control-plane/tasks"} in response.body["public_cli"]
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


def test_api_queue_returns_control_plane_queue(conn, config):
    project_id = create_project(conn, config, ProjectCreate("API Queue", "Desc", "."))
    conn.commit()

    response = handle_api_request(
        AppContext(config),
        ApiRequest(method="GET", target=f"/control-plane/queue?project_id={project_id}&limit=3"),
    )

    assert response.status == 200
    assert response.body["status"]["project_id"] == project_id
    assert set(response.body) == {
        "async_dispatch_jobs",
        "pagination",
        "status",
        "tasks",
        "worker_runs",
        "worker_team_reviews",
        "workflow_gates",
    }
    assert response.body["pagination"] == {"limit": 3, "offset": 0}


def test_api_status_returns_project_scoped_status(conn, config):
    project_id = create_project(conn, config, ProjectCreate("API Status", "Desc", "."))
    conn.commit()

    response = handle_api_request(
        AppContext(config),
        ApiRequest(method="GET", target=f"/control-plane/status?project_id={project_id}"),
    )

    assert response.status == 200
    assert response.body["status"]["project_id"] == project_id
    assert "ready_tasks" in response.body["status"]


def test_api_rejects_invalid_queue_limit(config):
    response = handle_api_request(
        AppContext(config),
        ApiRequest(method="GET", target="/control-plane/queue?limit=201"),
    )

    assert response.status == 400
    assert response.body == {
        "error": {"code": "invalid_request", "message": "limit must be between 1 and 200"}
    }


def test_api_rejects_negative_queue_offset(config):
    response = handle_api_request(
        AppContext(config),
        ApiRequest(method="GET", target="/control-plane/queue?offset=-1"),
    )

    assert response.status == 400
    assert response.body == {
        "error": {"code": "invalid_request", "message": "offset must be non-negative"}
    }


def test_api_queue_filters_tasks_by_status(conn, config):
    project_id = create_project(conn, config, ProjectCreate("API Filter", "Desc", "."))
    conn.commit()

    response = handle_api_request(
        AppContext(config),
        ApiRequest(method="GET", target=f"/control-plane/queue?project_id={project_id}&task_status=blocked"),
    )

    assert response.status == 200
    assert response.body["tasks"] == []
    assert response.body["pagination"] == {"limit": 50, "offset": 0}


def test_api_lists_async_dispatch_jobs_like_server_cli(conn, config):
    project_id = create_project(conn, config, ProjectCreate("API Async Jobs", "Desc", "."))
    job_id = create_async_dispatch_job(
        conn,
        config,
        AsyncDispatchJobCreate(project_id=project_id, dispatch_options={"task_ids": ["task-1"]}),
    )
    conn.commit()

    response = handle_api_request(
        AppContext(config),
        ApiRequest(method="GET", target=f"/control-plane/async-jobs?project_id={project_id}&status=queued"),
    )

    assert response.status == 200
    assert [job["id"] for job in response.body["async_dispatch_jobs"]] == [job_id]


def test_api_rejects_unknown_queue_status(config):
    response = handle_api_request(
        AppContext(config),
        ApiRequest(method="GET", target="/control-plane/queue?task_status=unknown"),
    )

    assert response.status == 400
    assert response.body == {"error": {"code": "invalid_request", "message": "task_status is invalid"}}


def test_api_evidence_returns_project_scoped_views(conn, config):
    project_id = create_project(conn, config, ProjectCreate("API Evidence", "Desc", "."))
    conn.commit()

    response = handle_api_request(
        AppContext(config),
        ApiRequest(method="GET", target=f"/control-plane/evidence?project_id={project_id}&limit=5"),
    )

    assert response.status == 200
    assert set(response.body) == {"traces", "runtime_logs", "artifacts", "accepted_change_costs", "pagination"}
    assert response.body["pagination"] == {"limit": 5, "offset": 0}


def test_api_graph_returns_executable_topology_and_request_markers(conn, config):
    project_id = create_project(conn, config, ProjectCreate("API Graph", "Desc", "."))
    from asec.control.tasks import create_task

    create_task(
        conn,
        config,
        TaskCreate(
            project_id=project_id,
            title="Graph task",
            goal="Show graph request",
            owner_role="engineering_lead",
            owned_paths=["src"],
            acceptance_criteria=["request is visible"],
        ),
    )
    conn.commit()

    response = handle_api_request(
        AppContext(config),
        ApiRequest(method="GET", target=f"/control-plane/graph?project_id={project_id}"),
    )

    assert response.status == 200
    assert response.body["graph"]["name"] == "main_tick"
    assert any(node["kind"] == "subgraph" for node in response.body["graph"]["nodes"])
    assert response.body["graph"]["edges"]
    assert response.body["requests"] == [{"node": "assemble_task_contexts", "summary": "planned tasks need context", "count": 1, "edge": "scan_to_context"}]
    context_node = next(node for node in response.body["graph"]["nodes"] if node["id"] == "assemble_task_contexts")
    assert context_node["request_count"] == 1
    context_edge = next(edge for edge in response.body["graph"]["edges"] if edge["id"] == "scan_to_context")
    assert context_edge["request_count"] == 1


def test_api_graph_rejects_unknown_graph(config):
    response = handle_api_request(AppContext(config), ApiRequest(method="GET", target="/control-plane/graph?graph=unknown"))

    assert response.status == 400
    assert response.body == {"error": {"code": "invalid_request", "message": "unknown graph: unknown"}}


def test_api_worker_team_inspection_requires_inspect_suffix(config):
    response = handle_api_request(
        AppContext(config),
        ApiRequest(method="GET", target="/control-plane/worker-teams/team-1/details"),
    )

    assert response.status == 404
    assert response.body == {"error": {"code": "not_found", "message": "route not found"}}


def test_api_graph_reports_pm_subgraph_requests(conn, config):
    project_id = create_project(conn, config, ProjectCreate("PM Graph", "Desc", "."))
    conn.commit()

    response = handle_api_request(
        AppContext(config),
        ApiRequest(method="GET", target=f"/control-plane/graph?project_id={project_id}&graph=pm_interview"),
    )

    assert response.status == 200
    assert response.body["requests"] == [{
        "node": "requirements_completeness_check",
        "summary": "requirements have not been initialized",
        "count": 1,
        "edge": "check_to_ask_client_questions",
    }]


def test_api_graph_reports_architecture_subgraph_requests(conn, config):
    project_id = create_project(conn, config, ProjectCreate("Architecture Graph", "Desc", "."))
    conn.commit()

    response = handle_api_request(
        AppContext(config),
        ApiRequest(method="GET", target=f"/control-plane/graph?project_id={project_id}&graph=architecture_council"),
    )

    assert response.status == 200
    assert response.body["requests"] == [{
        "node": "software_architect_proposal",
        "summary": "architecture package has not been generated",
        "count": 1,
        "edge": "engineering_lead_to_architect",
    }]


def test_api_graph_reports_sprint_request_after_approved_architecture(monkeypatch, conn, config):
    project_id = create_project(conn, config, ProjectCreate("Sprint Graph", "Desc", "."))
    monkeypatch.setattr(
        "asec.graph.view.get_latest_architecture_package_for_project",
        lambda _conn, _project_id: {"status": "approved"},
    )
    conn.commit()

    response = handle_api_request(
        AppContext(config),
        ApiRequest(method="GET", target=f"/control-plane/graph?project_id={project_id}&graph=sprint_planning"),
    )

    assert response.status == 200
    assert response.body["requests"] == [{
        "node": "engineering_lead_generates_candidate_tasks",
        "summary": "no sprint plan has been created",
        "count": 1,
        "edge": "previous_sprint_to_candidate_tasks",
    }]


def test_api_graph_reports_worker_team_requests(monkeypatch, conn, config):
    project_id = create_project(conn, config, ProjectCreate("Worker Graph", "Desc", "."))
    monkeypatch.setattr(
        "asec.graph.view.get_worker_team",
        lambda _conn, _team_id: {"status": "running"},
    )
    monkeypatch.setattr(
        "asec.graph.view.list_all_worker_team_tasks",
        lambda _conn, _team_id: [{"status": "pending", "blocker": None}],
    )
    conn.commit()

    response = handle_api_request(
        AppContext(config),
        ApiRequest(
            method="GET",
            target=f"/control-plane/graph?project_id={project_id}&graph=worker_team_task&worker_team_id=team-1",
        ),
    )

    assert response.status == 200
    assert response.body["requests"] == [{
        "node": "execute_worker_subloop",
        "summary": "worker-team tasks await execution",
        "count": 1,
        "edge": "prepare_to_execute",
    }]


def test_api_benchmarks_returns_observed_project_snapshot(conn, config):
    project_id = create_project(conn, config, ProjectCreate("API Benchmarks", "Desc", "."))
    conn.commit()

    response = handle_api_request(
        AppContext(config),
        ApiRequest(method="GET", target=f"/control-plane/benchmarks?project_id={project_id}"),
    )

    assert response.status == 200
    assert response.body["project_id"] == project_id
    assert response.body["worker_runs"] == {"total": 0, "by_status": {}}
    assert response.body["accepted_changes"]["accepted_runs"] == 0
    assert response.body["measurement"]["status"] == "observed"


def test_api_artifact_inspection_uses_bounded_optional_preview(conn, config):
    project_id = create_project(conn, config, ProjectCreate("API Artifact", "Desc", "."))
    artifact_id = write_artifact(conn, config, "summary", "artifact details", created_by="test", project_id=project_id)
    conn.commit()

    response = handle_api_request(
        AppContext(config),
        ApiRequest(
            method="GET",
            target=f"/control-plane/artifacts/{artifact_id}?project_id={project_id}&include_preview=true",
        ),
    )

    assert response.status == 200
    assert response.body["content_available"] is True
    assert response.body["preview"] == "artifact details"


def test_api_trace_inspection_is_project_scoped(conn, config):
    project_id = create_project(conn, config, ProjectCreate("API Trace", "Desc", "."))
    event_id = record_trace_event(
        conn,
        TraceEventCreate(
            event_type="test.event",
            context=TraceContext.new_graph_run(project_id=project_id),
            actor="test",
            source="test",
            summary="trace details",
        ),
    )
    conn.commit()

    response = handle_api_request(
        AppContext(config),
        ApiRequest(method="GET", target=f"/control-plane/traces/{event_id}?project_id={project_id}"),
    )

    assert response.status == 200
    assert response.body["id"] == event_id
    assert response.body["summary"] == "trace details"


def test_api_task_inspection_includes_project_scoped_team_details(conn, config):
    project_id = create_project(conn, config, ProjectCreate("API Task", "Desc", "."))
    from asec.control.tasks import create_task

    task_id = create_task(
        conn,
        config,
        TaskCreate(
            project_id=project_id,
            title="Inspect",
            goal="Inspect task",
            owner_role="engineering_lead",
            owned_paths=["src"],
            acceptance_criteria=["task is inspectable"],
        ),
    )
    team_id = create_worker_team(conn, config, task_id=task_id)
    conn.commit()

    response = handle_api_request(
        AppContext(config),
        ApiRequest(method="GET", target=f"/control-plane/tasks/{task_id}?project_id={project_id}"),
    )

    assert response.status == 200
    assert response.body["task"]["id"] == task_id
    assert response.body["worker_teams"][0]["team"]["id"] == team_id


def test_api_hides_team_from_other_project(conn, config):
    project_id = create_project(conn, config, ProjectCreate("API Team", "Desc", "."))
    other_project_id = create_project(conn, config, ProjectCreate("Other Team", "Desc", "."))
    from asec.control.tasks import create_task

    task_id = create_task(
        conn,
        config,
        TaskCreate(
            project_id=project_id,
            title="Team",
            goal="Inspect team",
            owner_role="engineering_lead",
            owned_paths=["src"],
            acceptance_criteria=["team is inspectable"],
        ),
    )
    team_id = create_worker_team(conn, config, task_id=task_id)
    conn.commit()

    response = handle_api_request(
        AppContext(config),
        ApiRequest(method="GET", target=f"/control-plane/worker-teams/{team_id}/inspect?project_id={other_project_id}"),
    )

    assert response.status == 404
    assert response.body == {
        "error": {"code": "not_found", "message": f"worker team not found: {team_id}"}
    }


def test_api_normalizes_missing_inspection_resources_to_404(conn, config):
    app = AppContext(config)
    artifact = handle_api_request(app, ApiRequest(method="GET", target="/control-plane/artifacts/missing"))
    trace = handle_api_request(app, ApiRequest(method="GET", target="/control-plane/traces/missing"))
    task = handle_api_request(app, ApiRequest(method="GET", target="/control-plane/tasks/missing"))

    assert artifact.status == trace.status == task.status == 404
    assert artifact.body["error"]["code"] == "not_found"
    assert trace.body["error"]["code"] == "not_found"
    assert task.body["error"]["code"] == "not_found"


def test_api_tick_runs_project_scoped_control_plane_tick(conn, config):
    project_id = create_project(conn, config, ProjectCreate("API Tick", "Desc", "."))
    conn.commit()

    response = handle_api_request(
        AppContext(config),
        ApiRequest(
            method="POST",
            target="/control-plane/tick",
            body=json.dumps({"project_id": project_id, "actor": "gui"}).encode("utf-8"),
        ),
    )

    assert response.status == 200
    assert response.body["result"]["project_id"] == project_id
    assert isinstance(response.body["result"]["actions"], list)


def test_api_tick_forwards_public_execution_options(monkeypatch, conn, config):
    project_id = create_project(conn, config, ProjectCreate("API Tick Options", "Desc", "."))
    conn.commit()
    captured = {}

    class Result:
        def to_dict(self):
            return {"project_id": project_id, "actions": []}

    def fake_tick(app, **kwargs):
        captured.update(kwargs)
        return Result()

    monkeypatch.setattr(public_server, "tick", fake_tick)

    response = handle_api_request(
        AppContext(config),
        ApiRequest(
            method="POST",
            target="/control-plane/tick",
            body=json.dumps({
                "project_id": project_id,
                "dispatch_workers": True,
                "execute_planning_models": True,
                "model_sandbox": "read-only",
                "model": "gpt-5-codex",
                "model_timeout_seconds": 12.5,
                "no_worktree_isolation": True,
                "max_workers": 2,
                "max_tool_rounds": 4,
                "allow_direct_edits": True,
                "async_worker_dispatch": True,
                "background_async_worker_dispatch": True,
            }).encode("utf-8"),
        ),
    )

    assert response.status == 200
    assert captured["dispatch_workers"] is True
    assert captured["client_factory"] is not None
    assert captured["architecture_client_factory"] is not None
    assert captured["client_factory"]().model == "gpt-5-codex"
    assert captured["architecture_client_factory"]().model == "gpt-5-codex"
    assert captured["max_workers"] == 2
    assert captured["max_tool_rounds"] == 4
    assert captured["enforce_tool_loop"] is False
    assert captured["isolate_worktrees"] is False
    assert captured["async_worker_dispatch"] is True
    assert captured["background_async_worker_dispatch"] is True
    assert captured["execute_metadata"] == {
        "mode": "api_tick",
        "model_timeout_seconds": 12.5,
        "model": "gpt-5-codex",
    }


def test_api_run_executes_bounded_loop(monkeypatch, conn, config):
    project_id = create_project(conn, config, ProjectCreate("API Run", "Desc", "."))
    conn.commit()
    captured = {}

    class Result:
        def to_dict(self):
            return {"project_id": project_id, "actions": [{"type": "noop"}]}

    def fake_run(app, **kwargs):
        captured.update(kwargs)
        return [Result()]

    monkeypatch.setattr(run_job_executor, "run_app", fake_run)

    response = handle_api_request(
        AppContext(config),
        ApiRequest(
            method="POST",
            target="/control-plane/run",
            body=json.dumps({
                "project_id": project_id,
                "max_ticks": 1,
                "interval_seconds": 0.1,
                "dispatch_workers": True,
                "model_sandbox": "read-only",
            }).encode("utf-8"),
        ),
    )

    assert response.status == 200
    assert response.body["results"] == [{"project_id": project_id, "actions": [{"type": "noop"}]}]
    assert captured["max_ticks"] == 1
    assert captured["interval_seconds"] == 0.1
    assert captured["dispatch_workers"] is True
    assert captured["async_worker_dispatch"] is True
    assert captured["background_async_worker_dispatch"] is True


def test_api_run_rejects_conflicting_async_flags(config):
    response = handle_api_request(
        AppContext(config),
        ApiRequest(
            method="POST",
            target="/control-plane/run",
            body=json.dumps({
                "max_ticks": 1,
                "sync_worker_dispatch": True,
                "async_worker_dispatch": True,
            }).encode("utf-8"),
        ),
    )

    assert response.status == 400
    assert response.body == {
        "error": {
            "code": "invalid_request",
            "message": "sync_worker_dispatch cannot be combined with async_worker_dispatch",
        }
    }


def test_api_run_rejects_background_without_dispatch_workers(config):
    response = handle_api_request(
        AppContext(config),
        ApiRequest(
            method="POST",
            target="/control-plane/run",
            body=json.dumps({
                "max_ticks": 1,
                "background_async_worker_dispatch": True,
            }).encode("utf-8"),
        ),
    )

    assert response.status == 400
    assert response.body == {
        "error": {
            "code": "invalid_request",
            "message": "background async worker dispatch requires dispatch_workers",
        }
    }


def test_api_run_jobs_persist_bounded_run_results(monkeypatch, conn, config):
    project_id = create_project(conn, config, ProjectCreate("API Run Job", "Desc", "."))
    conn.commit()

    class Result:
        def to_dict(self):
            return {"project_id": project_id, "actions": [{"type": "job"}]}

    monkeypatch.setattr(run_job_executor, "run_app", lambda app, **kwargs: [Result()])

    created = handle_api_request(
        AppContext(config),
        ApiRequest(
            method="POST",
            target="/control-plane/runs",
            body=json.dumps({"project_id": project_id, "max_ticks": 1}).encode("utf-8"),
        ),
    )

    assert created.status == 201
    run_id = created.body["run"]["id"]
    assert created.body["run"]["status"] == "completed"
    assert created.body["run"]["request"]["project_id"] == project_id
    assert created.body["run"]["results"] == [{"project_id": project_id, "actions": [{"type": "job"}]}]

    shown = handle_api_request(AppContext(config), ApiRequest(method="GET", target=f"/control-plane/runs/{run_id}"))
    cancelled = handle_api_request(AppContext(config), ApiRequest(method="POST", target=f"/control-plane/runs/{run_id}/cancel"))

    assert shown.status == 200
    assert shown.body["run"]["id"] == run_id
    assert cancelled.status == 409
    assert cancelled.body["error"]["code"] == "conflict"


def test_api_run_jobs_can_queue_unbounded_cli_parity_run(monkeypatch, conn, config):
    project_id = create_project(conn, config, ProjectCreate("API Queued Run", "Desc", "."))
    conn.commit()
    called = False

    def fake_run(app, **kwargs):
        nonlocal called
        called = True
        return []

    monkeypatch.setattr(run_job_executor, "run_app", fake_run)

    created = handle_api_request(
        AppContext(config),
        ApiRequest(
            method="POST",
            target="/control-plane/runs",
            body=json.dumps({"project_id": project_id, "interval_seconds": 0.1}).encode("utf-8"),
        ),
    )

    assert created.status == 202
    assert created.body["run"]["status"] == "queued"
    assert created.body["run"]["request"]["project_id"] == project_id
    assert called is False

    run_id = created.body["run"]["id"]
    cancelled = handle_api_request(AppContext(config), ApiRequest(method="POST", target=f"/control-plane/runs/{run_id}/cancel"))
    assert cancelled.status == 200
    assert cancelled.body["run"]["status"] == "cancelled"


def test_api_run_jobs_execute_queued_run_with_bounded_override(monkeypatch, conn, config):
    project_id = create_project(conn, config, ProjectCreate("API Execute Queued Run", "Desc", "."))
    conn.commit()
    captured = {}

    class Result:
        def to_dict(self):
            return {"project_id": project_id, "actions": [{"type": "executed"}]}

    def fake_run(app, **kwargs):
        captured.update(kwargs)
        return [Result()]

    monkeypatch.setattr(run_job_executor, "run_app", fake_run)
    app = AppContext(config)
    created = handle_api_request(
        app,
        ApiRequest(
            method="POST",
            target="/control-plane/runs",
            body=json.dumps({"project_id": project_id, "interval_seconds": 0.1}).encode("utf-8"),
        ),
    )
    run_id = created.body["run"]["id"]

    executed = handle_api_request(
        app,
        ApiRequest(
            method="POST",
            target=f"/control-plane/runs/{run_id}/execute",
            body=json.dumps({"max_ticks": 1}).encode("utf-8"),
        ),
    )

    assert executed.status == 200
    assert executed.body["run"]["status"] == "completed"
    assert executed.body["run"]["request"]["max_ticks"] == 1
    assert executed.body["run"]["results"] == [{"project_id": project_id, "actions": [{"type": "executed"}]}]
    assert captured["max_ticks"] == 1


def test_api_run_jobs_execute_queued_batch_with_bounded_override(monkeypatch, conn, config):
    project_id = create_project(conn, config, ProjectCreate("API Execute Queued Batch", "Desc", "."))
    conn.commit()
    captured: list[dict[str, object]] = []

    class Result:
        def to_dict(self):
            return {"project_id": project_id, "actions": [{"type": "batch"}]}

    def fake_run(app, **kwargs):
        captured.append(kwargs)
        return [Result()]

    monkeypatch.setattr(run_job_executor, "run_app", fake_run)
    app = AppContext(config)
    for interval_seconds in (0.1, 0.2):
        created = handle_api_request(
            app,
            ApiRequest(
                method="POST",
                target="/control-plane/runs",
                body=json.dumps({"project_id": project_id, "interval_seconds": interval_seconds}).encode("utf-8"),
            ),
        )
        assert created.status == 202

    drained = handle_api_request(
        app,
        ApiRequest(
            method="POST",
            target="/control-plane/runs/execute-queued",
            body=json.dumps({"project_id": project_id, "max_ticks": 1, "limit": 2}).encode("utf-8"),
        ),
    )

    assert drained.status == 200
    assert len(drained.body["executed"]) == 2
    assert drained.body["failed"] == []
    assert {run["status"] for run in drained.body["executed"]} == {"completed"}
    assert [call["max_ticks"] for call in captured] == [1, 1]


def test_api_run_jobs_execute_queued_batch_records_per_job_failures(monkeypatch, conn, config):
    project_id = create_project(conn, config, ProjectCreate("API Execute Queued Failure Batch", "Desc", "."))
    conn.commit()

    def fail_run(app, **kwargs):
        raise RuntimeError("batch run failed")

    monkeypatch.setattr(run_job_executor, "run_app", fail_run)
    app = AppContext(config)
    created = handle_api_request(
        app,
        ApiRequest(
            method="POST",
            target="/control-plane/runs",
            body=json.dumps({"project_id": project_id}).encode("utf-8"),
        ),
    )

    drained = handle_api_request(
        app,
        ApiRequest(
            method="POST",
            target="/control-plane/runs/execute-queued",
            body=json.dumps({"project_id": project_id, "max_ticks": 1}).encode("utf-8"),
        ),
    )

    assert drained.status == 200
    assert drained.body["executed"] == []
    assert drained.body["failed"] == [{"run_id": created.body["run"]["id"], "error": "batch run failed"}]
    shown = handle_api_request(app, ApiRequest(method="GET", target=f"/control-plane/runs/{created.body['run']['id']}"))
    assert shown.body["run"]["status"] == "failed"
    assert shown.body["run"]["error"] == "batch run failed"


def test_api_run_jobs_reject_unbounded_queued_batch_execution(conn, config):
    project_id = create_project(conn, config, ProjectCreate("API Unbounded Batch Execute", "Desc", "."))
    conn.commit()

    response = handle_api_request(
        AppContext(config),
        ApiRequest(
            method="POST",
            target="/control-plane/runs/execute-queued",
            body=json.dumps({"project_id": project_id}).encode("utf-8"),
        ),
    )

    assert response.status == 400
    assert response.body == {"error": {"code": "invalid_request", "message": "max_ticks is required"}}


def test_api_run_jobs_reject_unbounded_http_execution(conn, config):
    project_id = create_project(conn, config, ProjectCreate("API Unbounded Execute", "Desc", "."))
    conn.commit()
    app = AppContext(config)
    created = handle_api_request(
        app,
        ApiRequest(
            method="POST",
            target="/control-plane/runs",
            body=json.dumps({"project_id": project_id}).encode("utf-8"),
        ),
    )
    run_id = created.body["run"]["id"]

    executed = handle_api_request(app, ApiRequest(method="POST", target=f"/control-plane/runs/{run_id}/execute", body=b"{}"))

    assert executed.status == 400
    assert executed.body == {
        "error": {
            "code": "invalid_request",
            "message": "max_ticks is required to execute a queued run job over HTTP",
        }
    }


def test_api_run_jobs_reject_restart_of_completed_job(monkeypatch, conn, config):
    project_id = create_project(conn, config, ProjectCreate("API Completed Execute", "Desc", "."))
    conn.commit()

    class Result:
        def to_dict(self):
            return {"project_id": project_id, "actions": []}

    monkeypatch.setattr(run_job_executor, "run_app", lambda app, **kwargs: [Result()])
    app = AppContext(config)
    created = handle_api_request(
        app,
        ApiRequest(
            method="POST",
            target="/control-plane/runs",
            body=json.dumps({"project_id": project_id, "max_ticks": 1}).encode("utf-8"),
        ),
    )
    run_id = created.body["run"]["id"]

    executed = handle_api_request(
        app,
        ApiRequest(method="POST", target=f"/control-plane/runs/{run_id}/execute", body=json.dumps({"max_ticks": 1}).encode("utf-8")),
    )

    assert executed.status == 409
    assert executed.body["error"]["code"] == "conflict"


def test_api_run_jobs_record_failure_from_executor(monkeypatch, conn, config):
    project_id = create_project(conn, config, ProjectCreate("API Failed Run Job", "Desc", "."))
    conn.commit()

    def fail_run(app, **kwargs):
        raise RuntimeError("run failed")

    monkeypatch.setattr(run_job_executor, "run_app", fail_run)
    app = AppContext(config)
    created = handle_api_request(
        app,
        ApiRequest(
            method="POST",
            target="/control-plane/runs",
            body=json.dumps({"project_id": project_id, "max_ticks": 1}).encode("utf-8"),
        ),
    )

    assert created.status == 500
    runs = conn.execute("SELECT id, status, error FROM api_run_jobs").fetchall()
    assert len(runs) == 1
    assert runs[0]["status"] == "failed"
    assert runs[0]["error"] == "run failed"


def test_api_run_jobs_reject_invalid_max_ticks(config):
    response = handle_api_request(
        AppContext(config),
        ApiRequest(method="POST", target="/control-plane/runs", body=json.dumps({"max_ticks": 0}).encode("utf-8")),
    )

    assert response.status == 400
    assert response.body == {"error": {"code": "invalid_request", "message": "max_ticks must be at least 1"}}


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
