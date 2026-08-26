from __future__ import annotations

from asec.storage.types import DatabaseConnection

import json
import sqlite3
import uuid
from typing import Any

from ..monitoring.artifacts import now, read_artifact
from ..monitoring.artifacts import write_artifact
from ..monitoring.audit import record_event
from ..runtime.config import Config
from ..runtime.constants import CODE_AUDIT_ACCEPTED_RUN_THRESHOLD, CODE_AUDIT_CHANGED_FILE_THRESHOLD
from asec.planning.models import SprintTaskCandidateCreate
from asec.review.models import CodeAuditCreate
from ..planning.sprint_tasks import create_sprint_task_candidate
from .storage.repositories import code_audits as code_audit_repo
from ..monitoring.storage.repositories.artifacts import get_artifact
from ..control.storage.repositories.tasks import project_exists
from ..worker.storage.repositories.workers import get_worker_run


def evaluate_code_audit_trigger(
    conn: DatabaseConnection,
    config: Config,
    *,
    worker_run_id: str,
    actor: str = "operator",
    accepted_run_threshold: int = CODE_AUDIT_ACCEPTED_RUN_THRESHOLD,
    changed_file_threshold: int = CODE_AUDIT_CHANGED_FILE_THRESHOLD,
) -> str | None:
    worker_run = get_worker_run(conn, worker_run_id)
    if worker_run is None:
        raise ValueError(f"worker run not found: {worker_run_id}")
    if worker_run["status"] != "accepted":
        raise ValueError("code audit trigger evaluation requires accepted worker run")
    pending = code_audit_repo.get_pending_trigger_for_project(conn, worker_run["project_id"])
    if pending is not None:
        return None
    accepted_runs = _accepted_runs_since_last_trigger(conn, worker_run["project_id"])
    changed_files = sorted({path for run in accepted_runs for path in _changed_files_for_run(conn, config, run)})
    if not changed_files:
        return None
    reasons = []
    if len(accepted_runs) >= accepted_run_threshold:
        reasons.append("accepted_worker_run_threshold")
    if len(changed_files) >= changed_file_threshold:
        reasons.append("changed_file_threshold")
    if not reasons:
        return None
    trigger_id = str(uuid.uuid4())
    timestamp = now()
    metrics = {
        "accepted_worker_run_count": len(accepted_runs),
        "accepted_worker_run_threshold": accepted_run_threshold,
        "changed_file_count": len(changed_files),
        "changed_file_threshold": changed_file_threshold,
    }
    worker_run_ids = [run["id"] for run in accepted_runs]
    code_audit_repo.insert_code_audit_trigger(
        conn,
        trigger_id=trigger_id,
        project_id=worker_run["project_id"],
        triggering_worker_run_id=worker_run_id,
        status="pending",
        reason=",".join(reasons),
        worker_run_ids_json=json.dumps(worker_run_ids),
        changed_files_json=json.dumps(changed_files),
        metrics_json=json.dumps(metrics, sort_keys=True),
        created_at=timestamp,
        updated_at=timestamp,
    )
    record_event(
        conn,
        config,
        actor=actor,
        event_type="code_audit.triggered",
        target_type="code_audit_trigger",
        target_id=trigger_id,
        metadata={
            "project_id": worker_run["project_id"],
            "triggering_worker_run_id": worker_run_id,
            "reason": reasons,
            "worker_run_ids": worker_run_ids,
            "changed_files": changed_files,
            "metrics": metrics,
        },
    )
    return trigger_id


def get_code_audit_trigger(conn: DatabaseConnection, trigger_id: str) -> dict[str, Any]:
    row = code_audit_repo.get_code_audit_trigger(conn, trigger_id)
    if row is None:
        raise ValueError(f"code audit trigger not found: {trigger_id}")
    return _trigger_dict(row)


def list_code_audit_triggers(
    conn: DatabaseConnection,
    *,
    project_id: str | None = None,
    status: str | None = None,
) -> list[dict[str, Any]]:
    clauses: list[str] = []
    params: list[str] = []
    if project_id is not None:
        clauses.append("project_id = ?")
        params.append(project_id)
    if status is not None:
        clauses.append("status = ?")
        params.append(status)
    rows = code_audit_repo.list_code_audit_triggers(conn, clauses=clauses, params=params)
    return [_trigger_dict(row) for row in rows]


def create_code_audit(
    conn: DatabaseConnection,
    config: Config,
    audit: CodeAuditCreate,
    *,
    actor: str = "engineering_lead",
) -> str:
    audit.validate()
    if not project_exists(conn, audit.project_id):
        raise ValueError(f"project not found: {audit.project_id}")
    trigger = None
    if audit.trigger_id is not None:
        trigger = code_audit_repo.get_code_audit_trigger(conn, audit.trigger_id)
        if trigger is None:
            raise ValueError(f"code audit trigger not found: {audit.trigger_id}")
        if trigger["project_id"] != audit.project_id:
            raise ValueError("code audit trigger project must match audit project")
        if trigger["status"] not in {"pending", "claimed"}:
            raise ValueError("code audit trigger must be pending or claimed")
        existing = code_audit_repo.get_code_audit_by_trigger_id(conn, audit.trigger_id)
        if existing is not None:
            raise ValueError("code audit trigger already has an audit report")
    changed_files = audit.changed_files_reviewed
    worker_run_ids = audit.worker_run_ids_reviewed
    if trigger is not None:
        if not changed_files:
            changed_files = json.loads(trigger["changed_files"])
        if not worker_run_ids:
            worker_run_ids = json.loads(trigger["worker_run_ids"])
    audit_id = str(uuid.uuid4())
    timestamp = now()
    payload = {
        "id": audit_id,
        "project_id": audit.project_id,
        "trigger_id": audit.trigger_id,
        "reviewer_role": audit.reviewer_role,
        "verdict": audit.verdict,
        "summary": audit.summary,
        "findings": audit.findings,
        "recommendations": audit.recommendations,
        "follow_up_proposals": audit.follow_up_proposals,
        "changed_files_reviewed": changed_files,
        "worker_run_ids_reviewed": worker_run_ids,
        "notes": audit.notes,
        "created_at": timestamp,
    }
    report_ref = write_artifact(
        conn,
        config,
        "code_audit_report",
        payload,
        created_by=actor,
        project_id=audit.project_id,
    )
    code_audit_repo.insert_code_audit(
        conn,
        audit_id=audit_id,
        project_id=audit.project_id,
        trigger_id=audit.trigger_id,
        reviewer_role=audit.reviewer_role,
        verdict=audit.verdict,
        report_ref=report_ref,
        findings_json=json.dumps(audit.findings, sort_keys=True),
        recommendations_json=json.dumps(audit.recommendations),
        follow_up_proposals_json=json.dumps(audit.follow_up_proposals, sort_keys=True),
        changed_files_reviewed_json=json.dumps(changed_files),
        worker_run_ids_reviewed_json=json.dumps(worker_run_ids),
        created_at=timestamp,
    )
    if audit.trigger_id is not None:
        code_audit_repo.update_code_audit_trigger_status(
            conn, trigger_id=audit.trigger_id, status="completed", updated_at=timestamp
        )
    record_event(
        conn,
        config,
        actor=actor,
        event_type="code_audit.created",
        target_type="code_audit",
        target_id=audit_id,
        metadata={
            "project_id": audit.project_id,
            "trigger_id": audit.trigger_id,
            "verdict": audit.verdict,
            "report_ref": report_ref,
            "finding_count": len(audit.findings),
            "recommendation_count": len(audit.recommendations),
            "follow_up_proposal_count": len(audit.follow_up_proposals),
            "changed_file_count": len(changed_files),
            "worker_run_count": len(worker_run_ids),
        },
    )
    return audit_id


def get_code_audit(conn: DatabaseConnection, audit_id: str) -> dict[str, Any]:
    row = code_audit_repo.get_code_audit(conn, audit_id)
    if row is None:
        raise ValueError(f"code audit not found: {audit_id}")
    return _audit_dict(row)


def list_code_audits(
    conn: DatabaseConnection,
    *,
    project_id: str | None = None,
    trigger_id: str | None = None,
) -> list[dict[str, Any]]:
    clauses: list[str] = []
    params: list[str] = []
    if project_id is not None:
        clauses.append("project_id = ?")
        params.append(project_id)
    if trigger_id is not None:
        clauses.append("trigger_id = ?")
        params.append(trigger_id)
    rows = code_audit_repo.list_code_audits(conn, clauses=clauses, params=params)
    return [_audit_dict(row) for row in rows]


def create_follow_up_task_candidates_from_code_audit(
    conn: DatabaseConnection,
    config: Config,
    *,
    audit_id: str,
    sprint_plan_id: str,
    actor: str = "engineering_lead",
) -> list[str]:
    audit = get_code_audit(conn, audit_id)
    if not audit["follow_up_proposals"]:
        raise ValueError("code audit has no follow-up proposals")
    plan = code_audit_repo.get_sprint_plan(conn, sprint_plan_id)
    if plan is None:
        raise ValueError(f"sprint plan not found: {sprint_plan_id}")
    if plan["project_id"] != audit["project_id"]:
        raise ValueError("follow-up sprint plan project must match code audit project")
    created_ids: list[str] = []
    timestamp = now()
    for index, proposal in enumerate(audit["follow_up_proposals"]):
        existing = code_audit_repo.get_follow_up_task_candidate(conn, audit_id=audit_id, proposal_index=index)
        if existing is not None:
            created_ids.append(existing["sprint_task_candidate_id"])
            continue
        candidate = _candidate_from_follow_up_proposal(
            proposal,
            sprint_plan_id=sprint_plan_id,
            project_id=audit["project_id"],
            audit_id=audit_id,
            proposal_index=index,
        )
        candidate_id = create_sprint_task_candidate(conn, config, candidate, actor=actor)
        code_audit_repo.insert_follow_up_task_candidate(
            conn,
            link_id=str(uuid.uuid4()),
            audit_id=audit_id,
            sprint_task_candidate_id=candidate_id,
            proposal_index=index,
            created_at=timestamp,
        )
        created_ids.append(candidate_id)
    record_event(
        conn,
        config,
        actor=actor,
        event_type="code_audit.follow_up_task_candidates_created",
        target_type="code_audit",
        target_id=audit_id,
        metadata={
            "project_id": audit["project_id"],
            "sprint_plan_id": sprint_plan_id,
            "candidate_ids": created_ids,
            "proposal_count": len(audit["follow_up_proposals"]),
        },
    )
    return created_ids


def _accepted_runs_since_last_trigger(conn: DatabaseConnection, project_id: str) -> list[sqlite3.Row]:
    return code_audit_repo.list_accepted_worker_runs_since_last_trigger(conn, project_id)


def _changed_files_for_run(conn: DatabaseConnection, config: Config, worker_run: sqlite3.Row) -> list[str]:
    if worker_run["result_ref"] is None:
        return []
    artifact = get_artifact(conn, worker_run["result_ref"])
    if artifact is None:
        return []
    payload = json.loads(read_artifact(config, artifact["content_ref"]))
    changed_files = payload.get("changed_files", [])
    if not isinstance(changed_files, list):
        return []
    return sorted(str(path) for path in changed_files if isinstance(path, str) and path.strip())


def _trigger_dict(row: sqlite3.Row) -> dict[str, Any]:
    return {
        "id": row["id"],
        "project_id": row["project_id"],
        "triggering_worker_run_id": row["triggering_worker_run_id"],
        "status": row["status"],
        "reason": row["reason"],
        "worker_run_ids": json.loads(row["worker_run_ids"]),
        "changed_files": json.loads(row["changed_files"]),
        "metrics": json.loads(row["metrics"]),
        "created_at": row["created_at"],
        "updated_at": row["updated_at"],
    }


def _audit_dict(row: sqlite3.Row) -> dict[str, Any]:
    return {
        "id": row["id"],
        "project_id": row["project_id"],
        "trigger_id": row["trigger_id"],
        "reviewer_role": row["reviewer_role"],
        "verdict": row["verdict"],
        "report_ref": row["report_ref"],
        "findings": json.loads(row["findings"]),
        "recommendations": json.loads(row["recommendations"]),
        "follow_up_proposals": json.loads(row["follow_up_proposals"]),
        "changed_files_reviewed": json.loads(row["changed_files_reviewed"]),
        "worker_run_ids_reviewed": json.loads(row["worker_run_ids_reviewed"]),
        "created_at": row["created_at"],
    }


def _candidate_from_follow_up_proposal(
    proposal: dict[str, Any],
    *,
    sprint_plan_id: str,
    project_id: str,
    audit_id: str,
    proposal_index: int,
) -> SprintTaskCandidateCreate:
    if not isinstance(proposal, dict):
        raise ValueError("follow-up proposal must be an object")
    required = [
        "title",
        "goal",
        "owner_role",
        "owned_paths",
        "acceptance_criteria",
        "test_expectations",
    ]
    missing = [field for field in required if field not in proposal]
    if missing:
        raise ValueError(f"follow-up proposal is missing required fields: {', '.join(missing)}")
    risk_notes = list(proposal.get("risk_notes", []))
    risk_notes.extend([f"source:code_audit:{audit_id}", f"proposal_index:{proposal_index}"])
    return SprintTaskCandidateCreate(
        sprint_plan_id=sprint_plan_id,
        project_id=project_id,
        title=proposal["title"],
        goal=proposal["goal"],
        owner_role=proposal["owner_role"],
        owned_paths=proposal["owned_paths"],
        acceptance_criteria=proposal["acceptance_criteria"],
        test_expectations=proposal["test_expectations"],
        dependencies=proposal.get("dependencies", []),
        required_capabilities=proposal.get("required_capabilities", []),
        risk_notes=risk_notes,
        team_boundary_id=proposal.get("team_boundary_id"),
    )
