from __future__ import annotations

import sqlite3
from dataclasses import dataclass

from asec.config import Config
from asec.states import transition_task


@dataclass(frozen=True)
class TaskLifecycleWorkflow:
    """Thin workflow boundary.

    LangGraph can wrap this boundary later. Domain state remains in SQLite and
    transition rules remain in `asec.states`.
    """

    config: Config

    def transition(self, conn: sqlite3.Connection, task_id: str, new_status: str, actor: str = "operator") -> None:
        transition_task(conn, self.config, task_id=task_id, new_status=new_status, actor=actor)


def langgraph_available() -> bool:
    try:
        import langgraph  # noqa: F401
    except Exception:
        return False
    return True

