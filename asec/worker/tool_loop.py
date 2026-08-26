"""Supervised tool-loop helpers for worker execution."""

from __future__ import annotations

from asec.storage.types import DatabaseConnection

import sqlite3
from pathlib import Path
from typing import Any

from asec.control.ownership import normalize_relative, require_owned_path
from asec.policies import make_policy_outcome, policy_kind, tool_execution_policy_outcome, tool_request_policy_outcome
from asec.runtime.config import Config
from asec.tools.executor import create_tool_request, run_tool_request, run_tool_request_async
from asec.tools.models import ToolRequestCreate
from asec.tools.results import ToolExecutionResult
from asec.worker.execution_results import ToolTrace
from asec.worker.storage.repositories import worker_execution as worker_execution_repo
from asec.worker.tool_contracts import tool_contract_correction

MAX_NARROW_SCOPE_READ_LINES = 20


def execute_reported_tool_requests(
    conn: DatabaseConnection,
    config: Config,
    *,
    workspace_config: Config | None = None,
    task: dict[str, Any],
    requests: list[dict[str, Any]],
    actor: str,
    code_intelligence_used: bool = False,
) -> tuple[list[str], list[str], list[ToolTrace]]:
    path_config = workspace_config or config
    request_ids: list[str] = []
    failures: list[str] = []
    traces: list[ToolTrace] = []
    for index, request in enumerate(requests):
        tool_name = request["tool_name"]
        arguments = request["arguments"]
        working_directory = request["working_directory"]
        outside_repo_failure = outside_repo_mutation_failure(path_config, index, request)
        if outside_repo_failure is not None:
            failures.append(outside_repo_failure)
            traces.append(policy_trace(tool_name, arguments, working_directory, outside_repo_failure, status="blocked"))
            continue
        if tool_name == "read_file" and not code_intelligence_used:
            failure = code_intelligence_required_failure(index)
            failures.append(failure)
            traces.append(code_intelligence_required_trace(tool_name, arguments, working_directory, failure))
            continue
        read_scope_failure = read_file_scope_failure(task, index, request)
        if read_scope_failure is not None:
            failures.append(read_scope_failure)
            traces.append(read_scope_failure_trace(tool_name, arguments, working_directory, read_scope_failure))
            continue
        try:
            request_id = create_tool_request(
                conn,
                config,
                ToolRequestCreate(
                    requesting_agent="worker",
                    tool_name=tool_name,
                    arguments=arguments,
                    working_directory=working_directory,
                    project_id=task["project_id"],
                    task_id=task["id"],
                ),
                workspace_config=path_config,
                actor=actor,
            )
            request_ids.append(request_id)
            row = worker_execution_repo.get_tool_request_status(conn, request_id)
            if row["status"] == "denied":
                failure = f"tool request {request_id} was denied"
                failures.append(failure)
                traces.append(request_state_trace(request_id, tool_name, arguments, working_directory, failure, status="denied"))
                continue
            if row["approval_status"] == "required":
                failure = f"tool request {request_id} requires operator approval"
                failures.append(failure)
                traces.append(
                    request_state_trace(
                        request_id,
                        tool_name,
                        arguments,
                        working_directory,
                        failure,
                        status="approval_required",
                    )
                )
                continue
            result = run_tool_request(conn, config, request_id, workspace_config=path_config)
            traces.append(
                tool_result_trace(
                    path_config,
                    task,
                    request_id=request_id,
                    tool_name=tool_name,
                    arguments=arguments,
                    working_directory=working_directory,
                    result=result,
                )
            )
            if result.exit_code != 0:
                failures.append(tool_failure_message(request_id, result))
            elif tool_name == "code_intelligence_query":
                code_intelligence_used = True
        except Exception as exc:
            failure = f"tool request {index} invalid or failed: {type(exc).__name__}: {exc}"
            if isinstance(exc, ValueError):
                failure = f"tool_contract_error: {failure}"
            failures.append(failure)
            traces.append(tool_exception_trace(tool_name, arguments, working_directory, failure, exc))
    return request_ids, failures, traces


async def execute_reported_tool_requests_async(
    conn: DatabaseConnection,
    config: Config,
    *,
    workspace_config: Config | None = None,
    task: dict[str, Any],
    requests: list[dict[str, Any]],
    actor: str,
    code_intelligence_used: bool = False,
) -> tuple[list[str], list[str], list[ToolTrace]]:
    path_config = workspace_config or config
    request_ids: list[str] = []
    failures: list[str] = []
    traces: list[ToolTrace] = []
    for index, request in enumerate(requests):
        tool_name = request["tool_name"]
        arguments = request["arguments"]
        working_directory = request["working_directory"]
        outside_repo_failure = outside_repo_mutation_failure(path_config, index, request)
        if outside_repo_failure is not None:
            failures.append(outside_repo_failure)
            traces.append(policy_trace(tool_name, arguments, working_directory, outside_repo_failure, status="blocked"))
            continue
        if tool_name == "read_file" and not code_intelligence_used:
            failure = code_intelligence_required_failure(index)
            failures.append(failure)
            traces.append(code_intelligence_required_trace(tool_name, arguments, working_directory, failure))
            continue
        read_scope_failure = read_file_scope_failure(task, index, request)
        if read_scope_failure is not None:
            failures.append(read_scope_failure)
            traces.append(read_scope_failure_trace(tool_name, arguments, working_directory, read_scope_failure))
            continue
        try:
            request_id = create_tool_request(
                conn,
                config,
                ToolRequestCreate(
                    requesting_agent="worker",
                    tool_name=tool_name,
                    arguments=arguments,
                    working_directory=working_directory,
                    project_id=task["project_id"],
                    task_id=task["id"],
                ),
                workspace_config=path_config,
                actor=actor,
            )
            request_ids.append(request_id)
            row = worker_execution_repo.get_tool_request_status(conn, request_id)
            if row["status"] == "denied":
                failure = f"tool request {request_id} was denied"
                failures.append(failure)
                traces.append(request_state_trace(request_id, tool_name, arguments, working_directory, failure, status="denied"))
                continue
            if row["approval_status"] == "required":
                failure = f"tool request {request_id} requires operator approval"
                failures.append(failure)
                traces.append(
                    request_state_trace(
                        request_id,
                        tool_name,
                        arguments,
                        working_directory,
                        failure,
                        status="approval_required",
                    )
                )
                continue
            result = await run_tool_request_async(conn, config, request_id, workspace_config=path_config)
            traces.append(
                tool_result_trace(
                    path_config,
                    task,
                    request_id=request_id,
                    tool_name=tool_name,
                    arguments=arguments,
                    working_directory=working_directory,
                    result=result,
                )
            )
            if result.exit_code != 0:
                failures.append(tool_failure_message(request_id, result))
            elif tool_name == "code_intelligence_query":
                code_intelligence_used = True
        except Exception as exc:
            failure = f"tool request {index} invalid or failed: {type(exc).__name__}: {exc}"
            if isinstance(exc, ValueError):
                failure = f"tool_contract_error: {failure}"
            failures.append(failure)
            traces.append(tool_exception_trace(tool_name, arguments, working_directory, failure, exc))
    return request_ids, failures, traces


def count_edit_attempts(requests: list[dict[str, Any]]) -> int:
    return sum(1 for request in requests if request.get("tool_name") in {"write_file", "edit_file"})


def bound_requests_to_edit_budget(
    requests: list[dict[str, Any]],
    *,
    remaining_edit_attempts: int,
) -> tuple[list[dict[str, Any]], int]:
    """Return the executable ordered prefix and the number of deferred requests.

    A model may return one large batch containing more edits than remain in the
    worker budget. Rejecting that batch wholesale loses valid work and gives the
    model no actionable feedback. The prefix is therefore executed in order;
    the caller records the deferred suffix and lets the next model round finish
    it within the remaining budget.
    """
    if remaining_edit_attempts < 0:
        raise ValueError("remaining_edit_attempts must not be negative")

    edit_count = 0
    for index, request in enumerate(requests):
        if request.get("tool_name") not in {"write_file", "edit_file"}:
            continue
        if edit_count >= remaining_edit_attempts:
            return requests[:index], len(requests) - index
        edit_count += 1
    return requests, 0


def deferred_edit_budget_trace(deferred_count: int, *, remaining_edit_attempts: int) -> ToolTrace:
    summary = (
        f"deferred {deferred_count} supervised tool request(s) after the edit budget was exhausted; "
        "continue with validation or request only the remaining bounded work"
    )
    return ToolTrace(
        request_id=None,
        tool_name="worker_edit_budget",
        arguments={"remaining_edit_attempts": remaining_edit_attempts, "deferred_requests": deferred_count},
        working_directory=".",
        status="deferred",
        exit_code=None,
        summary=summary,
        error_class="edit_budget_exhausted",
        correction=(
            "The executed prefix is the only work allowed in this round. Do not repeat those edits; "
            "request validation or a smaller remaining edit set."
        ),
        blocking=False,
        policy_outcome=make_policy_outcome(
            "request_changes",
            owner="worker_team",
            retryable=True,
            reason=summary,
        ).to_dict(),
    )


def count_read_file_requests(requests: list[dict[str, Any]]) -> int:
    return sum(1 for request in requests if request.get("tool_name") == "read_file")


def policy_trace(
    tool_name: str,
    arguments: dict[str, Any],
    working_directory: str,
    summary: str,
    *,
    status: str,
) -> ToolTrace:
    return ToolTrace(
        request_id=None,
        tool_name=tool_name,
        arguments=arguments,
        working_directory=working_directory,
        status=status,
        exit_code=None,
        summary=summary,
        blocking=True,
        policy_outcome=make_policy_outcome(
            "request_changes",
            owner="worker_team",
            retryable=True,
            reason=summary,
        ).to_dict(),
    )


def read_scope_failure_trace(
    tool_name: str,
    arguments: dict[str, Any],
    working_directory: str,
    summary: str,
) -> ToolTrace:
    return ToolTrace(
        request_id=None,
        tool_name=tool_name,
        arguments=arguments,
        working_directory=working_directory,
        status="schema_invalid",
        exit_code=1,
        summary=summary,
        error_class="tool_contract_error",
        correction=(
            "Use code_intelligence_query to locate symbols first, then request read_file with the "
            "smallest start_line/end_line range needed for this deliverable."
        ),
        blocking=False,
        policy_outcome=make_policy_outcome(
            "request_changes",
            owner="worker_team",
            retryable=True,
            reason=summary,
        ).to_dict(),
    )


def code_intelligence_required_failure(index: int) -> str:
    return (
        f"tool request {index} attempted read_file before code_intelligence_query; "
        "query code intelligence first to identify the relevant symbol or path"
    )


def code_intelligence_required_trace(
    tool_name: str,
    arguments: dict[str, Any],
    working_directory: str,
    summary: str,
) -> ToolTrace:
    return ToolTrace(
        request_id=None,
        tool_name=tool_name,
        arguments=arguments,
        working_directory=working_directory,
        status="policy_blocked",
        exit_code=None,
        summary=summary,
        error_class="code_intelligence_required",
        correction=(
            "First request code_intelligence_query with summary, ranked_paths, selected_paths, "
            "ranked_symbols, selected_symbols, or dependency_edges; then issue a focused read_file request."
        ),
        blocking=False,
        policy_outcome=make_policy_outcome(
            "request_changes",
            owner="worker_team",
            retryable=True,
            reason=summary,
        ).to_dict(),
    )


def request_state_trace(
    request_id: str,
    tool_name: str,
    arguments: dict[str, Any],
    working_directory: str,
    summary: str,
    *,
    status: str,
) -> ToolTrace:
    waiting_for_approval = status == "approval_required"
    return ToolTrace(
        request_id=request_id,
        tool_name=tool_name,
        arguments=arguments,
        working_directory=working_directory,
        status=status,
        exit_code=None,
        summary=summary,
        blocking=True,
        policy_outcome=tool_request_policy_outcome(
            status="waiting_for_approval" if waiting_for_approval else "denied",
            permission_class="unknown",
            approval_required=waiting_for_approval,
            denied=not waiting_for_approval,
            reason=summary,
        ).to_dict(),
    )


def tool_exception_trace(
    tool_name: str,
    arguments: dict[str, Any],
    working_directory: str,
    summary: str,
    exc: Exception,
) -> ToolTrace:
    error_class = "tool_contract_error" if isinstance(exc, ValueError) else "tool_execution_error"
    is_contract_error = error_class == "tool_contract_error"
    return ToolTrace(
        request_id=None,
        tool_name=tool_name,
        arguments=arguments,
        working_directory=working_directory,
        status="schema_invalid" if is_contract_error else "failed",
        exit_code=1,
        summary=summary,
        error_class=error_class,
        correction=tool_contract_correction(tool_name) if is_contract_error else None,
        blocking=not is_contract_error,
        policy_outcome=make_policy_outcome(
            "request_changes" if is_contract_error else "retryable_block",
            owner="worker_team" if is_contract_error else "tool_executor",
            retryable=True,
            reason=summary,
        ).to_dict(),
    )


def tool_result_blocks_worker(
    config: Config,
    task: dict[str, Any],
    tool_name: str,
    arguments: dict[str, Any],
    result: ToolExecutionResult,
    policy_outcome: dict[str, Any] | None = None,
) -> bool:
    outcome_kind = policy_kind(policy_outcome or tool_result_policy_outcome(result))
    if outcome_kind == "accept":
        return False
    if is_missing_owned_read(config, task, tool_name, arguments, result):
        return False
    return outcome_kind in {"request_changes", "retryable_block", "hard_block", "needs_operator", "needs_capability", "failed"}


def tool_result_trace(
    config: Config,
    task: dict[str, Any],
    *,
    request_id: str,
    tool_name: str,
    arguments: dict[str, Any],
    working_directory: str,
    result: ToolExecutionResult,
) -> ToolTrace:
    policy_outcome = tool_result_policy_outcome(result)
    return ToolTrace(
        request_id=request_id,
        tool_name=tool_name,
        arguments=arguments,
        working_directory=working_directory,
        status="succeeded" if result.exit_code == 0 else "failed",
        exit_code=result.exit_code,
        summary=result.summary,
        stdout=truncate_tool_output(result.stdout),
        stderr=truncate_tool_output(result.stderr),
        error_class=result.error_class or "none",
        correction=tool_result_correction(config, task, tool_name, arguments, result),
        blocking=tool_result_blocks_worker(config, task, tool_name, arguments, result, policy_outcome),
        policy_outcome=policy_outcome,
    )


def tool_result_policy_outcome(result: ToolExecutionResult) -> dict[str, Any]:
    return tool_execution_policy_outcome(
        status="succeeded" if result.exit_code == 0 else "failed",
        error_class=result.error_class,
        allowlist_request_id=None,
        reason=result.summary,
    ).to_dict()


def tool_result_correction(
    config: Config,
    task: dict[str, Any],
    tool_name: str,
    arguments: dict[str, Any],
    result: ToolExecutionResult,
) -> str | None:
    if not is_missing_owned_read(config, task, tool_name, arguments, result):
        return None
    path = arguments.get("path")
    return (
        f"{path} does not exist yet. If this task needs a new in-repo owned file at that path, "
        "create it with write_file instead of reading it first."
    )


def tool_failure_message(request_id: str, result: ToolExecutionResult) -> str:
    detail = _tool_failure_output(result) or result.summary
    suffix = f"; exit_code={result.exit_code}"
    if result.error_class == "permission_denied":
        return f"tool_policy_blocker: tool request {request_id} denied by tool policy: {detail}{suffix}"
    if result.error_class and result.error_class != "none":
        return f"tool request {request_id} failed ({result.error_class}): {detail}{suffix}"
    return f"tool request {request_id} failed: {detail}{suffix}"


def _tool_failure_output(result: ToolExecutionResult) -> str:
    streams = []
    if result.stderr.strip():
        streams.append(f"stderr={result.stderr.strip()}")
    if result.stdout.strip():
        streams.append(f"stdout={result.stdout.strip()}")
    return " | ".join(streams)[:8000]


def is_missing_owned_read(
    config: Config,
    task: dict[str, Any],
    tool_name: str,
    arguments: dict[str, Any],
    result: ToolExecutionResult,
) -> bool:
    if tool_name != "read_file" or result.error_class != "file_not_found":
        return False
    path = arguments.get("path")
    if not isinstance(path, str) or not path.strip():
        return False
    try:
        require_owned_path(config.root, path, task["owned_paths"])
        normalize_relative(config.root, path)
    except ValueError:
        return False
    return True


def outside_repo_mutation_failure(config: Config, index: int, request: dict[str, Any]) -> str | None:
    tool_name = request["tool_name"]
    if tool_name in {"write_file", "edit_file"}:
        path = request["arguments"].get("path")
        if isinstance(path, str) and path_is_outside_root(config.root, path):
            return f"tool request {index} attempted non-read-only access outside project root: {path}"
    if tool_name == "test_command" and path_is_outside_root(config.root, request["working_directory"]):
        return (
            "tool request "
            f"{index} attempted non-read-only access outside project root: {request['working_directory']}"
        )
    return None


def read_file_scope_failure(task: dict[str, Any], index: int, request: dict[str, Any]) -> str | None:
    if request["tool_name"] != "read_file":
        return None
    if not task_requires_narrow_reads(task):
        return None
    arguments = request["arguments"]
    start_line = arguments.get("start_line")
    end_line = arguments.get("end_line")
    if not isinstance(start_line, int) or not isinstance(end_line, int):
        return (
            f"tool request {index} violates narrow read scope: read_file must include focused start_line "
            "and end_line for this task"
        )
    max_lines = task_max_read_lines(task)
    if end_line - start_line + 1 > max_lines:
        return (
            f"tool request {index} violates narrow read scope: requested {end_line - start_line + 1} lines, "
            f"maximum is {max_lines} for this task"
        )
    return None


def task_requires_narrow_reads(task: dict[str, Any]) -> bool:
    metadata = task.get("metadata")
    if not isinstance(metadata, dict):
        return False
    read_policy = metadata.get("read_policy")
    if isinstance(read_policy, dict):
        return read_policy.get("mode") == "focused"
    return metadata.get("scope_kind") == "focused_read"


def task_max_read_lines(task: dict[str, Any]) -> int:
    metadata = task.get("metadata")
    if not isinstance(metadata, dict):
        return MAX_NARROW_SCOPE_READ_LINES
    read_policy = metadata.get("read_policy")
    if isinstance(read_policy, dict):
        max_lines = read_policy.get("max_read_lines")
        if isinstance(max_lines, int) and max_lines > 0:
            return max_lines
    max_lines = metadata.get("max_read_lines")
    if isinstance(max_lines, int) and max_lines > 0:
        return max_lines
    return MAX_NARROW_SCOPE_READ_LINES


def path_is_outside_root(root: Path, requested_path: str) -> bool:
    project_root = root.resolve()
    path = Path(requested_path)
    if not path.is_absolute():
        path = project_root / path
    try:
        path.resolve().relative_to(project_root)
    except ValueError:
        return True
    return False


def truncate_tool_output(output: str, limit: int = 4000) -> str:
    if len(output) <= limit:
        return output
    return output[:limit] + "\n[truncated]"
