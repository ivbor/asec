from __future__ import annotations

import sqlite3
import json

from asec.storage.db import SQLITE_BUSY_TIMEOUT_MS, connect, init_db
from asec.storage.migration_steps.helpers import execute_schema_statement, schema_table_statement, schema_table_statements
from asec.storage.migration_steps.prompt_registry import apply as apply_prompt_registry_migration
from asec.storage.migration_steps.worker_review_policy import apply as apply_worker_review_policy_migration
from asec.storage.migration_steps.allowlist_paths import apply as apply_allowlist_paths_migration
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


def test_sqlite_connection_uses_recoverable_write_settings(config) -> None:
    init_db(config)
    conn = connect(config)
    try:
        assert conn.execute("PRAGMA journal_mode").fetchone()[0].lower() == "wal"
        assert conn.execute("PRAGMA busy_timeout").fetchone()[0] == SQLITE_BUSY_TIMEOUT_MS
    finally:
        conn.close()


def test_migration_steps_load_table_ddl_from_canonical_schema() -> None:
    statement = schema_table_statement("worker_runs")

    assert statement.startswith("CREATE TABLE IF NOT EXISTS worker_runs")
    assert "model_invocation_ids TEXT NOT NULL DEFAULT '[]'" in statement


def test_removed_async_dispatch_jobs_schema_is_not_reintroduced() -> None:
    assert "async_dispatch_jobs" not in schema_table_statements()


def test_api_run_jobs_schema_is_loaded_from_canonical_schema() -> None:
    statement = schema_table_statement("api_run_jobs")

    assert statement.startswith("CREATE TABLE IF NOT EXISTS api_run_jobs")
    assert "request TEXT NOT NULL DEFAULT '{}'" in statement
    assert "results TEXT NOT NULL DEFAULT '[]'" in statement


def test_custom_tool_capabilities_schema_is_loaded_from_canonical_schema() -> None:
    statement = schema_table_statement("custom_tool_capabilities")

    assert statement.startswith("CREATE TABLE IF NOT EXISTS custom_tool_capabilities")
    assert "proposal_artifact_id TEXT NOT NULL" in statement
    assert "execution_approval_status TEXT NOT NULL DEFAULT 'not_granted'" in statement


def test_a2a_tasks_schema_is_loaded_from_canonical_schema() -> None:
    statement = schema_table_statement("a2a_tasks")

    assert statement.startswith("CREATE TABLE IF NOT EXISTS a2a_tasks")
    assert "context_id TEXT NOT NULL" in statement
    assert "response TEXT NOT NULL DEFAULT '{}'" in statement
    assert "events TEXT NOT NULL DEFAULT '[]'" in statement
    assert "push_notification TEXT NOT NULL DEFAULT '{}'" in statement

    push_statement = schema_table_statement("a2a_push_notifications")
    assert push_statement.startswith("CREATE TABLE IF NOT EXISTS a2a_push_notifications")
    assert "target_url TEXT NOT NULL" in push_statement
    assert "status TEXT NOT NULL DEFAULT 'pending'" in push_statement
    assert "attempt_count INTEGER NOT NULL DEFAULT 0" in push_statement
    assert "attempts TEXT NOT NULL DEFAULT '[]'" in push_statement
    assert "last_error TEXT" in push_statement
    assert "next_attempt_at TEXT" in push_statement


def test_execution_kernel_operator_command_schema_is_loaded_from_canonical_schema() -> None:
    retry_statement = schema_table_statement("work_item_retry_authorizations")
    exception_statement = schema_table_statement("objective_exceptions")

    assert retry_statement.startswith("CREATE TABLE IF NOT EXISTS work_item_retry_authorizations")
    assert "authorized_by TEXT NOT NULL" in retry_statement
    assert exception_statement.startswith("CREATE TABLE IF NOT EXISTS objective_exceptions")
    assert "accepted_by TEXT NOT NULL" in exception_statement


def test_execution_kernel_lease_path_schema_is_loaded_from_canonical_schema() -> None:
    statement = schema_table_statement("work_item_lease_paths")

    assert statement.startswith("CREATE TABLE IF NOT EXISTS work_item_lease_paths")
    assert "UNIQUE(active_path)" in statement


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


def test_worker_review_policy_migration_backfills_existing_table() -> None:
    connection = sqlite3.connect(":memory:")
    connection.row_factory = sqlite3.Row
    try:
        connection.execute(
            """
            CREATE TABLE worker_reviews (
                id TEXT PRIMARY KEY,
                worker_run_id TEXT NOT NULL,
                review_id TEXT NOT NULL,
                created_at TEXT NOT NULL
            )
            """
        )

        apply_worker_review_policy_migration(connection)

        columns = {row["name"] for row in connection.execute("PRAGMA table_info(worker_reviews)").fetchall()}
        assert "policy_outcome" in columns
    finally:
        connection.close()


def test_allowlist_path_migration_normalizes_existing_repository_paths(conn, config) -> None:
    repo_root = config.root / "repo"
    repo_root.mkdir()
    project_id = "allowlist-migration-project"
    conn.execute(
        """
        INSERT INTO projects
            (id, name, description, repo_path, project_kind, status, owner, current_phase,
             active_sprint_id, created_at, updated_at)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (project_id, "Repo", "Migration", str(repo_root), "implementation", "initialized", "operator", "phase-0", None, "now", "now"),
    )
    original = ["python", str(repo_root / "manage.py"), "test", "app"]
    conn.execute(
        """
        INSERT INTO test_command_allowlist_requests
            (id, project_id, command, command_key, status, requested_by, requested_at, metadata)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            "allowlist-row",
            project_id,
            json.dumps(original),
            json.dumps(original, separators=(",", ":")),
            "approved",
            "operator",
            "now",
            "{}",
        ),
    )

    apply_allowlist_paths_migration(conn)

    row = conn.execute("SELECT command, metadata FROM test_command_allowlist_requests WHERE id = ?", ("allowlist-row",)).fetchone()
    assert json.loads(row["command"]) == ["python", "manage.py", "test", "app"]
    assert json.loads(row["metadata"])["original_command"] == original
