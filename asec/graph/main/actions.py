from __future__ import annotations

from asec.storage.types import DatabaseConnection

import sqlite3

from asec.code_intelligence import assemble_task_context, list_codebase_maps, scan_codebase_map
from asec.control.storage.repositories.tasks import get_task_sprint_id
from asec.control.storage.repositories.tasks import list_tasks_for_main_tick
from asec.control.states import transition_task, validate_worker_dispatch_readiness
from asec.graph.main.action_helpers import failed_action, skipped_action
from asec.graph.main.results import MainTickActionResult
from asec.review.engineering_lead import create_pm_clarification_from_worker_blocker, triage_worker_result
from asec.review.code_audits import list_code_audit_triggers
from asec.runtime.config import Config
from asec.worker.worker_subloops import (
    complete_worker_subloop,
    escalate_worker_subloop_terminal,
    list_worker_attempts,
    list_worker_subloops,
)


def scan_needed_code_maps(
    conn: DatabaseConnection,
    config: Config,
    *,
    project_id: str | None,
    actor: str,
) -> list[MainTickActionResult]:
    maps = [code_map for code_map in list_codebase_maps(conn, project_id=project_id) if code_map["status"] != "ready"]
    actions: list[MainTickActionResult] = []
    for code_map in maps:
        try:
            result = scan_codebase_map(conn, config, code_map["id"], actor=actor)
            actions.append(
                MainTickActionResult(
                    action_type="code_map.scan",
                    target_type="codebase_map",
                    target_id=code_map["id"],
                    status="done",
                    summary=f"scanned {result['file_count']} file(s)",
                    metadata=result,
                )
            )
        except Exception as exc:
            actions.append(failed_action("code_map.scan", "codebase_map", code_map["id"], exc))
    return actions


def assemble_planned_task_contexts(
    conn: DatabaseConnection,
    config: Config,
    *,
    project_id: str | None,
    actor: str,
) -> list[MainTickActionResult]:
    rows = list_tasks_for_main_tick(conn, project_id=project_id, status="planned", context_missing=True)
    actions: list[MainTickActionResult] = []
    for row in rows:
        try:
            context = assemble_task_context(conn, config, row["id"], actor=actor)
            actions.append(
                MainTickActionResult(
                    action_type="task_context.assemble",
                    target_type="task",
                    target_id=row["id"],
                    status="done",
                    summary="assembled task context bundle",
                    metadata={"context_bundle_id": context["context_bundle_id"]},
                )
            )
        except Exception as exc:
            actions.append(skipped_action("task_context.assemble", "task", row["id"], exc))
    return actions


def move_planned_tasks_to_ready(
    conn: DatabaseConnection,
    config: Config,
    *,
    project_id: str | None,
    actor: str,
) -> list[MainTickActionResult]:
    rows = list_tasks_for_main_tick(conn, project_id=project_id, status="planned", context_missing=False)
    actions: list[MainTickActionResult] = []
    for row in rows:
        try:
            transition_task(conn, config, task_id=row["id"], new_status="ready", actor=actor)
            validate_worker_dispatch_readiness(conn, row["id"])
            actions.append(
                MainTickActionResult(
                    action_type="task.ready",
                    target_type="task",
                    target_id=row["id"],
                    status="done",
                    summary="moved planned task to ready",
                )
            )
        except Exception as exc:
            actions.append(skipped_action("task.ready", "task", row["id"], exc))
    return actions


def gate_pending_code_audit_triggers(
    conn: DatabaseConnection,
    *,
    project_id: str | None,
) -> list[MainTickActionResult]:
    actions: list[MainTickActionResult] = []
    for trigger in list_code_audit_triggers(conn, project_id=project_id, status="pending"):
        actions.append(
            MainTickActionResult(
                action_type="code_audit.report.gate",
                target_type="code_audit_trigger",
                target_id=trigger["id"],
                status="blocked",
                summary="pending code audit trigger requires operator-created report",
                metadata={
                    "project_id": trigger["project_id"],
                    "report_creation_mode": "operator_gated",
                    "next_action": "create a code-audit report for this trigger or leave it pending until engineering-lead review is available",
                    "triggering_worker_run_id": trigger["triggering_worker_run_id"],
                    "reason": trigger["reason"],
                },
            )
        )
    return actions


def escalate_terminal_worker_subloops(
    conn: DatabaseConnection,
    config: Config,
    *,
    project_id: str | None,
    actor: str,
) -> list[MainTickActionResult]:
    actions: list[MainTickActionResult] = []
    terminal_subloops = [
        subloop
        for status in ["succeeded", "failed", "blocked", "needs_operator"]
        for subloop in list_worker_subloops(conn, project_id=project_id, status=status)
        if not isinstance(subloop["metadata"].get("escalation"), dict)
    ]
    for subloop in terminal_subloops:
        try:
            escalation = escalate_worker_subloop_terminal(
                conn,
                config,
                worker_subloop_id=subloop["id"],
                actor=actor,
            )
            actions.append(
                MainTickActionResult(
                    action_type="worker_subloop.escalate",
                    target_type="worker_subloop",
                    target_id=subloop["id"],
                    status="done",
                    summary=escalation.summary,
                    metadata=escalation.to_dict(),
                )
            )
            pm_action = _pm_clarification_action_for_escalation(
                conn,
                config,
                escalation.worker_run_id,
                actor=actor,
            )
            if pm_action is not None:
                actions.append(pm_action)
        except Exception as exc:
            actions.append(skipped_action("worker_subloop.escalate", "worker_subloop", subloop["id"], exc))
    return actions


def _pm_clarification_action_for_escalation(
    conn: DatabaseConnection,
    config: Config,
    worker_run_id: str,
    *,
    actor: str,
) -> MainTickActionResult | None:
    task_id = conn.execute("SELECT task_id FROM worker_runs WHERE id = ?", (worker_run_id,)).fetchone()["task_id"]
    sprint_plan_id = get_task_sprint_id(conn, task_id)
    triage = triage_worker_result(conn, config, worker_run_id=worker_run_id, sprint_plan_id=sprint_plan_id)
    if triage["recommended_action"] != "request_pm_clarification":
        return None
    turn_id = create_pm_clarification_from_worker_blocker(conn, config, worker_run_id=worker_run_id, actor=actor)
    return MainTickActionResult(
        action_type="pm_interview.clarification.create",
        target_type="worker_run",
        target_id=worker_run_id,
        status="done",
        summary="created PM clarification turn from escalated worker-team requirements blocker",
        metadata={"pm_interview_turn_id": turn_id, "triage": triage},
    )


def finalize_exhausted_worker_subloops(
    conn: DatabaseConnection,
    config: Config,
    *,
    project_id: str | None,
    actor: str,
) -> list[MainTickActionResult]:
    actions: list[MainTickActionResult] = []
    active_subloops = [
        subloop
        for status in ["created", "running"]
        for subloop in list_worker_subloops(conn, project_id=project_id, status=status)
    ]
    for subloop in active_subloops:
        attempts = list_worker_attempts(conn, subloop["id"])
        if not attempts or len(attempts) < subloop["max_attempts"] or attempts[-1]["status"] != "retry_requested":
            continue
        try:
            complete_worker_subloop(conn, config, worker_subloop_id=subloop["id"], status="failed", actor=actor)
            actions.append(
                MainTickActionResult(
                    action_type="worker_subloop.finalize_exhausted",
                    target_type="worker_subloop",
                    target_id=subloop["id"],
                    status="done",
                    summary="finalized exhausted worker subloop after max retry attempts",
                    metadata={
                        "task_id": subloop["task_id"],
                        "attempt_count": len(attempts),
                        "max_attempts": subloop["max_attempts"],
                        "terminal_status": "failed",
                    },
                )
            )
        except Exception as exc:
            actions.append(skipped_action("worker_subloop.finalize_exhausted", "worker_subloop", subloop["id"], exc))
    return actions
