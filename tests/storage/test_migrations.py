from __future__ import annotations

from asec.storage.db import connect, init_db
from asec.storage.migration_steps.helpers import execute_schema_statement, schema_table_statement
from asec.storage.migration_steps.prompt_registry import apply as apply_prompt_registry_migration
from asec.storage.migrations import MIGRATION_STEPS


def test_migration_steps_are_ordered_and_unique() -> None:
    ids = [step.id for step in MIGRATION_STEPS]

    assert ids == sorted(ids)
    assert len(ids) == len(set(ids))


def test_init_db_records_migrations_once(config) -> None:
    init_db(config)
    init_db(config)

    conn = connect(config)
    try:
        rows = conn.execute("SELECT id, description FROM schema_migrations ORDER BY id").fetchall()
    finally:
        conn.close()

    assert [row["id"] for row in rows] == [step.id for step in MIGRATION_STEPS]
    assert [row["description"] for row in rows] == [step.description for step in MIGRATION_STEPS]


def test_migration_steps_load_table_ddl_from_canonical_schema() -> None:
    statement = schema_table_statement("worker_runs")

    assert statement.startswith("CREATE TABLE IF NOT EXISTS worker_runs")
    assert "model_invocation_ids TEXT NOT NULL DEFAULT '[]'" in statement


def test_async_dispatch_jobs_schema_is_loaded_from_canonical_schema() -> None:
    statement = schema_table_statement("async_dispatch_jobs")

    assert statement.startswith("CREATE TABLE IF NOT EXISTS async_dispatch_jobs")
    assert "dispatch_options TEXT NOT NULL DEFAULT '{}'" in statement
    assert "sprint_worker_run_id TEXT" in statement


def test_schema_statement_execution_uses_backend_client_hook() -> None:
    calls = []

    class Client:
        def execute_schema(self, statement: str) -> None:
            calls.append(statement)

    execute_schema_statement(Client(), "CREATE TABLE example (id TEXT PRIMARY KEY)")

    assert calls == ["CREATE TABLE example (id TEXT PRIMARY KEY)"]


def test_prompt_registry_cleanup_removes_runtime_evaluation_status(config) -> None:
    init_db(config)
    conn = connect(config)
    try:
        columns = {row["name"] for row in conn.execute("PRAGMA table_info(prompt_definitions)").fetchall()}
    finally:
        conn.close()

    assert "evaluation_status" not in columns


def test_prompt_registry_cleanup_removes_legacy_runtime_evaluation_status(conn) -> None:
    conn.execute(
        """
        CREATE TABLE legacy_prompt_definitions (
            id TEXT PRIMARY KEY,
            role TEXT NOT NULL,
            source_path TEXT NOT NULL,
            version TEXT NOT NULL,
            status TEXT NOT NULL,
            input_schema_ref TEXT,
            output_schema_ref TEXT,
            evaluation_status TEXT NOT NULL,
            notes TEXT,
            created_at TEXT NOT NULL,
            UNIQUE(source_path, version)
        )
        """
    )
    conn.execute("DROP TABLE prompt_definitions")
    conn.execute("ALTER TABLE legacy_prompt_definitions RENAME TO prompt_definitions")

    apply_prompt_registry_migration(conn)

    columns = {row["name"] for row in conn.execute("PRAGMA table_info(prompt_definitions)").fetchall()}
    assert "evaluation_status" not in columns
