from __future__ import annotations

import sqlite3
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Iterator

from .config import Config, ensure_runtime_dirs


def connect(config: Config) -> sqlite3.Connection:
    conn = sqlite3.connect(config.db_path)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def init_db(config: Config) -> None:
    ensure_runtime_dirs(config)
    schema_path = Path(__file__).with_name("schema.sql")
    conn = connect(config)
    try:
        conn.executescript(schema_path.read_text(encoding="utf-8"))
        _apply_lightweight_migrations(conn)
        conn.commit()
    finally:
        conn.close()


def _apply_lightweight_migrations(conn: sqlite3.Connection) -> None:
    requirement_columns = {row["name"] for row in conn.execute("PRAGMA table_info(requirements)").fetchall()}
    additions = {
        "target_users": "TEXT NOT NULL DEFAULT '[]'",
        "core_workflows": "TEXT NOT NULL DEFAULT '[]'",
        "data_model_expectations": "TEXT NOT NULL DEFAULT '[]'",
        "integrations": "TEXT NOT NULL DEFAULT '[]'",
        "summary": "TEXT",
        "rejected_by": "TEXT",
        "rejected_at": "TEXT",
    }
    for name, definition in additions.items():
        if name not in requirement_columns:
            conn.execute(f"ALTER TABLE requirements ADD COLUMN {name} {definition}")
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS requirements_history (
            id TEXT PRIMARY KEY,
            project_id TEXT NOT NULL,
            change_type TEXT NOT NULL,
            actor TEXT NOT NULL,
            changed_fields TEXT NOT NULL DEFAULT '[]',
            before_values TEXT NOT NULL DEFAULT '{}',
            after_values TEXT NOT NULL DEFAULT '{}',
            approval_status_before TEXT,
            approval_status_after TEXT,
            reason TEXT,
            artifact_id TEXT,
            created_at TEXT NOT NULL,
            FOREIGN KEY(project_id) REFERENCES projects(id)
        )
        """
    )
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS architecture_packages (
            id TEXT PRIMARY KEY,
            project_id TEXT NOT NULL,
            requirements_history_id TEXT,
            status TEXT NOT NULL,
            summary TEXT NOT NULL,
            stack_direction TEXT NOT NULL,
            data_model_direction TEXT NOT NULL,
            api_boundaries TEXT NOT NULL DEFAULT '[]',
            testing_strategy TEXT NOT NULL,
            deployment_assumptions TEXT NOT NULL DEFAULT '[]',
            security_assumptions TEXT NOT NULL DEFAULT '[]',
            observability_assumptions TEXT NOT NULL DEFAULT '[]',
            integration_list TEXT NOT NULL DEFAULT '[]',
            approved_by TEXT,
            approved_at TEXT,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL,
            FOREIGN KEY(project_id) REFERENCES projects(id),
            FOREIGN KEY(requirements_history_id) REFERENCES requirements_history(id)
        )
        """
    )
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS architecture_package_revisions (
            id TEXT PRIMARY KEY,
            architecture_package_id TEXT NOT NULL,
            project_id TEXT NOT NULL,
            version INTEGER NOT NULL,
            supersedes_package_id TEXT,
            requirements_history_id TEXT,
            approval_id TEXT NOT NULL,
            created_at TEXT NOT NULL,
            FOREIGN KEY(architecture_package_id) REFERENCES architecture_packages(id),
            FOREIGN KEY(project_id) REFERENCES projects(id),
            FOREIGN KEY(supersedes_package_id) REFERENCES architecture_packages(id),
            FOREIGN KEY(requirements_history_id) REFERENCES requirements_history(id),
            FOREIGN KEY(approval_id) REFERENCES approvals(id),
            UNIQUE(project_id, version)
        )
        """
    )
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS architecture_reviews (
            id TEXT PRIMARY KEY,
            architecture_package_id TEXT NOT NULL,
            reviewer_role TEXT NOT NULL,
            verdict TEXT NOT NULL,
            findings TEXT NOT NULL DEFAULT '[]',
            required_changes TEXT NOT NULL DEFAULT '[]',
            risks TEXT NOT NULL DEFAULT '[]',
            created_at TEXT NOT NULL,
            FOREIGN KEY(architecture_package_id) REFERENCES architecture_packages(id)
        )
        """
    )
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS team_boundaries (
            id TEXT PRIMARY KEY,
            architecture_package_id TEXT NOT NULL,
            name TEXT NOT NULL,
            responsibilities TEXT NOT NULL DEFAULT '[]',
            owned_paths TEXT NOT NULL DEFAULT '[]',
            interfaces TEXT NOT NULL DEFAULT '[]',
            dependencies TEXT NOT NULL DEFAULT '[]',
            risks TEXT NOT NULL DEFAULT '[]',
            created_at TEXT NOT NULL,
            FOREIGN KEY(architecture_package_id) REFERENCES architecture_packages(id)
        )
        """
    )
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS sprint_plans (
            id TEXT PRIMARY KEY,
            project_id TEXT NOT NULL,
            architecture_package_id TEXT NOT NULL,
            architecture_revision_id TEXT NOT NULL,
            number INTEGER NOT NULL,
            goal TEXT NOT NULL,
            status TEXT NOT NULL,
            task_candidate_ids TEXT NOT NULL DEFAULT '[]',
            capacity_budget TEXT,
            token_budget INTEGER,
            approved_by TEXT,
            approved_at TEXT,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL,
            FOREIGN KEY(project_id) REFERENCES projects(id),
            FOREIGN KEY(architecture_package_id) REFERENCES architecture_packages(id),
            FOREIGN KEY(architecture_revision_id) REFERENCES architecture_package_revisions(id),
            UNIQUE(project_id, number)
        )
        """
    )
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS sprint_task_candidates (
            id TEXT PRIMARY KEY,
            sprint_plan_id TEXT NOT NULL,
            project_id TEXT NOT NULL,
            team_boundary_id TEXT,
            title TEXT NOT NULL,
            goal TEXT NOT NULL,
            owner_role TEXT NOT NULL,
            owned_paths TEXT NOT NULL DEFAULT '[]',
            dependencies TEXT NOT NULL DEFAULT '[]',
            required_capabilities TEXT NOT NULL DEFAULT '[]',
            acceptance_criteria TEXT NOT NULL DEFAULT '[]',
            test_expectations TEXT NOT NULL DEFAULT '[]',
            risk_notes TEXT NOT NULL DEFAULT '[]',
            promoted_task_id TEXT,
            status TEXT NOT NULL,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL,
            FOREIGN KEY(sprint_plan_id) REFERENCES sprint_plans(id),
            FOREIGN KEY(project_id) REFERENCES projects(id),
            FOREIGN KEY(team_boundary_id) REFERENCES team_boundaries(id),
            FOREIGN KEY(promoted_task_id) REFERENCES tasks(id)
        )
        """
    )
    sprint_task_candidate_columns = {
        row["name"]
        for row in conn.execute("PRAGMA table_info(sprint_task_candidates)").fetchall()
    }
    if "promoted_task_id" not in sprint_task_candidate_columns:
        conn.execute("ALTER TABLE sprint_task_candidates ADD COLUMN promoted_task_id TEXT")
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS worker_runs (
            id TEXT PRIMARY KEY,
            task_id TEXT NOT NULL,
            project_id TEXT NOT NULL,
            context_bundle_id TEXT NOT NULL,
            status TEXT NOT NULL,
            attempt_number INTEGER NOT NULL,
            plan_ref TEXT,
            result_ref TEXT,
            tool_request_ids TEXT NOT NULL DEFAULT '[]',
            model_invocation_ids TEXT NOT NULL DEFAULT '[]',
            started_by TEXT NOT NULL,
            started_at TEXT NOT NULL,
            submitted_at TEXT,
            completed_at TEXT,
            metadata TEXT NOT NULL DEFAULT '{}',
            FOREIGN KEY(task_id) REFERENCES tasks(id),
            FOREIGN KEY(project_id) REFERENCES projects(id),
            FOREIGN KEY(plan_ref) REFERENCES artifacts(id),
            FOREIGN KEY(result_ref) REFERENCES artifacts(id),
            UNIQUE(task_id, attempt_number)
        )
        """
    )
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS worker_reviews (
            id TEXT PRIMARY KEY,
            worker_run_id TEXT NOT NULL,
            review_id TEXT NOT NULL,
            created_at TEXT NOT NULL,
            FOREIGN KEY(worker_run_id) REFERENCES worker_runs(id),
            FOREIGN KEY(review_id) REFERENCES reviews(id),
            UNIQUE(worker_run_id)
        )
        """
    )
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS worker_review_follow_up_task_candidates (
            id TEXT PRIMARY KEY,
            worker_review_id TEXT NOT NULL,
            sprint_task_candidate_id TEXT NOT NULL,
            required_change_index INTEGER NOT NULL,
            created_at TEXT NOT NULL,
            FOREIGN KEY(worker_review_id) REFERENCES worker_reviews(id),
            FOREIGN KEY(sprint_task_candidate_id) REFERENCES sprint_task_candidates(id),
            UNIQUE(worker_review_id, required_change_index)
        )
        """
    )
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS code_audit_triggers (
            id TEXT PRIMARY KEY,
            project_id TEXT NOT NULL,
            triggering_worker_run_id TEXT NOT NULL,
            status TEXT NOT NULL,
            reason TEXT NOT NULL,
            worker_run_ids TEXT NOT NULL DEFAULT '[]',
            changed_files TEXT NOT NULL DEFAULT '[]',
            metrics TEXT NOT NULL DEFAULT '{}',
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL,
            FOREIGN KEY(project_id) REFERENCES projects(id),
            FOREIGN KEY(triggering_worker_run_id) REFERENCES worker_runs(id)
        )
        """
    )
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS code_audits (
            id TEXT PRIMARY KEY,
            project_id TEXT NOT NULL,
            trigger_id TEXT,
            reviewer_role TEXT NOT NULL,
            verdict TEXT NOT NULL,
            report_ref TEXT NOT NULL,
            findings TEXT NOT NULL DEFAULT '[]',
            recommendations TEXT NOT NULL DEFAULT '[]',
            follow_up_proposals TEXT NOT NULL DEFAULT '[]',
            changed_files_reviewed TEXT NOT NULL DEFAULT '[]',
            worker_run_ids_reviewed TEXT NOT NULL DEFAULT '[]',
            created_at TEXT NOT NULL,
            FOREIGN KEY(project_id) REFERENCES projects(id),
            FOREIGN KEY(trigger_id) REFERENCES code_audit_triggers(id),
            FOREIGN KEY(report_ref) REFERENCES artifacts(id),
            UNIQUE(trigger_id)
        )
        """
    )
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS code_audit_follow_up_task_candidates (
            id TEXT PRIMARY KEY,
            code_audit_id TEXT NOT NULL,
            sprint_task_candidate_id TEXT NOT NULL,
            proposal_index INTEGER NOT NULL,
            created_at TEXT NOT NULL,
            FOREIGN KEY(code_audit_id) REFERENCES code_audits(id),
            FOREIGN KEY(sprint_task_candidate_id) REFERENCES sprint_task_candidates(id),
            UNIQUE(code_audit_id, proposal_index)
        )
        """
    )
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS merge_readiness_checks (
            id TEXT PRIMARY KEY,
            project_id TEXT NOT NULL,
            task_id TEXT NOT NULL,
            worker_run_id TEXT NOT NULL,
            worker_result_artifact_id TEXT NOT NULL,
            engineering_review_id TEXT NOT NULL,
            operator_decision_id TEXT NOT NULL,
            status TEXT NOT NULL,
            blocking_reasons TEXT NOT NULL DEFAULT '[]',
            checks TEXT NOT NULL DEFAULT '{}',
            required_test_evidence TEXT NOT NULL DEFAULT '[]',
            ownership_review TEXT NOT NULL DEFAULT '{}',
            tool_failure_review TEXT NOT NULL DEFAULT '{}',
            conflict_review TEXT NOT NULL DEFAULT '{}',
            created_at TEXT NOT NULL,
            FOREIGN KEY(project_id) REFERENCES projects(id),
            FOREIGN KEY(task_id) REFERENCES tasks(id),
            FOREIGN KEY(worker_run_id) REFERENCES worker_runs(id),
            FOREIGN KEY(worker_result_artifact_id) REFERENCES artifacts(id),
            FOREIGN KEY(engineering_review_id) REFERENCES reviews(id),
            FOREIGN KEY(operator_decision_id) REFERENCES approvals(id)
        )
        """
    )
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS failure_reports (
            id TEXT PRIMARY KEY,
            project_id TEXT NOT NULL,
            task_id TEXT NOT NULL,
            worker_run_id TEXT,
            merge_readiness_check_id TEXT,
            source_type TEXT NOT NULL,
            failure_class TEXT NOT NULL,
            severity TEXT NOT NULL,
            summary TEXT NOT NULL,
            root_cause TEXT,
            evidence_refs TEXT NOT NULL DEFAULT '[]',
            recommended_action TEXT NOT NULL,
            operator_attention_required TEXT NOT NULL DEFAULT '[]',
            metadata TEXT NOT NULL DEFAULT '{}',
            status TEXT NOT NULL,
            report_ref TEXT NOT NULL,
            created_at TEXT NOT NULL,
            FOREIGN KEY(project_id) REFERENCES projects(id),
            FOREIGN KEY(task_id) REFERENCES tasks(id),
            FOREIGN KEY(worker_run_id) REFERENCES worker_runs(id),
            FOREIGN KEY(merge_readiness_check_id) REFERENCES merge_readiness_checks(id),
            FOREIGN KEY(report_ref) REFERENCES artifacts(id)
        )
        """
    )
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS reconciliation_proposals (
            id TEXT PRIMARY KEY,
            failure_report_id TEXT NOT NULL,
            sprint_task_candidate_id TEXT NOT NULL,
            created_at TEXT NOT NULL,
            FOREIGN KEY(failure_report_id) REFERENCES failure_reports(id),
            FOREIGN KEY(sprint_task_candidate_id) REFERENCES sprint_task_candidates(id),
            UNIQUE(failure_report_id)
        )
        """
    )
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS post_merge_validations (
            id TEXT PRIMARY KEY,
            project_id TEXT NOT NULL,
            task_id TEXT NOT NULL,
            worker_run_id TEXT NOT NULL,
            merge_readiness_check_id TEXT NOT NULL,
            commit_ref TEXT,
            commands_run TEXT NOT NULL DEFAULT '[]',
            status TEXT NOT NULL,
            failures TEXT NOT NULL DEFAULT '[]',
            artifact_refs TEXT NOT NULL DEFAULT '[]',
            follow_up_recommendation TEXT,
            metadata TEXT NOT NULL DEFAULT '{}',
            report_ref TEXT NOT NULL,
            created_at TEXT NOT NULL,
            FOREIGN KEY(project_id) REFERENCES projects(id),
            FOREIGN KEY(task_id) REFERENCES tasks(id),
            FOREIGN KEY(worker_run_id) REFERENCES worker_runs(id),
            FOREIGN KEY(merge_readiness_check_id) REFERENCES merge_readiness_checks(id),
            FOREIGN KEY(report_ref) REFERENCES artifacts(id)
        )
        """
    )
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS capability_check_reports (
            id TEXT PRIMARY KEY,
            sprint_plan_id TEXT NOT NULL,
            project_id TEXT NOT NULL,
            available_capabilities TEXT NOT NULL DEFAULT '[]',
            missing_capabilities TEXT NOT NULL DEFAULT '[]',
            waived_capabilities TEXT NOT NULL DEFAULT '[]',
            ready INTEGER NOT NULL,
            created_at TEXT NOT NULL,
            FOREIGN KEY(sprint_plan_id) REFERENCES sprint_plans(id),
            FOREIGN KEY(project_id) REFERENCES projects(id)
        )
        """
    )
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS model_invocation_results (
            id TEXT PRIMARY KEY,
            project_id TEXT,
            task_id TEXT,
            role TEXT NOT NULL,
            prompt_definition_id TEXT,
            model TEXT,
            exit_code INTEGER NOT NULL,
            error_class TEXT NOT NULL,
            retryable INTEGER NOT NULL,
            resolution_strategy TEXT NOT NULL,
            provider_error_code TEXT,
            prompt_ref TEXT,
            output_ref TEXT,
            stderr_ref TEXT,
            token_usage TEXT,
            metadata TEXT NOT NULL DEFAULT '{}',
            created_at TEXT NOT NULL,
            FOREIGN KEY(project_id) REFERENCES projects(id),
            FOREIGN KEY(task_id) REFERENCES tasks(id),
            FOREIGN KEY(prompt_definition_id) REFERENCES prompt_definitions(id),
            FOREIGN KEY(prompt_ref) REFERENCES artifacts(id),
            FOREIGN KEY(output_ref) REFERENCES artifacts(id),
            FOREIGN KEY(stderr_ref) REFERENCES artifacts(id)
        )
        """
    )
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS codebase_maps (
            id TEXT PRIMARY KEY,
            project_id TEXT NOT NULL UNIQUE,
            repo_path TEXT NOT NULL,
            status TEXT NOT NULL,
            languages TEXT NOT NULL DEFAULT '[]',
            frameworks TEXT NOT NULL DEFAULT '[]',
            source_roots TEXT NOT NULL DEFAULT '[]',
            test_roots TEXT NOT NULL DEFAULT '[]',
            ignored_paths TEXT NOT NULL DEFAULT '[]',
            generated_paths TEXT NOT NULL DEFAULT '[]',
            unsupported_paths TEXT NOT NULL DEFAULT '[]',
            entry_points TEXT NOT NULL DEFAULT '[]',
            ownership_hints TEXT NOT NULL DEFAULT '[]',
            last_scan_at TEXT,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL,
            FOREIGN KEY(project_id) REFERENCES projects(id)
        )
        """
    )
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS code_files (
            id TEXT PRIMARY KEY,
            codebase_map_id TEXT NOT NULL,
            path TEXT NOT NULL,
            language TEXT,
            adapter TEXT,
            content_hash TEXT,
            is_supported INTEGER NOT NULL DEFAULT 0,
            is_test INTEGER NOT NULL DEFAULT 0,
            is_generated INTEGER NOT NULL DEFAULT 0,
            scan_status TEXT NOT NULL,
            last_scanned_at TEXT,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL,
            FOREIGN KEY(codebase_map_id) REFERENCES codebase_maps(id),
            UNIQUE(codebase_map_id, path)
        )
        """
    )
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS code_symbols (
            id TEXT PRIMARY KEY,
            code_file_id TEXT NOT NULL,
            path TEXT NOT NULL,
            language TEXT NOT NULL,
            symbol_type TEXT NOT NULL,
            name TEXT NOT NULL,
            qualified_name TEXT NOT NULL,
            signature TEXT,
            parent_symbol_id TEXT,
            line_start INTEGER,
            line_end INTEGER,
            visibility TEXT,
            created_at TEXT NOT NULL,
            FOREIGN KEY(code_file_id) REFERENCES code_files(id),
            FOREIGN KEY(parent_symbol_id) REFERENCES code_symbols(id)
        )
        """
    )
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS symbol_descriptions (
            id TEXT PRIMARY KEY,
            code_symbol_id TEXT NOT NULL,
            source_hash TEXT NOT NULL,
            description TEXT NOT NULL,
            source_type TEXT NOT NULL,
            source_quality TEXT NOT NULL,
            metadata TEXT NOT NULL DEFAULT '{}',
            generated_at TEXT NOT NULL,
            FOREIGN KEY(code_symbol_id) REFERENCES code_symbols(id) ON DELETE CASCADE
        )
        """
    )
    _migrate_symbol_descriptions_source_quality(conn)
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS code_dependency_edges (
            id TEXT PRIMARY KEY,
            codebase_map_id TEXT NOT NULL,
            source_path TEXT NOT NULL,
            target TEXT NOT NULL,
            target_path TEXT,
            dependency_type TEXT NOT NULL,
            is_resolved INTEGER NOT NULL DEFAULT 0,
            language TEXT NOT NULL,
            created_at TEXT NOT NULL,
            FOREIGN KEY(codebase_map_id) REFERENCES codebase_maps(id)
        )
        """
    )
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS code_mapping_rules (
            id TEXT PRIMARY KEY,
            codebase_map_id TEXT NOT NULL,
            rule_type TEXT NOT NULL,
            path_pattern TEXT NOT NULL,
            created_by TEXT NOT NULL,
            created_at TEXT NOT NULL,
            FOREIGN KEY(codebase_map_id) REFERENCES codebase_maps(id),
            UNIQUE(codebase_map_id, rule_type, path_pattern)
        )
        """
    )


def _migrate_symbol_descriptions_source_quality(conn: sqlite3.Connection) -> None:
    columns = {row["name"] for row in conn.execute("PRAGMA table_info(symbol_descriptions)").fetchall()}
    if "confidence" not in columns:
        return
    conn.execute("ALTER TABLE symbol_descriptions RENAME TO symbol_descriptions_legacy")
    conn.execute(
        """
        CREATE TABLE symbol_descriptions (
            id TEXT PRIMARY KEY,
            code_symbol_id TEXT NOT NULL,
            source_hash TEXT NOT NULL,
            description TEXT NOT NULL,
            source_type TEXT NOT NULL,
            source_quality TEXT NOT NULL,
            metadata TEXT NOT NULL DEFAULT '{}',
            generated_at TEXT NOT NULL,
            FOREIGN KEY(code_symbol_id) REFERENCES code_symbols(id) ON DELETE CASCADE
        )
        """
    )
    conn.execute(
        """
        INSERT INTO symbol_descriptions
            (id, code_symbol_id, source_hash, description, source_type,
             source_quality, metadata, generated_at)
        SELECT id, code_symbol_id, source_hash, description, source_type,
               CASE
                   WHEN source_type = 'docstring' THEN 'formal'
                   WHEN source_type = 'comment' THEN 'conventional'
                   ELSE 'generated'
               END,
               metadata, generated_at
        FROM symbol_descriptions_legacy
        """
    )
    conn.execute("DROP TABLE symbol_descriptions_legacy")


@contextmanager
def transaction(conn: sqlite3.Connection) -> Iterator[sqlite3.Connection]:
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise


def fetch_one(conn: sqlite3.Connection, query: str, params: tuple[Any, ...] = ()) -> sqlite3.Row | None:
    return conn.execute(query, params).fetchone()


def fetch_all(conn: sqlite3.Connection, query: str, params: tuple[Any, ...] = ()) -> list[sqlite3.Row]:
    return list(conn.execute(query, params).fetchall())


def execute(conn: sqlite3.Connection, query: str, params: tuple[Any, ...] = ()) -> sqlite3.Cursor:
    return conn.execute(query, params)
