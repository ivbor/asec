"""Parser and validation rules for team-lead decomposition JSON."""

from __future__ import annotations

import json
import sqlite3
from typing import Any

from .team_specs import (
    DEFAULT_MAX_ESTIMATED_READS_PER_WORKER_TASK,
    DEFAULT_MAX_ESTIMATED_WRITES_PER_WORKER_TASK,
    WorkerTeamTaskSpec,
)
from .task_intent import file_location_only_reason, implementation_pressure_reason, requires_implementation
from .tool_contracts import MAX_READ_ONLY_ANALYSIS_READ_FILE_REQUESTS, MAX_WORKER_READ_FILE_REQUESTS


def parse_model_decomposition(
    content: str,
    *,
    parent_task: sqlite3.Row,
    max_internal_tasks: int,
) -> tuple[list[WorkerTeamTaskSpec] | None, str | None]:
    try:
        payload = json.loads(content)
    except json.JSONDecodeError as exc:
        return None, f"invalid JSON: {exc.msg}"
    if not isinstance(payload, dict):
        return None, "decomposition output must be a JSON object"
    raw_tasks = payload.get("internal_tasks")
    if not isinstance(raw_tasks, list) or not raw_tasks:
        return None, "internal_tasks must be a non-empty list"
    if len(raw_tasks) > max_internal_tasks:
        return None, "internal task count exceeds max_internal_tasks"
    parent_owned_paths = json.loads(parent_task["owned_paths"])
    parent_acceptance = json.loads(parent_task["acceptance_criteria"])
    parent_tests = json.loads(parent_task["test_expectations"])
    parent_parts = [parent_task["title"], parent_task["goal"], *parent_acceptance]
    specs: list[WorkerTeamTaskSpec] = []
    for index, item in enumerate(raw_tasks):
        if not isinstance(item, dict):
            return None, f"internal_tasks[{index}] must be an object"
        spec, error = _parse_task_spec(
            item,
            index=index,
            parent_task=parent_task,
            parent_owned_paths=parent_owned_paths,
            parent_acceptance=parent_acceptance,
            parent_tests=parent_tests,
            parent_parts=parent_parts,
        )
        if error is not None:
            return None, error
        assert spec is not None
        specs.append(spec)
    return specs, None


class PackageTaskView:
    def __init__(self, task: sqlite3.Row, package: dict[str, Any]) -> None:
        self._task = task
        self._package = package

    def __getitem__(self, key: str) -> Any:
        if key == "title":
            return self._package["title"]
        if key == "goal":
            return self._package["goal"]
        if key == "owner_role":
            return self._package["team_lead_role"]
        if key == "owned_paths":
            return json.dumps(self._package["owned_paths"])
        if key == "acceptance_criteria":
            return json.dumps(self._package["acceptance_criteria"])
        if key == "test_expectations":
            return json.dumps(self._package["test_expectations"])
        return self._task[key]


def _parse_task_spec(
    item: dict[str, Any],
    *,
    index: int,
    parent_task: sqlite3.Row,
    parent_owned_paths: list[str],
    parent_acceptance: list[str],
    parent_tests: list[str],
    parent_parts: list[str],
) -> tuple[WorkerTeamTaskSpec | None, str | None]:
    title = _string_field(item, "title", fallback=parent_task["title"])
    goal = _string_field(item, "goal")
    if goal is None:
        return None, f"internal_tasks[{index}].goal is required"
    owned_paths = _string_list_field(item, "owned_paths", fallback=parent_owned_paths)
    if not owned_paths:
        return None, f"internal_tasks[{index}].owned_paths must not be empty"
    if not all(_path_is_within_any(path, parent_owned_paths) for path in owned_paths):
        return None, f"internal_tasks[{index}].owned_paths must stay inside parent owned_paths"
    acceptance = _string_list_field(item, "acceptance_criteria", fallback=parent_acceptance)
    tests = _string_list_field(item, "test_expectations", fallback=parent_tests)
    dependencies = _string_list_field(item, "dependencies", fallback=[])
    assigned_role = _string_field(item, "assigned_role", fallback=parent_task["owner_role"])
    estimated_reads = _int_field(
        item,
        "estimated_reads",
        fallback=min(len(owned_paths), DEFAULT_MAX_ESTIMATED_READS_PER_WORKER_TASK),
    )
    estimated_writes = _int_field(item, "estimated_writes", fallback=min(len(owned_paths), 1))
    if estimated_reads is None or estimated_reads < 0:
        return None, f"internal_tasks[{index}].estimated_reads must be a non-negative integer"
    if estimated_writes is None or estimated_writes < 0:
        return None, f"internal_tasks[{index}].estimated_writes must be a non-negative integer"
    if estimated_reads > DEFAULT_MAX_ESTIMATED_READS_PER_WORKER_TASK:
        return None, (
            f"internal_tasks[{index}].estimated_reads exceeds max_reads_per_worker; "
            "split this work into smaller worker tasks"
        )
    if estimated_writes > DEFAULT_MAX_ESTIMATED_WRITES_PER_WORKER_TASK:
        return None, (
            f"internal_tasks[{index}].estimated_writes exceeds max_writes_per_worker; "
            "split this work into smaller worker tasks"
        )
    location_only_reason = file_location_only_reason([title, goal, *acceptance])
    if location_only_reason is not None:
        return None, f"internal_tasks[{index}] is file-location-only: {location_only_reason}"
    pressure_reason = implementation_pressure_reason(parent_parts, [title, goal, *acceptance])
    if pressure_reason is not None:
        return None, f"internal_tasks[{index}] is discovery-only: {pressure_reason}"
    split_reason = _string_field(item, "split_reason", fallback="within worker read/write budget")
    parallel_group = _string_field(item, "parallel_group")
    max_read_file_requests = (
        MAX_READ_ONLY_ANALYSIS_READ_FILE_REQUESTS if estimated_writes == 0 else MAX_WORKER_READ_FILE_REQUESTS
    )
    assert title is not None
    assert assigned_role is not None
    return (
        WorkerTeamTaskSpec(
            title=title,
            goal=goal,
            owned_paths=owned_paths,
            acceptance_criteria=acceptance,
            test_expectations=tests,
            dependencies=dependencies,
            assigned_role=assigned_role,
            metadata={
                "model_decomposed": True,
                "model_sequence": index + 1,
                "estimated_reads": estimated_reads,
                "estimated_writes": estimated_writes,
                "max_reads_per_worker": DEFAULT_MAX_ESTIMATED_READS_PER_WORKER_TASK,
                "max_writes_per_worker": DEFAULT_MAX_ESTIMATED_WRITES_PER_WORKER_TASK,
                "max_read_file_requests": max_read_file_requests,
                "split_reason": split_reason,
                "parallel_group": parallel_group,
                "implementation_pressure": requires_implementation(parent_parts),
            },
        ),
        None,
    )


def _string_field(item: dict[str, Any], name: str, *, fallback: str | None = None) -> str | None:
    value = item.get(name, fallback)
    if not isinstance(value, str) or not value.strip():
        return fallback
    return value.strip()


def _string_list_field(item: dict[str, Any], name: str, *, fallback: list[str]) -> list[str]:
    value = item.get(name, fallback)
    if not isinstance(value, list):
        return fallback
    return [entry.strip() for entry in value if isinstance(entry, str) and entry.strip()]


def _int_field(item: dict[str, Any], name: str, *, fallback: int) -> int | None:
    value = item.get(name, fallback)
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value
    return None


def _path_is_within_any(path: str, parent_paths: list[str]) -> bool:
    normalized = path.strip("/")
    for parent_path in parent_paths:
        parent = parent_path.strip("/")
        if normalized == parent or normalized.startswith(f"{parent}/"):
            return True
    return False
