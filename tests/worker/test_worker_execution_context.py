import json

from asec.model_clients.base import ModelResponse
from asec.tools.results import ToolExecutionResult
from asec.worker.execution_results import ToolTrace
from asec.worker.tool_loop import tool_failure_message
from asec.worker.worker_execution import (
    _failed_test_changed_file_context_traces,
    _failed_test_file_context_traces,
    _has_terminal_blocking_trace,
    _inline_small_file_context,
    _synthetic_small_task_response,
    _synthetic_small_task_result,
)


def test_tool_failure_message_preserves_underlying_command_output():
    message = tool_failure_message(
        "request-1",
        ToolExecutionResult(
            exit_code=1,
            stdout="TypeError: fetchExcelTypes is not a function",
            stderr="",
            summary="command failed",
            error_class="command_failed",
            duration_ms=12,
        ),
    )

    assert "TypeError: fetchExcelTypes is not a function" in message
    assert "exit_code=1" in message


def test_synthetic_small_task_completion_prefers_passing_validation_over_prior_tool_noise():
    result = _synthetic_small_task_result(
        task={
            "metadata": {"decomposition_source": "direct_compact_task"},
            "acceptance_criteria": ["cli output is deterministic"],
        },
        execution_metadata=None,
        changed_files=["config_merge/__main__.py"],
        tool_traces=[
            ToolTrace(
                request_id="edit-1",
                tool_name="edit_file",
                arguments={"path": "config_merge/__main__.py"},
                working_directory=".",
                status="succeeded",
                exit_code=0,
                summary="edited file",
            ),
            ToolTrace(
                request_id="test-1",
                tool_name="test_command",
                arguments={"command": ["python", "-m", "pytest", "specs/spec_config_merge.py::test_cli"]},
                working_directory=".",
                status="succeeded",
                exit_code=0,
                summary="focused test passed",
            ),
        ],
        pending_tool_failures=["prior invalid tool request"],
    )

    assert result is not None
    assert result["test_status"] == "passed"
    assert result["tests_run"] == ["python -m pytest specs/spec_config_merge.py::test_cli"]


def test_synthetic_worker_team_completion_after_successful_edit_and_validation():
    result = _synthetic_small_task_result(
        task={
            "metadata": {"validation_scope": "deferred_parent"},
            "acceptance_criteria": ["invoice totals are deterministic"],
        },
        execution_metadata={"worker_team_task_id": "team-task-1"},
        changed_files=["billing_platform/invoices.py"],
        tool_traces=[
            ToolTrace(
                request_id="edit-1",
                tool_name="edit_file",
                arguments={"path": "billing_platform/invoices.py"},
                working_directory=".",
                status="succeeded",
                exit_code=0,
                summary="edited invoice code",
            ),
            ToolTrace(
                request_id="test-1",
                tool_name="test_command",
                arguments={"command": ["python", "-m", "pytest", "specs/spec_billing.py::test_invoice"]},
                working_directory=".",
                status="succeeded",
                exit_code=0,
                summary="focused test passed",
            ),
        ],
        pending_tool_failures=[],
    )

    assert result is not None
    assert result["test_status"] == "passed"
    assert result["tests_run"] == ["python -m pytest specs/spec_billing.py::test_invoice"]
    assert result["acceptance_criteria_coverage"] == ["invoice totals are deterministic"]


def test_synthetic_small_task_response_clears_stale_model_continuation():
    response = _synthetic_small_task_response(
        response=ModelResponse(content="kept exploring", exit_code=0, model="fake-worker"),
        task={
            "metadata": {"decomposition_source": "direct_compact_task"},
            "acceptance_criteria": ["full suite passes"],
        },
        execution_metadata=None,
        changed_files=["config_merge/core.py", "config_merge/__main__.py"],
        tool_traces=[
            ToolTrace(
                request_id="edit-1",
                tool_name="edit_file",
                arguments={"path": "config_merge/core.py"},
                working_directory=".",
                status="succeeded",
                exit_code=0,
                summary="edited core",
            ),
            ToolTrace(
                request_id="test-1",
                tool_name="test_command",
                arguments={"command": ["python", "-m", "pytest", "specs"]},
                working_directory=".",
                status="succeeded",
                exit_code=0,
                summary="full suite passed",
            ),
        ],
        pending_tool_failures=[],
    )

    assert response is not None
    payload = json.loads(response.content)
    assert payload["worker_result"]["test_status"] == "passed"
    assert payload["worker_result"]["tests_run"] == ["python -m pytest specs"]


def test_failed_test_file_context_is_injected_for_direct_compact_tasks(tmp_path):
    spec_path = tmp_path / "specs" / "spec_config_merge.py"
    spec_path.parent.mkdir()
    spec_path.write_text(
        "def test_cli_applies_overlays_and_emits_sorted_json():\n"
        "    assert output == '{\\n  \"features\": {}\\n}\\n'\n",
        encoding="utf-8",
    )

    traces = _failed_test_file_context_traces(
        tmp_path,
        task={"metadata": {"decomposition_source": "direct_compact_task"}},
        execution_metadata=None,
        tool_traces=[
            ToolTrace(
                request_id="test-1",
                tool_name="test_command",
                arguments={"command": ["python", "-m", "pytest", "specs"]},
                working_directory=".",
                status="failed",
                exit_code=1,
                summary="pytest failed",
                stdout="FAILED specs/spec_config_merge.py::test_cli_applies_overlays_and_emits_sorted_json",
                stderr="",
            )
        ],
    )

    assert len(traces) == 1
    assert traces[0].tool_name == "read_file"
    assert traces[0].arguments["path"] == "specs/spec_config_merge.py"
    assert "test_cli_applies_overlays" in traces[0].stdout


def test_failed_test_changed_file_context_is_injected_for_direct_compact_tasks(tmp_path):
    source_path = tmp_path / "notes_search" / "core.py"
    source_path.parent.mkdir()
    source_path.write_text("def search_notes(root, query, tags=None):\n    return []\n", encoding="utf-8")

    traces = _failed_test_changed_file_context_traces(
        tmp_path,
        task={"metadata": {"decomposition_source": "direct_compact_task"}},
        execution_metadata=None,
        changed_files=["notes_search/core.py"],
        tool_traces=[
            ToolTrace(
                request_id="test-1",
                tool_name="test_command",
                arguments={"command": ["python", "-m", "pytest", "specs"]},
                working_directory=".",
                status="failed",
                exit_code=1,
                summary="pytest failed",
                stdout="FAILED specs/spec_notes_search.py::test_repeated_tag_filters_require_all_tags",
                stderr="",
            )
        ],
    )

    assert len(traces) == 1
    assert traces[0].tool_name == "read_file"
    assert traces[0].arguments == {"path": "notes_search/core.py", "source": "failed_test_changed_file"}
    assert "def search_notes" in traces[0].stdout


def test_failed_test_changed_file_context_skips_existing_reads(tmp_path):
    source_path = tmp_path / "notes_search" / "core.py"
    source_path.parent.mkdir()
    source_path.write_text("def search_notes(root, query, tags=None):\n    return []\n", encoding="utf-8")

    traces = _failed_test_changed_file_context_traces(
        tmp_path,
        task={"metadata": {"decomposition_source": "direct_compact_task"}},
        execution_metadata=None,
        changed_files=["notes_search/core.py"],
        tool_traces=[
            ToolTrace(
                request_id="read-1",
                tool_name="read_file",
                arguments={"path": "notes_search/core.py"},
                working_directory=".",
                status="succeeded",
                exit_code=0,
                summary="read source",
            ),
            ToolTrace(
                request_id="test-1",
                tool_name="test_command",
                arguments={"command": ["python", "-m", "pytest", "specs"]},
                working_directory=".",
                status="failed",
                exit_code=1,
                summary="pytest failed",
            ),
        ],
    )

    assert traces == []


def test_inline_small_file_context_prioritizes_retry_changed_files(tmp_path):
    source_path = tmp_path / "notes_search" / "core.py"
    source_path.parent.mkdir()
    source_path.write_text("def search_notes(root, query, tags=None):\n    return []\n", encoding="utf-8")
    selected_path = tmp_path / "notes_search" / "__main__.py"
    selected_path.write_text("from .core import search_notes\n", encoding="utf-8")

    inline = _inline_small_file_context(
        tmp_path,
        {"selected_paths": ["notes_search/__main__.py"]},
        task={
            "owned_paths": ["notes_search"],
            "metadata": {"decomposition_source": "direct_compact_task"},
        },
        execution_metadata={
            "prior_changed_files": ["notes_search/core.py"],
            "worker_team_task_metadata": {"decomposition_source": "direct_compact_task"},
        },
    )

    assert [item["path"] for item in inline] == ["notes_search/core.py", "notes_search/__main__.py"]
    assert "def search_notes" in inline[0]["content"]


def test_failed_validation_is_nonterminal_for_direct_compact_changed_task():
    assert (
        _has_terminal_blocking_trace(
            [
                ToolTrace(
                    request_id="test-1",
                    tool_name="test_command",
                    arguments={"command": ["python", "-m", "pytest", "specs"]},
                    working_directory=".",
                    status="failed",
                    exit_code=1,
                    summary="pytest failed",
                    blocking=True,
                )
            ],
            task={"metadata": {"decomposition_source": "direct_compact_task"}},
            execution_metadata=None,
            changed_files=["notes_search/core.py"],
        )
        is False
    )


def test_non_validation_blocking_trace_remains_terminal_for_direct_compact_task():
    assert (
        _has_terminal_blocking_trace(
            [
                ToolTrace(
                    request_id="approval-1",
                    tool_name="test_command",
                    arguments={"command": ["python", "-m", "pytest", "specs"]},
                    working_directory=".",
                    status="approval_required",
                    exit_code=None,
                    summary="approval required",
                    blocking=True,
                )
            ],
            task={"metadata": {"decomposition_source": "direct_compact_task"}},
            execution_metadata=None,
            changed_files=["notes_search/core.py"],
        )
        is True
    )
