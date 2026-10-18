import asyncio
from pathlib import Path

import pytest

from asec.model_clients.base import ModelRequest, ModelResponse
from asec.monitoring.runtime_logs import list_runtime_logs
from asec.storage.db import connection_scope
from asec.worker.model_calls import worker_model_request
from asec.worker.model_calls import complete_worker_model_with_trace_async


class SlowModelClient:
    async def complete(self, request: ModelRequest) -> ModelResponse:
        await asyncio.sleep(0.08)
        return ModelResponse(content='{"worker_result": {"test_status": "not_run"}}', exit_code=0, model="slow")


class CancelledModelClient:
    async def complete(self, request: ModelRequest) -> ModelResponse:
        raise asyncio.CancelledError()


class OperatorInterrupt(BaseException):
    pass


class OperatorInterruptedModelClient:
    async def complete(self, request: ModelRequest) -> ModelResponse:
        await asyncio.sleep(0.02)
        raise OperatorInterrupt("operator requested stop")


def test_worker_model_request_selects_model_and_effort_from_task_description(tmp_path):
    request = worker_model_request(
        "SYSTEM",
        "PROMPT",
        Path(tmp_path),
        task_id="task-1",
        worker_run_id="run-1",
        isolate_worktree=False,
        tool_round=1,
        task_description=(
            "Build a greenfield frontend plugin SDK with API storage migrations, "
            "visual regression benchmarks, and security review."
        ),
        available_models={"fast": "fast-model", "balanced": "balanced-model", "deep": "deep-model"},
    )

    assert request.model == "deep-model"
    assert request.reasoning_effort == "high"
    assert request.metadata["model_tier"] == "deep"
    assert request.metadata["selected_model"] == "deep-model"
    assert "high-complexity signals" in request.metadata["model_selection_reasons"]


def test_worker_model_request_defaults_to_effort_without_model_catalog(tmp_path):
    request = worker_model_request(
        "SYSTEM",
        "PROMPT",
        Path(tmp_path),
        task_id="task-1",
        worker_run_id="run-1",
        isolate_worktree=False,
        tool_round=None,
        task_description="Fix worker tool handling and update tests.",
    )

    assert request.model is None
    assert request.reasoning_effort == "medium"
    assert request.metadata["model_tier"] == "balanced"


def test_worker_model_request_records_estimated_prompt_tokens_and_heartbeat(tmp_path):
    request = worker_model_request(
        "SYSTEM",
        "PROMPT",
        Path(tmp_path),
        task_id="task-1",
        worker_run_id="run-1",
        isolate_worktree=False,
        tool_round=2,
        model_timeout_seconds=20,
        model_heartbeat_seconds=5,
        task_description="Implement a database migration and test it.",
        available_models={"deep": "deep-model"},
    )

    assert request.metadata["selected_model"] == "deep-model"
    assert int(request.metadata["estimated_prompt_tokens"]) > 0
    assert request.metadata["model_timeout_seconds"] == "20"
    assert request.metadata["model_heartbeat_seconds"] == "5"


def test_worker_model_call_writes_durable_heartbeat_while_in_flight(conn, config):
    async def run_call():
        request = worker_model_request(
            "SYSTEM",
            "PROMPT",
            Path(config.root),
            task_id="task-1",
            worker_run_id="run-1",
            isolate_worktree=False,
            tool_round=1,
            model_timeout_seconds=20,
            model_heartbeat_seconds=0.01,
            task_description="Implement a large billing module.",
            available_models={"deep": "deep-model"},
        )
        task = asyncio.create_task(
            complete_worker_model_with_trace_async(
                conn,
                config,
                SlowModelClient(),
                request,
                project_id="project-1",
                task_id="task-1",
                worker_run_id="run-1",
                worker_team_id="team-1",
                worker_team_task_id="team-task-1",
                actor="worker",
            )
        )
        await asyncio.sleep(0.04)
        with connection_scope(config) as read_conn:
            in_flight_logs = list_runtime_logs(read_conn, log_type="model_call")
        assert any(log["action_type"] == "worker_model_started" for log in in_flight_logs)
        assert any(log["action_type"] == "worker_model_heartbeat" for log in in_flight_logs)
        await task

    asyncio.run(run_call())


def test_worker_model_call_records_interruption_before_reraising(conn, config):
    request = worker_model_request(
        "SYSTEM",
        "PROMPT",
        Path(config.root),
        task_id="task-1",
        worker_run_id="run-1",
        isolate_worktree=False,
        tool_round=1,
        model_timeout_seconds=20,
        model_heartbeat_seconds=0.01,
        task_description="Implement a large billing module.",
        available_models={"deep": "deep-model"},
    )

    async def run_call():
        with pytest.raises(asyncio.CancelledError):
            await complete_worker_model_with_trace_async(
                conn,
                config,
                CancelledModelClient(),
                request,
                project_id="project-1",
                task_id="task-1",
                worker_run_id="run-1",
                worker_team_id="team-1",
                worker_team_task_id="team-task-1",
                actor="worker",
            )

    asyncio.run(run_call())

    with connection_scope(config) as read_conn:
        logs = list_runtime_logs(read_conn, log_type="model_call")
    interrupted = [log for log in logs if log["action_type"] == "worker_model_interrupted"]
    assert interrupted
    assert interrupted[-1]["status"] == "interrupted"
    assert interrupted[-1]["metadata"]["interruption_class"] == "CancelledError"
    assert interrupted[-1]["metadata"]["recommended_recovery_action"] == "retry_worker_model_invocation"
    assert interrupted[-1]["metadata"]["result_persisted"] is False
    assert interrupted[-1]["metadata"]["prompt_sha256"]
    assert interrupted[-1]["metadata"]["working_directory"] == str(config.root)
    assert interrupted[-1]["payload_ref"] is not None


def test_worker_model_call_records_full_debug_envelope_for_base_exception(conn, config):
    request = worker_model_request(
        "SYSTEM",
        "PROMPT",
        Path(config.root),
        task_id="task-1",
        worker_run_id="run-1",
        isolate_worktree=False,
        tool_round=3,
        model_timeout_seconds=20,
        model_heartbeat_seconds=0.005,
        task_description="Build a greenfield database migration with security, API storage, and benchmark coverage.",
        available_models={"balanced": "balanced-model", "deep": "deep-model"},
    )

    async def run_call():
        with pytest.raises(OperatorInterrupt):
            await complete_worker_model_with_trace_async(
                conn,
                config,
                OperatorInterruptedModelClient(),
                request,
                project_id="project-1",
                task_id="task-1",
                worker_run_id="run-1",
                worker_team_id="team-1",
                worker_team_task_id="team-task-1",
                actor="worker",
            )

    asyncio.run(run_call())

    with connection_scope(config) as read_conn:
        logs = list_runtime_logs(read_conn, log_type="model_call")
    interrupted = [log for log in logs if log["action_type"] == "worker_model_interrupted"]
    assert interrupted
    metadata = interrupted[-1]["metadata"]
    expected = {
        "worker_run_id": "run-1",
        "worker_team_id": "team-1",
        "worker_team_task_id": "team-task-1",
        "tool_round": "3",
        "selected_model": "deep-model",
        "request_model": "deep-model",
        "request_reasoning_effort": "high",
        "interruption_class": "OperatorInterrupt",
        "interruption_message": "operator requested stop",
        "recommended_recovery_action": "retry_worker_model_invocation",
        "recovery_scope": "model_invocation",
        "retryable": True,
        "result_persisted": False,
        "working_directory": str(config.root),
    }
    for key, value in expected.items():
        assert metadata[key] == value
    assert metadata["prompt_chars"] == len("PROMPT")
    assert metadata["system_prompt_chars"] == len("SYSTEM")
    assert metadata["heartbeat_count"] >= 1
    assert metadata["last_heartbeat_elapsed_seconds"] is not None
    assert interrupted[-1]["payload_ref"] is not None
