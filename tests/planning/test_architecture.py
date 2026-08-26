import json

import pytest

from asec.control.approvals import list_approvals
from asec.planning.architecture import (
    approve_architecture_package,
    create_architecture_decision,
    create_architecture_package,
    get_architecture_decision,
    get_latest_architecture_package,
    get_architecture_package,
    list_architecture_decisions,
    list_architecture_packages,
    update_architecture_decision_status,
    update_architecture_package,
)
from asec.planning.architecture_reviews import create_architecture_review
from asec.monitoring.audit import list_events
from asec.control.models import ProjectCreate
from asec.planning.models import ArchitectureDecisionCreate, ArchitecturePackageCreate, ArchitecturePackageUpdate, ArchitectureReviewCreate, RequirementsUpdate
from asec.control.projects import create_project
from asec.planning.requirements import approve_requirements, update_requirements
from asec.planning.requirements_history import list_requirements_history


def make_project(conn, config):
    for relative_path in ("pkg", "src", "tests"):
        (config.root / relative_path).mkdir(parents=True, exist_ok=True)
    return create_project(conn, config, ProjectCreate("Architecture", "Phase 2", str(config.root)))


def approve_project_requirements(conn, config, project_id):
    update_requirements(
        conn,
        config,
        RequirementsUpdate(
            project_id=project_id,
            target_users=["operator"],
            core_workflows=["architecture package"],
            data_model_expectations=["architecture packages"],
            integrations=["none"],
            assumptions=["supervised"],
            acceptance_criteria=["package can be created"],
            non_functional_requirements=["auditable"],
        ),
    )
    approve_requirements(conn, config, project_id)


def package_create(project_id):
    return ArchitecturePackageCreate(
        project_id=project_id,
        summary="Local supervised architecture package",
        stack_direction="Python CLI",
        data_model_direction="SQLite plus artifacts",
        api_boundaries=["CLI commands call domain modules"],
        testing_strategy="pytest",
        security_assumptions=["local supervised execution"],
        deployment_assumptions=["no deployment in MVP"],
        observability_assumptions=["audit events"],
        integration_list=["Codex CLI adapter"],
    )


def test_architecture_package_requires_approved_requirements(conn, config):
    project_id = make_project(conn, config)
    with pytest.raises(ValueError, match="approved requirements"):
        create_architecture_package(conn, config, package_create(project_id))


def test_architecture_package_can_be_created_listed_and_shown(conn, config):
    project_id = make_project(conn, config)
    approve_project_requirements(conn, config, project_id)
    latest_history = list_requirements_history(conn, project_id)[-1]["id"]

    package_id = create_architecture_package(conn, config, package_create(project_id))

    row = get_architecture_package(conn, package_id)
    assert row["id"] == package_id
    assert row["project_id"] == project_id
    assert row["requirements_history_id"] == latest_history
    assert row["status"] == "draft"
    assert json.loads(row["api_boundaries"]) == ["CLI commands call domain modules"]
    assert json.loads(row["security_assumptions"]) == ["local supervised execution"]
    assert list_architecture_packages(conn, project_id)[0]["id"] == package_id
    assert list_architecture_packages(conn)[0]["id"] == package_id

    events = list_events(conn, limit=5)
    assert "architecture_package.created" in [event["event_type"] for event in events]


def test_latest_architecture_package_returns_newest_package(conn, config):
    project_id = make_project(conn, config)
    approve_project_requirements(conn, config, project_id)

    first_package_id = create_architecture_package(conn, config, package_create(project_id))
    second_package_id = create_architecture_package(conn, config, package_create(project_id))

    assert get_latest_architecture_package(conn, project_id)["id"] == second_package_id
    assert [row["id"] for row in list_architecture_packages(conn, project_id)][:2] == [
        second_package_id,
        first_package_id,
    ]


def test_missing_architecture_package_raises(conn):
    with pytest.raises(ValueError, match="architecture package not found"):
        get_architecture_package(conn, "missing")


def test_architecture_package_can_be_updated(conn, config):
    project_id = make_project(conn, config)
    approve_project_requirements(conn, config, project_id)
    package_id = create_architecture_package(conn, config, package_create(project_id))

    changed = update_architecture_package(
        conn,
        config,
        ArchitecturePackageUpdate(
            package_id=package_id,
            summary="Updated architecture package",
            api_boundaries=["CLI", "domain modules"],
            security_assumptions=["local supervised execution", "no raw secrets"],
        ),
    )

    assert changed is True
    row = get_architecture_package(conn, package_id)
    assert row["summary"] == "Updated architecture package"
    assert json.loads(row["api_boundaries"]) == ["CLI", "domain modules"]
    assert json.loads(row["security_assumptions"]) == ["local supervised execution", "no raw secrets"]
    events = list_events(conn, limit=5)
    update_event = next(event for event in events if event["event_type"] == "architecture_package.updated")
    assert json.loads(update_event["metadata"])["changed_fields"] == [
        "summary",
        "api_boundaries",
        "security_assumptions",
    ]


def test_architecture_package_noop_update_returns_false_and_skips_audit(conn, config):
    project_id = make_project(conn, config)
    approve_project_requirements(conn, config, project_id)
    package_id = create_architecture_package(conn, config, package_create(project_id))

    changed = update_architecture_package(
        conn,
        config,
        ArchitecturePackageUpdate(package_id=package_id, summary="Local supervised architecture package"),
    )

    assert changed is False
    assert "architecture_package.updated" not in [event["event_type"] for event in list_events(conn, limit=5)]


def test_architecture_package_update_rejects_empty_required_lists(conn, config):
    project_id = make_project(conn, config)
    approve_project_requirements(conn, config, project_id)
    package_id = create_architecture_package(conn, config, package_create(project_id))

    with pytest.raises(ValueError, match="api_boundaries"):
        update_architecture_package(
            conn,
            config,
            ArchitecturePackageUpdate(package_id=package_id, api_boundaries=[]),
        )


def decision_create(project_id):
    return ArchitectureDecisionCreate(
        project_id=project_id,
        title="Use SQLite",
        context="Local supervised control plane",
        decision="Use SQLite for structured state",
        consequences="Simple local persistence and lightweight migrations",
        alternatives_considered=["JSON files", "Postgres"],
        owner="architect",
    )


def review_create(package_id):
    return ArchitectureReviewCreate(
        architecture_package_id=package_id,
        reviewer_role="engineering_lead",
        verdict="request_changes",
        findings=["Clarify operational risks"],
        required_changes=["Document rollback expectations"],
    )


def test_architecture_package_approval_requires_adr(conn, config):
    project_id = make_project(conn, config)
    approve_project_requirements(conn, config, project_id)
    package_id = create_architecture_package(conn, config, package_create(project_id))
    create_architecture_review(conn, config, review_create(package_id))

    with pytest.raises(ValueError, match="requires at least one proposed or approved ADR"):
        approve_architecture_package(conn, config, package_id)


def test_architecture_package_approval_requires_engineering_lead_review(conn, config):
    project_id = make_project(conn, config)
    approve_project_requirements(conn, config, project_id)
    package_id = create_architecture_package(conn, config, package_create(project_id))
    create_architecture_decision(conn, config, decision_create(project_id))

    with pytest.raises(ValueError, match="requires engineering-lead review"):
        approve_architecture_package(conn, config, package_id)


def test_architecture_package_can_be_approved_after_guard_inputs(conn, config):
    project_id = make_project(conn, config)
    approve_project_requirements(conn, config, project_id)
    package_id = create_architecture_package(conn, config, package_create(project_id))
    create_architecture_decision(conn, config, decision_create(project_id))
    create_architecture_review(conn, config, review_create(package_id))

    changed = approve_architecture_package(conn, config, package_id, actor="lead", reason="ready for sprint planning")

    row = get_architecture_package(conn, package_id)
    assert changed is True
    assert row["status"] == "approved"
    assert row["approved_by"] == "lead"
    assert row["approved_at"] is not None
    event = next(event for event in list_events(conn, limit=5) if event["event_type"] == "architecture_package.approved")
    assert json.loads(event["metadata"]) == {"project_id": project_id, "from": "draft", "to": "approved"}
    approvals = list_approvals(conn, target_type="architecture_package", target_id=package_id)
    assert len(approvals) == 1
    assert approvals[0]["project_id"] == project_id
    assert approvals[0]["decision"] == "approved"
    assert approvals[0]["actor"] == "lead"
    assert approvals[0]["reason"] == "ready for sprint planning"
    assert json.loads(approvals[0]["metadata"]) == {
        "new_status": "approved",
        "previous_status": "draft",
        "requirements_history_id": row["requirements_history_id"],
    }


def test_architecture_package_reapproval_is_noop(conn, config):
    project_id = make_project(conn, config)
    approve_project_requirements(conn, config, project_id)
    package_id = create_architecture_package(conn, config, package_create(project_id))
    create_architecture_decision(conn, config, decision_create(project_id))
    create_architecture_review(conn, config, review_create(package_id))
    approve_architecture_package(conn, config, package_id)

    changed = approve_architecture_package(conn, config, package_id)

    assert changed is False
    approvals = list_approvals(conn, target_type="architecture_package", target_id=package_id)
    assert len(approvals) == 1


def test_approved_architecture_package_is_invalidated_when_requirements_change(conn, config):
    project_id = make_project(conn, config)
    approve_project_requirements(conn, config, project_id)
    package_id = create_architecture_package(conn, config, package_create(project_id))
    create_architecture_decision(conn, config, decision_create(project_id))
    create_architecture_review(conn, config, review_create(package_id))
    approve_architecture_package(conn, config, package_id, actor="lead")

    update_requirements(conn, config, RequirementsUpdate(project_id=project_id, open_questions=["new constraint"]))

    row = get_architecture_package(conn, package_id)
    assert row["status"] == "changes_requested"
    assert row["approved_by"] is None
    assert row["approved_at"] is None
    event = next(
        event for event in list_events(conn, limit=10)
        if event["event_type"] == "architecture_package.invalidated"
    )
    assert json.loads(event["metadata"]) == {
        "project_id": project_id,
        "from": "approved",
        "to": "changes_requested",
        "reason": "approved requirements changed",
    }


def test_draft_architecture_package_is_not_invalidated_when_requirements_change(conn, config):
    project_id = make_project(conn, config)
    approve_project_requirements(conn, config, project_id)
    package_id = create_architecture_package(conn, config, package_create(project_id))

    update_requirements(conn, config, RequirementsUpdate(project_id=project_id, open_questions=["new constraint"]))

    assert get_architecture_package(conn, package_id)["status"] == "draft"
    assert "architecture_package.invalidated" not in [event["event_type"] for event in list_events(conn, limit=10)]


def test_architecture_decision_can_be_created_listed_and_shown(conn, config):
    project_id = make_project(conn, config)
    decision_id = create_architecture_decision(conn, config, decision_create(project_id))

    row = get_architecture_decision(conn, decision_id)
    assert row["id"] == decision_id
    assert row["project_id"] == project_id
    assert row["status"] == "proposed"
    assert json.loads(row["alternatives_considered"]) == ["JSON files", "Postgres"]
    assert list_architecture_decisions(conn, project_id)[0]["id"] == decision_id
    assert list_architecture_decisions(conn)[0]["id"] == decision_id
    events = list_events(conn, limit=5)
    assert "architecture_decision.created" in [event["event_type"] for event in events]


def test_architecture_decision_status_can_be_updated(conn, config):
    project_id = make_project(conn, config)
    decision_id = create_architecture_decision(conn, config, decision_create(project_id))

    changed = update_architecture_decision_status(conn, config, decision_id, "approved")

    assert changed is True
    assert get_architecture_decision(conn, decision_id)["status"] == "approved"
    event = next(event for event in list_events(conn, limit=5) if event["event_type"] == "architecture_decision.status_updated")
    assert json.loads(event["metadata"]) == {"from": "proposed", "to": "approved"}


def test_architecture_decision_status_noop_skips_audit(conn, config):
    project_id = make_project(conn, config)
    decision_id = create_architecture_decision(conn, config, decision_create(project_id))

    changed = update_architecture_decision_status(conn, config, decision_id, "proposed")

    assert changed is False
    assert "architecture_decision.status_updated" not in [event["event_type"] for event in list_events(conn, limit=5)]


def test_architecture_decision_rejects_invalid_status_and_missing_project(conn, config):
    project_id = make_project(conn, config)
    with pytest.raises(ValueError, match="invalid architecture decision status"):
        create_architecture_decision(conn, config, ArchitectureDecisionCreate(
            project_id=project_id,
            title="Use SQLite",
            context="Local supervised control plane",
            decision="Use SQLite for structured state",
            consequences="Simple local persistence",
            alternatives_considered=["JSON files"],
            status="unknown",
        ))
    with pytest.raises(ValueError, match="project not found"):
        create_architecture_decision(conn, config, decision_create("missing"))
    with pytest.raises(ValueError, match="architecture decision not found"):
        get_architecture_decision(conn, "missing")
