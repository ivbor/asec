from __future__ import annotations

import json

from asec.control.models import ProjectCreate, TaskCreate
from asec.control.projects import create_project
from asec.control.tasks import create_task
from asec.interfaces.api import ApiRequest
from asec.runtime.app import AppContext
from asec.worker.async_dispatch_jobs import AsyncDispatchJobCreate, create_async_dispatch_job
from asec.worker.worker_teams import create_worker_team
from asec.monitoring.artifacts import write_artifact
from asec.tracing import TraceContext, TraceEventCreate, record_trace_event
from tests.interfaces.test_api_routes import handle_api_request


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
