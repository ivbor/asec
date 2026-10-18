from __future__ import annotations

import json
import sqlite3
import hashlib
import re
from pathlib import PurePosixPath
from typing import Any

from asec.control.models import TaskCreate
from asec.control.storage.repositories import tasks as task_repo
from asec.control.tasks import create_task
from asec.monitoring.artifacts import now
from asec.monitoring.audit import record_event
from asec.runtime.config import Config
from asec.storage.types import DatabaseConnection
from asec.worker.validation_obligations import result_validation_obligations

from .parent_task_contract import validate_parent_task_contract


def create_parent_split_tasks_from_model_output(
    conn: DatabaseConnection,
    config: Config,
    *,
    parent_task: sqlite3.Row,
    model_output: str,
    actor: str = "team_lead",
) -> list[str]:
    suggestions = _split_suggestions(model_output)
    if not suggestions:
        return []
    budget = parent_split_budget(conn, parent_task)
    depth = parent_split_depth(conn, str(parent_task["id"]))
    if depth >= budget:
        raise ValueError(f"parent split recursion budget exhausted: depth {depth}, budget {budget}")
    parent_owned_paths = _json_list(parent_task["owned_paths"])
    parent_dependencies = _json_list(parent_task["dependencies"])
    prior_titles: set[str] = set()
    sibling_paths: list[str] = []
    prepared: list[dict[str, Any]] = []
    for index, suggestion in enumerate(suggestions, start=1):
        if not isinstance(suggestion, dict):
            raise ValueError(f"suggested_parent_tasks[{index}] must be an object")
        title = _string_field(suggestion, "title", fallback=f"{parent_task['title']} [{index}]")
        goal = _string_field(suggestion, "goal")
        owned_paths = _string_list_field(suggestion, "owned_paths", fallback=parent_owned_paths)
        acceptance = _string_list_field(suggestion, "acceptance_criteria", fallback=[])
        tests = _string_list_field(suggestion, "test_expectations", fallback=[])
        dependencies = _string_list_field(suggestion, "dependencies", fallback=[])
        if not goal:
            raise ValueError(f"suggested_parent_tasks[{index}].goal is required")
        if not all(_path_is_within_any(path, parent_owned_paths) for path in owned_paths):
            raise ValueError(f"suggested_parent_tasks[{index}].owned_paths must stay inside parent owned_paths")
        overlap = _first_overlap(owned_paths, sibling_paths)
        if overlap is not None:
            raise ValueError(f"suggested_parent_tasks[{index}].owned_paths overlap sibling split path: {overlap}")
        contract = validate_parent_task_contract(
            title=title,
            goal=goal,
            owned_paths=owned_paths,
            acceptance_criteria=acceptance,
            test_expectations=tests,
            dependencies=dependencies,
            prior_dependency_titles=prior_titles,
            allow_external_dependencies=False,
        )
        if not contract.passed:
            raise ValueError(
                f"suggested_parent_tasks[{index}] parent contract is incomplete: "
                + "; ".join(contract.issues)
            )
        prepared.append(
            {
                "title": title,
                "goal": goal,
                "owned_paths": owned_paths,
                "acceptance": acceptance,
                "tests": tests,
                "dependencies": dependencies,
                "owner_role": _string_field(suggestion, "owner_role", fallback=parent_task["owner_role"])
                or parent_task["owner_role"],
            }
        )
        prior_titles.add(title)
        sibling_paths.extend(owned_paths)
    split_signature = _split_signature(prepared)
    existing_split_child_ids = _matching_existing_split_child_ids(conn, str(parent_task["id"]), split_signature)
    if existing_split_child_ids:
        record_event(
            conn,
            config,
            actor=actor,
            event_type="task.parent_split_duplicate_ignored",
            target_type="task",
            target_id=parent_task["id"],
            metadata={"split_signature": split_signature, "child_task_ids": existing_split_child_ids},
        )
        return existing_split_child_ids
    created_task_ids: list[str] = []
    created_by_title: dict[str, str] = {}
    for item in prepared:
        existing = task_repo.find_task_by_project_title_goal(
            conn,
            project_id=parent_task["project_id"],
            title=item["title"],
            goal=item["goal"],
        )
        if existing is not None:
            task_id = str(existing["id"])
            created_task_ids.append(task_id)
            created_by_title[item["title"]] = task_id
            continue
        task_id = create_task(
            conn,
            config,
            TaskCreate(
                project_id=parent_task["project_id"],
                sprint_id=parent_task["sprint_id"],
                title=item["title"],
                goal=item["goal"],
                owner_role=item["owner_role"],
                owned_paths=item["owned_paths"],
                dependencies=[
                    *parent_dependencies,
                    f"source_task:{parent_task['id']}",
                    *[created_by_title.get(dependency, dependency) for dependency in item["dependencies"]],
                ],
                allowed_tools=_json_list(parent_task["allowed_tools"]),
                required_capabilities=_json_list(parent_task["required_capabilities"]),
                acceptance_criteria=item["acceptance"],
                test_expectations=item["tests"],
                max_attempts=int(parent_task["max_attempts"] or 3),
            ),
            actor=actor,
            enforce_parent_contract=True,
        )
        created_task_ids.append(task_id)
        created_by_title[item["title"]] = task_id
    record_event(
        conn,
        config,
        actor=actor,
        event_type="task.parent_split_children_created",
        target_type="task",
        target_id=parent_task["id"],
        metadata={"split_signature": split_signature, "child_task_ids": created_task_ids},
    )
    return created_task_ids


def parent_split_budget(conn: DatabaseConnection, parent_task: sqlite3.Row) -> int:
    """Return architect-derived split depth budget for this task."""

    sprint_id = parent_task["sprint_id"] if "sprint_id" in parent_task.keys() else None
    if not sprint_id:
        return 2
    row = conn.execute(
        """
        SELECT sp.capacity_budget, sp.token_budget, ap.summary, ap.testing_strategy,
               ap.api_boundaries, ap.integration_list
        FROM sprint_plans sp
        JOIN architecture_packages ap ON ap.id = sp.architecture_package_id
        WHERE sp.id = ?
        """,
        (sprint_id,),
    ).fetchone()
    if row is None:
        return 2
    explicit_budget = _explicit_parent_split_budget(row["capacity_budget"])
    if explicit_budget is not None:
        return explicit_budget
    text = " ".join(
        str(row[key] or "")
        for key in ["capacity_budget", "summary", "testing_strategy", "api_boundaries", "integration_list"]
    ).lower()
    token_budget = int(row["token_budget"] or 0)
    if token_budget >= 8000 or any(term in text for term in ("complex", "large", "multi-team", "multi team", "distributed")):
        return 4
    if token_budget >= 3000 or any(term in text for term in ("moderate", "several", "multiple", "integration")):
        return 3
    return 2


def parent_split_depth(conn: DatabaseConnection, task_id: str, *, _seen: set[str] | None = None) -> int:
    seen = _seen or set()
    if task_id in seen:
        return 0
    seen.add(task_id)
    row = task_repo.get_task(conn, task_id)
    if row is None:
        return 0
    source_ids = [
        dependency.split(":", 1)[1]
        for dependency in _json_list(row["dependencies"])
        if dependency.startswith("source_task:")
    ]
    if not source_ids:
        return 0
    return 1 + max(parent_split_depth(conn, source_id, _seen=seen) for source_id in source_ids)


def child_tasks_for_parent_split(conn: DatabaseConnection, parent_task_id: str) -> list[sqlite3.Row]:
    needle = f"source_task:{parent_task_id}"
    rows = conn.execute(
        "SELECT * FROM tasks WHERE dependencies LIKE ? ORDER BY created_at",
        (f"%{needle}%",),
    ).fetchall()
    return [row for row in rows if needle in _json_list(row["dependencies"])]


def descendant_tasks_for_parent_split(conn: DatabaseConnection, parent_task_id: str) -> list[sqlite3.Row]:
    descendants: list[sqlite3.Row] = []
    pending = [parent_task_id]
    seen = {parent_task_id}
    while pending:
        current_id = pending.pop(0)
        for child in child_tasks_for_parent_split(conn, current_id):
            child_id = str(child["id"])
            if child_id in seen:
                continue
            seen.add(child_id)
            descendants.append(child)
            pending.append(child_id)
    return descendants


def reconcile_parent_split_rollups(
    conn: DatabaseConnection,
    config: Config,
    *,
    actor: str = "dispatcher",
) -> list[str]:
    rolled_up: list[str] = []
    while True:
        changed = False
        parents = conn.execute("SELECT * FROM tasks WHERE status = 'blocked' ORDER BY updated_at").fetchall()
        for parent in parents:
            children = child_tasks_for_parent_split(conn, str(parent["id"]))
            if not children:
                continue
            descendants = descendant_tasks_for_parent_split(conn, str(parent["id"]))
            descendant_statuses = {str(descendant["status"]) for descendant in descendants}
            if descendant_statuses <= {"merged", "superseded", "cancelled"} and any(
                descendant["status"] == "merged" for descendant in descendants
            ):
                coverage_issues = _parent_rollup_acceptance_issues(
                    conn,
                    config,
                    parent,
                    descendants,
                )
                if coverage_issues:
                    record_event(
                        conn,
                        config,
                        actor=actor,
                        event_type="task.parent_split_rollup_blocked",
                        target_type="task",
                        target_id=parent["id"],
                        metadata={
                            "child_task_ids": [child["id"] for child in children],
                            "descendant_task_ids": [descendant["id"] for descendant in descendants],
                            "issues": coverage_issues,
                        },
                    )
                    continue
                conn.execute("UPDATE tasks SET status = 'merged', updated_at = ? WHERE id = ?", (now(), parent["id"]))
                record_event(
                    conn,
                    config,
                    actor=actor,
                    event_type="task.parent_split_rolled_up",
                    target_type="task",
                    target_id=parent["id"],
                    metadata={
                        "child_task_ids": [child["id"] for child in children],
                        "descendant_task_ids": [descendant["id"] for descendant in descendants],
                        "to": "merged",
                    },
                )
                rolled_up.append(str(parent["id"]))
                changed = True
        if not changed:
            return rolled_up


def _split_suggestions(model_output: str) -> list[Any]:
    try:
        payload = json.loads(model_output)
    except json.JSONDecodeError:
        return []
    if (
        isinstance(payload, dict)
        and isinstance(payload.get("oversized_response"), dict)
        and payload["oversized_response"].get("status") == "requires_further_parent_split"
        and isinstance(payload["oversized_response"].get("suggested_parent_tasks"), list)
        and payload["oversized_response"]["suggested_parent_tasks"]
    ):
        payload = payload["oversized_response"]
    if not isinstance(payload, dict) or payload.get("status") != "requires_further_parent_split":
        return []
    suggestions = payload.get("suggested_parent_tasks")
    return suggestions if isinstance(suggestions, list) else []


def _split_signature(items: list[dict[str, Any]]) -> str:
    normalized = [
        {
            "owned_paths": sorted(_normalize_owned_path(path) or path for path in item["owned_paths"]),
            "acceptance": sorted(_normalize_text(value) for value in item["acceptance"]),
            "tests": sorted(_normalize_text(value) for value in item["tests"]),
        }
        for item in items
    ]
    payload = json.dumps(sorted(normalized, key=lambda item: (item["owned_paths"], item["acceptance"])), sort_keys=True)
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def _matching_existing_split_child_ids(conn: DatabaseConnection, parent_task_id: str, split_signature: str) -> list[str]:
    rows = conn.execute(
        """
        SELECT metadata
        FROM audit_events
        WHERE target_type = 'task'
          AND target_id = ?
          AND event_type = 'task.parent_split_children_created'
        ORDER BY created_at DESC
        """,
        (parent_task_id,),
    ).fetchall()
    for row in rows:
        try:
            metadata = json.loads(row["metadata"])
        except (TypeError, json.JSONDecodeError):
            continue
        if metadata.get("split_signature") != split_signature:
            continue
        child_ids = [str(child_id) for child_id in metadata.get("child_task_ids", []) if str(child_id).strip()]
        direct_child_ids = {str(child["id"]) for child in child_tasks_for_parent_split(conn, parent_task_id)}
        if child_ids and set(child_ids) <= direct_child_ids:
            return child_ids
    return []


def _explicit_parent_split_budget(raw_capacity_budget: object) -> int | None:
    if raw_capacity_budget is None:
        return None
    text = str(raw_capacity_budget)
    candidates: list[Any] = []
    try:
        parsed = json.loads(text)
    except json.JSONDecodeError:
        parsed = None
    if isinstance(parsed, dict):
        candidates.extend(
            parsed.get(key) for key in ("parent_split_budget", "task_complexity_budget", "recursive_split_budget")
        )
    lowered = text.lower()
    for marker in ("parent_split_budget", "task_complexity_budget", "recursive_split_budget"):
        marker_index = lowered.find(marker)
        if marker_index < 0:
            continue
        tail = lowered[marker_index + len(marker) :]
        match = re.search(r"\b([1-8])\b", tail[:24])
        if match:
            candidates.append(match.group(1))
    for candidate in candidates:
        try:
            budget = int(candidate)
        except (TypeError, ValueError):
            continue
        if 1 <= budget <= 8:
            return budget
    return None


def _parent_rollup_acceptance_issues(
    conn: DatabaseConnection,
    config: Config,
    parent: sqlite3.Row,
    descendants: list[sqlite3.Row],
) -> list[str]:
    parent_acceptance = _json_list(parent["acceptance_criteria"])
    if not parent_acceptance:
        return ["parent task has no acceptance criteria to roll up"]
    merged_descendants = [descendant for descendant in descendants if descendant["status"] == "merged"]
    proven_acceptance = [
        str(obligation.get("acceptance_criterion") or "")
        for descendant in merged_descendants
        for obligation in result_validation_obligations(conn, config, task_id=str(descendant["id"]))
        if obligation.get("status") == "satisfied"
    ]
    if proven_acceptance:
        return [
            f"parent acceptance is not covered by proven split-child validation obligations: {criterion}"
            for criterion in parent_acceptance
            if not any(_texts_related(criterion, proven) for proven in proven_acceptance)
        ]
    child_acceptance = [
        criterion
        for descendant in merged_descendants
        for criterion in _json_list(descendant["acceptance_criteria"])
    ]
    child_tests = [
        expectation
        for descendant in merged_descendants
        for expectation in _json_list(descendant["test_expectations"])
    ]
    issues: list[str] = []
    for criterion in parent_acceptance:
        if not any(_texts_related(criterion, child_criterion) for child_criterion in child_acceptance):
            issues.append(f"parent acceptance is not covered by merged split children: {criterion}")
    if not child_tests:
        issues.append("merged split children did not retain validation evidence")
    return issues


def _texts_related(left: str, right: str) -> bool:
    left_tokens = set(_normalize_text(left).split())
    right_tokens = set(_normalize_text(right).split())
    if not left_tokens or not right_tokens:
        return False
    if left_tokens <= right_tokens or right_tokens <= left_tokens:
        return True
    return len(left_tokens & right_tokens) >= min(2, len(left_tokens), len(right_tokens))


def _normalize_text(text: str) -> str:
    return " ".join(
        token
        for token in str(text).lower().replace("_", " ").replace("-", " ").split()
        if token.strip()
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


def _json_list(value: object) -> list[str]:
    if isinstance(value, str):
        try:
            value = json.loads(value)
        except json.JSONDecodeError:
            return []
    if not isinstance(value, list):
        return []
    return [str(item) for item in value if str(item).strip()]


def _path_is_within_any(path: str, parents: list[str]) -> bool:
    normalized = _normalize_owned_path(path)
    if normalized is None:
        return False
    for parent in parents:
        normalized_parent = _normalize_owned_path(parent)
        if normalized_parent is None:
            continue
        if normalized_parent == ".":
            return True
        if normalized == normalized_parent or normalized.startswith(f"{normalized_parent}/"):
            return True
    return False


def _first_overlap(paths: list[str], existing: list[str]) -> str | None:
    for path in paths:
        normalized = _normalize_owned_path(path)
        if normalized is None:
            continue
        for other in existing:
            normalized_other = _normalize_owned_path(other)
            if normalized_other is None:
                continue
            if (
                normalized == normalized_other
                or normalized.startswith(f"{normalized_other}/")
                or normalized_other.startswith(f"{normalized}/")
            ):
                return f"{path} overlaps {other}"
    return None


def _normalize_owned_path(path: str) -> str | None:
    if not isinstance(path, str) or not path.strip():
        return None
    candidate = PurePosixPath(path.strip())
    if candidate.is_absolute():
        return None
    parts = [part for part in candidate.parts if part not in {"", "."}]
    if any(part == ".." for part in parts):
        return None
    return "/".join(parts) or "."
