"""Parser and validation rules for team-lead decomposition JSON."""

from __future__ import annotations

import json
import re
import sqlite3
import shlex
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
    allowed_external_dependency_titles: list[str] | None = None,
) -> tuple[list[WorkerTeamTaskSpec] | None, str | None]:
    payload, json_error = _load_decomposition_json(content)
    if json_error is not None:
        return None, json_error
    if not isinstance(payload, dict):
        return None, "decomposition output must be a JSON object"
    oversized_response = payload.get("oversized_response")
    if isinstance(oversized_response, dict) and oversized_response.get("status") == "requires_further_parent_split":
        if payload.get("status") == "requires_further_parent_split" or payload.get("internal_tasks"):
            return None, "contradictory decomposition output: parent split cannot be combined with internal_tasks"
        payload = oversized_response
    if payload.get("status") == "requires_further_parent_split":
        reason = _string_field(payload, "reason", fallback="team lead reported that the task exceeds worker-team decomposition limits")
        return None, f"requires_further_parent_split: {reason}"
    raw_tasks = payload.get("internal_tasks")
    if not isinstance(raw_tasks, list) or not raw_tasks:
        return None, "internal_tasks must be a non-empty list"
    if len(raw_tasks) > max_internal_tasks:
        return None, "internal task count exceeds max_internal_tasks"
    parent_owned_paths = json.loads(parent_task["owned_paths"])
    parent_acceptance = json.loads(parent_task["acceptance_criteria"])
    parent_tests = json.loads(parent_task["test_expectations"])
    parent_acceptance_ids = _parent_acceptance_id_map(parent_task, parent_acceptance)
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
            parent_acceptance_ids=parent_acceptance_ids,
            allow_discovery_only=allow_discovery_only,
        )
        if error is not None:
            return None, error
        assert spec is not None
        specs.append(spec)
    dependency_error = _validate_dependency_graph(
        specs,
        allowed_external_dependency_titles=allowed_external_dependency_titles or [],
    )
    if dependency_error is not None:
        return None, dependency_error
    explicit_split_error = _validate_explicit_worker_split_requirement(
        parent_task,
        specs,
        parent_owned_paths=parent_owned_paths,
    )
    if explicit_split_error is not None:
        return None, explicit_split_error
    coverage_error = _validate_parent_contract_coverage(
        specs,
        parent_acceptance=parent_acceptance,
        parent_tests=parent_tests,
        parent_requires_implementation=_parent_task_intent(parent_task).requires_implementation,
    )
    if coverage_error is not None:
        return None, coverage_error
    if _parent_task_intent(parent_task).requires_implementation:
        specs = _order_implementation_before_regression_specs(specs)
        specs = _assign_validation_scopes(
            specs,
            parent_owned_paths=parent_owned_paths,
            parent_acceptance=parent_acceptance,
            parent_tests=parent_tests,
            max_internal_tasks=max_internal_tasks,
        )
    specs = _order_specs_by_dependencies(specs, allowed_external_dependency_titles=allowed_external_dependency_titles or [])
    return specs, None


def _validate_explicit_worker_split_requirement(
    parent_task: sqlite3.Row,
    specs: list[WorkerTeamTaskSpec],
    *,
    parent_owned_paths: list[str],
) -> str | None:
    """Enforce a parent-authored multi-worker contract before dispatch.

    This is deliberately narrow: ordinary tasks may be legitimately completed
    by one worker, but an explicit instruction not to assign the whole task to
    one worker is a deterministic orchestration constraint, not model advice.
    """
    goal = str(parent_task["goal"] or "").lower()
    requires_multiple_workers = (
        "do not assign the whole task to one worker" in goal
        or "must be decomposed into ordered worker slices" in goal
    )
    if not requires_multiple_workers:
        return None
    implementation_specs = [
        spec
        for spec in specs
        if bool(spec.metadata.get("task_intent", {}).get("requires_implementation"))
    ]
    if len(implementation_specs) < 2:
        return "explicit parent multi-worker requirement needs at least two implementation slices"
    covered_paths = [path for spec in implementation_specs for path in spec.owned_paths]
    missing_paths = [
        path for path in parent_owned_paths if not any(_path_is_within_any(path, [covered]) for covered in covered_paths)
    ]
    if missing_paths:
        return "explicit parent multi-worker requirement leaves owned paths uncovered: " + ", ".join(missing_paths)
    return None


class PackageTaskView:
    def __init__(self, task: sqlite3.Row, package: dict[str, Any]) -> None:
        self._task = task
        self._package = package

    def __getitem__(self, key: str) -> Any:
        metadata = self._package.get("metadata", {})
        if key == "title":
            return self._package["title"]
        if key == "goal":
            return self._package["goal"]
        if key == "owner_role":
            return self._package["team_lead_role"]
        if key == "owned_paths":
            return json.dumps(self._package["owned_paths"])
        if key == "acceptance_criteria":
            if isinstance(metadata, dict) and isinstance(metadata.get("parent_acceptance_owned"), list):
                return json.dumps(metadata["parent_acceptance_owned"])
            return json.dumps(self._package["acceptance_criteria"])
        if key == "test_expectations":
            return json.dumps(self._package["test_expectations"])
        if key == "metadata":
            return json.dumps(metadata if isinstance(metadata, dict) else {}, sort_keys=True)
        return self._task[key]


def _parse_task_spec(
    item: dict[str, Any],
    *,
    index: int,
    parent_task: sqlite3.Row,
    parent_owned_paths: list[str],
    parent_acceptance: list[str],
    parent_tests: list[str],
    parent_acceptance_ids: dict[str, str],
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
    tests = _sanitize_test_expectations(_string_list_field(item, "test_expectations", fallback=parent_tests))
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
    focused_validation = _string_list_field(item, "focused_validation", fallback=[])
    parent_acceptance_owned = _parent_acceptance_owned(
        item,
        acceptance=acceptance,
        parent_acceptance=parent_acceptance,
        parent_acceptance_ids=parent_acceptance_ids,
    )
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
    if (
        parent_intent.requires_implementation
        and task_intent.discovery_only
        and not allow_discovery_only
        and not _is_dependent_validation_slice(
            item,
            title=title,
            goal=goal,
            estimated_writes=estimated_writes,
            dependencies=dependencies,
            tests=tests,
        )
    ):
        return None, (
            f"internal_tasks[{index}] is discovery-only: implementation/refactor parent tasks must not be "
            "decomposed into pure discovery-only worker tasks; the worker slice must include inspect, decide, "
            "and implement-or-block responsibility"
        )
    if (
        parent_intent.requires_implementation
        and estimated_writes > 0
        and _only_parent_tests(tests, parent_tests)
        and not focused_validation
    ):
        focused_validation = [
            "Define or run the narrowest focused validation for this slice before using parent acceptance tests."
        ]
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
                "validation_contract": _validation_contract(
                    focused_validation=focused_validation,
                    parent_acceptance_owned=parent_acceptance_owned,
                    parent_acceptance_ids=parent_acceptance_ids,
                    tests=tests,
                    parent_tests=parent_tests,
                    estimated_writes=estimated_writes,
                ),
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


def _load_decomposition_json(content: str) -> tuple[dict[str, Any] | Any | None, str | None]:
    try:
        return json.loads(content), None
    except json.JSONDecodeError as exc:
        repaired = re.sub(r',\s*""(?=\s*[},])', "", content)
        if repaired != content:
            try:
                return json.loads(repaired), None
            except json.JSONDecodeError:
                pass
        return None, f"invalid JSON: {exc.msg}"


def _string_list_field(item: dict[str, Any], name: str, *, fallback: list[str]) -> list[str]:
    value = item.get(name, fallback)
    if not isinstance(value, list):
        return fallback
    return [entry.strip() for entry in value if isinstance(entry, str) and entry.strip()]


def _sanitize_test_expectations(test_expectations: list[str]) -> list[str]:
    return [command for command in test_expectations if not _is_forbidden_inline_eval_command(command)]


def _is_forbidden_inline_eval_command(command: str) -> bool:
    stripped = command.strip()
    if "\n" in stripped:
        first_line = stripped.splitlines()[0]
        if _is_forbidden_interpreter_stdin_command(first_line):
            return True
    try:
        parts = shlex.split(stripped)
    except ValueError:
        return any(pattern in stripped for pattern in ("python -c", "python -", "node -e", "ruby -e", "perl -e", "php -r"))
    if len(parts) < 2:
        return False
    executable = parts[0].rsplit("/", 1)[-1]
    if executable in {"python", "python3", "node", "ruby", "perl", "php"} and parts[1] in {"-c", "-e", "-r"}:
        return True
    if executable in {"sh", "bash", "zsh"} and parts[1] in {"-c", "-lc"}:
        return True
    return False


def _is_forbidden_interpreter_stdin_command(command: str) -> bool:
    try:
        parts = shlex.split(command)
    except ValueError:
        return command.startswith(("python -", "python3 -", "node -", "ruby -", "perl -", "php -"))
    if len(parts) < 2:
        return False
    executable = parts[0].rsplit("/", 1)[-1]
    return executable in {"python", "python3", "node", "ruby", "perl", "php"} and parts[1] == "-"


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


def _parent_acceptance_owned(
    item: dict[str, Any],
    *,
    acceptance: list[str],
    parent_acceptance: list[str],
    parent_acceptance_ids: dict[str, str],
) -> list[str]:
    explicit_ids = _string_list_field(item, "parent_acceptance_owned_ids", fallback=[])
    if explicit_ids:
        id_to_criterion = {value: key for key, value in parent_acceptance_ids.items()}
        return [id_to_criterion[criterion_id] for criterion_id in explicit_ids if criterion_id in id_to_criterion]
    explicit = _string_list_field(item, "parent_acceptance_owned", fallback=[])
    if explicit:
        return _normalize_acceptance_references(explicit, parent_acceptance=parent_acceptance, parent_acceptance_ids=parent_acceptance_ids)
    return [criterion for criterion in acceptance if criterion in parent_acceptance]


def _normalize_acceptance_references(
    references: list[str],
    *,
    parent_acceptance: list[str],
    parent_acceptance_ids: dict[str, str],
) -> list[str]:
    id_to_criterion = {value.upper(): key for key, value in parent_acceptance_ids.items()}
    lower_to_criterion = {criterion.lower(): criterion for criterion in parent_acceptance}
    normalized: list[str] = []
    for reference in references:
        key = reference.strip()
        mapped = id_to_criterion.get(key.upper()) or lower_to_criterion.get(key.lower()) or key
        if mapped not in normalized:
            normalized.append(mapped)
    return normalized


def _validation_contract(
    *,
    focused_validation: list[str],
    parent_acceptance_owned: list[str],
    parent_acceptance_ids: dict[str, str],
    tests: list[str],
    parent_tests: list[str],
    estimated_writes: int,
) -> dict[str, Any]:
    parent_test_set = {test.strip() for test in parent_tests if test.strip()}
    parent_validation = [test for test in tests if test.strip() in parent_test_set]
    focused_tests = [test for test in tests if test.strip() not in parent_test_set]
    if focused_validation:
        focused_tests = _dedupe_strings([*focused_tests, *focused_validation])
    return {
        "schema_version": 1,
        "primary_validation": focused_tests,
        "parent_acceptance_owned": parent_acceptance_owned,
        "parent_acceptance_owned_ids": [
            parent_acceptance_ids[criterion]
            for criterion in parent_acceptance_owned
            if criterion in parent_acceptance_ids
        ],
        "parent_acceptance_id_map": dict(parent_acceptance_ids),
        "parent_validation": parent_validation,
        "parent_validation_role": "final_integration" if estimated_writes == 0 else "diagnostic_only",
        "requires_focused_validation": estimated_writes > 0,
    }


def _only_parent_tests(tests: list[str], parent_tests: list[str]) -> bool:
    if not tests or not parent_tests:
        return False
    parent_test_set = {test.strip() for test in parent_tests if test.strip()}
    return all(test.strip() in parent_test_set for test in tests if test.strip())


def _is_dependent_validation_slice(
    item: dict[str, Any],
    *,
    title: str | None,
    goal: str,
    estimated_writes: int,
    dependencies: list[str],
    tests: list[str],
) -> bool:
    if estimated_writes != 0 or not dependencies:
        return False
    text = " ".join(
        [
            title or "",
            goal,
            _string_field(item, "task_kind", fallback="") or "",
            _string_field(item, "scope_kind", fallback="") or "",
        ]
    ).lower()
    validation_terms = {"validate", "validation", "verify", "verification", "test", "tests", "spec", "specs"}
    return bool(tests) and any(term in text for term in validation_terms)


def _order_implementation_before_regression_specs(specs: list[WorkerTeamTaskSpec]) -> list[WorkerTeamTaskSpec]:
    if len(specs) < 2:
        return specs
    movable_titles = {spec.title for spec in specs if not spec.dependencies and _is_regression_spec_slice(spec)}
    if not movable_titles:
        return specs
    movable_specs: list[WorkerTeamTaskSpec] = []
    ordered: list[WorkerTeamTaskSpec] = []
    implementation_titles: list[str] = []
    changed = False
    for spec in specs:
        if spec.title in movable_titles:
            movable_specs.append(spec)
            continue
        if _is_code_implementation_slice(spec):
            filtered_dependencies = [dependency for dependency in spec.dependencies if dependency not in movable_titles]
            if filtered_dependencies != spec.dependencies:
                spec = WorkerTeamTaskSpec(
                    title=spec.title,
                    goal=spec.goal,
                    owned_paths=spec.owned_paths,
                    acceptance_criteria=spec.acceptance_criteria,
                    test_expectations=spec.test_expectations,
                    dependencies=filtered_dependencies,
                    assigned_role=spec.assigned_role,
                    metadata={
                        **spec.metadata,
                        "order_normalized": True,
                        "order_normalized_reason": "implementation slice cannot depend on regression specs that fail before implementation",
                    },
                )
                changed = True
        ordered.append(spec)
        if _is_code_implementation_slice(spec):
            implementation_titles.append(spec.title)
            changed = changed or bool(movable_specs)
    if not movable_specs or not implementation_titles:
        return specs
    relocated: list[WorkerTeamTaskSpec] = []
    for spec in movable_specs:
        relocated.append(
            WorkerTeamTaskSpec(
                title=spec.title,
                goal=spec.goal,
                owned_paths=spec.owned_paths,
                acceptance_criteria=spec.acceptance_criteria,
                test_expectations=spec.test_expectations,
                dependencies=implementation_titles,
                assigned_role=spec.assigned_role,
                metadata={
                    **spec.metadata,
                    "order_normalized": True,
                    "order_normalized_reason": "regression-spec slice depends on implementation slices for a passing worker result",
                },
            )
        )
    return ordered + relocated if changed else specs


def _order_specs_by_dependencies(
    specs: list[WorkerTeamTaskSpec],
    *,
    allowed_external_dependency_titles: list[str] | None = None,
) -> list[WorkerTeamTaskSpec]:
    title_to_spec = {spec.title: spec for spec in specs}
    if len(title_to_spec) != len(specs):
        return specs
    external_titles = set(allowed_external_dependency_titles or [])
    known_dependencies = {
        spec.title: [dependency for dependency in spec.dependencies if dependency in title_to_spec] for spec in specs
    }
    if any(
        any(dependency not in title_to_spec and dependency not in external_titles for dependency in spec.dependencies)
        for spec in specs
    ):
        return specs

    ordered: list[WorkerTeamTaskSpec] = []
    ordered_titles: set[str] = set()
    remaining = list(specs)
    while remaining:
        ready = [spec for spec in remaining if all(dependency in ordered_titles for dependency in known_dependencies[spec.title])]
        if not ready:
            return specs
        for spec in ready:
            ordered.append(spec)
            ordered_titles.add(spec.title)
            remaining.remove(spec)
    return ordered


def _validate_dependency_graph(
    specs: list[WorkerTeamTaskSpec],
    *,
    allowed_external_dependency_titles: list[str],
) -> str | None:
    titles = [spec.title for spec in specs]
    duplicate_titles = sorted({title for title in titles if titles.count(title) > 1})
    if duplicate_titles:
        return f"internal task titles must be unique; duplicate titles: {', '.join(duplicate_titles)}"
    known_titles = set(titles)
    external_titles = set(allowed_external_dependency_titles)
    for spec in specs:
        unknown = [
            dependency
            for dependency in spec.dependencies
            if dependency not in known_titles and dependency not in external_titles
        ]
        if unknown:
            return (
                f"internal task {spec.title!r} depends on unknown internal task(s): "
                f"{', '.join(unknown)}"
            )
        if spec.title in spec.dependencies:
            return f"internal task {spec.title!r} must not depend on itself"

    visiting: set[str] = set()
    visited: set[str] = set()
    stack: list[str] = []
    dependencies_by_title = {spec.title: list(spec.dependencies) for spec in specs}

    def visit(title: str) -> list[str] | None:
        if title in visiting:
            start = stack.index(title) if title in stack else 0
            return stack[start:] + [title]
        if title in visited:
            return None
        visiting.add(title)
        stack.append(title)
        for dependency in dependencies_by_title[title]:
            if dependency not in known_titles:
                continue
            cycle = visit(dependency)
            if cycle is not None:
                return cycle
        stack.pop()
        visiting.remove(title)
        visited.add(title)
        return None

    for title in titles:
        cycle = visit(title)
        if cycle is not None:
            return f"internal task dependency graph contains a cycle: {' -> '.join(cycle)}"
    return None


def _assign_validation_scopes(
    specs: list[WorkerTeamTaskSpec],
    *,
    parent_owned_paths: list[str],
    parent_acceptance: list[str],
    parent_tests: list[str],
    max_internal_tasks: int,
) -> list[WorkerTeamTaskSpec]:
    if len(specs) < 2 or not parent_tests:
        return [_with_validation_scope(spec, "parent" if len(specs) == 1 else "slice") for spec in specs]
    implementation_specs = [spec for spec in specs if _estimated_writes(spec) > 0]
    if len(implementation_specs) < 2:
        return [_with_validation_scope(spec, _validation_scope_for_existing_slice(spec)) for spec in specs]
    implementation_titles = [spec.title for spec in implementation_specs]
    scoped: list[WorkerTeamTaskSpec] = []
    has_parent_validation = False
    for spec in specs:
        existing_scope = _validation_scope_for_existing_slice(spec)
        if existing_scope == "parent":
            has_parent_validation = True
            scoped.append(_with_validation_scope(spec, "parent"))
            continue
        scope = "deferred_parent" if spec.title in implementation_titles else existing_scope
        scoped.append(_with_validation_scope(spec, scope))
    if has_parent_validation:
        return scoped
    if len(scoped) >= max_internal_tasks:
        return [
            _with_parent_validation_needed(
                spec,
                implementation_titles=implementation_titles,
                reason="parent validation requires an additional worker-team slice; implementation slices were preserved",
            )
            for spec in scoped
        ]
    return scoped + [
        _parent_validation_spec(
            parent_owned_paths=parent_owned_paths,
            parent_acceptance=parent_acceptance,
            parent_tests=parent_tests,
            implementation_titles=implementation_titles,
            split_reason="auto-added final validation for a multi-slice implementation team",
        )
    ]


def _parent_validation_spec(
    *,
    parent_owned_paths: list[str],
    parent_acceptance: list[str],
    parent_tests: list[str],
    implementation_titles: list[str],
    split_reason: str,
) -> WorkerTeamTaskSpec:
    return WorkerTeamTaskSpec(
        title="Run Parent Acceptance Validation",
        goal="Run the parent task acceptance validation after all implementation slices have completed.",
        owned_paths=_dedupe_strings(parent_owned_paths),
        acceptance_criteria=list(parent_acceptance),
        test_expectations=list(parent_tests),
        dependencies=implementation_titles,
        assigned_role="worker",
        metadata={
            "model_decomposed": True,
            "estimated_reads": min(len(parent_owned_paths), DEFAULT_MAX_ESTIMATED_READS_PER_WORKER_TASK),
            "estimated_writes": 0,
            "max_reads_per_worker": DEFAULT_MAX_ESTIMATED_READS_PER_WORKER_TASK,
            "max_writes_per_worker": DEFAULT_MAX_ESTIMATED_WRITES_PER_WORKER_TASK,
            "max_read_file_requests": MAX_READ_ONLY_ANALYSIS_READ_FILE_REQUESTS,
            "validation_scope": "parent",
            "validation_contract": {
                "schema_version": 1,
                "primary_validation": list(parent_tests),
                "parent_acceptance_owned": list(parent_acceptance),
                "parent_validation": list(parent_tests),
                "parent_validation_role": "final_integration",
                "requires_focused_validation": False,
            },
            "verification_only": True,
            "implementation_pressure": False,
            "task_intent": task_intent_metadata(
                task_kind="validation",
                deliverable_types=["analysis_report"],
                estimated_writes=0,
                requires_code_change=False,
                allows_no_change=True,
                requires_discovery=False,
                scope_kind="validation_slice",
            ),
            "split_reason": split_reason,
            "order_normalized": True,
            "order_normalized_reason": "parent test expectations are enforced after dependent implementation slices",
        },
    )


def _validation_scope_for_existing_slice(spec: WorkerTeamTaskSpec) -> str:
    metadata = spec.metadata if isinstance(spec.metadata, dict) else {}
    scope = str(metadata.get("validation_scope") or "").strip()
    if scope in {"slice", "parent", "deferred_parent"}:
        return scope
    if _is_dependent_validation_spec(spec):
        return "parent"
    return "slice"


def _with_validation_scope(spec: WorkerTeamTaskSpec, scope: str) -> WorkerTeamTaskSpec:
    metadata = spec.metadata if isinstance(spec.metadata, dict) else {}
    if metadata.get("validation_scope") == scope:
        return spec
    return WorkerTeamTaskSpec(
        title=spec.title,
        goal=spec.goal,
        owned_paths=spec.owned_paths,
        acceptance_criteria=spec.acceptance_criteria,
        test_expectations=spec.test_expectations,
        dependencies=spec.dependencies,
        assigned_role=spec.assigned_role,
        metadata={**metadata, "validation_scope": scope},
    )


def _with_parent_validation_needed(
    spec: WorkerTeamTaskSpec,
    *,
    implementation_titles: list[str],
    reason: str,
) -> WorkerTeamTaskSpec:
    metadata = spec.metadata if isinstance(spec.metadata, dict) else {}
    if metadata.get("parent_validation_needed") is True:
        return spec
    return WorkerTeamTaskSpec(
        title=spec.title,
        goal=spec.goal,
        owned_paths=spec.owned_paths,
        acceptance_criteria=spec.acceptance_criteria,
        test_expectations=spec.test_expectations,
        dependencies=spec.dependencies,
        assigned_role=spec.assigned_role,
        metadata={
            **metadata,
            "parent_validation_needed": True,
            "parent_validation_needed_reason": reason,
            "parent_validation_dependencies": list(implementation_titles),
        },
    )


def _replace_spec_dependencies(spec: WorkerTeamTaskSpec, dependencies: list[str], *, reason: str) -> WorkerTeamTaskSpec:
    if dependencies == spec.dependencies:
        return spec
    return WorkerTeamTaskSpec(
        title=spec.title,
        goal=spec.goal,
        owned_paths=spec.owned_paths,
        acceptance_criteria=spec.acceptance_criteria,
        test_expectations=spec.test_expectations,
        dependencies=dependencies,
        assigned_role=spec.assigned_role,
        metadata={
            **spec.metadata,
            "order_normalized": True,
            "order_normalized_reason": reason,
        },
    )


def _is_regression_spec_slice(spec: WorkerTeamTaskSpec) -> bool:
    metadata = spec.metadata if isinstance(spec.metadata, dict) else {}
    estimated_writes = _estimated_writes(spec)
    if not isinstance(estimated_writes, int) or estimated_writes <= 0:
        return False
    text = _spec_text(spec, include_test_expectations=False)
    paths_are_tests = bool(spec.owned_paths) and all(
        path.strip("/").split("/", 1)[0].lower() in {"spec", "specs", "test", "tests"} for path in spec.owned_paths
    )
    creates_tests = any(term in text for term in ("add", "create", "write", "cover", "coverage", "regression"))
    names_tests = any(term in text for term in ("test", "tests", "spec", "specs", "pytest", "regression"))
    implementation_terms = ("fix ", "update ", "implement ", "refactor ")
    if paths_are_tests:
        return names_tests
    return creates_tests and names_tests and not any(term in text for term in implementation_terms)


def _is_code_implementation_slice(spec: WorkerTeamTaskSpec) -> bool:
    estimated_writes = _estimated_writes(spec)
    if not isinstance(estimated_writes, int) or estimated_writes <= 0:
        return False
    if _is_regression_spec_slice(spec):
        return False
    text = _spec_text(spec)
    return any(
        term in text for term in ("fix", "update", "implement", "refactor", "extend", "calculation", "logic", "behavior", "feature")
    )


def _is_dependent_validation_spec(spec: WorkerTeamTaskSpec) -> bool:
    estimated_writes = _estimated_writes(spec)
    return estimated_writes == 0 and bool(spec.dependencies) and any(
        term in _spec_text(spec) for term in ("validate", "validation", "verify", "verification")
    )


def _spec_text(spec: WorkerTeamTaskSpec, *, include_test_expectations: bool = True) -> str:
    parts = [
        spec.title,
        spec.goal,
        " ".join(spec.acceptance_criteria),
        " ".join(spec.owned_paths),
        str((spec.metadata if isinstance(spec.metadata, dict) else {}).get("split_reason") or ""),
    ]
    if include_test_expectations:
        parts.append(" ".join(spec.test_expectations))
    return " ".join(
        parts
    ).lower()


def _dedupe_strings(values: list[str]) -> list[str]:
    result: list[str] = []
    seen: set[str] = set()
    for value in values:
        if value not in seen:
            result.append(value)
            seen.add(value)
    return result


def _acceptance_id_map(parent_acceptance: list[str]) -> dict[str, str]:
    return {criterion: f"AC{index}" for index, criterion in enumerate(parent_acceptance, start=1) if criterion}


def _parent_acceptance_id_map(parent_task: sqlite3.Row, parent_acceptance: list[str]) -> dict[str, str]:
    try:
        metadata = json.loads(parent_task["metadata"])
    except (IndexError, KeyError, TypeError, json.JSONDecodeError):
        metadata = {}
    if isinstance(metadata, dict) and isinstance(metadata.get("parent_acceptance_id_map"), dict):
        mapped = {
            criterion: str(metadata["parent_acceptance_id_map"][criterion])
            for criterion in parent_acceptance
            if criterion in metadata["parent_acceptance_id_map"]
        }
        if len(mapped) == len([criterion for criterion in parent_acceptance if criterion]):
            return mapped
    return _acceptance_id_map(parent_acceptance)


def _estimated_writes(spec: WorkerTeamTaskSpec) -> int:
    metadata = spec.metadata if isinstance(spec.metadata, dict) else {}
    value = metadata.get("estimated_writes")
    return value if isinstance(value, int) else 0


def _validate_parent_contract_coverage(
    specs: list[WorkerTeamTaskSpec],
    *,
    parent_acceptance: list[str],
    parent_tests: list[str],
    parent_requires_implementation: bool,
) -> str | None:
    if not specs or not parent_acceptance:
        return None
    implementation_specs = [spec for spec in specs if _estimated_writes(spec) > 0]
    parent_acceptance_set = {criterion for criterion in parent_acceptance if criterion}
    covered_by_implementation: set[str] = set()
    for index, spec in enumerate(specs):
        metadata = spec.metadata if isinstance(spec.metadata, dict) else {}
        contract = metadata.get("validation_contract") if isinstance(metadata.get("validation_contract"), dict) else {}
        owned = _string_list(contract.get("parent_acceptance_owned"))
        invalid_owned = [criterion for criterion in owned if criterion not in parent_acceptance_set]
        if invalid_owned:
            return (
                f"internal_tasks[{index}].parent_acceptance_owned references criteria outside parent acceptance: "
                + ", ".join(invalid_owned)
            )
        if (
            len(parent_acceptance) > 1
            and len(implementation_specs) > 1
            and _estimated_writes(spec) > 0
            and spec.acceptance_criteria == parent_acceptance
        ):
            return (
                f"internal_tasks[{index}].acceptance_criteria inherits the full parent contract in a multi-slice "
                "decomposition; assign only the criteria owned by this slice"
            )
        if parent_requires_implementation and _estimated_writes(spec) > 0:
            covered_by_implementation.update(owned)
            primary_validation = _string_list(contract.get("primary_validation"))
            parent_validation = set(_string_list(contract.get("parent_validation")))
            focused_validation = [item for item in primary_validation if item not in parent_validation]
            if len(implementation_specs) > 1 and not focused_validation:
                return (
                    f"internal_tasks[{index}] is an implementation slice without focused validation; "
                    "include focused_validation for the slice instead of relying only on parent validation"
                )
            if not owned:
                return (
                    f"internal_tasks[{index}] is an implementation slice without parent_acceptance_owned; "
                    "assign at least one exact parent acceptance criterion to the slice"
                )
    missing = [criterion for criterion in parent_acceptance if criterion not in covered_by_implementation]
    if parent_requires_implementation and implementation_specs and missing:
        return "parent acceptance criteria are not owned by any implementation slice: " + ", ".join(missing)
    return None


def _string_list(value: object) -> list[str]:
    if not isinstance(value, list):
        return []
    return [item.strip() for item in value if isinstance(item, str) and item.strip()]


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
    text = " ".join(
        str(parent_task[key])
        for key in ["title", "goal"]
        if hasattr(parent_task, "keys") and key in parent_task.keys() and parent_task[key]
    ).lower()
    if _looks_like_analysis_parent_task(text):
        return classify_task_intent_metadata(
            task_intent_metadata(
                task_kind="audit",
                deliverable_types=["analysis_report", "no_change_decision"],
                estimated_writes=0,
                requires_code_change=False,
                allows_no_change=False,
                requires_discovery=True,
                scope_kind="analysis_slice",
            )
        )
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


def _looks_like_analysis_parent_task(text: str) -> bool:
    if not text.strip():
        return False
    analysis_markers = ["analysis-only", "analysis_report", "no_change_decision", "audit", "gap audit", "report"]
    if not any(marker in text for marker in analysis_markers):
        return False
    implementation_markers = ["implement", "fix", "build", "create the entire", "substantially upgrade"]
    no_write_markers = ["do not modify", "do not edit", "without modifying", "analysis-only"]
    if any(marker in text for marker in no_write_markers):
        return True
    return not any(marker in text for marker in implementation_markers)


def _path_is_within_any(path: str, parent_paths: list[str]) -> bool:
    normalized = path.strip("/")
    for parent_path in parent_paths:
        parent = parent_path.strip("/")
        if normalized == parent or normalized.startswith(f"{parent}/"):
            return True
    return False
