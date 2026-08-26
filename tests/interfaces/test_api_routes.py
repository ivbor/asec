from __future__ import annotations

import json

import asec.interfaces.api.routes as api_routes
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

    assert response.status == 400
    assert response.body == {
        "error": {"code": "invalid_request", "message": f"worker team not found: {team_id}"}
    }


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
