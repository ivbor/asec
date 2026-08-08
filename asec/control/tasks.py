from __future__ import annotations

import json
import uuid
from typing import Any

from ..monitoring.artifacts import now
from ..monitoring.audit import record_event
from ..runtime.config import Config
from asec.control.models import TaskCreate
from .storage.repositories.tasks import get_task as get_task_row
from .storage.repositories.tasks import insert_task, project_exists


def create_task(conn: Any, config: Config, task: TaskCreate, *, actor: str = "operator") -> str:
    task.validate()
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


def get_task(conn: Any, task_id: str) -> Any:
    row = get_task_row(conn, task_id)
    if row is None:
        raise ValueError(f"task not found: {task_id}")
    return row
