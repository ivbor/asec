import pytest

from asec.planning.architecture import approve_architecture_package, create_architecture_decision, create_architecture_package
from asec.planning.architecture_reviews import create_architecture_review
from asec.planning.models import ArchitectureReviewCreate, RequirementsUpdate
from asec.planning.requirements import update_requirements
from asec.planning.sprint_planning import require_sprint_planning_ready
from tests.planning.test_architecture import approve_project_requirements, decision_create, make_project, package_create


def make_approved_package(conn, config):
    project_id = make_project(conn, config)
    approve_project_requirements(conn, config, project_id)
    package_id = create_architecture_package(conn, config, package_create(project_id))
    create_architecture_decision(conn, config, decision_create(project_id))
    create_architecture_review(
        conn,
        config,
        ArchitectureReviewCreate(
            architecture_package_id=package_id,
            reviewer_role="engineering_lead",
            verdict="approve",
        ),
    )
    approve_architecture_package(conn, config, package_id, actor="lead")
    return project_id, package_id


def test_sprint_planning_requires_approved_architecture_with_human_approval(conn, config):
    project_id, package_id = make_approved_package(conn, config)

    package = require_sprint_planning_ready(conn, package_id)

    assert package["id"] == package_id
    assert package["project_id"] == project_id


def test_sprint_planning_rejects_unapproved_architecture(conn, config):
    project_id = make_project(conn, config)
    approve_project_requirements(conn, config, project_id)
    package_id = create_architecture_package(conn, config, package_create(project_id))

    with pytest.raises(ValueError, match="approved architecture package"):
        require_sprint_planning_ready(conn, package_id)


def test_sprint_planning_rejects_stale_architecture_after_requirements_change(conn, config):
    project_id, package_id = make_approved_package(conn, config)

    update_requirements(conn, config, RequirementsUpdate(project_id=project_id, open_questions=["new constraint"]))

    with pytest.raises(ValueError, match="approved architecture package"):
        require_sprint_planning_ready(conn, package_id)


def test_sprint_planning_rejects_missing_human_architecture_approval(conn, config):
    project_id, package_id = make_approved_package(conn, config)
    conn.execute("DELETE FROM approvals WHERE target_type = 'architecture_package' AND target_id = ?", (package_id,))

    with pytest.raises(ValueError, match="human architecture approval"):
        require_sprint_planning_ready(conn, package_id)
