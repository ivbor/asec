from asec.control.approvals import list_approvals
from asec.planning.architecture import create_architecture_decision, create_architecture_package, get_architecture_package
from asec.planning.architecture_approval_flow import approve_architecture_for_sprint_planning
from asec.planning.architecture_reviews import create_architecture_review
from asec.planning.architecture_versions import list_architecture_package_revisions
from tests.planning.test_architecture import approve_project_requirements, decision_create, make_project, package_create, review_create
from tests.planning.test_architecture_versions import make_approved_package


def test_architecture_approval_flow_approves_package_and_creates_revision(conn, config):
    project_id = make_project(conn, config)
    approve_project_requirements(conn, config, project_id)
    package_id = create_architecture_package(conn, config, package_create(project_id))
    create_architecture_decision(conn, config, decision_create(project_id))
    create_architecture_review(conn, config, review_create(package_id))

    result = approve_architecture_for_sprint_planning(
        conn,
        config,
        package_id,
        actor="operator",
        reason="Architecture evidence is acceptable.",
    )

    revisions = list_architecture_package_revisions(conn, architecture_package_id=package_id)
    assert result.package_id == package_id
    assert result.revision_id == revisions[0]["id"]
    assert result.approval_changed is True
    assert result.revision_created is True
    assert get_architecture_package(conn, package_id)["status"] == "approved"
    approvals = list_approvals(conn, target_type="architecture_package", target_id=package_id)
    assert len(approvals) == 1


def test_architecture_approval_flow_reuses_existing_revision(conn, config):
    _, package_id = make_approved_package(conn, config)
    first = approve_architecture_for_sprint_planning(conn, config, package_id)

    second = approve_architecture_for_sprint_planning(conn, config, package_id)

    assert second.revision_id == first.revision_id
    assert second.approval_changed is False
    assert second.revision_created is False
    assert len(list_architecture_package_revisions(conn, architecture_package_id=package_id)) == 1
