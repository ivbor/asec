from __future__ import annotations

from asec.storage.types import DatabaseConnection

import sqlite3

from asec.code_intelligence.storage.repositories.code_intelligence import count_codebase_maps_needing_scan
from asec.control.storage.repositories.tasks import count_tasks_for_main_tick
from asec.graph.main.results import MainTickStatus
from asec.review.product_validation import collect_product_scenario_run
from asec.review.storage.repositories.code_audits import count_code_audit_triggers
from asec.runtime.config import Config
from asec.worker.async_dispatch_jobs import count_async_dispatch_jobs
from asec.worker.storage.repositories.workers import count_worker_runs_by_status


def get_main_tick_status(
    conn: DatabaseConnection,
    config: Config | None = None,
    *,
    project_id: str | None = None,
) -> MainTickStatus:
    return MainTickStatus(
        project_id=project_id,
        code_maps_needing_scan=count_codebase_maps_needing_scan(conn, project_id=project_id),
        planned_tasks=count_tasks_for_main_tick(conn, project_id=project_id, status="planned"),
        planned_tasks_without_context=count_tasks_for_main_tick(
            conn,
            project_id=project_id,
            status="planned",
            context_missing=True,
        ),
        ready_tasks=count_tasks_for_main_tick(conn, project_id=project_id, status="ready"),
        worker_results_needing_review=count_worker_runs_by_status(
            conn,
            project_id=project_id,
            status="submitted_for_review",
        ),
        accepted_worker_runs=count_worker_runs_by_status(conn, project_id=project_id, status="accepted"),
        pending_code_audit_triggers=count_code_audit_triggers(conn, project_id=project_id, status="pending"),
        queued_async_dispatch_jobs=count_async_dispatch_jobs(conn, project_id=project_id, status="queued"),
        running_async_dispatch_jobs=count_async_dispatch_jobs(conn, project_id=project_id, status="running"),
        completed_async_dispatch_jobs=count_async_dispatch_jobs(conn, project_id=project_id, status="completed"),
        failed_async_dispatch_jobs=count_async_dispatch_jobs(conn, project_id=project_id, status="failed"),
        product_validation=(
            collect_product_scenario_run(conn, config, project_id=project_id).to_dict() if config is not None else None
        ),
    )
