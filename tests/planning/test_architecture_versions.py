import json

import pytest

from asec.control.approvals import list_approvals
from asec.planning.architecture import approve_architecture_package, create_architecture_decision, create_architecture_package
from asec.planning.architecture_reviews import create_architecture_review
from asec.planning.architecture_versions import (
    create_architecture_package_revision,
    get_architecture_package_revision,
    list_architecture_package_revisions,
)
from asec.monitoring.audit import list_events
from asec.planning.models import ArchitecturePackageRevisionCreate, ArchitectureReviewCreate
from tests.planning.test_architecture import approve_project_requirements, decision_create, make_project, package_create


def make_approved_package(conn, config):
    project_id = make_project(conn, config)
    approve_project_requirements(conn, config, project_id)
    return project_id, make_approved_package_for_project(conn, config, project_id)


def make_approved_package_for_project(conn, config, project_id):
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
    return package_id


def test_architecture_package_revision_table_exists(conn):
    row = conn.execute(
        "SELECT name FROM sqlite_master WHERE type = 'table' AND name = ?",
        ("architecture_package_revisions",),
    ).fetchone()

    assert row["name"] == "architecture_package_revisions"


def test_architecture_package_revision_model_requires_package_id():
    revision = ArchitecturePackageRevisionCreate(architecture_package_id="package-1")
    assert revision.validate() is revision
    with pytest.raises(ValueError, match="architecture_package_id"):
        ArchitecturePackageRevisionCreate(architecture_package_id="").validate()


def test_architecture_package_revision_can_be_created_from_approved_package(conn, config):
    project_id, package_id = make_approved_package(conn, config)
    approval_id = list_approvals(conn, target_type="architecture_package", target_id=package_id)[0]["id"]

    revision_id = create_architecture_package_revision(
        conn,
        config,
        ArchitecturePackageRevisionCreate(architecture_package_id=package_id),
        actor="lead",
    )

    row = get_architecture_package_revision(conn, revision_id)
    assert row["architecture_package_id"] == package_id
    assert row["project_id"] == project_id
    assert row["version"] == 1
    assert row["approval_id"] == approval_id
    assert row["requirements_history_id"] is not None
    assert list_architecture_package_revisions(conn, project_id=project_id)[0]["id"] == revision_id
    event = next(
        event for event in list_events(conn, limit=5)
        if event["event_type"] == "architecture_package_revision.created"
    )
    assert json.loads(event["metadata"])["version"] == 1


def test_architecture_package_revisions_increment_per_project(conn, config):
    project_id, first_package_id = make_approved_package(conn, config)
    second_package_id = make_approved_package_for_project(conn, config, project_id)

    first_revision_id = create_architecture_package_revision(
        conn,
        config,
        ArchitecturePackageRevisionCreate(architecture_package_id=first_package_id),
    )
    second_revision_id = create_architecture_package_revision(
        conn,
        config,
        ArchitecturePackageRevisionCreate(
            architecture_package_id=second_package_id,
            supersedes_package_id=first_package_id,
        ),
    )

    assert get_architecture_package_revision(conn, first_revision_id)["version"] == 1
    second = get_architecture_package_revision(conn, second_revision_id)
    assert second["version"] == 2
    assert second["supersedes_package_id"] == first_package_id
    assert [row["version"] for row in list_architecture_package_revisions(conn, project_id=project_id)] == [1, 2]


def test_architecture_package_revision_requires_approved_package_and_approval(conn, config):
    project_id = make_project(conn, config)
    approve_project_requirements(conn, config, project_id)
    package_id = create_architecture_package(conn, config, package_create(project_id))

    with pytest.raises(ValueError, match="approved architecture package"):
        create_architecture_package_revision(
            conn,
            config,
            ArchitecturePackageRevisionCreate(architecture_package_id=package_id),
        )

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
    approve_architecture_package(conn, config, package_id)
    conn.execute("DELETE FROM approvals WHERE target_type = 'architecture_package' AND target_id = ?", (package_id,))

    with pytest.raises(ValueError, match="human architecture approval"):
        create_architecture_package_revision(
            conn,
            config,
            ArchitecturePackageRevisionCreate(architecture_package_id=package_id),
        )


def test_architecture_package_revision_requires_same_project_supersession(conn, config):
    _, first_package_id = make_approved_package(conn, config)
    _, second_package_id = make_approved_package(conn, config)

    with pytest.raises(ValueError, match="same project"):
        create_architecture_package_revision(
            conn,
            config,
            ArchitecturePackageRevisionCreate(
                architecture_package_id=first_package_id,
                supersedes_package_id=second_package_id,
            ),
        )
