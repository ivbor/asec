from __future__ import annotations

from asec.storage.types import DatabaseConnection

import json
import sqlite3
import uuid

from ..monitoring.artifacts import now
from ..monitoring.audit import record_event
from ..runtime.config import Config
from asec.planning.models import TeamBoundaryCreate
from .storage.repositories import architecture as architecture_repo
from .storage.repositories import sprint_work as sprint_work_repo


def create_team_boundary(
    conn: DatabaseConnection,
    config: Config,
    boundary: TeamBoundaryCreate,
    *,
    actor: str = "operator",
) -> str:
    boundary.validate()
    _require_architecture_package(conn, boundary.architecture_package_id)
    boundary_id = str(uuid.uuid4())
    sprint_work_repo.insert_team_boundary(
        conn,
        boundary_id=boundary_id,
        architecture_package_id=boundary.architecture_package_id,
        name=boundary.name,
        responsibilities_json=json.dumps(boundary.responsibilities),
        owned_paths_json=json.dumps(boundary.owned_paths),
        interfaces_json=json.dumps(boundary.interfaces),
        dependencies_json=json.dumps(boundary.dependencies),
        risks_json=json.dumps(boundary.risks),
        created_at=now(),
    )
    record_event(
        conn,
        config,
        actor=actor,
        event_type="team_boundary.created",
        target_type="team_boundary",
        target_id=boundary_id,
        metadata={"architecture_package_id": boundary.architecture_package_id, "name": boundary.name},
    )
    return boundary_id


def list_team_boundaries(conn: DatabaseConnection, architecture_package_id: str) -> list[sqlite3.Row]:
    _require_architecture_package(conn, architecture_package_id)
    return sprint_work_repo.list_team_boundaries(conn, architecture_package_id)


def _require_architecture_package(conn: DatabaseConnection, architecture_package_id: str) -> None:
    if architecture_repo.get_architecture_package(conn, architecture_package_id) is None:
        raise ValueError(f"architecture package not found: {architecture_package_id}")
