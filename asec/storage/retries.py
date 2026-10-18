from __future__ import annotations

import sqlite3
import time
from typing import Any

from .types import DatabaseConnection


SQLITE_LOCK_RETRY_ATTEMPTS = 8
SQLITE_LOCK_RETRY_BASE_SECONDS = 0.05
SQLITE_LOCK_RETRY_MAX_SECONDS = 1.0


def is_database_locked_error(exc: BaseException) -> bool:
    message = str(exc).lower()
    return isinstance(exc, sqlite3.OperationalError) and (
        "database is locked" in message or "database table is locked" in message or message.strip() == "locked"
    )


def execute_with_retry(
    conn: DatabaseConnection,
    query: str,
    params: tuple[Any, ...] = (),
    *,
    attempts: int = SQLITE_LOCK_RETRY_ATTEMPTS,
    base_sleep_seconds: float = SQLITE_LOCK_RETRY_BASE_SECONDS,
    max_sleep_seconds: float = SQLITE_LOCK_RETRY_MAX_SECONDS,
) -> Any:
    for attempt in range(max(1, attempts)):
        try:
            return conn.execute(query, params)
        except sqlite3.OperationalError as exc:
            if not is_database_locked_error(exc) or attempt >= attempts - 1:
                raise
            time.sleep(min(max_sleep_seconds, base_sleep_seconds * (2**attempt)))
    raise RuntimeError("unreachable sqlite retry loop")


def executemany_with_retry(
    conn: DatabaseConnection,
    query: str,
    params_seq: list[tuple[Any, ...]],
    *,
    attempts: int = SQLITE_LOCK_RETRY_ATTEMPTS,
    base_sleep_seconds: float = SQLITE_LOCK_RETRY_BASE_SECONDS,
    max_sleep_seconds: float = SQLITE_LOCK_RETRY_MAX_SECONDS,
) -> Any:
    for attempt in range(max(1, attempts)):
        try:
            return conn.executemany(query, params_seq)
        except sqlite3.OperationalError as exc:
            if not is_database_locked_error(exc) or attempt >= attempts - 1:
                raise
            time.sleep(min(max_sleep_seconds, base_sleep_seconds * (2**attempt)))
    raise RuntimeError("unreachable sqlite retry loop")


def executescript_with_retry(
    conn: DatabaseConnection,
    script: str,
    *,
    attempts: int = SQLITE_LOCK_RETRY_ATTEMPTS,
    base_sleep_seconds: float = SQLITE_LOCK_RETRY_BASE_SECONDS,
    max_sleep_seconds: float = SQLITE_LOCK_RETRY_MAX_SECONDS,
) -> Any:
    for attempt in range(max(1, attempts)):
        try:
            return conn.executescript(script)
        except sqlite3.OperationalError as exc:
            if not is_database_locked_error(exc) or attempt >= attempts - 1:
                raise
            time.sleep(min(max_sleep_seconds, base_sleep_seconds * (2**attempt)))
    raise RuntimeError("unreachable sqlite retry loop")


def commit_with_retry(
    conn: DatabaseConnection,
    *,
    attempts: int = SQLITE_LOCK_RETRY_ATTEMPTS,
    base_sleep_seconds: float = SQLITE_LOCK_RETRY_BASE_SECONDS,
    max_sleep_seconds: float = SQLITE_LOCK_RETRY_MAX_SECONDS,
) -> None:
    for attempt in range(max(1, attempts)):
        try:
            conn.commit()
            return
        except sqlite3.OperationalError as exc:
            if not is_database_locked_error(exc) or attempt >= attempts - 1:
                raise
            time.sleep(min(max_sleep_seconds, base_sleep_seconds * (2**attempt)))
    raise RuntimeError("unreachable sqlite retry loop")
