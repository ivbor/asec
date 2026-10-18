import sqlite3

from asec.control.storage.repositories import controls as controls_repo
from asec.monitoring.audit import record_event
from asec.storage import retries
from asec.storage.db import ResilientConnection
from asec.tracing import TraceEventCreate, record_trace_event
from asec.worker.storage.repositories import worker_dispatcher


class _Cursor:
    rowcount = 1

    def fetchone(self):
        return None

    def fetchall(self):
        return []


class _FlakyConnection:
    def __init__(self, *, failures: int, message: str = "database is locked") -> None:
        self.failures = failures
        self.calls = 0

    def execute(self, query, params=()):
        self.calls += 1
        if self.calls <= self.failures:
            raise sqlite3.OperationalError("database is locked")
        return _Cursor()


class _CommitFlakyConnection:
    def __init__(self, *, failures: int) -> None:
        self.failures = failures
        self.calls = 0

    def commit(self):
        self.calls += 1
        if self.calls <= self.failures:
            raise sqlite3.OperationalError("database is locked")


class _FlakyFullConnection(_FlakyConnection):
    def __init__(self, *, failures: int) -> None:
        super().__init__(failures=failures)
        self.executemany_calls = 0
        self.executescript_calls = 0
        self.commit_calls = 0

    def executemany(self, query, params_seq):
        self.executemany_calls += 1
        if self.executemany_calls <= self.failures:
            raise sqlite3.OperationalError("database is locked")
        return _Cursor()

    def executescript(self, script):
        self.executescript_calls += 1
        if self.executescript_calls <= self.failures:
            raise sqlite3.OperationalError("database is locked")
        return _Cursor()

    def commit(self):
        self.commit_calls += 1
        if self.commit_calls <= self.failures:
            raise sqlite3.OperationalError("database is locked")

    def rollback(self):
        pass

    def close(self):
        pass

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, traceback):
        return None


def test_execute_with_retry_recovers_from_sqlite_writer_lock(monkeypatch):
    monkeypatch.setattr(retries.time, "sleep", lambda seconds: None)
    conn = _FlakyConnection(failures=2)

    cursor = retries.execute_with_retry(conn, "INSERT INTO probe(value) VALUES (?)", ("value",))

    assert isinstance(cursor, _Cursor)
    assert conn.calls == 3


def test_commit_with_retry_recovers_from_sqlite_writer_lock(monkeypatch):
    monkeypatch.setattr(retries.time, "sleep", lambda seconds: None)
    conn = _CommitFlakyConnection(failures=2)

    retries.commit_with_retry(conn)

    assert conn.calls == 3


def test_resilient_connection_retries_sqlite_writer_lock_for_db_operations(monkeypatch):
    monkeypatch.setattr(retries.time, "sleep", lambda seconds: None)
    raw = _FlakyFullConnection(failures=2)
    conn = ResilientConnection(raw)

    assert isinstance(conn.execute("INSERT INTO probe(value) VALUES (?)", ("value",)), _Cursor)
    assert isinstance(conn.executemany("INSERT INTO probe(value) VALUES (?)", [("value",)]), _Cursor)
    assert isinstance(conn.executescript("CREATE TABLE probe(value TEXT)"), _Cursor)
    conn.commit()

    assert raw.calls == 3
    assert raw.executemany_calls == 3
    assert raw.executescript_calls == 3
    assert raw.commit_calls == 3


def test_lock_repository_uses_connection_level_retry_for_lock_release(monkeypatch):
    monkeypatch.setattr(retries.time, "sleep", lambda seconds: None)
    raw = _FlakyConnection(failures=2)
    conn = ResilientConnection(raw)

    assert controls_repo.delete_lock(conn, key="worker:path:README.md", owner="worker") == 1
    assert raw.calls == 3


def test_async_dispatch_job_failure_write_uses_connection_level_retry(monkeypatch):
    monkeypatch.setattr(retries.time, "sleep", lambda seconds: None)
    raw = _FlakyConnection(failures=2)
    conn = ResilientConnection(raw)

    worker_dispatcher.mark_async_dispatch_job_failed(
        conn,
        job_id="job-1",
        error="RuntimeError: failed",
        completed_at="2026-10-13T00:00:00+00:00",
        metadata_json="{}",
    )

    assert raw.calls == 3


def test_trace_event_is_best_effort_after_exhausted_sqlite_writer_lock(monkeypatch):
    monkeypatch.setattr(retries.time, "sleep", lambda seconds: None)
    raw = _FlakyConnection(failures=99)
    conn = ResilientConnection(raw)

    event_id = record_trace_event(
        conn,
        TraceEventCreate(
            event_type="model.invocation.requested",
            actor="worker",
            source="model.worker",
            summary="Model invocation requested",
            status="requested",
        ),
    )

    assert event_id
    assert raw.calls == retries.SQLITE_LOCK_RETRY_ATTEMPTS


def test_audit_event_is_best_effort_after_exhausted_sqlite_writer_lock(monkeypatch, config):
    monkeypatch.setattr(retries.time, "sleep", lambda seconds: None)
    raw = _FlakyConnection(failures=99)
    conn = ResilientConnection(raw)

    event_id = record_event(
        conn,
        config,
        actor="orchestrator",
        event_type="async_dispatch_job.failed",
        target_type="async_dispatch_job",
        target_id="job-1",
    )

    assert event_id
    assert raw.calls == retries.SQLITE_LOCK_RETRY_ATTEMPTS
