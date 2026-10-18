from __future__ import annotations

import re
from pathlib import Path
from typing import Any

from .execution_results import ToolTrace
from .worker_execution_payloads import path_in_scope


def has_failed_test_trace(tool_traces: list[ToolTrace]) -> bool:
    return any(
        trace.tool_name == "test_command"
        and (trace.status == "failed" or (trace.exit_code is not None and trace.exit_code != 0))
        for trace in tool_traces
    )


def has_terminal_blocking_trace(
    tool_traces: list[ToolTrace],
    *,
    task: dict[str, Any],
    execution_metadata: dict[str, Any] | None,
    changed_files: list[str],
) -> bool:
    direct_changed_task = bool(changed_files) and is_direct_small_task_execution(
        task=task,
        execution_metadata=execution_metadata,
    )
    for trace in tool_traces:
        if not trace.blocking:
            continue
        if direct_changed_task and trace.tool_name == "test_command" and (
            trace.status == "failed" or (trace.exit_code is not None and trace.exit_code != 0)
        ):
            continue
        return True
    return False


def failed_test_file_context_traces(
    root: Path,
    *,
    task: dict[str, Any],
    execution_metadata: dict[str, Any] | None,
    tool_traces: list[ToolTrace],
) -> list[ToolTrace]:
    if not is_direct_small_task_execution(task=task, execution_metadata=execution_metadata):
        return []
    existing_reads = {
        str(trace.arguments.get("path"))
        for trace in tool_traces
        if trace.tool_name == "read_file" and isinstance(trace.arguments, dict)
    }
    traces: list[ToolTrace] = []
    for path in _failed_test_paths(tool_traces):
        if path in existing_reads:
            continue
        target = root / path
        if not target.is_file():
            continue
        try:
            content = target.read_text(encoding="utf-8")
        except OSError:
            continue
        traces.append(
            ToolTrace(
                request_id=None,
                tool_name="read_file",
                arguments={"path": path, "source": "failed_test_trace"},
                working_directory=".",
                status="succeeded",
                exit_code=0,
                summary=f"Injected failed test file context from {path}",
                stdout=content[:8000],
                stderr="",
                blocking=False,
            )
        )
        existing_reads.add(path)
        if len(traces) >= 2:
            break
    return traces


def failed_test_changed_file_context_traces(
    root: Path,
    *,
    task: dict[str, Any],
    execution_metadata: dict[str, Any] | None,
    tool_traces: list[ToolTrace],
    changed_files: list[str],
) -> list[ToolTrace]:
    if not changed_files or not has_failed_test_trace(tool_traces):
        return []
    if not is_direct_small_task_execution(task=task, execution_metadata=execution_metadata):
        return []
    existing_reads = {
        str(trace.arguments.get("path"))
        for trace in tool_traces
        if trace.tool_name == "read_file" and isinstance(trace.arguments, dict)
    }
    traces: list[ToolTrace] = []
    for path in changed_files:
        if path in existing_reads or not _is_source_context_path(path):
            continue
        target = root / path
        if not target.is_file():
            continue
        try:
            content = target.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError):
            continue
        traces.append(
            ToolTrace(
                request_id=None,
                tool_name="read_file",
                arguments={"path": path, "source": "failed_test_changed_file"},
                working_directory=".",
                status="succeeded",
                exit_code=0,
                summary=f"Injected changed file context after failed test from {path}",
                stdout=content[:8000],
                stderr="",
                blocking=False,
            )
        )
        existing_reads.add(path)
        if len(traces) >= 2:
            break
    return traces


def is_direct_small_task_execution(*, task: dict[str, Any], execution_metadata: dict[str, Any] | None) -> bool:
    direct_sources = {"direct_small_task", "direct_compact_task"}
    task_metadata = task.get("metadata")
    if isinstance(task_metadata, dict) and task_metadata.get("decomposition_source") in direct_sources:
        return True
    if not isinstance(execution_metadata, dict):
        return False
    if execution_metadata.get("decomposition_source") in direct_sources:
        return True
    team_task_metadata = execution_metadata.get("worker_team_task_metadata")
    return isinstance(team_task_metadata, dict) and team_task_metadata.get("decomposition_source") in direct_sources


def inline_small_file_context(
    root: Any,
    context_bundle: dict[str, Any],
    *,
    task: dict[str, Any],
    execution_metadata: dict[str, Any] | None,
) -> list[dict[str, Any]]:
    if not is_direct_small_task_execution(task=task, execution_metadata=execution_metadata):
        return []
    owned_paths = task.get("owned_paths", [])
    selected_paths = context_bundle.get("selected_paths", [])
    candidates: list[str] = []
    metadata_sources = [execution_metadata]
    task_metadata = task.get("metadata")
    if isinstance(task_metadata, dict):
        metadata_sources.append(task_metadata)
    for source in metadata_sources:
        if not isinstance(source, dict):
            continue
        for value in (source.get("prior_changed_files"), source.get("changed_files")):
            if not isinstance(value, list):
                continue
            for path in value:
                if isinstance(path, str) and path_in_scope(path, owned_paths) and path not in candidates:
                    candidates.append(path)
        team_task_metadata = source.get("worker_team_task_metadata")
        if isinstance(team_task_metadata, dict):
            for value in (team_task_metadata.get("prior_changed_files"), team_task_metadata.get("changed_files")):
                if not isinstance(value, list):
                    continue
                for path in value:
                    if isinstance(path, str) and path_in_scope(path, owned_paths) and path not in candidates:
                        candidates.append(path)
    for item in selected_paths:
        path = item if isinstance(item, str) else item.get("path") if isinstance(item, dict) else None
        if isinstance(path, str) and path_in_scope(path, owned_paths) and path not in candidates:
            candidates.append(path)
    inline: list[dict[str, Any]] = []
    total_chars = 0
    for relative_path in candidates[:4]:
        target = root / relative_path
        if not target.is_file():
            continue
        try:
            content = target.read_text(encoding="utf-8")
        except UnicodeDecodeError:
            continue
        if len(content) > 4_000 or total_chars + len(content) > 8_000:
            continue
        inline.append({"path": relative_path, "content": content})
        total_chars += len(content)
    return inline


def is_successful_edit_trace(trace: ToolTrace) -> bool:
    return trace.tool_name in {"edit_file", "write_file"} and trace.status == "succeeded" and trace.exit_code == 0


def is_successful_test_trace(trace: ToolTrace) -> bool:
    return trace.tool_name == "test_command" and trace.status == "succeeded" and trace.exit_code == 0


def trace_command(trace: ToolTrace) -> str:
    command = trace.arguments.get("command") if isinstance(trace.arguments, dict) else None
    if isinstance(command, list):
        return " ".join(str(part) for part in command)
    return str(command or trace.summary)


def _is_source_context_path(path: str) -> bool:
    return path.endswith((".py", ".js", ".jsx", ".ts", ".tsx", ".md", ".toml", ".yaml", ".yml", ".json"))


def _failed_test_paths(tool_traces: list[ToolTrace]) -> list[str]:
    paths: list[str] = []
    for trace in tool_traces:
        if trace.tool_name != "test_command" or not (trace.status == "failed" or (trace.exit_code is not None and trace.exit_code != 0)):
            continue
        text = f"{trace.stdout}\n{trace.stderr}"
        for match in re.finditer(r"(?<![\w./-])((?:specs|tests)/[A-Za-z0-9_./-]+\.py)(?::\d+)?", text):
            path = match.group(1)
            if path not in paths:
                paths.append(path)
            if len(paths) >= 2:
                return paths
    return paths
