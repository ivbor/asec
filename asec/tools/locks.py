from __future__ import annotations

from asec.storage.types import DatabaseConnection

import sqlite3
from datetime import UTC, datetime, timedelta

from ..monitoring.artifacts import now
from ..control.storage.repositories import controls as controls_repo
from ..tracing import TraceContext, TraceEventCreate, record_trace_event


def acquire_lock(
    conn: DatabaseConnection,
    key: str,
    owner: str,
    *,
    ttl_seconds: int = 300,
    trace_context: TraceContext | None = None,
    actor: str = "lock_manager",
    source: str = "lock.manager",
) -> bool:
    if not key.strip():
        raise ValueError("lock key is required")
    if not owner.strip():
        raise ValueError("lock owner is required")
    expire_locks(conn)
    if controls_repo.lock_exists(conn, key):
        _record_lock_trace_event(
            conn,
            "lock.acquire.failed",
            key=key,
            owner=owner,
            ttl_seconds=ttl_seconds,
            context=trace_context,
            actor=actor,
            source=source,
            status="failed",
            reason="lock already held",
        )
        return False
    try:
        controls_repo.insert_lock(conn, key=key, owner=owner, acquired_at=now(), expires_at=_expires_at(ttl_seconds))
    except sqlite3.IntegrityError:
        _record_lock_trace_event(
            conn,
            "lock.acquire.failed",
            key=key,
            owner=owner,
            ttl_seconds=ttl_seconds,
            context=trace_context,
            actor=actor,
            source=source,
            status="failed",
            reason="lock insert conflicted",
        )
        return False
    _record_lock_trace_event(
        conn,
        "lock.acquired",
        key=key,
        owner=owner,
        ttl_seconds=ttl_seconds,
        context=trace_context,
        actor=actor,
        source=source,
        status="acquired",
    )
    return True


def acquire_locks(
    conn: DatabaseConnection,
    keys: list[str],
    owner: str,
    *,
    ttl_seconds: int = 300,
    trace_context: TraceContext | None = None,
    actor: str = "lock_manager",
    source: str = "lock.manager",
) -> bool:
    acquired: list[str] = []
    for key in sorted(set(keys)):
        if not acquire_lock(
            conn,
            key,
            owner,
            ttl_seconds=ttl_seconds,
            trace_context=trace_context,
            actor=actor,
            source=source,
        ):
            release_locks(conn, acquired, owner, trace_context=trace_context, actor=actor, source=source)
            return False
        acquired.append(key)
    return True


def release_lock(
    conn: DatabaseConnection,
    key: str,
    owner: str,
    *,
    trace_context: TraceContext | None = None,
    actor: str = "lock_manager",
    source: str = "lock.manager",
) -> bool:
    released = controls_repo.delete_lock(conn, key=key, owner=owner) > 0
    if released:
        _record_lock_trace_event(
            conn,
            "lock.released",
            key=key,
            owner=owner,
            ttl_seconds=None,
            context=trace_context,
            actor=actor,
            source=source,
            status="released",
        )
    return released


def release_locks(
    conn: DatabaseConnection,
    keys: list[str],
    owner: str,
    *,
    trace_context: TraceContext | None = None,
    actor: str = "lock_manager",
    source: str = "lock.manager",
) -> None:
    for key in keys:
        release_lock(conn, key, owner, trace_context=trace_context, actor=actor, source=source)


def expire_locks(conn: DatabaseConnection) -> int:
    return controls_repo.delete_expired_locks(conn, now())


def list_locks(conn: DatabaseConnection) -> list[sqlite3.Row]:
    expire_locks(conn)
    return controls_repo.list_locks(conn)


def _expires_at(ttl_seconds: int) -> str | None:
    if ttl_seconds <= 0:
        return datetime.now(UTC).isoformat()
    return (datetime.now(UTC) + timedelta(seconds=ttl_seconds)).isoformat()


def _record_lock_trace_event(
    conn: DatabaseConnection,
    event_type: str,
    *,
    key: str,
    owner: str,
    ttl_seconds: int | None,
    context: TraceContext | None,
    actor: str,
    source: str,
    status: str,
    reason: str | None = None,
) -> None:
    lock_context = (context or TraceContext()).with_lock(key)
    metadata = {
        "lock_key": key,
        "owner": owner,
        "ttl_seconds": ttl_seconds,
        "reason": reason,
    }
    record_trace_event(
        conn,
        TraceEventCreate(
            event_type=event_type,
            actor=actor,
            source=source,
            summary=f"Lock {key} {status}",
            context=lock_context,
            target_type="lock",
            target_id=key,
            status=status,
            metadata={item_key: value for item_key, value in metadata.items() if value is not None},
        ),
    )
