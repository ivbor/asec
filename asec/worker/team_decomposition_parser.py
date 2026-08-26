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
from .task_intent import (
    classify_task_intent_metadata,
    task_intent_metadata,
)
from .tool_contracts import MAX_READ_ONLY_ANALYSIS_READ_FILE_REQUESTS, MAX_WORKER_READ_FILE_REQUESTS


def parse_model_decomposition(
    content: str,
    *,
    parent_task: sqlite3.Row,
    max_internal_tasks: int,
    allow_discovery_only: bool = False,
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
            allow_discovery_only=allow_discovery_only,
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
        if key == "metadata":
            return json.dumps(self._package.get("metadata", {}), sort_keys=True)
        return self._task[key]


def _parse_task_spec(
    item: dict[str, Any],
    *,
    index: int,
    parent_task: sqlite3.Row,
    parent_owned_paths: list[str],
    parent_acceptance: list[str],
    parent_tests: list[str],
    allow_discovery_only: bool,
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
    parent_intent = _parent_task_intent(parent_task)
    intent_metadata = task_intent_metadata(
        task_kind=_string_field(item, "task_kind", fallback=_default_task_kind(estimated_writes)) or _default_task_kind(estimated_writes),
        deliverable_types=_string_list_field(item, "deliverable_types", fallback=[]),
        estimated_writes=estimated_writes,
        requires_code_change=_bool_field(item, "requires_code_change"),
        allows_no_change=bool(_bool_field(item, "allows_no_change")),
        requires_discovery=bool(_bool_field(item, "requires_discovery")),
        scope_kind=_string_field(item, "scope_kind", fallback=_default_scope_kind(estimated_writes))
        or _default_scope_kind(estimated_writes),
    )
    task_intent = classify_task_intent_metadata(intent_metadata)
    if task_intent.file_location_only:
        return None, f"internal_tasks[{index}] is file-location-only: worker task intent metadata cannot be file_location_only"
    if parent_intent.requires_implementation and task_intent.discovery_only and not allow_discovery_only:
        return None, (
            f"internal_tasks[{index}] is discovery-only: implementation/refactor parent tasks must not be "
            "decomposed into pure discovery-only worker tasks; the worker slice must include inspect, decide, "
            "and implement-or-block responsibility"
        )
    split_reason = _string_field(item, "split_reason", fallback="within worker read/write budget")
    parallel_group = _string_field(item, "parallel_group")
    max_read_file_requests = (
        MAX_READ_ONLY_ANALYSIS_READ_FILE_REQUESTS if estimated_writes == 0 else MAX_WORKER_READ_FILE_REQUESTS
    )
    read_policy = _read_policy(item, max_read_file_requests=max_read_file_requests)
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
                "read_policy": read_policy,
                "split_reason": split_reason,
                "parallel_group": parallel_group,
                "implementation_pressure": parent_intent.requires_implementation,
                "task_intent": intent_metadata,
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


def _bool_field(item: dict[str, Any], name: str) -> bool | None:
    value = item.get(name)
    if isinstance(value, bool):
        return value
    return None


def _default_task_kind(estimated_writes: int) -> str:
    return "implementation" if estimated_writes > 0 else "analysis"


def _default_scope_kind(estimated_writes: int) -> str:
    return "implementation_slice" if estimated_writes > 0 else "analysis_slice"


def _read_policy(item: dict[str, Any], *, max_read_file_requests: int) -> dict[str, Any]:
    value = item.get("read_policy")
    if isinstance(value, dict):
        mode = str(value.get("mode") or "broad_allowed").strip().lower()
        max_lines = value.get("max_read_lines", 20)
        return {
            "mode": mode if mode in {"focused", "broad_allowed"} else "broad_allowed",
            "max_read_lines": max_lines if isinstance(max_lines, int) and max_lines > 0 else 20,
            "max_read_file_requests": max_read_file_requests,
        }
    return {
        "mode": "broad_allowed",
        "max_read_lines": 20,
        "max_read_file_requests": max_read_file_requests,
    }


def _parent_task_intent(parent_task: sqlite3.Row):
    if hasattr(parent_task, "keys") and "metadata" not in parent_task.keys():
        metadata = {}
    else:
        try:
            metadata = json.loads(parent_task["metadata"])
        except (KeyError, TypeError, json.JSONDecodeError):
            metadata = {}
    if isinstance(metadata, dict) and isinstance(metadata.get("task_intent"), dict):
        return classify_task_intent_metadata(metadata["task_intent"])
    return classify_task_intent_metadata(
        task_intent_metadata(
            task_kind="implementation",
            deliverable_types=["code_change"],
            estimated_writes=1,
            requires_code_change=True,
            allows_no_change=False,
            requires_discovery=True,
            scope_kind="implementation_slice",
        )
    )


def _path_is_within_any(path: str, parent_paths: list[str]) -> bool:
    normalized = path.strip("/")
    for parent_path in parent_paths:
        parent = parent_path.strip("/")
        if normalized == parent or normalized.startswith(f"{parent}/"):
            return True
    return False
