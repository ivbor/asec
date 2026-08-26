from __future__ import annotations

from asec.storage.types import DatabaseConnection

import uuid
from pathlib import Path
from typing import Any

from ..monitoring.artifacts import now
from ..monitoring.audit import record_event
from ..code_intelligence import create_empty_codebase_map
from ..runtime.config import Config
from asec.control.models import ProjectCreate
from ..review.quality_benchmarks import define_initial_project_quality_benchmarks
from .storage.repositories.projects import insert_project
from .storage.repositories.projects import list_projects as list_project_rows


def create_project(conn: DatabaseConnection, config: Config, project: ProjectCreate, *, actor: str = "operator") -> str:
    project.validate()
    project_id = str(uuid.uuid4())
    timestamp = now()
    repo_path = str(Path(project.repo_path).resolve())
    insert_project(
        conn,
        project_id=project_id,
        name=project.name,
        description=project.description,
        repo_path=repo_path,
        project_kind=project.project_kind,
        owner=project.owner,
        timestamp=timestamp,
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
    create_empty_codebase_map(
        conn,
        config,
        project_id=project_id,
        repo_path=repo_path,
        actor=actor,
    )
    define_initial_project_quality_benchmarks(
        conn,
        config,
        project_id=project_id,
        repo_path=repo_path,
        actor="engineering_lead",
    )
    return project_id


def list_projects(conn: DatabaseConnection) -> list[Any]:
    return list_project_rows(conn)
