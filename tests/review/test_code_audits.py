import json

import pytest

from asec.monitoring.artifacts import read_artifact
from asec.planning.architecture_versions import create_architecture_package_revision
from asec.monitoring.audit import list_events
from asec.review.code_audits import create_code_audit, create_follow_up_task_candidates_from_code_audit, get_code_audit
from asec.review.code_audits import get_code_audit_trigger, list_code_audit_triggers
from asec.review.code_audits import list_code_audits
from asec.code_intelligence import assemble_task_context, list_codebase_maps, scan_codebase_map
from asec.control.models import ProjectCreate, TaskCreate
from asec.planning.models import ArchitecturePackageRevisionCreate
from asec.review.models import CodeAuditCreate
from asec.worker.models import WorkerDecisionCreate, WorkerResultCreate, WorkerReviewCreate
from asec.worker.models import WorkerRunCreate
from asec.control.projects import create_project
from asec.planning.sprint_plans import create_sprint_plan
from asec.planning.sprint_tasks import list_sprint_task_candidates
from asec.control.states import transition_task
from asec.control.tasks import create_task
from asec.worker.workers import create_worker_review, create_worker_run, decide_worker_run, submit_worker_result
from tests.planning.test_architecture_versions import make_approved_package
from tests.planning.test_sprint_plans import sprint_plan_create


def test_code_audit_trigger_is_created_after_accepted_worker_run_threshold(conn, config):
    project_id = _project_with_scanned_map(conn, config)

    first_run_id = _accepted_worker_run(conn, config, project_id, "pkg/first.py")
    second_run_id = _accepted_worker_run(conn, config, project_id, "pkg/second.py")

    assert list_code_audit_triggers(conn, project_id=project_id) == []

    third_run_id = _accepted_worker_run(conn, config, project_id, "pkg/third.py")

    triggers = list_code_audit_triggers(conn, project_id=project_id)
    assert len(triggers) == 1
    trigger = get_code_audit_trigger(conn, triggers[0]["id"])
    assert trigger["project_id"] == project_id
    assert trigger["triggering_worker_run_id"] == third_run_id
    assert trigger["status"] == "pending"
    assert trigger["reason"] == "accepted_worker_run_threshold"
    assert trigger["worker_run_ids"] == [first_run_id, second_run_id, third_run_id]
    assert trigger["changed_files"] == ["pkg/first.py", "pkg/second.py", "pkg/third.py"]
    assert trigger["metrics"]["accepted_worker_run_count"] == 3
    assert trigger["metrics"]["accepted_worker_run_threshold"] == 3
    assert trigger["metrics"]["changed_file_count"] == 3
    event = next(event for event in list_events(conn, limit=20) if event["event_type"] == "code_audit.triggered")
    assert event["target_id"] == trigger["id"]
    assert json.loads(event["metadata"])["triggering_worker_run_id"] == third_run_id

    _accepted_worker_run(conn, config, project_id, "pkg/fourth.py")

    assert [trigger["id"] for trigger in list_code_audit_triggers(conn, project_id=project_id)] == [trigger["id"]]


def test_code_audit_trigger_is_not_created_for_read_only_accepted_runs(conn, config):
    project_id = _project_with_scanned_map(conn, config)

    for index in range(3):
        task_id = create_task(
            conn,
            config,
            TaskCreate(
                project_id=project_id,
                title=f"Read-only audit {index}",
                goal="Record audit evidence without changing files.",
                owner_role="engineering_lead",
                owned_paths=["pkg"],
                acceptance_criteria=["audit evidence recorded"],
            ),
        )
        assemble_task_context(conn, config, task_id)
        transition_task(conn, config, task_id=task_id, new_status="ready")
        run_id = create_worker_run(conn, config, WorkerRunCreate(task_id=task_id), actor="worker")
        submit_worker_result(
            conn,
            config,
            WorkerResultCreate(
                worker_run_id=run_id,
                changed_files=[],
                acceptance_criteria_coverage=["audit evidence recorded"],
                test_status="not_run",
            ),
            actor="worker",
        )
        create_worker_review(
            conn,
            config,
            WorkerReviewCreate(worker_run_id=run_id, verdict="approve"),
            actor="engineering_lead",
        )
        decide_worker_run(
            conn,
            config,
            WorkerDecisionCreate(worker_run_id=run_id, decision="accept", actor="operator"),
        )

    assert list_code_audit_triggers(conn, project_id=project_id) == []


def test_code_audit_trigger_schema_exists_after_init(conn):
    columns = {row["name"] for row in conn.execute("PRAGMA table_info(code_audit_triggers)").fetchall()}
    assert {
        "id",
        "project_id",
        "triggering_worker_run_id",
        "status",
        "reason",
        "worker_run_ids",
        "changed_files",
        "metrics",
        "created_at",
        "updated_at",
    } <= columns


def test_code_audit_report_package_completes_pending_trigger(conn, config):
    project_id = _project_with_scanned_map(conn, config)
    _accepted_worker_run(conn, config, project_id, "pkg/first.py")
    _accepted_worker_run(conn, config, project_id, "pkg/second.py")
    third_run_id = _accepted_worker_run(conn, config, project_id, "pkg/third.py")
    trigger = list_code_audit_triggers(conn, project_id=project_id)[0]

    audit_id = create_code_audit(
        conn,
        config,
        CodeAuditCreate(
            project_id=project_id,
            trigger_id=trigger["id"],
            reviewer_role="engineering_lead",
            verdict="follow_up_recommended",
            summary="Review accumulated worker changes.",
            findings=[
                {
                    "severity": "medium",
                    "category": "single_use_abstraction",
                    "summary": "Three small modules should be reviewed together.",
                    "paths": ["pkg/first.py", "pkg/second.py", "pkg/third.py"],
                }
            ],
            recommendations=["Create a focused cleanup task before the next phase closes."],
            follow_up_proposals=[
                {
                    "title": "Review worker-created module split",
                    "owned_paths": ["pkg"],
                    "acceptance_criteria": ["module split has documented rationale"],
                }
            ],
        ),
        actor="engineering_lead",
    )

    audit = get_code_audit(conn, audit_id)
    assert audit["project_id"] == project_id
    assert audit["trigger_id"] == trigger["id"]
    assert audit["reviewer_role"] == "engineering_lead"
    assert audit["verdict"] == "follow_up_recommended"
    assert audit["changed_files_reviewed"] == ["pkg/first.py", "pkg/second.py", "pkg/third.py"]
    assert audit["worker_run_ids_reviewed"][-1] == third_run_id
    assert audit["findings"][0]["severity"] == "medium"
    assert audit["recommendations"] == ["Create a focused cleanup task before the next phase closes."]
    assert audit["follow_up_proposals"][0]["title"] == "Review worker-created module split"
    assert list_code_audits(conn, trigger_id=trigger["id"])[0]["id"] == audit_id
    assert get_code_audit_trigger(conn, trigger["id"])["status"] == "completed"
    artifact = conn.execute("SELECT * FROM artifacts WHERE id = ?", (audit["report_ref"],)).fetchone()
    assert artifact["artifact_type"] == "code_audit_report"
    payload = json.loads(read_artifact(config, artifact["content_ref"]))
    assert payload["id"] == audit_id
    assert payload["trigger_id"] == trigger["id"]
    event = next(event for event in list_events(conn, limit=20) if event["event_type"] == "code_audit.created")
    assert event["target_id"] == audit_id
    assert json.loads(event["metadata"])["report_ref"] == audit["report_ref"]


def test_code_audit_report_rejects_duplicate_trigger_report(conn, config):
    project_id = _project_with_scanned_map(conn, config)
    _accepted_worker_run(conn, config, project_id, "pkg/first.py")
    _accepted_worker_run(conn, config, project_id, "pkg/second.py")
    _accepted_worker_run(conn, config, project_id, "pkg/third.py")
    trigger_id = list_code_audit_triggers(conn, project_id=project_id)[0]["id"]
    create_code_audit(
        conn,
        config,
        CodeAuditCreate(
            project_id=project_id,
            trigger_id=trigger_id,
            reviewer_role="engineering_lead",
            verdict="no_action_needed",
        ),
    )

    with pytest.raises(ValueError, match="pending or claimed"):
        create_code_audit(
            conn,
            config,
            CodeAuditCreate(
                project_id=project_id,
                trigger_id=trigger_id,
                reviewer_role="engineering_lead",
                verdict="no_action_needed",
            ),
        )


def test_manual_code_audit_report_can_be_created_without_trigger(conn, config):
    project_id = _project_with_scanned_map(conn, config)

    audit_id = create_code_audit(
        conn,
        config,
        CodeAuditCreate(
            project_id=project_id,
            reviewer_role="engineering_lead",
            verdict="no_action_needed",
            summary="Manual phase-close audit found no immediate action.",
            changed_files_reviewed=["pkg/module.py"],
            worker_run_ids_reviewed=[],
        ),
    )

    audit = list_code_audits(conn, project_id=project_id)[0]
    assert audit["id"] == audit_id
    assert audit["trigger_id"] is None
    assert audit["verdict"] == "no_action_needed"
    assert audit["changed_files_reviewed"] == ["pkg/module.py"]


def test_code_audit_follow_up_proposals_create_draft_sprint_task_candidates(conn, config):
    project_id, plan_id = _project_with_sprint_plan_and_scanned_map(conn, config)
    audit_id = create_code_audit(
        conn,
        config,
        CodeAuditCreate(
            project_id=project_id,
            reviewer_role="engineering_lead",
            verdict="follow_up_recommended",
            findings=[{"severity": "medium", "summary": "cleanup needed"}],
            follow_up_proposals=[
                {
                    "title": "Review module split",
                    "goal": "Validate whether worker-created modules should be consolidated",
                    "owner_role": "platform",
                    "owned_paths": ["pkg"],
                    "acceptance_criteria": ["module split has a documented rationale"],
                    "test_expectations": ["pytest tests/test_code_audits.py"],
                    "required_capabilities": ["sqlite"],
                    "risk_notes": ["cleanup could widen scope"],
                }
            ],
        ),
    )

    candidate_ids = create_follow_up_task_candidates_from_code_audit(
        conn,
        config,
        audit_id=audit_id,
        sprint_plan_id=plan_id,
        actor="engineering_lead",
    )
    repeated_ids = create_follow_up_task_candidates_from_code_audit(
        conn,
        config,
        audit_id=audit_id,
        sprint_plan_id=plan_id,
        actor="engineering_lead",
    )

    assert repeated_ids == candidate_ids
    candidates = list_sprint_task_candidates(conn, sprint_plan_id=plan_id)
    assert [candidate["id"] for candidate in candidates] == candidate_ids
    candidate = candidates[0]
    assert candidate["project_id"] == project_id
    assert candidate["title"] == "Review module split"
    assert candidate["status"] == "draft"
    assert json.loads(candidate["owned_paths"]) == ["pkg"]
    assert json.loads(candidate["acceptance_criteria"]) == ["module split has a documented rationale"]
    assert json.loads(candidate["test_expectations"]) == ["pytest tests/test_code_audits.py"]
    assert json.loads(candidate["required_capabilities"]) == ["sqlite"]
    assert json.loads(candidate["risk_notes"]) == [
        "cleanup could widen scope",
        f"source:code_audit:{audit_id}",
        "proposal_index:0",
    ]
    link = conn.execute(
        "SELECT * FROM code_audit_follow_up_task_candidates WHERE code_audit_id = ?",
        (audit_id,),
    ).fetchone()
    assert link["sprint_task_candidate_id"] == candidate_ids[0]
    event = next(
        event
        for event in list_events(conn, limit=20)
        if event["event_type"] == "code_audit.follow_up_task_candidates_created"
    )
    assert json.loads(event["metadata"])["candidate_ids"] == candidate_ids


def test_code_audit_follow_up_proposal_requires_complete_candidate_shape(conn, config):
    project_id, plan_id = _project_with_sprint_plan_and_scanned_map(conn, config)
    audit_id = create_code_audit(
        conn,
        config,
        CodeAuditCreate(
            project_id=project_id,
            reviewer_role="engineering_lead",
            verdict="follow_up_recommended",
            recommendations=["proposal needs tests before conversion"],
            follow_up_proposals=[
                {
                    "title": "Incomplete proposal",
                    "goal": "Cannot become a candidate yet",
                    "owned_paths": ["pkg"],
                    "acceptance_criteria": ["shape is complete"],
                }
            ],
        ),
    )

    with pytest.raises(ValueError, match="missing required fields"):
        create_follow_up_task_candidates_from_code_audit(
            conn,
            config,
            audit_id=audit_id,
            sprint_plan_id=plan_id,
        )


def test_code_audit_report_schema_exists_after_init(conn):
    columns = {row["name"] for row in conn.execute("PRAGMA table_info(code_audits)").fetchall()}
    assert {
        "id",
        "project_id",
        "trigger_id",
        "reviewer_role",
        "verdict",
        "report_ref",
        "findings",
        "recommendations",
        "follow_up_proposals",
        "changed_files_reviewed",
        "worker_run_ids_reviewed",
        "created_at",
    } <= columns


def test_code_audit_follow_up_task_candidate_schema_exists_after_init(conn):
    columns = {
        row["name"]
        for row in conn.execute("PRAGMA table_info(code_audit_follow_up_task_candidates)").fetchall()
    }
    assert {
        "id",
        "code_audit_id",
        "sprint_task_candidate_id",
        "proposal_index",
        "created_at",
    } <= columns


def _project_with_scanned_map(conn, config) -> str:
    (config.root / "pkg").mkdir()
    (config.root / "pkg" / "module.py").write_text("def run():\n    return None\n", encoding="utf-8")
    project_id = create_project(conn, config, ProjectCreate("Code Audit", "Desc", str(config.root)))
    map_id = list_codebase_maps(conn, project_id=project_id)[0]["id"]
    scan_codebase_map(conn, config, map_id)
    return project_id


def _project_with_sprint_plan_and_scanned_map(conn, config) -> tuple[str, str]:
    (config.root / "pkg").mkdir()
    (config.root / "pkg" / "module.py").write_text("def run():\n    return None\n", encoding="utf-8")
    project_id, package_id = make_approved_package(conn, config)
    revision_id = create_architecture_package_revision(
        conn,
        config,
        ArchitecturePackageRevisionCreate(architecture_package_id=package_id),
    )
    plan_id = create_sprint_plan(conn, config, sprint_plan_create(project_id, package_id, revision_id))
    map_id = list_codebase_maps(conn, project_id=project_id)[0]["id"]
    scan_codebase_map(conn, config, map_id)
    return project_id, plan_id


def _accepted_worker_run(conn, config, project_id: str, changed_file: str) -> str:
    task_id = create_task(
        conn,
        config,
        TaskCreate(
            project_id=project_id,
            title=f"Update {changed_file}",
            goal=f"Change {changed_file}",
            owner_role="platform",
            owned_paths=["pkg"],
            acceptance_criteria=[f"{changed_file} is updated"],
        ),
    )
    assemble_task_context(conn, config, task_id)
    transition_task(conn, config, task_id=task_id, new_status="ready")
    run_id = create_worker_run(conn, config, WorkerRunCreate(task_id=task_id), actor="worker")
    submit_worker_result(
        conn,
        config,
        WorkerResultCreate(
            worker_run_id=run_id,
            changed_files=[changed_file],
            acceptance_criteria_coverage=[f"{changed_file} is updated"],
        ),
        actor="worker",
    )
    create_worker_review(
        conn,
        config,
        WorkerReviewCreate(worker_run_id=run_id, verdict="approve"),
        actor="engineering_lead",
    )
    decide_worker_run(
        conn,
        config,
        WorkerDecisionCreate(worker_run_id=run_id, decision="accept", actor="operator"),
    )
    return run_id
