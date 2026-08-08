import json

import pytest

from asec.planning.architecture import create_architecture_package
from asec.monitoring.audit import list_events
from asec.planning.models import TeamBoundaryCreate
from asec.planning.team_boundaries import create_team_boundary, list_team_boundaries
from tests.planning.test_architecture import approve_project_requirements, make_project, package_create


def make_package(conn, config):
    project_id = make_project(conn, config)
    approve_project_requirements(conn, config, project_id)
    return create_architecture_package(conn, config, package_create(project_id))


def test_team_boundary_can_be_created_and_listed(conn, config):
    package_id = make_package(conn, config)
    boundary_id = create_team_boundary(
        conn,
        config,
        TeamBoundaryCreate(
            architecture_package_id=package_id,
            name="Platform",
            responsibilities=["Control plane", "Persistence"],
            owned_paths=["asec"],
            interfaces=["CLI", "SQLite"],
            dependencies=["pytest"],
            risks=["Schema drift"],
        ),
    )

    rows = list_team_boundaries(conn, package_id)
    assert len(rows) == 1
    assert rows[0]["id"] == boundary_id
    assert rows[0]["name"] == "Platform"
    assert json.loads(rows[0]["responsibilities"]) == ["Control plane", "Persistence"]
    assert json.loads(rows[0]["owned_paths"]) == ["asec"]
    assert json.loads(rows[0]["interfaces"]) == ["CLI", "SQLite"]
    assert json.loads(rows[0]["dependencies"]) == ["pytest"]
    assert json.loads(rows[0]["risks"]) == ["Schema drift"]
    events = list_events(conn, limit=5)
    assert "team_boundary.created" in [event["event_type"] for event in events]


def test_team_boundary_requires_existing_package(conn, config):
    with pytest.raises(ValueError, match="architecture package not found"):
        create_team_boundary(
            conn,
            config,
            TeamBoundaryCreate(
                architecture_package_id="missing",
                name="Platform",
                responsibilities=["Control plane"],
                owned_paths=["asec"],
                interfaces=["CLI"],
            ),
        )
    with pytest.raises(ValueError, match="architecture package not found"):
        list_team_boundaries(conn, "missing")


def test_team_boundary_rejects_missing_required_lists(conn, config):
    package_id = make_package(conn, config)
    with pytest.raises(ValueError, match="responsibilities"):
        create_team_boundary(
            conn,
            config,
            TeamBoundaryCreate(
                architecture_package_id=package_id,
                name="Platform",
                responsibilities=[],
                owned_paths=["asec"],
                interfaces=["CLI"],
            ),
        )
