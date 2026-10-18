from __future__ import annotations

from asec.storage.types import DatabaseConnection

import json
import uuid
from typing import Any

from ..monitoring.artifacts import now
from ..monitoring.audit import record_event
from ..runtime.config import Config
from asec.control.models import TaskCreate
from asec.planning.parent_task_contract import validate_parent_task_contract
from .storage.repositories.tasks import get_task as get_task_row
from .storage.repositories.tasks import insert_task, project_exists, update_task_owned_paths


def create_task(
    conn: DatabaseConnection,
    config: Config,
    task: TaskCreate,
    *,
    actor: str = "operator",
    enforce_parent_contract: bool = False,
) -> str:
    task.validate()
    if enforce_parent_contract:
        contract = validate_parent_task_contract(
            title=task.title,
            goal=task.goal,
            owned_paths=task.owned_paths,
            acceptance_criteria=task.acceptance_criteria,
            test_expectations=task.test_expectations,
        )
        if not contract.passed:
            raise ValueError("task parent contract is incomplete: " + "; ".join(contract.issues))
    if not project_exists(conn, task.project_id):
        raise ValueError(f"project not found: {task.project_id}")
    task_id = str(uuid.uuid4())
    timestamp = now()
    insert_task(
        conn,
        task_id=task_id,
        project_id=task.project_id,
        sprint_id=task.sprint_id,
        title=task.title,
        goal=task.goal,
        owner_role=task.owner_role,
        dependencies_json=json.dumps(task.dependencies),
        owned_paths_json=json.dumps(task.owned_paths),
        allowed_tools_json=json.dumps(task.allowed_tools),
        required_capabilities_json=json.dumps(task.required_capabilities),
        acceptance_criteria_json=json.dumps(task.acceptance_criteria),
        test_expectations_json=json.dumps(task.test_expectations),
        max_attempts=task.max_attempts,
        timestamp=timestamp,
    )
    record_event(
        conn,
        config,
        actor=actor,
        event_type="task.created",
        target_type="task",
        target_id=task_id,
        metadata={"title": task.title, "project_id": task.project_id},
    )
    return task_id


def get_task(conn: DatabaseConnection, task_id: str) -> Any:
    row = get_task_row(conn, task_id)
    if row is None:
        raise ValueError(f"task not found: {task_id}")
    return row


def replace_task_owned_paths(
    conn: DatabaseConnection,
    config: Config,
    *,
    task_id: str,
    owned_paths: list[str],
    actor: str = "operator",
) -> None:
    """Correct a task scope after operator review of concrete repository paths."""

    task = get_task(conn, task_id)
    if not owned_paths or any(not isinstance(path, str) or not path.strip() for path in owned_paths):
        raise ValueError("task owned_paths must contain non-empty strings")
    timestamp = now()
    update_task_owned_paths(conn, task_id=task_id, owned_paths_json=json.dumps(owned_paths), updated_at=timestamp)
    record_event(
        conn,
        config,
        actor=actor,
        event_type="task.owned_paths_replaced",
        target_type="task",
        target_id=task_id,
        metadata={"project_id": task["project_id"], "owned_paths": owned_paths},
    )
