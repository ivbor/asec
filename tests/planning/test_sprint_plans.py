import json

import pytest

from asec.planning.architecture_versions import create_architecture_package_revision
from asec.monitoring.audit import list_events
from asec.control.capabilities import upsert_capability
from asec.control.capability_reports import create_capability_check_report
from asec.control.approvals import list_approvals
from asec.control.models import CapabilityCheckReportCreate
from asec.planning.models import ArchitecturePackageRevisionCreate, RequirementsUpdate, SprintPlanCreate, SprintTaskCandidateCreate
from asec.planning.requirements import update_requirements
from asec.planning.sprint_plans import (
    approve_sprint_plan,
    create_sprint_plan,
    get_sprint_plan,
    list_sprint_plans,
    validate_sprint_approval_readiness,
)
from asec.planning.sprint_tasks import create_sprint_task_candidate
from tests.planning.test_architecture import approve_project_requirements, make_project
from tests.planning.test_architecture_versions import make_approved_package, make_approved_package_for_project


def sprint_plan_create(project_id: str, package_id: str, revision_id: str, *, number: int = 1) -> SprintPlanCreate:
    return SprintPlanCreate(
        project_id=project_id,
        architecture_package_id=package_id,
        architecture_revision_id=revision_id,
        number=number,
        goal="Build the first supervised sprint",
        capacity_budget="one platform task",
        token_budget=1000,
    )


def sprint_task_candidate_create(sprint_plan_id: str, project_id: str, **overrides) -> SprintTaskCandidateCreate:
    data = {
        "sprint_plan_id": sprint_plan_id,
        "project_id": project_id,
        "title": "Add sprint task persistence",
        "goal": "Store task candidates with ownership and verification criteria",
        "owner_role": "platform",
        "owned_paths": ["asec/sprint_tasks.py"],
        "acceptance_criteria": ["candidate can be persisted and listed"],
        "test_expectations": ["pytest tests/test_sprint_tasks.py"],
        "dependencies": [],
        "required_capabilities": ["sqlite"],
        "risk_notes": ["plan task id list can drift"],
    }
    data.update(overrides)
    return SprintTaskCandidateCreate(**data)


def test_sprint_plan_can_be_created_from_matching_architecture_revision(conn, config):
    project_id, package_id = make_approved_package(conn, config)
    revision_id = create_architecture_package_revision(
        conn,
        config,
        ArchitecturePackageRevisionCreate(architecture_package_id=package_id),
    )

    plan_id = create_sprint_plan(
        conn,
        config,
        sprint_plan_create(project_id, package_id, revision_id),
        actor="planner",
    )

    row = get_sprint_plan(conn, plan_id)
    assert row["project_id"] == project_id
    assert row["architecture_package_id"] == package_id
    assert row["architecture_revision_id"] == revision_id
    assert row["number"] == 1
    assert row["status"] == "draft"
    assert json.loads(row["task_candidate_ids"]) == []
    assert list_sprint_plans(conn, project_id=project_id)[0]["id"] == plan_id
    assert list_sprint_plans(conn, architecture_package_id=package_id)[0]["id"] == plan_id
    event = next(event for event in list_events(conn, limit=5) if event["event_type"] == "sprint_plan.created")
    assert json.loads(event["metadata"])["architecture_revision_id"] == revision_id


def test_sprint_plan_rejects_missing_architecture_revision(conn, config):
    project_id, package_id = make_approved_package(conn, config)

    with pytest.raises(ValueError, match="architecture package revision not found"):
        create_sprint_plan(
            conn,
            config,
            sprint_plan_create(project_id, package_id, "missing"),
        )


def test_sprint_plan_rejects_revision_from_different_package(conn, config):
    project_id, package_id = make_approved_package(conn, config)
    other_package_id = make_approved_package_for_project(conn, config, project_id)
    other_revision_id = create_architecture_package_revision(
        conn,
        config,
        ArchitecturePackageRevisionCreate(architecture_package_id=other_package_id),
    )

    with pytest.raises(ValueError, match="revision must match architecture package"):
        create_sprint_plan(
            conn,
            config,
            sprint_plan_create(project_id, package_id, other_revision_id),
        )


def test_sprint_plan_rejects_project_mismatch(conn, config):
    project_id, package_id = make_approved_package(conn, config)
    revision_id = create_architecture_package_revision(
        conn,
        config,
        ArchitecturePackageRevisionCreate(architecture_package_id=package_id),
    )
    other_project_id = make_project(conn, config)
    approve_project_requirements(conn, config, other_project_id)

    with pytest.raises(ValueError, match="project must match"):
        create_sprint_plan(
            conn,
            config,
            sprint_plan_create(other_project_id, package_id, revision_id),
        )


def test_sprint_plan_rejects_stale_architecture_after_requirements_change(conn, config):
    project_id, package_id = make_approved_package(conn, config)
    revision_id = create_architecture_package_revision(
        conn,
        config,
        ArchitecturePackageRevisionCreate(architecture_package_id=package_id),
    )
    update_requirements(
        conn,
        config,
        RequirementsUpdate(project_id=project_id, open_questions=["new sprint constraint"]),
    )

    with pytest.raises(ValueError, match="approved architecture package"):
        create_sprint_plan(
            conn,
            config,
            sprint_plan_create(project_id, package_id, revision_id),
        )


def test_sprint_approval_readiness_passes_with_complete_tasks_and_ready_capability_report(conn, config):
    project_id, package_id = make_approved_package(conn, config)
    revision_id = create_architecture_package_revision(
        conn,
        config,
        ArchitecturePackageRevisionCreate(architecture_package_id=package_id),
    )
    plan_id = create_sprint_plan(conn, config, sprint_plan_create(project_id, package_id, revision_id))
    candidate_id = create_sprint_task_candidate(
        conn,
        config,
        sprint_task_candidate_create(plan_id, project_id),
    )
    upsert_capability(
        conn,
        project_id=project_id,
        name="sqlite",
        kind="database",
        status="available",
    )
    report_id = create_capability_check_report(
        conn,
        config,
        CapabilityCheckReportCreate(sprint_plan_id=plan_id),
    )

    readiness = validate_sprint_approval_readiness(conn, plan_id)

    assert readiness == {
        "sprint_plan_id": plan_id,
        "project_id": project_id,
        "task_candidate_ids": [candidate_id],
        "capability_report_id": report_id,
        "capability_report_ready": True,
        "candidate_consolidation_checks": [],
        "warnings": [],
    }


def test_sprint_approval_readiness_requires_task_candidates(conn, config):
    project_id, package_id = make_approved_package(conn, config)
    revision_id = create_architecture_package_revision(
        conn,
        config,
        ArchitecturePackageRevisionCreate(architecture_package_id=package_id),
    )
    plan_id = create_sprint_plan(conn, config, sprint_plan_create(project_id, package_id, revision_id))

    with pytest.raises(ValueError, match="at least one task candidate"):
        validate_sprint_approval_readiness(conn, plan_id)


def test_sprint_approval_readiness_requires_complete_persisted_task_candidates(conn, config):
    project_id, package_id = make_approved_package(conn, config)
    revision_id = create_architecture_package_revision(
        conn,
        config,
        ArchitecturePackageRevisionCreate(architecture_package_id=package_id),
    )
    plan_id = create_sprint_plan(conn, config, sprint_plan_create(project_id, package_id, revision_id))
    candidate_id = create_sprint_task_candidate(
        conn,
        config,
        sprint_task_candidate_create(plan_id, project_id),
    )
    conn.execute("UPDATE sprint_task_candidates SET acceptance_criteria = '[]' WHERE id = ?", (candidate_id,))

    with pytest.raises(ValueError, match=candidate_id):
        validate_sprint_approval_readiness(conn, plan_id)


def test_sprint_approval_readiness_requires_capability_report(conn, config):
    project_id, package_id = make_approved_package(conn, config)
    revision_id = create_architecture_package_revision(
        conn,
        config,
        ArchitecturePackageRevisionCreate(architecture_package_id=package_id),
    )
    plan_id = create_sprint_plan(conn, config, sprint_plan_create(project_id, package_id, revision_id))
    create_sprint_task_candidate(
        conn,
        config,
        sprint_task_candidate_create(plan_id, project_id),
    )

    with pytest.raises(ValueError, match="capability readiness report"):
        validate_sprint_approval_readiness(conn, plan_id)


def test_sprint_approval_readiness_warns_on_capability_gap_without_blocking_approval(conn, config):
    project_id, package_id = make_approved_package(conn, config)
    revision_id = create_architecture_package_revision(
        conn,
        config,
        ArchitecturePackageRevisionCreate(architecture_package_id=package_id),
    )
    plan_id = create_sprint_plan(conn, config, sprint_plan_create(project_id, package_id, revision_id))
    candidate_id = create_sprint_task_candidate(
        conn,
        config,
        sprint_task_candidate_create(plan_id, project_id),
    )
    report_id = create_capability_check_report(
        conn,
        config,
        CapabilityCheckReportCreate(sprint_plan_id=plan_id),
    )

    readiness = validate_sprint_approval_readiness(conn, plan_id)

    assert readiness["task_candidate_ids"] == [candidate_id]
    assert readiness["capability_report_id"] == report_id
    assert readiness["capability_report_ready"] is False
    assert readiness["warnings"] == [
        {
            "type": "missing_capabilities",
            "message": "capability gaps require explicit waiver before task execution",
            "capabilities": ["sqlite"],
        }
    ]


def test_sprint_approval_readiness_warns_that_waivers_require_implementation_or_alternatives(conn, config):
    project_id, package_id = make_approved_package(conn, config)
    revision_id = create_architecture_package_revision(
        conn,
        config,
        ArchitecturePackageRevisionCreate(architecture_package_id=package_id),
    )
    plan_id = create_sprint_plan(conn, config, sprint_plan_create(project_id, package_id, revision_id))
    create_sprint_task_candidate(
        conn,
        config,
        sprint_task_candidate_create(plan_id, project_id),
    )
    create_capability_check_report(
        conn,
        config,
        CapabilityCheckReportCreate(sprint_plan_id=plan_id, waived_capabilities=["sqlite"]),
    )

    readiness = validate_sprint_approval_readiness(conn, plan_id)

    assert readiness["capability_report_ready"] is True
    assert readiness["warnings"] == [
        {
            "type": "waived_capabilities",
            "message": "waived capabilities must drive implementation work or alternative analysis",
            "capabilities": ["sqlite"],
        }
    ]


def test_sprint_approval_readiness_warns_on_unresolved_candidate_dependencies(conn, config):
    project_id, package_id = make_approved_package(conn, config)
    revision_id = create_architecture_package_revision(
        conn,
        config,
        ArchitecturePackageRevisionCreate(architecture_package_id=package_id),
    )
    plan_id = create_sprint_plan(conn, config, sprint_plan_create(project_id, package_id, revision_id))
    candidate_id = create_sprint_task_candidate(
        conn,
        config,
        sprint_task_candidate_create(plan_id, project_id, dependencies=["Mounted /target_repo availability"]),
    )
    upsert_capability(conn, project_id=project_id, name="sqlite", kind="database", status="available")
    create_capability_check_report(conn, config, CapabilityCheckReportCreate(sprint_plan_id=plan_id))

    readiness = validate_sprint_approval_readiness(conn, plan_id)

    assert readiness["warnings"] == [
        {
            "type": "unresolved_candidate_dependencies",
            "message": "candidate dependencies not matching earlier task titles are treated as risk notes, not executable blockers",
            "candidate_id": candidate_id,
            "dependencies": ["Mounted /target_repo availability"],
        }
    ]


def test_sprint_approval_readiness_reports_candidate_consolidation_checks(conn, config):
    project_id, package_id = make_approved_package(conn, config)
    revision_id = create_architecture_package_revision(
        conn,
        config,
        ArchitecturePackageRevisionCreate(architecture_package_id=package_id),
    )
    plan_id = create_sprint_plan(conn, config, sprint_plan_create(project_id, package_id, revision_id))
    first_id = create_sprint_task_candidate(
        conn,
        config,
        SprintTaskCandidateCreate(
            sprint_plan_id=plan_id,
            project_id=project_id,
            title="Refactor worker validation",
            goal="Improve worker validation maintainability",
            owner_role="platform",
            owned_paths=["asec/workers.py"],
            acceptance_criteria=["worker validation remains correct"],
            test_expectations=["pytest tests/test_workers.py"],
            required_capabilities=["sqlite"],
        ),
    )
    second_id = create_sprint_task_candidate(
        conn,
        config,
        SprintTaskCandidateCreate(
            sprint_plan_id=plan_id,
            project_id=project_id,
            title="Refine worker validation errors",
            goal="Improve worker validation diagnostics",
            owner_role="platform",
            owned_paths=["asec/worker_blockers.py"],
            acceptance_criteria=["worker validation reports blocker errors correctly"],
            test_expectations=["pytest tests/test_workers.py"],
            required_capabilities=["sqlite"],
        ),
    )
    upsert_capability(conn, project_id=project_id, name="sqlite", kind="database", status="available")
    create_capability_check_report(conn, config, CapabilityCheckReportCreate(sprint_plan_id=plan_id))

    readiness = validate_sprint_approval_readiness(conn, plan_id)

    assert readiness["candidate_consolidation_checks"] == [
        {
            "candidate_ids": [first_id, second_id],
            "decision": "group",
            "reasons": [
                "groupable candidates need consolidation or explicit split rationale",
                "same owner role",
                "owned paths overlap or share a parent",
                "required capabilities match",
                "test expectations match",
                "acceptance criteria describe one coherent outcome",
            ],
            "recommended_action": "consolidate_or_add_split_rationale",
        }
    ]


def test_sprint_approval_readiness_omits_consolidation_checks_for_unrelated_candidates(conn, config):
    project_id, package_id = make_approved_package(conn, config)
    revision_id = create_architecture_package_revision(
        conn,
        config,
        ArchitecturePackageRevisionCreate(architecture_package_id=package_id),
    )
    plan_id = create_sprint_plan(conn, config, sprint_plan_create(project_id, package_id, revision_id))
    create_sprint_task_candidate(
        conn,
        config,
        SprintTaskCandidateCreate(
            sprint_plan_id=plan_id,
            project_id=project_id,
            title="Refactor worker validation",
            goal="Improve worker validation maintainability",
            owner_role="platform",
            owned_paths=["asec/workers.py"],
            acceptance_criteria=["worker validation remains correct"],
            test_expectations=["pytest tests/test_workers.py"],
            required_capabilities=["sqlite"],
        ),
    )
    create_sprint_task_candidate(
        conn,
        config,
        SprintTaskCandidateCreate(
            sprint_plan_id=plan_id,
            project_id=project_id,
            title="Add CLI database status",
            goal="Expose database status to operators",
            owner_role="cli",
            owned_paths=["asec/cli.py"],
            acceptance_criteria=["database status command reports active backend"],
            test_expectations=["pytest tests/interfaces/test_sprint_cli.py"],
            required_capabilities=["sqlite"],
        ),
    )
    upsert_capability(conn, project_id=project_id, name="sqlite", kind="database", status="available")
    create_capability_check_report(conn, config, CapabilityCheckReportCreate(sprint_plan_id=plan_id))

    readiness = validate_sprint_approval_readiness(conn, plan_id)

    assert readiness["candidate_consolidation_checks"] == []


def test_sprint_plan_can_be_approved_with_readiness_context(conn, config):
    project_id, package_id = make_approved_package(conn, config)
    revision_id = create_architecture_package_revision(
        conn,
        config,
        ArchitecturePackageRevisionCreate(architecture_package_id=package_id),
    )
    plan_id = create_sprint_plan(conn, config, sprint_plan_create(project_id, package_id, revision_id))
    candidate_id = create_sprint_task_candidate(
        conn,
        config,
        sprint_task_candidate_create(plan_id, project_id),
    )
    upsert_capability(
        conn,
        project_id=project_id,
        name="sqlite",
        kind="database",
        status="available",
    )
    report_id = create_capability_check_report(
        conn,
        config,
        CapabilityCheckReportCreate(sprint_plan_id=plan_id),
    )

    changed = approve_sprint_plan(conn, config, plan_id, actor="lead", reason="ready for implementation")

    row = get_sprint_plan(conn, plan_id)
    assert changed is True
    assert row["status"] == "approved"
    assert row["approved_by"] == "lead"
    assert row["approved_at"] is not None
    approvals = list_approvals(conn, target_type="sprint_plan", target_id=plan_id)
    assert len(approvals) == 1
    assert approvals[0]["decision"] == "approved"
    assert approvals[0]["actor"] == "lead"
    metadata = json.loads(approvals[0]["metadata"])
    assert metadata["previous_status"] == "draft"
    assert metadata["new_status"] == "approved"
    assert metadata["task_candidate_ids"] == [candidate_id]
    assert metadata["capability_report_id"] == report_id
    assert metadata["capability_report_ready"] is True
    assert metadata["warnings"] == []
    event = next(event for event in list_events(conn, limit=10) if event["event_type"] == "sprint_plan.approved")
    assert json.loads(event["metadata"])["capability_report_id"] == report_id


def test_sprint_plan_approval_is_idempotent(conn, config):
    project_id, package_id = make_approved_package(conn, config)
    revision_id = create_architecture_package_revision(
        conn,
        config,
        ArchitecturePackageRevisionCreate(architecture_package_id=package_id),
    )
    plan_id = create_sprint_plan(conn, config, sprint_plan_create(project_id, package_id, revision_id))
    create_sprint_task_candidate(
        conn,
        config,
        sprint_task_candidate_create(plan_id, project_id),
    )
    upsert_capability(
        conn,
        project_id=project_id,
        name="sqlite",
        kind="database",
        status="available",
    )
    create_capability_check_report(
        conn,
        config,
        CapabilityCheckReportCreate(sprint_plan_id=plan_id),
    )

    assert approve_sprint_plan(conn, config, plan_id, actor="lead") is True
    assert approve_sprint_plan(conn, config, plan_id, actor="lead") is False

    approvals = list_approvals(conn, target_type="sprint_plan", target_id=plan_id)
    assert len(approvals) == 1


def test_sprint_plan_approval_requires_readiness_before_mutation(conn, config):
    project_id, package_id = make_approved_package(conn, config)
    revision_id = create_architecture_package_revision(
        conn,
        config,
        ArchitecturePackageRevisionCreate(architecture_package_id=package_id),
    )
    plan_id = create_sprint_plan(conn, config, sprint_plan_create(project_id, package_id, revision_id))

    with pytest.raises(ValueError, match="at least one task candidate"):
        approve_sprint_plan(conn, config, plan_id, actor="lead")

    row = get_sprint_plan(conn, plan_id)
    assert row["status"] == "draft"
    assert row["approved_by"] is None
    assert list_approvals(conn, target_type="sprint_plan", target_id=plan_id) == []


def test_sprint_plan_approval_records_capability_gap_warnings(conn, config):
    project_id, package_id = make_approved_package(conn, config)
    revision_id = create_architecture_package_revision(
        conn,
        config,
        ArchitecturePackageRevisionCreate(architecture_package_id=package_id),
    )
    plan_id = create_sprint_plan(conn, config, sprint_plan_create(project_id, package_id, revision_id))
    create_sprint_task_candidate(
        conn,
        config,
        sprint_task_candidate_create(plan_id, project_id),
    )
    create_capability_check_report(
        conn,
        config,
        CapabilityCheckReportCreate(sprint_plan_id=plan_id),
    )

    approve_sprint_plan(conn, config, plan_id, actor="lead")

    approvals = list_approvals(conn, target_type="sprint_plan", target_id=plan_id)
    metadata = json.loads(approvals[0]["metadata"])
    assert metadata["capability_report_ready"] is False
    assert metadata["warnings"] == [
        {
            "type": "missing_capabilities",
            "message": "capability gaps require explicit waiver before task execution",
            "capabilities": ["sqlite"],
        }
    ]
