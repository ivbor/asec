from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Callable

from .migration_steps import async_dispatch_jobs, code_intelligence, foundation, monitoring, path_expansions, planning, prompt_registry
from .migration_steps import quality_review
from .migration_steps import tools_policy
from .migration_steps import worker_runtime


MigrationHandler = Callable[[Any], None]


@dataclass(frozen=True)
class MigrationStep:
    id: str
    description: str
    apply: MigrationHandler


def apply_migrations(conn: Any) -> None:
    _ensure_schema_migrations_table(conn)
    applied = _applied_migration_ids(conn)
    for step in MIGRATION_STEPS:
        if step.id in applied:
            continue
        step.apply(conn)
        _record_migration(conn, step)


def _ensure_schema_migrations_table(conn: Any) -> None:
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS schema_migrations (
            id TEXT PRIMARY KEY,
            description TEXT NOT NULL,
            applied_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
        )
        """
    )


def _applied_migration_ids(conn: Any) -> set[str]:
    return {row["id"] for row in conn.execute("SELECT id FROM schema_migrations").fetchall()}


def _record_migration(conn: Any, step: MigrationStep) -> None:
    conn.execute(
        "INSERT INTO schema_migrations (id, description) VALUES (?, ?)",
        (step.id, step.description),
    )


MIGRATION_STEPS = (
    MigrationStep(
        id="0001_foundation_backfill",
        description="Backfill project quality, requirements, architecture, and team-boundary tables and columns.",
        apply=foundation.apply,
    ),
    MigrationStep(
        id="0002_planning_backfill",
        description="Backfill sprint planning tables and candidate promotion column.",
        apply=planning.apply,
    ),
    MigrationStep(
        id="0003_worker_runtime_backfill",
        description="Backfill worker run, worker team, worker attempt, and follow-up tables.",
        apply=worker_runtime.apply,
    ),
    MigrationStep(
        id="0004_path_expansion_backfill",
        description="Backfill path expansion request table and lifecycle columns.",
        apply=path_expansions.apply,
    ),
    MigrationStep(
        id="0005_quality_review_backfill",
        description="Backfill code audit, merge readiness, failure, reconciliation, and capability report tables.",
        apply=quality_review.apply,
    ),
    MigrationStep(
        id="0006_monitoring_backfill",
        description="Backfill model invocation, runtime log, and trace event tables.",
        apply=monitoring.apply,
    ),
    MigrationStep(
        id="0007_code_intelligence_backfill",
        description="Backfill code intelligence tables and migrate symbol description quality metadata.",
        apply=code_intelligence.apply,
    ),
    MigrationStep(
        id="0008_prompt_registry_cleanup",
        description="Remove runtime prompt evaluation status from prompt registry records.",
        apply=prompt_registry.apply,
    ),
    MigrationStep(
        id="0009_tools_policy_backfill",
        description="Backfill test command allowlist request table.",
        apply=tools_policy.apply,
    ),
    MigrationStep(
        id="0010_async_dispatch_jobs",
        description="Backfill async dispatch job table.",
        apply=async_dispatch_jobs.apply,
    ),
)
