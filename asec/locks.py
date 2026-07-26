from __future__ import annotations

import sqlite3
from datetime import UTC, datetime, timedelta

from .artifacts import now


def acquire_lock(conn: sqlite3.Connection, key: str, owner: str, *, ttl_seconds: int = 300) -> bool:
    if not key.strip():
        raise ValueError("lock key is required")
    if not owner.strip():
        raise ValueError("lock owner is required")
    expire_locks(conn)
    try:
        conn.execute(
            """
            INSERT INTO locks (key, owner, acquired_at, expires_at)
            VALUES (?, ?, ?, ?)
            """,
            (key, owner, now(), _expires_at(ttl_seconds)),
        )
    except sqlite3.IntegrityError:
        return False
    return True


def acquire_locks(conn: sqlite3.Connection, keys: list[str], owner: str, *, ttl_seconds: int = 300) -> bool:
    acquired: list[str] = []
    for key in sorted(set(keys)):
        if not acquire_lock(conn, key, owner, ttl_seconds=ttl_seconds):
            release_locks(conn, acquired, owner)
            return False
        acquired.append(key)
    return True


def release_lock(conn: sqlite3.Connection, key: str, owner: str) -> bool:
    cursor = conn.execute("DELETE FROM locks WHERE key = ? AND owner = ?", (key, owner))
    return cursor.rowcount > 0


def release_locks(conn: sqlite3.Connection, keys: list[str], owner: str) -> None:
    for key in keys:
        release_lock(conn, key, owner)


def expire_locks(conn: sqlite3.Connection) -> int:
    cursor = conn.execute("DELETE FROM locks WHERE expires_at IS NOT NULL AND expires_at <= ?", (now(),))
    return cursor.rowcount


def list_locks(conn: sqlite3.Connection) -> list[sqlite3.Row]:
    expire_locks(conn)
    return list(conn.execute("SELECT * FROM locks ORDER BY key").fetchall())


def _expires_at(ttl_seconds: int) -> str | None:
    if ttl_seconds <= 0:
        return datetime.now(UTC).isoformat()
    return (datetime.now(UTC) + timedelta(seconds=ttl_seconds)).isoformat()
