from __future__ import annotations

from asec.storage.types import DatabaseConnection

import json
import sqlite3
import uuid
from typing import Any

from asec.failure_triage import legacy_failure_report_fields, triage_failure
from ..monitoring.artifacts import now, write_artifact
from ..monitoring.audit import record_event
from ..policies import failure_report_policy_outcome
from ..runtime.config import Config
from ..runtime.constants import PHASE7_FAILURE_CLASSES, PHASE7_FAILURE_SEVERITIES
from ..runtime.constants import PHASE7_FAILURE_SOURCE_TYPES, PHASE7_RECOMMENDED_ACTIONS
from asec.review.models import FailureReportCreate
from .storage.repositories import failure_reports as failure_report_repo
from .storage.repositories.merge_readiness import get_merge_readiness_check
from ..control.storage.repositories.tasks import get_task, project_exists
from ..worker.storage.repositories.workers import get_worker_run


def create_failure_reports_for_merge_readiness(
    conn: DatabaseConnection,
    config: Config,
    *,
    merge_readiness_check_id: str,
    actor: str = "engineering_lead",
) -> list[str]:
    check = get_merge_readiness_check(conn, merge_readiness_check_id)
    if check is None:
        raise ValueError(f"merge readiness check not found: {merge_readiness_check_id}")
    if check["status"] == "ready":
        return []
    reports = _reports_for_merge_readiness_check(check)
    created_ids: list[str] = []
    for report in reports:
        existing = _existing_report_for_check(conn, merge_readiness_check_id, report.failure_class, report.source_type)
        if existing is not None:
            created_ids.append(existing["id"])
            continue
        created_ids.append(create_failure_report(conn, config, report, actor=actor))
    return created_ids


def create_failure_report(
    conn: DatabaseConnection,
    config: Config,
    report: FailureReportCreate,
    *,
    actor: str = "engineering_lead",
) -> str:
    report.validate()
    _validate_report_values(report)
    _validate_report_links(conn, report)
    report = _report_with_shared_triage(report)
    report_id = str(uuid.uuid4())
    timestamp = now()
    payload = {
        "id": report_id,
        "project_id": report.project_id,
        "task_id": report.task_id,
        "worker_run_id": report.worker_run_id,
        "merge_readiness_check_id": report.merge_readiness_check_id,
        "source_type": report.source_type,
        "failure_class": report.failure_class,
        "severity": report.severity,
        "summary": report.summary,
        "root_cause": report.root_cause,
        "evidence_refs": report.evidence_refs,
        "recommended_action": report.recommended_action,
        "operator_attention_required": report.operator_attention_required,
        "metadata": report.metadata,
        "status": report.status,
        "policy_outcome": failure_report_policy_outcome(
            recommended_action=report.recommended_action,
            severity=report.severity,
            status=report.status,
            reason=report.summary,
        ).to_dict(),
        "created_at": timestamp,
    }
    report_ref = write_artifact(
        conn,
        config,
        "failure_report",
        payload,
        created_by=actor,
        project_id=report.project_id,
        task_id=report.task_id,
    )
    failure_report_repo.insert_failure_report(
        conn,
        report_id=report_id,
        project_id=report.project_id,
        task_id=report.task_id,
        worker_run_id=report.worker_run_id,
        merge_readiness_check_id=report.merge_readiness_check_id,
        source_type=report.source_type,
        failure_class=report.failure_class,
        severity=report.severity,
        summary=report.summary,
        root_cause=report.root_cause,
        evidence_refs_json=json.dumps(report.evidence_refs),
        recommended_action=report.recommended_action,
        operator_attention_required_json=json.dumps(report.operator_attention_required),
        metadata_json=json.dumps(report.metadata, sort_keys=True),
        status=report.status,
        report_ref=report_ref,
        created_at=timestamp,
    )
    record_event(
        conn,
        config,
        actor=actor,
        event_type="failure_report.created",
        target_type="failure_report",
        target_id=report_id,
        metadata={
            "project_id": report.project_id,
            "task_id": report.task_id,
            "worker_run_id": report.worker_run_id,
            "merge_readiness_check_id": report.merge_readiness_check_id,
            "source_type": report.source_type,
            "failure_class": report.failure_class,
            "severity": report.severity,
            "recommended_action": report.recommended_action,
            "report_ref": report_ref,
            "policy_outcome": failure_report_policy_outcome(
                recommended_action=report.recommended_action,
                severity=report.severity,
                status=report.status,
                reason=report.summary,
            ).to_dict(),
        },
    )
    return report_id


def get_failure_report(conn: DatabaseConnection, report_id: str) -> dict[str, Any]:
    row = failure_report_repo.get_failure_report(conn, report_id)
    if row is None:
        raise ValueError(f"failure report not found: {report_id}")
    return _failure_report_dict(row)


def list_failure_reports(
    conn: DatabaseConnection,
    *,
    project_id: str | None = None,
    task_id: str | None = None,
    worker_run_id: str | None = None,
    merge_readiness_check_id: str | None = None,
    failure_class: str | None = None,
    status: str | None = None,
) -> list[dict[str, Any]]:
    if failure_class is not None and failure_class not in PHASE7_FAILURE_CLASSES:
        raise ValueError(f"invalid failure class: {failure_class}")
    clauses: list[str] = []
    params: list[str] = []
    for column, value in [
        ("project_id", project_id),
        ("task_id", task_id),
        ("worker_run_id", worker_run_id),
        ("merge_readiness_check_id", merge_readiness_check_id),
        ("failure_class", failure_class),
        ("status", status),
    ]:
        if value is not None:
            clauses.append(f"{column} = ?")
            params.append(value)
    rows = failure_report_repo.list_failure_reports(conn, clauses=clauses, params=params)
    return [_failure_report_dict(row) for row in rows]


def _reports_for_merge_readiness_check(check: sqlite3.Row) -> list[FailureReportCreate]:
    checks = json.loads(check["checks"])
    blocking_reasons = json.loads(check["blocking_reasons"])
    ownership_review = json.loads(check["ownership_review"])
    tool_failure_review = json.loads(check["tool_failure_review"])
    conflict_review = json.loads(check["conflict_review"])
    required_test_evidence = json.loads(check["required_test_evidence"])
    base = {
        "project_id": check["project_id"],
        "task_id": check["task_id"],
        "worker_run_id": check["worker_run_id"],
        "merge_readiness_check_id": check["id"],
        "evidence_refs": [f"merge_readiness_check:{check['id']}", f"worker_run:{check['worker_run_id']}"],
    }
    reports: list[FailureReportCreate] = []
    if checks.get("conflicts") == "needs_reconciliation":
        conflict_paths = conflict_review.get("conflict_paths", [])
        reports.append(
            FailureReportCreate(
                **base,
                source_type="merge",
                failure_class="merge_conflict",
                severity="high",
                summary="Merge readiness detected conflicts that require reconciliation.",
                root_cause=", ".join(conflict_paths) if conflict_paths else None,
                recommended_action="create_reconciliation_task",
                operator_attention_required=["Review merge conflicts before creating reconciliation work."],
                metadata={"conflict_paths": conflict_paths, "blocking_reasons": blocking_reasons},
            )
        )
    if checks.get("ownership") == "blocked":
        violations = ownership_review.get("violations", [])
        reports.append(
            FailureReportCreate(
                **base,
                source_type="merge",
                failure_class="ownership_violation",
                severity="blocking",
                summary="Merge readiness found changed files outside task ownership boundaries.",
                root_cause=", ".join(violations) if violations else None,
                recommended_action="ask_human",
                operator_attention_required=["Decide whether to reject, split, or explicitly waive the ownership boundary."],
                metadata={"ownership_review": ownership_review, "blocking_reasons": blocking_reasons},
            )
        )
    if checks.get("tool_failures") == "blocked":
        unresolved = tool_failure_review.get("unresolved_failures", [])
        reports.append(
            FailureReportCreate(
                **base,
                source_type="tool",
                failure_class="tool_failure",
                severity="medium",
                summary="Merge readiness found unresolved tool failures.",
                root_cause=", ".join(item.get("reason", "") for item in unresolved) if unresolved else None,
                recommended_action="retry",
                operator_attention_required=[],
                metadata={"tool_failure_review": tool_failure_review, "blocking_reasons": blocking_reasons},
            )
        )
    if checks.get("test_expectations") == "blocked":
        reports.append(
            FailureReportCreate(
                **base,
                source_type="test",
                failure_class="test_failure",
                severity="high",
                summary="Merge readiness found missing or failed test evidence.",
                root_cause=", ".join(required_test_evidence) if required_test_evidence else None,
                recommended_action="retry",
                operator_attention_required=[],
                metadata={"required_test_evidence": required_test_evidence, "blocking_reasons": blocking_reasons},
            )
        )
    if checks.get("engineering_review") == "blocked" or checks.get("review_required_changes") == "blocked":
        reports.append(
            FailureReportCreate(
                **base,
                source_type="review",
                failure_class="implementation_error",
                severity="high",
                summary="Merge readiness found unresolved engineering review concerns.",
                root_cause=None,
                recommended_action="retry",
                operator_attention_required=[],
                metadata={"checks": checks, "blocking_reasons": blocking_reasons},
            )
        )
    if checks.get("operator_decision") == "blocked":
        reports.append(
            FailureReportCreate(
                **base,
                source_type="operator",
                failure_class="operator_escalation",
                severity="medium",
                summary="Merge readiness cannot proceed because the operator decision is not acceptance.",
                root_cause=None,
                recommended_action="ask_human",
                operator_attention_required=["Resolve the operator decision before merge readiness can continue."],
                metadata={"checks": checks, "blocking_reasons": blocking_reasons},
            )
        )
    if checks.get("worker_run_status") == "blocked":
        reports.append(
            FailureReportCreate(
                **base,
                source_type="worker",
                failure_class="implementation_error",
                severity="medium",
                summary="Merge readiness cannot proceed from the current worker run status.",
                root_cause=None,
                recommended_action="block",
                operator_attention_required=["Review worker run lifecycle state before merge readiness can continue."],
                metadata={"checks": checks, "blocking_reasons": blocking_reasons},
            )
        )
    return reports


def _report_with_shared_triage(report: FailureReportCreate) -> FailureReportCreate:
    reason = " ".join(
        part
        for part in [
            report.failure_class,
            report.summary,
            report.root_cause or "",
            " ".join(report.operator_attention_required),
        ]
        if part
    )
    triage = triage_failure(reason, blocker_type=report.failure_class, evidence=report.metadata)
    metadata = dict(report.metadata)
    metadata.setdefault("failure_triage", triage.to_dict())
    metadata.setdefault("failure_report_triage_mapping", legacy_failure_report_fields(triage))
    return FailureReportCreate(
        project_id=report.project_id,
        task_id=report.task_id,
        source_type=report.source_type,
        failure_class=report.failure_class,
        severity=report.severity,
        summary=report.summary,
        recommended_action=report.recommended_action,
        worker_run_id=report.worker_run_id,
        merge_readiness_check_id=report.merge_readiness_check_id,
        root_cause=report.root_cause,
        evidence_refs=report.evidence_refs,
        operator_attention_required=report.operator_attention_required,
        metadata=metadata,
        status=report.status,
    )


def _existing_report_for_check(
    conn: DatabaseConnection,
    merge_readiness_check_id: str,
    failure_class: str,
    source_type: str,
) -> sqlite3.Row | None:
    return failure_report_repo.get_failure_report_for_merge_check(
        conn,
        merge_readiness_check_id=merge_readiness_check_id,
        failure_class=failure_class,
        source_type=source_type,
    )


def _validate_report_values(report: FailureReportCreate) -> None:
    if report.source_type not in PHASE7_FAILURE_SOURCE_TYPES:
        raise ValueError(f"invalid failure source type: {report.source_type}")
    if report.failure_class not in PHASE7_FAILURE_CLASSES:
        raise ValueError(f"invalid failure class: {report.failure_class}")
    if report.severity not in PHASE7_FAILURE_SEVERITIES:
        raise ValueError(f"invalid failure severity: {report.severity}")
    if report.recommended_action not in PHASE7_RECOMMENDED_ACTIONS:
        raise ValueError(f"invalid recommended action: {report.recommended_action}")


def _validate_report_links(conn: DatabaseConnection, report: FailureReportCreate) -> None:
    task = get_task(conn, report.task_id)
    if task is None:
        raise ValueError(f"task not found: {report.task_id}")
    if task["project_id"] != report.project_id:
        raise ValueError("failure report project must match task project")
    if not project_exists(conn, report.project_id):
        raise ValueError(f"project not found: {report.project_id}")
    if report.worker_run_id is not None:
        worker_run = get_worker_run(conn, report.worker_run_id)
        if worker_run is None:
            raise ValueError(f"worker run not found: {report.worker_run_id}")
        if worker_run["project_id"] != report.project_id or worker_run["task_id"] != report.task_id:
            raise ValueError("failure report worker run must match report project and task")
    if report.merge_readiness_check_id is not None:
        check = get_merge_readiness_check(conn, report.merge_readiness_check_id)
        if check is None:
            raise ValueError(f"merge readiness check not found: {report.merge_readiness_check_id}")
        if check["project_id"] != report.project_id or check["task_id"] != report.task_id:
            raise ValueError("failure report merge readiness check must match report project and task")
        if report.worker_run_id is not None and check["worker_run_id"] != report.worker_run_id:
            raise ValueError("failure report merge readiness check must match worker run")


def _failure_report_dict(row: sqlite3.Row) -> dict[str, Any]:
    recommended_action = row["recommended_action"]
    severity = row["severity"]
    status = row["status"]
    summary = row["summary"]
    return {
        "id": row["id"],
        "project_id": row["project_id"],
        "task_id": row["task_id"],
        "worker_run_id": row["worker_run_id"],
        "merge_readiness_check_id": row["merge_readiness_check_id"],
        "source_type": row["source_type"],
        "failure_class": row["failure_class"],
        "severity": severity,
        "summary": summary,
        "root_cause": row["root_cause"],
        "evidence_refs": json.loads(row["evidence_refs"]),
        "recommended_action": recommended_action,
        "operator_attention_required": json.loads(row["operator_attention_required"]),
        "metadata": json.loads(row["metadata"]),
        "status": status,
        "report_ref": row["report_ref"],
        "created_at": row["created_at"],
        "policy_outcome": failure_report_policy_outcome(
            recommended_action=recommended_action,
            severity=severity,
            status=status,
            reason=summary,
        ).to_dict(),
    }
