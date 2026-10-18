from __future__ import annotations

from asec.storage.types import DatabaseConnection

import sqlite3
import uuid
from typing import Any

from ..monitoring.artifacts import now
from ..monitoring.audit import record_event
from ..runtime.config import Config
from asec.planning.pm_clarifications import create_pm_clarification_turn
from .quality_benchmarks import get_project_regression_benchmarks
from .related_work import build_related_work_packet, build_worker_run_summary, task_status
from .storage.repositories import engineering_lead as engineering_lead_repo
from .triage_policy import decide_worker_triage, triage_action_label
from ..tools.storage.repositories import allowlist as allowlist_repo


def triage_worker_result(
    conn: DatabaseConnection,
    config: Config,
    *,
    worker_run_id: str,
    sprint_plan_id: str | None = None,
) -> dict[str, Any]:
    subject = build_worker_run_summary(conn, config, worker_run_id)
    packet = build_related_work_packet(conn, config, worker_run_id=worker_run_id)
    result = _result_with_allowlist_request_statuses(conn, subject["result"])
    decision = decide_worker_triage(
        result,
        related_work_packet=packet,
        existing_follow_up=_existing_blocker_follow_up(conn, worker_run_id),
        sprint_plan_id=sprint_plan_id,
    )
    return {
        "worker_run_id": worker_run_id,
        "task_id": subject["task_id"],
        "project_id": subject["project_id"],
        "recommended_action": decision.recommended_action,
        "action_label": triage_action_label(decision.recommended_action),
        "recommended_operator_decision": decision.recommended_operator_decision,
        "policy_outcome": decision.policy_outcome.to_dict(),
        "reason": decision.reason,
        "failure_triage": decision.failure_triage,
        "repo_regression_benchmarks": get_project_regression_benchmarks(conn, subject["project_id"], config=config),
        "related_work_packet": packet,
    }


def _result_with_allowlist_request_statuses(conn: DatabaseConnection, result: dict[str, Any] | None) -> dict[str, Any] | None:
    if result is None:
        return None
    request_ids = [_allowlist_request_id(str(failure)) for failure in result.get("failures", []) if isinstance(failure, str)]
    statuses: dict[str, str] = {}
    for request_id in [request_id for request_id in request_ids if request_id]:
        row = allowlist_repo.get_test_command_allowlist_request(conn, request_id)
        if row is not None:
            statuses[request_id] = row["status"]
    if not statuses:
        return result
    enriched = dict(result)
    enriched["allowlist_request_statuses"] = statuses
    enriched["failure_records"] = _failure_records_with_allowlist_statuses(
        result.get("failure_records", []),
        statuses,
    )
    return enriched


def _allowlist_request_id(failure: str) -> str | None:
    marker = "allowlist_request_id="
    if marker not in failure:
        return None
    return failure.split(marker, 1)[1].strip().split()[0].strip(".,;")


def _failure_records_with_allowlist_statuses(value: Any, statuses: dict[str, str]) -> list[dict[str, Any]]:
    records = [dict(record) for record in value if isinstance(record, dict)] if isinstance(value, list) else []
    known = {record.get("allowlist_request_id") for record in records}
    for request_id, status in statuses.items():
        if request_id in known:
            for record in records:
                if record.get("allowlist_request_id") == request_id:
                    record["allowlist_status"] = status
                    if status == "rejected":
                        record["operator_action"] = "request_denied_tool_command_correction"
            continue
        records.append(
            {
                "error_class": "permission_denied",
                "source": "tool_allowlist",
                "retryable": status != "rejected",
                "operator_action": "request_denied_tool_command_correction"
                if status == "rejected"
                else "request_tool_policy_remediation",
                "allowlist_request_id": request_id,
                "allowlist_status": status,
                "summary": f"allowlist request {request_id} is {status}",
            }
        )
    return records


def ensure_worker_blocker_follow_up_relation(
    conn: DatabaseConnection,
    config: Config,
    *,
    worker_run_id: str,
    sprint_task_candidate_id: str,
    blocker_key: str = "relevancy_superseding_follow_up",
    actor: str = "engineering_lead",
) -> str:
    existing = engineering_lead_repo.get_worker_blocker_follow_up_by_candidate(
        conn, worker_run_id=worker_run_id, sprint_task_candidate_id=sprint_task_candidate_id
    )
    if existing is not None:
        return existing["sprint_task_candidate_id"]
    keyed = engineering_lead_repo.get_worker_blocker_follow_up_by_key(
        conn, worker_run_id=worker_run_id, blocker_key=blocker_key
    )
    if keyed is not None:
        return keyed["sprint_task_candidate_id"]
    engineering_lead_repo.insert_worker_blocker_follow_up(
        conn,
        link_id=str(uuid.uuid4()),
        worker_run_id=worker_run_id,
        sprint_task_candidate_id=sprint_task_candidate_id,
        blocker_key=blocker_key,
        created_at=now(),
    )
    record_event(
        conn,
        config,
        actor=actor,
        event_type="worker_blocker.follow_up_relation_created",
        target_type="worker_run",
        target_id=worker_run_id,
        metadata={"sprint_task_candidate_id": sprint_task_candidate_id, "blocker_key": blocker_key},
    )
    return sprint_task_candidate_id


def create_pm_clarification_from_worker_blocker(
    conn: DatabaseConnection,
    config: Config,
    *,
    worker_run_id: str,
    actor: str = "engineering_lead",
) -> str:
    subject = build_worker_run_summary(conn, config, worker_run_id)
    result = subject["result"] or {}
    blocker_report = result.get("blocker_report")
    if not isinstance(blocker_report, dict):
        raise ValueError("worker result has no structured blocker report")
    if str(blocker_report.get("blocker_type") or "").strip() != "unclear_requirements":
        raise ValueError("PM clarification requires blocker_type unclear_requirements")
    question = _pm_clarification_question(subject, blocker_report)
    source = f"engineering_lead:{worker_run_id}"
    turn_id = create_pm_clarification_turn(
        conn,
        config,
        project_id=subject["project_id"],
        question=question,
        source=source,
        metadata={
            "task_id": subject["task_id"],
            "worker_run_id": worker_run_id,
            "blocker_type": blocker_report.get("blocker_type"),
        },
        actor=actor,
    )
    record_event(
        conn,
        config,
        actor=actor,
        event_type="engineering_lead.pm_clarification_requested",
        target_type="pm_interview_turn",
        target_id=turn_id,
        metadata={
            "project_id": subject["project_id"],
            "task_id": subject["task_id"],
            "worker_run_id": worker_run_id,
            "blocker_type": blocker_report.get("blocker_type"),
        },
    )
    return turn_id


def _existing_blocker_follow_up(conn: DatabaseConnection, worker_run_id: str) -> dict[str, Any] | None:
    row = engineering_lead_repo.get_worker_blocker_follow_up_candidate_for_run(conn, worker_run_id)
    if row is None:
        return None
    return {
        "kind": "sprint_task_candidate",
        "id": row["id"],
        "promoted_task_id": row["promoted_task_id"],
        "promoted_task_status": task_status(conn, row["promoted_task_id"]),
        "status": row["status"],
        "title": row["title"],
    }


def _pm_clarification_question(subject: dict[str, Any], blocker_report: dict[str, Any]) -> str:
    evidence = _string_list(blocker_report.get("evidence"))
    parts = [
        f"Worker run {subject['id']} for task '{subject['title']}' is blocked by unclear requirements.",
        f"Blocked on: {_string_or_default(blocker_report.get('blocked_on'), 'unspecified requirement detail')}.",
        f"Worker/team-lead explanation: {_string_or_default(blocker_report.get('why_worker_cannot_continue'), 'No explanation provided')}.",
    ]
    if evidence:
        parts.append("Evidence: " + "; ".join(evidence) + ".")
    repair = _string_or_default(blocker_report.get("recommended_repair"), "")
    if repair:
        parts.append(f"Engineering lead request: {repair}.")
    parts.append("What requirement, acceptance criterion, workflow detail, or explicit assumption should be clarified before implementation continues?")
    return " ".join(parts)


def _string_or_default(value: Any, default: str) -> str:
    if isinstance(value, str) and value.strip():
        return value.strip()
    return default


def _string_list(value: Any) -> list[str]:
    if not isinstance(value, list):
        return []
    return [item.strip() for item in value if isinstance(item, str) and item.strip()]
