from __future__ import annotations

from asec.storage.types import DatabaseConnection

from typing import Any

from ..sql.controls import (
    DELETE_EXPIRED_LOCKS,
    DELETE_LOCK_BY_KEY_AND_OWNER,
    INSERT_APPROVAL,
    INSERT_LOCK,
    SELECT_APPROVAL_BY_WORKER_RUN_DECISION,
    SELECT_APPROVALS_BASE,
    SELECT_LOCK_BY_KEY,
    SELECT_LOCKS,
)


def insert_approval(
    conn: DatabaseConnection,
    *,
    approval_id: str,
    target_type: str,
    target_id: str,
    project_id: str | None,
    task_id: str | None,
    decision: str,
    actor: str,
    reason: str | None,
    metadata_json: str,
    artifact_id: str,
    created_at: str,
) -> None:
    conn.execute(
        INSERT_APPROVAL,
        (
            approval_id,
            target_type,
            target_id,
            project_id,
            task_id,
            decision,
            actor,
            reason,
            metadata_json,
            artifact_id,
            created_at,
        ),
    )


def list_approvals(conn: DatabaseConnection, *, clauses: list[str], params: list[str]) -> list[Any]:
    where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
    return list(conn.execute(f"{SELECT_APPROVALS_BASE} {where} ORDER BY created_at", params).fetchall())


def get_worker_run_decision_approval(conn: DatabaseConnection, *, approval_id: str, worker_run_id: str) -> Any | None:
    return conn.execute(SELECT_APPROVAL_BY_WORKER_RUN_DECISION, (approval_id, "worker_run", worker_run_id)).fetchone()


def lock_exists(conn: DatabaseConnection, key: str) -> bool:
    return conn.execute(SELECT_LOCK_BY_KEY, (key,)).fetchone() is not None


def insert_lock(conn: DatabaseConnection, *, key: str, owner: str, acquired_at: str, expires_at: str | None) -> None:
    conn.execute(INSERT_LOCK, (key, owner, acquired_at, expires_at))


def delete_lock(conn: DatabaseConnection, *, key: str, owner: str) -> int:
    return conn.execute(DELETE_LOCK_BY_KEY_AND_OWNER, (key, owner)).rowcount


def delete_expired_locks(conn: DatabaseConnection, now_value: str) -> int:
    return conn.execute(DELETE_EXPIRED_LOCKS, (now_value,)).rowcount


def list_locks(conn: DatabaseConnection) -> list[Any]:
    return list(conn.execute(SELECT_LOCKS).fetchall())
