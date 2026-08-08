import json

import pytest

from asec.planning.architecture import create_architecture_package
from asec.planning.architecture_reviews import create_architecture_review, list_architecture_reviews
from asec.monitoring.audit import list_events
from asec.planning.models import ArchitectureReviewCreate
from tests.planning.test_architecture import approve_project_requirements, make_project, package_create


def make_package(conn, config):
    project_id = make_project(conn, config)
    approve_project_requirements(conn, config, project_id)
    return create_architecture_package(conn, config, package_create(project_id))


def test_architecture_review_can_be_created_and_listed(conn, config):
    package_id = make_package(conn, config)
    review_id = create_architecture_review(
        conn,
        config,
        ArchitectureReviewCreate(
            architecture_package_id=package_id,
            reviewer_role="engineering_lead",
            verdict="request_changes",
            findings=["Testing strategy is too vague"],
            required_changes=["Add integration test expectations"],
            risks=["Weak verification"],
        ),
    )

    rows = list_architecture_reviews(conn, package_id)
    assert len(rows) == 1
    assert rows[0]["id"] == review_id
    assert rows[0]["reviewer_role"] == "engineering_lead"
    assert rows[0]["verdict"] == "request_changes"
    assert json.loads(rows[0]["findings"]) == ["Testing strategy is too vague"]
    assert json.loads(rows[0]["required_changes"]) == ["Add integration test expectations"]
    assert json.loads(rows[0]["risks"]) == ["Weak verification"]
    events = list_events(conn, limit=5)
    assert "architecture_review.created" in [event["event_type"] for event in events]


def test_architecture_review_rejects_invalid_verdict(conn, config):
    package_id = make_package(conn, config)
    with pytest.raises(ValueError, match="invalid architecture review verdict"):
        create_architecture_review(
            conn,
            config,
            ArchitectureReviewCreate(
                architecture_package_id=package_id,
                reviewer_role="engineering_lead",
                verdict="maybe",
            ),
        )


def test_architecture_review_requires_existing_package(conn, config):
    with pytest.raises(ValueError, match="architecture package not found"):
        create_architecture_review(
            conn,
            config,
            ArchitectureReviewCreate(
                architecture_package_id="missing",
                reviewer_role="engineering_lead",
                verdict="approve",
            ),
        )
    with pytest.raises(ValueError, match="architecture package not found"):
        list_architecture_reviews(conn, "missing")
