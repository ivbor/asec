from __future__ import annotations

import json
import sqlite3
import uuid

from .artifacts import now
from .audit import record_event
from .config import Config
from .models import TeamBoundaryCreate


def create_team_boundary(
    conn: sqlite3.Connection,
    config: Config,
    boundary: TeamBoundaryCreate,
    *,
    actor: str = "operator",
) -> str:
    boundary.validate()
    _require_architecture_package(conn, boundary.architecture_package_id)
    boundary_id = str(uuid.uuid4())
    conn.execute(
        """
        INSERT INTO team_boundaries
            (id, architecture_package_id, name, responsibilities, owned_paths,
             interfaces, dependencies, risks, created_at)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            boundary_id,
            boundary.architecture_package_id,
            boundary.name,
            json.dumps(boundary.responsibilities),
            json.dumps(boundary.owned_paths),
            json.dumps(boundary.interfaces),
            json.dumps(boundary.dependencies),
            json.dumps(boundary.risks),
            now(),
        ),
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


def list_team_boundaries(conn: sqlite3.Connection, architecture_package_id: str) -> list[sqlite3.Row]:
    _require_architecture_package(conn, architecture_package_id)
    return list(
        conn.execute(
            "SELECT * FROM team_boundaries WHERE architecture_package_id = ? ORDER BY created_at",
            (architecture_package_id,),
        ).fetchall()
    )


def _require_architecture_package(conn: sqlite3.Connection, architecture_package_id: str) -> None:
    if conn.execute("SELECT id FROM architecture_packages WHERE id = ?", (architecture_package_id,)).fetchone() is None:
        raise ValueError(f"architecture package not found: {architecture_package_id}")
