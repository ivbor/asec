"""Supervised tool-loop helpers for worker execution."""

from __future__ import annotations

import sqlite3
from pathlib import Path
from typing import Any

from asec.control.ownership import normalize_relative, require_owned_path
from asec.runtime.config import Config
from asec.tools.executor import create_tool_request, run_tool_request, run_tool_request_async
from asec.tools.models import ToolRequestCreate
from asec.tools.results import ToolExecutionResult
from asec.worker.execution_results import ToolTrace
from asec.worker.storage.repositories import worker_execution as worker_execution_repo
from asec.worker.tool_contracts import tool_contract_correction

NARROW_READ_MARKERS = (
    "class declaration",
    "do not inspect",
    "do not read",
    "only",
)
MAX_NARROW_SCOPE_READ_LINES = 20


def execute_reported_tool_requests(
    conn: sqlite3.Connection,
    config: Config,
    *,
    workspace_config: Config | None = None,
    task: dict[str, Any],
    requests: list[dict[str, Any]],
    actor: str,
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
            traces.append(
                ToolTrace(
                    request_id=None,
                    tool_name=tool_name,
                    arguments=arguments,
                    working_directory=working_directory,
                    status="blocked",
                    exit_code=None,
                    summary=outside_repo_failure,
                    blocking=True,
                )
            )
            continue
        read_scope_failure = read_file_scope_failure(task, index, request)
        if read_scope_failure is not None:
            failures.append(read_scope_failure)
            traces.append(
                ToolTrace(
                    request_id=None,
                    tool_name=tool_name,
                    arguments=arguments,
                    working_directory=working_directory,
                    status="schema_invalid",
                    exit_code=1,
                    summary=read_scope_failure,
                    error_class="tool_contract_error",
                    correction=(
                        "Use code_intelligence_query to locate symbols first, then request read_file with the "
                        "smallest start_line/end_line range needed for this deliverable."
                    ),
                    blocking=False,
                )
            )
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
                traces.append(
                    ToolTrace(
                        request_id=request_id,
                        tool_name=tool_name,
                        arguments=arguments,
                        working_directory=working_directory,
                        status="denied",
                        exit_code=None,
                        summary=failure,
                        blocking=True,
                    )
                )
                continue
            if row["approval_status"] == "required":
                failure = f"tool request {request_id} requires operator approval"
                failures.append(failure)
                traces.append(
                    ToolTrace(
                        request_id=request_id,
                        tool_name=tool_name,
                        arguments=arguments,
                        working_directory=working_directory,
                        status="approval_required",
                        exit_code=None,
                        summary=failure,
                        blocking=True,
                    )
                )
                continue
            result = run_tool_request(conn, config, request_id, workspace_config=path_config)
            blocking = tool_result_blocks_worker(path_config, task, tool_name, arguments, result)
            correction = tool_result_correction(path_config, task, tool_name, arguments, result)
            traces.append(
                ToolTrace(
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
                    correction=correction,
                    blocking=blocking,
                )
            )
            if result.exit_code != 0:
                failures.append(tool_failure_message(request_id, result))
        except Exception as exc:
            failure = f"tool request {index} invalid or failed: {type(exc).__name__}: {exc}"
            if isinstance(exc, ValueError):
                failure = f"tool_contract_error: {failure}"
            failures.append(failure)
            error_class = "tool_contract_error" if isinstance(exc, ValueError) else "tool_execution_error"
            traces.append(
                ToolTrace(
                    request_id=None,
                    tool_name=tool_name,
                    arguments=arguments,
                    working_directory=working_directory,
                    status="schema_invalid" if error_class == "tool_contract_error" else "failed",
                    exit_code=1,
                    summary=failure,
                    error_class=error_class,
                    correction=tool_contract_correction(tool_name) if error_class == "tool_contract_error" else None,
                    blocking=False if error_class == "tool_contract_error" else True,
                )
            )
    return request_ids, failures, traces


async def execute_reported_tool_requests_async(
    conn: sqlite3.Connection,
    config: Config,
    *,
    workspace_config: Config | None = None,
    task: dict[str, Any],
    requests: list[dict[str, Any]],
    actor: str,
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
            traces.append(
                ToolTrace(
                    request_id=None,
                    tool_name=tool_name,
                    arguments=arguments,
                    working_directory=working_directory,
                    status="blocked",
                    exit_code=None,
                    summary=outside_repo_failure,
                    blocking=True,
                )
            )
            continue
        read_scope_failure = read_file_scope_failure(task, index, request)
        if read_scope_failure is not None:
            failures.append(read_scope_failure)
            traces.append(
                ToolTrace(
                    request_id=None,
                    tool_name=tool_name,
                    arguments=arguments,
                    working_directory=working_directory,
                    status="schema_invalid",
                    exit_code=1,
                    summary=read_scope_failure,
                    error_class="tool_contract_error",
                    correction=(
                        "Use code_intelligence_query to locate symbols first, then request read_file with the "
                        "smallest start_line/end_line range needed for this deliverable."
                    ),
                    blocking=False,
                )
            )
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
                traces.append(
                    ToolTrace(
                        request_id=request_id,
                        tool_name=tool_name,
                        arguments=arguments,
                        working_directory=working_directory,
                        status="denied",
                        exit_code=None,
                        summary=failure,
                        blocking=True,
                    )
                )
                continue
            if row["approval_status"] == "required":
                failure = f"tool request {request_id} requires operator approval"
                failures.append(failure)
                traces.append(
                    ToolTrace(
                        request_id=request_id,
                        tool_name=tool_name,
                        arguments=arguments,
                        working_directory=working_directory,
                        status="approval_required",
                        exit_code=None,
                        summary=failure,
                        blocking=True,
                    )
                )
                continue
            result = await run_tool_request_async(conn, config, request_id, workspace_config=path_config)
            blocking = tool_result_blocks_worker(path_config, task, tool_name, arguments, result)
            correction = tool_result_correction(path_config, task, tool_name, arguments, result)
            traces.append(
                ToolTrace(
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
                    correction=correction,
                    blocking=blocking,
                )
            )
            if result.exit_code != 0:
                failures.append(tool_failure_message(request_id, result))
        except Exception as exc:
            failure = f"tool request {index} invalid or failed: {type(exc).__name__}: {exc}"
            if isinstance(exc, ValueError):
                failure = f"tool_contract_error: {failure}"
            failures.append(failure)
            error_class = "tool_contract_error" if isinstance(exc, ValueError) else "tool_execution_error"
            traces.append(
                ToolTrace(
                    request_id=None,
                    tool_name=tool_name,
                    arguments=arguments,
                    working_directory=working_directory,
                    status="schema_invalid" if error_class == "tool_contract_error" else "failed",
                    exit_code=1,
                    summary=failure,
                    error_class=error_class,
                    correction=tool_contract_correction(tool_name) if error_class == "tool_contract_error" else None,
                    blocking=False if error_class == "tool_contract_error" else True,
                )
            )
    return request_ids, failures, traces


def count_edit_attempts(requests: list[dict[str, Any]]) -> int:
    return sum(1 for request in requests if request.get("tool_name") in {"write_file", "edit_file"})


def count_read_file_requests(requests: list[dict[str, Any]]) -> int:
    return sum(1 for request in requests if request.get("tool_name") == "read_file")


def tool_result_blocks_worker(
    config: Config,
    task: dict[str, Any],
    tool_name: str,
    arguments: dict[str, Any],
    result: ToolExecutionResult,
) -> bool:
    if result.exit_code == 0:
        return False
    if is_missing_owned_read(config, task, tool_name, arguments, result):
        return False
    return True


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
    detail = result.stderr.strip() or result.summary
    if result.error_class == "permission_denied":
        return f"tool_policy_blocker: tool request {request_id} denied by tool policy: {detail}"
    if result.error_class and result.error_class != "none":
        return f"tool request {request_id} failed ({result.error_class}): {detail}"
    return f"tool request {request_id} failed: {result.summary}"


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
    if end_line - start_line + 1 > MAX_NARROW_SCOPE_READ_LINES:
        return (
            f"tool request {index} violates narrow read scope: requested {end_line - start_line + 1} lines, "
            f"maximum is {MAX_NARROW_SCOPE_READ_LINES} for this task"
        )
    return None


def task_requires_narrow_reads(task: dict[str, Any]) -> bool:
    values: list[object] = [task.get("title"), task.get("goal")]
    for key in ["acceptance_criteria", "test_expectations"]:
        value = task.get(key)
        if isinstance(value, list):
            values.extend(value)
    text = " ".join(str(value).casefold() for value in values if value)
    return any(marker in text for marker in NARROW_READ_MARKERS)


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
