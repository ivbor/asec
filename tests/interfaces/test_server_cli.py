import asyncio
import json

from asec.cli import build_parser
from asec.interfaces.cli import server as server_cli
from asec.model_clients.codex_cli import CodexCliClient
from asec.policies import product_mvp_scenarios, scenario_task
from asec.worker.models import WorkerResultCreate, WorkerRunCreate
from asec.worker.workers import create_worker_run, submit_worker_result
from tests.worker.test_workers import create_ready_task_with_context


def test_server_cli_is_registered():
    parser = build_parser()
    tick_args = parser.parse_args(
        [
            "server",
            "tick",
            "--project-id",
            "project-1",
            "--actor",
            "orchestrator",
            "--dispatch-workers",
            "--execute-model",
            "--execute-planning-models",
            "--model-sandbox",
            "danger-full-access",
            "--model",
            "gpt-5-codex",
            "--max-workers",
            "2",
            "--max-tool-rounds",
            "4",
            "--model-timeout-seconds",
            "17",
            "--allow-direct-edits",
            "--no-worktree-isolation",
        ]
    )
    run_args = parser.parse_args(
        [
            "server",
            "run",
            "--project-id",
            "project-1",
            "--interval",
            "0.25",
            "--max-ticks",
            "3",
            "--dispatch-workers",
            "--execute-planning-models",
            "--model-sandbox",
            "workspace-write",
            "--model",
            "codex-mini-latest",
            "--max-workers",
            "2",
            "--model-timeout-seconds",
            "18",
        ]
    )
    status_args = parser.parse_args(["server", "status", "--project-id", "project-1"])
    jobs_args = parser.parse_args(["server", "async-jobs", "--project-id", "project-1", "--status", "failed"])
    retry_args = parser.parse_args(["server", "async-job", "retry", "job-1", "--actor", "operator"])
    abandon_args = parser.parse_args(
        ["server", "async-job", "abandon", "job-1", "--reason", "stale job", "--actor", "operator"]
    )
    recover_args = parser.parse_args(
        ["server", "async-job", "recover", "job-1", "--reason", "stale running job", "--actor", "operator"]
    )

    assert tick_args.func.__name__ == "cmd_server_tick"
    assert tick_args.project_id == "project-1"
    assert tick_args.dispatch_workers is True
    assert not hasattr(tick_args, "async_worker_dispatch")
    assert not hasattr(tick_args, "background_async_worker_dispatch")
    assert not hasattr(tick_args, "sync_worker_dispatch")
    assert tick_args.execute_model is True
    assert tick_args.execute_planning_models is True
    assert tick_args.model_sandbox == "danger-full-access"
    assert tick_args.model == "gpt-5-codex"
    assert tick_args.max_workers == 2
    assert tick_args.max_tool_rounds == 4
    assert tick_args.model_timeout_seconds == 17
    assert tick_args.allow_direct_edits is True
    assert tick_args.no_worktree_isolation is True
    assert run_args.func.__name__ == "cmd_server_run"
    assert run_args.interval == 0.25
    assert run_args.max_ticks == 3
    assert run_args.execute_model is False
    assert not hasattr(run_args, "async_worker_dispatch")
    assert not hasattr(run_args, "background_async_worker_dispatch")
    assert not hasattr(run_args, "sync_worker_dispatch")
    assert run_args.execute_planning_models is True
    assert run_args.model_sandbox == "workspace-write"
    assert run_args.model == "codex-mini-latest"
    assert run_args.model_timeout_seconds == 18
    assert run_args.allow_direct_edits is False
    assert run_args.no_worktree_isolation is False
    assert status_args.func.__name__ == "cmd_server_status"
    assert status_args.project_id == "project-1"
    assert jobs_args.func.__name__ == "cmd_server_async_jobs"
    assert jobs_args.project_id == "project-1"
    assert jobs_args.status == "failed"
    assert retry_args.func.__name__ == "cmd_server_async_job_retry"
    assert retry_args.job_id == "job-1"
    assert retry_args.actor == "operator"
    assert abandon_args.func.__name__ == "cmd_server_async_job_abandon"
    assert abandon_args.job_id == "job-1"
    assert abandon_args.reason == "stale job"
    assert abandon_args.actor == "operator"
    assert recover_args.func.__name__ == "cmd_server_async_job_recover"
    assert recover_args.job_id == "job-1"
    assert recover_args.reason == "stale running job"
    assert recover_args.actor == "operator"


def test_server_cli_rejects_permissive_model_sandbox_without_worktree_isolation():
    parser = build_parser()
    args = parser.parse_args(
        [
            "server",
            "tick",
            "--project-id",
            "project-1",
            "--dispatch-workers",
            "--execute-model",
            "--model-sandbox",
            "danger-full-access",
            "--no-worktree-isolation",
        ]
    )

    try:
        asyncio.run(args.func(args))
    except SystemExit as exc:
        assert "worktree isolation" in str(exc)
    else:
        raise AssertionError("expected SystemExit")


def test_server_cli_rejects_permissive_model_sandbox_without_execute_model_flag():
    parser = build_parser()
    args = parser.parse_args(
        [
            "server",
            "tick",
            "--project-id",
            "project-1",
            "--dispatch-workers",
            "--model-sandbox",
            "danger-full-access",
            "--no-worktree-isolation",
        ]
    )

    try:
        asyncio.run(args.func(args))
    except SystemExit as exc:
        assert "worktree isolation" in str(exc)
    else:
        raise AssertionError("expected SystemExit")


def test_server_status_includes_product_validation(conn, config, capsys):
    project_id, task_id, _ = create_ready_task_with_context(conn, config)
    scenario = product_mvp_scenarios()[0]
    run_id = create_worker_run(
        conn,
        config,
        WorkerRunCreate(task_id=task_id, metadata=scenario_task(scenario)["metadata"]),
        actor="worker",
    )
    submit_worker_result(
        conn,
        config,
        WorkerResultCreate(
            worker_run_id=run_id,
            changed_files=["pkg/module.py"],
            tests_run=["pytest tests/test_module.py"],
            test_status="passed",
            acceptance_criteria_coverage=["module behavior preserved"],
        ),
        actor="worker",
    )
    conn.commit()
    parser = build_parser()
    args = parser.parse_args(["--root", str(config.root), "server", "status", "--project-id", project_id])

    server_cli.cmd_server_status(args)

    output = json.loads(capsys.readouterr().out)
    assert output["product_validation"]["satisfied"] is False
    by_id = {result["scenario_id"]: result for result in output["product_validation"]["results"]}
    assert by_id["refactor_large_module"]["satisfied"] is True


def test_server_run_rejects_removed_background_async_flag(capsys):
    parser = build_parser()

    try:
        parser.parse_args(["server", "run", "--background-async-worker-dispatch"])
    except SystemExit:
        error_output = capsys.readouterr().err
    else:
        raise AssertionError("expected SystemExit")

    assert "--background-async-worker-dispatch" in error_output


def test_server_run_rejects_worker_dispatch_without_project_id():
    parser = build_parser()
    args = parser.parse_args(["server", "run", "--dispatch-workers"])

    try:
        asyncio.run(args.func(args))
    except SystemExit as exc:
        assert "requires --project-id" in str(exc)
    else:
        raise AssertionError("expected SystemExit")


def test_server_run_rejects_sync_worker_dispatch_option(capsys):
    parser = build_parser()

    try:
        parser.parse_args(["server", "run", "--dispatch-workers", "--async-worker-dispatch", "--sync-worker-dispatch"])
    except SystemExit:
        error_output = capsys.readouterr().err
    else:
        raise AssertionError("expected SystemExit")

    assert "--sync-worker-dispatch" in error_output

    try:
        parser.parse_args(["server", "run", "--help"])
    except SystemExit:
        help_output = capsys.readouterr().out
    else:
        raise AssertionError("expected SystemExit")

    assert "--sync-worker-dispatch" not in help_output


def test_server_tick_passes_planning_model_factories_when_enabled(monkeypatch):
    parser = build_parser()
    args = parser.parse_args(
        [
            "server",
            "tick",
            "--execute-planning-models",
            "--model",
            "gpt-5-codex",
            "--model-timeout-seconds",
            "11",
        ]
    )
    captured = {}

    class FakeConnection:
        def __enter__(self):
            return self

        def __exit__(self, exc_type, exc, tb):
            return False

    class FakeResult:
        def to_dict(self):
            return {"actions": []}

    async def fake_run_main_tick(conn, config, **kwargs):
        captured.update(kwargs)
        return FakeResult()

    monkeypatch.setattr(server_cli, "conn_from_args", lambda _args: ("config", FakeConnection()))
    monkeypatch.setattr(server_cli, "run_main_tick_async", fake_run_main_tick)

    asyncio.run(args.func(args))

    assert captured["client_factory"] is None
    assert captured["team_lead_client_factory"] is None
    assert isinstance(captured["architecture_client_factory"](), CodexCliClient)
    assert isinstance(captured["engineering_lead_client_factory"](), CodexCliClient)
    assert isinstance(captured["sprint_planner_client_factory"](), CodexCliClient)
    assert captured["architecture_client_factory"]().timeout_seconds == 11
    assert captured["architecture_client_factory"]().model == "gpt-5-codex"


def test_server_tick_passes_async_worker_dispatch_and_tool_loop_policy(monkeypatch):
    parser = build_parser()
    args = parser.parse_args(
        [
            "server",
            "tick",
            "--project-id",
            "project-1",
            "--dispatch-workers",
            "--allow-direct-edits",
            "--model-sandbox",
            "read-only",
        ]
    )
    captured = {}

    class FakeConnection:
        def __enter__(self):
            return self

        def __exit__(self, exc_type, exc, tb):
            return False

    class FakeResult:
        def to_dict(self):
            return {"actions": []}

    async def fake_run_main_tick(conn, config, **kwargs):
        captured.update(kwargs)
        return FakeResult()

    monkeypatch.setattr(server_cli, "conn_from_args", lambda _args: ("config", FakeConnection()))
    monkeypatch.setattr(server_cli, "run_main_tick_async", fake_run_main_tick)

    asyncio.run(args.func(args))

    assert captured["dispatch_workers"] is True
    assert captured["async_worker_dispatch"] is True
    assert captured["enforce_tool_loop"] is False
    assert isinstance(captured["client_factory"](), CodexCliClient)
    assert isinstance(captured["team_lead_client_factory"](), CodexCliClient)


def test_server_run_uses_background_async_loop_by_default_for_worker_dispatch(monkeypatch):
    parser = build_parser()
    args = parser.parse_args(
        [
            "server",
            "run",
            "--project-id",
            "project-1",
            "--dispatch-workers",
            "--model-sandbox",
            "read-only",
            "--max-ticks",
            "1",
        ]
    )
    captured = {}

    class FakeConnection:
        def __enter__(self):
            return self

        def __exit__(self, exc_type, exc, tb):
            return False

    class FakeResult:
        def to_dict(self):
            return {"actions": []}

    async def fake_run_main_loop_async(conn, config, **kwargs):
        captured.update(kwargs)
        return [FakeResult()]

    monkeypatch.setattr(server_cli, "conn_from_args", lambda _args: ("config", FakeConnection()))
    monkeypatch.setattr(server_cli, "run_main_loop_async", fake_run_main_loop_async)

    asyncio.run(args.func(args))

    assert captured["dispatch_workers"] is True
    assert captured["async_worker_dispatch"] is True
    assert captured["background_async_worker_dispatch"] is True
    assert isinstance(captured["client_factory"](), CodexCliClient)


def test_server_run_without_worker_dispatch_uses_async_loop(monkeypatch):
    parser = build_parser()
    args = parser.parse_args(
        [
            "server",
            "run",
            "--project-id",
            "project-1",
            "--model-sandbox",
            "read-only",
            "--max-ticks",
            "1",
        ]
    )
    captured = {}

    class FakeConnection:
        def __enter__(self):
            return self

        def __exit__(self, exc_type, exc, tb):
            return False

    class FakeResult:
        def to_dict(self):
            return {"actions": []}

    async def fake_run_main_loop_async(conn, config, **kwargs):
        captured.update(kwargs)
        return [FakeResult()]

    monkeypatch.setattr(server_cli, "conn_from_args", lambda _args: ("config", FakeConnection()))
    monkeypatch.setattr(server_cli, "run_main_loop_async", fake_run_main_loop_async)

    asyncio.run(args.func(args))

    assert captured["dispatch_workers"] is False
    assert captured["async_worker_dispatch"] is False
    assert captured["client_factory"] is None


def test_server_async_jobs_filters_by_project_and_status(monkeypatch, capsys):
    parser = build_parser()
    args = parser.parse_args(["server", "async-jobs", "--project-id", "project-1", "--status", "queued"])
    captured = {}

    class FakeConnection:
        def __enter__(self):
            return self

        def __exit__(self, exc_type, exc, tb):
            return False

    def fake_list_jobs(conn, **kwargs):
        captured.update(kwargs)
        return [{"id": "job-1", "status": "queued"}]

    monkeypatch.setattr(server_cli, "conn_from_args", lambda _args: ("config", FakeConnection()))
    monkeypatch.setattr(server_cli, "list_async_dispatch_jobs", fake_list_jobs)

    args.func(args)

    assert captured == {"project_id": "project-1", "status": "queued"}
    assert '"job-1"' in capsys.readouterr().out


def test_server_async_job_retry_queues_new_job(monkeypatch, capsys):
    parser = build_parser()
    args = parser.parse_args(["server", "async-job", "retry", "failed-job", "--actor", "operator"])
    captured = {}

    class FakeConnection:
        def __enter__(self):
            return self

        def __exit__(self, exc_type, exc, tb):
            return False

    def fake_retry(conn, config, job_id, **kwargs):
        captured.update({"config": config, "job_id": job_id, **kwargs})
        return "retry-job"

    monkeypatch.setattr(server_cli, "conn_from_args", lambda _args: ("config", FakeConnection()))
    monkeypatch.setattr(server_cli, "retry_failed_async_dispatch_job", fake_retry)

    args.func(args)

    assert captured == {"config": "config", "job_id": "failed-job", "actor": "operator"}
    output = capsys.readouterr().out
    assert '"job_id": "retry-job"' in output
    assert '"retry_of": "failed-job"' in output


def test_server_async_job_abandon_marks_job_abandoned(monkeypatch, capsys):
    parser = build_parser()
    args = parser.parse_args(
        ["server", "async-job", "abandon", "queued-job", "--reason", "operator cancelled", "--actor", "operator"]
    )
    captured = {}

    class FakeConnection:
        def __enter__(self):
            return self

        def __exit__(self, exc_type, exc, tb):
            return False

    def fake_abandon(conn, config, job_id, **kwargs):
        captured.update({"config": config, "job_id": job_id, **kwargs})

    monkeypatch.setattr(server_cli, "conn_from_args", lambda _args: ("config", FakeConnection()))
    monkeypatch.setattr(server_cli, "abandon_async_dispatch_job", fake_abandon)

    args.func(args)

    assert captured == {
        "config": "config",
        "job_id": "queued-job",
        "reason": "operator cancelled",
        "actor": "operator",
    }
    output = capsys.readouterr().out
    assert '"job_id": "queued-job"' in output
    assert '"status": "abandoned"' in output


def test_server_async_job_recover_queues_replacement_job(monkeypatch, capsys):
    parser = build_parser()
    args = parser.parse_args(
        ["server", "async-job", "recover", "running-job", "--reason", "worker disappeared", "--actor", "operator"]
    )
    captured = {}

    class FakeConnection:
        def __enter__(self):
            return self

        def __exit__(self, exc_type, exc, tb):
            return False

    def fake_recover(conn, config, job_id, **kwargs):
        captured.update({"config": config, "job_id": job_id, **kwargs})
        return "recovery-job"

    monkeypatch.setattr(server_cli, "conn_from_args", lambda _args: ("config", FakeConnection()))
    monkeypatch.setattr(server_cli, "recover_running_async_dispatch_job", fake_recover)

    args.func(args)

    assert captured == {
        "config": "config",
        "job_id": "running-job",
        "reason": "worker disappeared",
        "actor": "operator",
    }
    output = capsys.readouterr().out
    assert '"job_id": "recovery-job"' in output
    assert '"recovery_of": "running-job"' in output
