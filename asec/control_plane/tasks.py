from __future__ import annotations

from asec.storage.types import DatabaseConnection

import sqlite3
from typing import Any

from asec.control.states import transition_task
from asec.control.storage.repositories.control_states import get_task_status
from asec.runtime.config import Config


def transition_task_status(
    conn: DatabaseConnection,
    config: Config,
    *,
    task_id: str,
    status: str,
    actor: str = "operator",
) -> dict[str, Any]:
    before = get_task_status(conn, task_id)
    transition_task(conn, config, task_id=task_id, new_status=status, actor=actor)
    after = get_task_status(conn, task_id)
    return {
        "applied": True,
        "task_id": task_id,
        "from": before,
        "to": after,
    }
