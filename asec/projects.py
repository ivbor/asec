from __future__ import annotations

import sqlite3
import uuid
from pathlib import Path

from .artifacts import now
from .audit import record_event
from .config import Config
from .models import ProjectCreate


def create_project(conn: sqlite3.Connection, config: Config, project: ProjectCreate, *, actor: str = "operator") -> str:
    project.validate()
    project_id = str(uuid.uuid4())
    timestamp = now()
    conn.execute(
        """
        INSERT INTO projects
            (id, name, description, repo_path, status, owner, current_phase, active_sprint_id, created_at, updated_at)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            project_id,
            project.name,
            project.description,
            str(Path(project.repo_path).resolve()),
            "initialized",
            project.owner,
            "phase-0",
            None,
            timestamp,
            timestamp,
        ),
    )
    record_event(
        conn,
        config,
        actor=actor,
        event_type="project.created",
        target_type="project",
        target_id=project_id,
        metadata={"name": project.name, "repo_path": project.repo_path},
    )
    return project_id


def list_projects(conn: sqlite3.Connection) -> list[sqlite3.Row]:
    return list(conn.execute("SELECT * FROM projects ORDER BY created_at DESC").fetchall())

