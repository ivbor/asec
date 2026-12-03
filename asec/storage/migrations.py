from __future__ import annotations

from asec.storage.types import DatabaseConnection

from dataclasses import dataclass
from typing import Any, Callable

from .migration_steps import api_run_jobs, code_intelligence, foundation, monitoring, path_expansions, planning, prompt_registry
from .migration_steps import a2a_tasks
from .migration_steps import custom_tool_capabilities
from .migration_steps import tool_gap_proposals
from .migration_steps import workflow_gates
from .migration_steps import model_observability, project_context, quality_review
from .migration_steps import allowlist_paths, tools_policy
from .migration_steps import worker_runtime
from .migration_steps import worker_review_policy
from .migration_steps import execution_kernel
from .migration_steps import execution_kernel_operator_commands
from .migration_steps import execution_kernel_leases


MigrationHandler = Callable[[Any], None]


@dataclass(frozen=True)
class MigrationStep:
    id: str
    description: str
    apply: MigrationHandler


def apply_migrations(conn: DatabaseConnection) -> None:
    _ensure_schema_migrations_table(conn)
    applied = _applied_migration_ids(conn)
    for step in MIGRATION_STEPS:
        if step.id in applied:
            continue
        step.apply(conn)
        _record_migration(conn, step)


def _ensure_schema_migrations_table(conn: DatabaseConnection) -> None:
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS schema_migrations (
            id TEXT PRIMARY KEY,
            description TEXT NOT NULL,
            applied_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
        )
        """
    )


def _applied_migration_ids(conn: DatabaseConnection) -> set[str]:
    return {row["id"] for row in conn.execute("SELECT id FROM schema_migrations").fetchall()}


def _record_migration(conn: DatabaseConnection, step: MigrationStep) -> None:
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
        id="0011_worker_review_policy_outcome",
        description="Backfill worker review policy outcome for existing installations.",
        apply=worker_review_policy.apply,
    ),
    MigrationStep(
        id="0012_project_context_kind",
        description="Separate implementation projects from product-validation projects.",
        apply=project_context.apply,
    ),
    MigrationStep(
        id="0013_target_repository_pm_context",
        description="Scope product-validation PM interview questions to the target repository.",
        apply=project_context.normalize_product_validation_questions,
    ),
    MigrationStep(
        id="0014_invalidate_stale_validation_questions",
        description="Invalidate stale repository-directed product-validation PM questions.",
        apply=project_context.invalidate_stale_validation_questions,
    ),
    MigrationStep(
        id="0015_normalize_allowlist_paths",
        description="Normalize repository-owned paths in existing test-command allowlist entries.",
        apply=allowlist_paths.apply,
    ),
    MigrationStep(
        id="0016_model_observability",
        description="Add durable model invocation duration for execution-cost reporting.",
        apply=model_observability.apply,
    ),
    MigrationStep(
        id="0017_workflow_gates",
        description="Add durable workflow gates and structured PM clarification metadata.",
        apply=workflow_gates.apply,
    ),
    MigrationStep(
        id="0018_api_run_jobs",
        description="Add persisted API run job table.",
        apply=api_run_jobs.apply,
    ),
    MigrationStep(
        id="0019_tool_gap_proposals",
        description="Add persisted tool-gap proposal lifecycle table.",
        apply=tool_gap_proposals.apply,
    ),
    MigrationStep(
        id="0020_custom_tool_capabilities",
        description="Add custom tool capability registry table.",
        apply=custom_tool_capabilities.apply,
    ),
    MigrationStep(
        id="0021_a2a_tasks",
        description="Add persisted A2A task table.",
        apply=a2a_tasks.apply,
    ),
    MigrationStep(
        id="0022_a2a_async_transports",
        description="Add A2A task event log and push notification outbox.",
        apply=a2a_tasks.apply,
    ),
    MigrationStep(
        id="0023_execution_kernel",
        description="Add plan revision, immutable work item, attempt, lease, evidence, decision, escalation, and command records.",
        apply=execution_kernel.apply,
    ),
    MigrationStep(
        id="0024_execution_kernel_operator_commands",
        description="Add retry authorization and accepted-exception records for execution-kernel operator commands.",
        apply=execution_kernel_operator_commands.apply,
    ),
    MigrationStep(
        id="0025_execution_kernel_lease_paths",
        description="Add durable active-path claims for execution-kernel work leases.",
        apply=execution_kernel_leases.apply,
    ),
)
