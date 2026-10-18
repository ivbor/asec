from __future__ import annotations

import json

from asec.control.models import ProjectCreate
from asec.control.projects import create_project
from asec.interfaces.api import public_server
from asec.interfaces.api import run_job_executor
from asec.interfaces.api import ApiRequest
from asec.runtime.app import AppContext
from tests.interfaces.test_api_routes import handle_api_request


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

    async def fake_tick(app, **kwargs):
        captured.update(kwargs)
        return Result()

    monkeypatch.setattr(public_server, "tick_async", fake_tick)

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

    async def fake_run(app, **kwargs):
        captured.update(kwargs)
        return [Result()]

    monkeypatch.setattr(run_job_executor, "run_app_async", fake_run)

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


def test_api_run_rejects_sync_worker_dispatch(config):
    response = handle_api_request(
        AppContext(config),
        ApiRequest(
            method="POST",
            target="/control-plane/run",
            body=json.dumps({
                "max_ticks": 1,
                "sync_worker_dispatch": True,
            }).encode("utf-8"),
        ),
    )

    assert response.status == 400
    assert response.body == {
        "error": {
            "code": "invalid_request",
            "message": "sync_worker_dispatch is no longer supported on main execution surfaces",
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

    async def fake_run(app, **kwargs):
        return [Result()]

    monkeypatch.setattr(run_job_executor, "run_app_async", fake_run)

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

    async def fake_run(app, **kwargs):
        nonlocal called
        called = True
        return []

    monkeypatch.setattr(run_job_executor, "run_app_async", fake_run)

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

    async def fake_run(app, **kwargs):
        captured.update(kwargs)
        return [Result()]

    monkeypatch.setattr(run_job_executor, "run_app_async", fake_run)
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

    async def fake_run(app, **kwargs):
        captured.append(kwargs)
        return [Result()]

    monkeypatch.setattr(run_job_executor, "run_app_async", fake_run)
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

    async def fail_run(app, **kwargs):
        raise RuntimeError("batch run failed")

    monkeypatch.setattr(run_job_executor, "run_app_async", fail_run)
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

    async def fake_run(app, **kwargs):
        return [Result()]

    monkeypatch.setattr(run_job_executor, "run_app_async", fake_run)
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

    async def fail_run(app, **kwargs):
        raise RuntimeError("run failed")

    monkeypatch.setattr(run_job_executor, "run_app_async", fail_run)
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
