import asyncio
import json

from asec.tracing import list_trace_events
from asec.worker.worker_subloops import (
    execute_worker_subloop_attempt_async,
    get_worker_subloop,
    list_worker_attempts,
    run_worker_subloop_until_terminal_async,
)
from asec.worker.workers import get_worker_run
from tests.worker.test_worker_execution import _copy_worker_prompt
from tests.worker.test_worker_subloops import AsyncSequenceClient
from tests.worker.test_workers import create_ready_task_with_context


def test_worker_subloop_run_async_retries_until_local_success(conn, config):
    _copy_worker_prompt(config)
    _, task_id, _ = create_ready_task_with_context(conn, config)
    incomplete = json.dumps(
        {
            "worker_result": {
                "changed_files": ["pkg/module.py"],
                "tests_run": [],
                "test_status": "not_run",
                "failures": [],
                "acceptance_criteria_coverage": ["implementation changed"],
            }
        }
    )
    complete = json.dumps(
        {
            "worker_result": {
                "changed_files": [],
                "tests_run": ["pytest tests/test_workers.py"],
                "test_status": "passed",
                "failures": [],
                "acceptance_criteria_coverage": ["retry addressed local review"],
            }
        }
    )
    client = AsyncSequenceClient(
        [incomplete, complete],
        edits=[{"pkg/module.py": "def run():\n    return 'attempt-1'\n"}, {}],
        root=config.root,
    )

    result = asyncio.run(
        run_worker_subloop_until_terminal_async(
            conn,
            config,
            task_id=task_id,
            client=client,
            plan={"summary": "Run async local worker subloop."},
            enforce_tool_loop=False,
        )
    )

    attempts = list_worker_attempts(conn, result.worker_subloop_id)
    assert result.status == "succeeded"
    assert len(result.attempt_results) == 2
    assert len(result.review_ids) == 2
    assert [attempt["status"] for attempt in attempts] == ["retry_requested", "succeeded"]
    assert attempts[0]["metadata"]["execution_mode"] == "async"
    assert get_worker_subloop(conn, result.worker_subloop_id)["status"] == "succeeded"
    assert "Provide passing test evidence" in client.requests[1].prompt
    assert "subloop_retry" in client.requests[1].prompt
    trace_events = list_trace_events(conn, task_id=task_id)
    async_attempt_events = [
        event for event in trace_events if event["source"] == "worker_subloop.async_attempt"
    ]
    assert [event["event_type"] for event in async_attempt_events] == [
        "worker_subloop.attempt.started",
        "worker_subloop.attempt.finished",
        "worker_subloop.attempt.started",
        "worker_subloop.attempt.finished",
    ]
    assert [event["metadata"]["execution_mode"] for event in async_attempt_events] == ["async"] * 4


def test_worker_subloop_attempt_async_runs_supervised_tool_loop(conn, config):
    _copy_worker_prompt(config)
    _, task_id, _ = create_ready_task_with_context(conn, config)
    content = json.dumps(
        {
            "tool_execution_requests": [
                {
                    "tool_name": "write_file",
                    "arguments": {"path": "pkg/module.py", "content": "def run():\n    return 'async subloop tool'\n"},
                    "working_directory": ".",
                }
            ],
            "worker_result": {
                "tests_run": [],
                "test_status": "not_run",
                "failures": [],
                "acceptance_criteria_coverage": ["implementation changed"],
            },
        }
    )
    final_content = json.dumps(
        {
            "tool_execution_requests": [],
            "worker_result": {
                "tests_run": [],
                "test_status": "not_run",
                "failures": [],
                "acceptance_criteria_coverage": ["implementation changed"],
                "notes": "Async supervised tool completed.",
            },
        }
    )

    result = asyncio.run(
        execute_worker_subloop_attempt_async(
            conn,
            config,
            task_id=task_id,
            client=AsyncSequenceClient([content, final_content]),
            enforce_tool_loop=True,
        )
    )

    attempts = list_worker_attempts(conn, result.worker_subloop_id)
    assert result.attempt_status == "submitted"
    assert attempts[0]["status"] == "submitted"
    assert attempts[0]["metadata"]["changed_files"] == ["pkg/module.py"]
    assert (config.root / "pkg" / "module.py").read_text(encoding="utf-8") == "def run():\n    return 'async subloop tool'\n"
    tool_request_ids = get_worker_run(conn, result.worker_execution.worker_run_id)["tool_request_ids"]
    tool_traces = [
        trace for trace in list_trace_events(conn, tool_execution_id=tool_request_ids[0]) if trace["event_type"].startswith("tool.execution.")
    ]
    assert [trace["metadata"]["execution_mode"] for trace in tool_traces] == ["async", "async"]


def test_worker_subloop_run_async_supervised_tool_loop_retries_until_success(conn, config):
    _copy_worker_prompt(config)
    _, task_id, _ = create_ready_task_with_context(conn, config)
    first_tool = json.dumps(
        {
            "tool_execution_requests": [
                {
                    "tool_name": "write_file",
                    "arguments": {"path": "pkg/module.py", "content": "def run():\n    return 'first async tool'\n"},
                    "working_directory": ".",
                }
            ],
            "worker_result": {
                "tests_run": [],
                "test_status": "not_run",
                "failures": [],
                "acceptance_criteria_coverage": ["implementation changed"],
            },
        }
    )
    first_final = json.dumps(
        {
            "tool_execution_requests": [],
            "worker_result": {
                "tests_run": [],
                "test_status": "not_run",
                "failures": [],
                "acceptance_criteria_coverage": ["implementation changed"],
                "notes": "First async tool execution completed.",
            },
        }
    )
    second_tool = json.dumps(
        {
            "tool_execution_requests": [
                {
                    "tool_name": "write_file",
                    "arguments": {"path": "pkg/module.py", "content": "def run():\n    return 'final async tool'\n"},
                    "working_directory": ".",
                }
            ],
            "worker_result": {
                "tests_run": ["pytest tests/test_workers.py"],
                "test_status": "passed",
                "failures": [],
                "acceptance_criteria_coverage": ["retry addressed local review"],
            },
        }
    )
    second_final = json.dumps(
        {
            "tool_execution_requests": [],
            "worker_result": {
                "tests_run": ["pytest tests/test_workers.py"],
                "test_status": "passed",
                "failures": [],
                "acceptance_criteria_coverage": ["retry addressed local review"],
                "notes": "Second async tool execution completed.",
            },
        }
    )

    result = asyncio.run(
        run_worker_subloop_until_terminal_async(
            conn,
            config,
            task_id=task_id,
            client=AsyncSequenceClient([first_tool, first_final, second_tool, second_final]),
            plan={"summary": "Run async supervised local worker subloop."},
            enforce_tool_loop=True,
        )
    )

    attempts = list_worker_attempts(conn, result.worker_subloop_id)
    assert result.status == "succeeded"
    assert [attempt["status"] for attempt in attempts] == ["retry_requested", "retry_requested", "succeeded"]
    assert len(result.attempt_results) == 3
    assert len(result.review_ids) == 3
    assert (config.root / "pkg" / "module.py").read_text(encoding="utf-8") == "def run():\n    return 'final async tool'\n"
    trace_events = list_trace_events(conn, task_id=task_id)
    async_attempt_events = [event for event in trace_events if event["source"] == "worker_subloop.async_attempt"]
    assert [event["event_type"] for event in async_attempt_events] == [
        "worker_subloop.attempt.started",
        "worker_subloop.attempt.finished",
        "worker_subloop.attempt.started",
        "worker_subloop.attempt.finished",
        "worker_subloop.attempt.started",
        "worker_subloop.attempt.finished",
    ]
    tool_events = [event for event in trace_events if event["event_type"].startswith("tool.execution.")]
    assert [event["metadata"]["execution_mode"] for event in tool_events] == ["async"] * 4

