import json

import pytest

from asec.control.capabilities import upsert_capability
from asec.control.capability_reports import (
    create_capability_check_report,
    get_capability_check_report,
    list_capability_check_reports,
)
from asec.monitoring.audit import list_events
from asec.control.models import CapabilityCheckReportCreate
from asec.planning.models import SprintTaskCandidateCreate
from asec.planning.sprint_tasks import create_sprint_task_candidate
from tests.planning.test_sprint_tasks import make_sprint_plan, sprint_task_candidate_create


def test_capability_check_report_schema_exists(conn):
    row = conn.execute(
        "SELECT name FROM sqlite_master WHERE type = 'table' AND name = ?",
        ("capability_check_reports",),
    ).fetchone()
    columns = {
        column["name"]
        for column in conn.execute("PRAGMA table_info(capability_check_reports)").fetchall()
    }

    assert row["name"] == "capability_check_reports"
    assert {
        "id",
        "sprint_plan_id",
        "project_id",
        "available_capabilities",
        "missing_capabilities",
        "waived_capabilities",
        "ready",
        "created_at",
    }.issubset(columns)


def test_capability_check_report_model_requires_sprint_plan_id():
    report = CapabilityCheckReportCreate(sprint_plan_id="sprint-plan-1")
    assert report.validate() is report
    with pytest.raises(ValueError, match="sprint_plan_id"):
        CapabilityCheckReportCreate(sprint_plan_id="").validate()


def test_capability_check_report_marks_missing_required_capabilities(conn, config):
    project_id, _, plan_id = make_sprint_plan(conn, config)
    create_sprint_task_candidate(
        conn,
        config,
        sprint_task_candidate_create(plan_id, project_id),
    )

    report_id = create_capability_check_report(
        conn,
        config,
        CapabilityCheckReportCreate(sprint_plan_id=plan_id),
        actor="planner",
    )

    row = get_capability_check_report(conn, report_id)
    assert row["sprint_plan_id"] == plan_id
    assert row["project_id"] == project_id
    assert json.loads(row["available_capabilities"]) == []
    assert json.loads(row["missing_capabilities"]) == ["sqlite"]
    assert json.loads(row["waived_capabilities"]) == []
    assert row["ready"] == 0
    assert list_capability_check_reports(conn, sprint_plan_id=plan_id)[0]["id"] == report_id
    assert list_capability_check_reports(conn, project_id=project_id)[0]["id"] == report_id
    event = next(
        event for event in list_events(conn, limit=5)
        if event["event_type"] == "capability_check_report.created"
    )
    assert json.loads(event["metadata"])["missing_capabilities"] == ["sqlite"]


def test_capability_check_report_marks_ready_with_project_and_global_capabilities(conn, config):
    project_id, _, plan_id = make_sprint_plan(conn, config)
    create_sprint_task_candidate(
        conn,
        config,
        sprint_task_candidate_create(plan_id, project_id),
    )
    create_sprint_task_candidate(
        conn,
        config,
        SprintTaskCandidateCreate(
            sprint_plan_id=plan_id,
            project_id=project_id,
            title="Add sprint task tests",
            goal="Verify sprint task helpers",
            owner_role="platform",
            owned_paths=["tests/test_sprint_tasks.py"],
            acceptance_criteria=["tests cover task helper behavior"],
            test_expectations=["pytest tests/test_sprint_tasks.py"],
            required_capabilities=["pytest"],
        ),
    )
    upsert_capability(
        conn,
        project_id=project_id,
        name="sqlite",
        kind="database",
        status="available",
    )
    upsert_capability(
        conn,
        project_id=None,
        name="pytest",
        kind="test_runner",
        status="available",
    )

    report_id = create_capability_check_report(
        conn,
        config,
        CapabilityCheckReportCreate(sprint_plan_id=plan_id, waived_capabilities=["pytest"]),
    )

    row = get_capability_check_report(conn, report_id)
    assert json.loads(row["available_capabilities"]) == ["pytest", "sqlite"]
    assert json.loads(row["missing_capabilities"]) == []
    assert json.loads(row["waived_capabilities"]) == []
    assert row["ready"] == 1


def test_capability_check_report_tracks_explicit_waivers(conn, config):
    project_id, _, plan_id = make_sprint_plan(conn, config)
    create_sprint_task_candidate(
        conn,
        config,
        sprint_task_candidate_create(plan_id, project_id),
    )

    report_id = create_capability_check_report(
        conn,
        config,
        CapabilityCheckReportCreate(sprint_plan_id=plan_id, waived_capabilities=["sqlite"]),
    )

    row = get_capability_check_report(conn, report_id)
    assert json.loads(row["available_capabilities"]) == []
    assert json.loads(row["missing_capabilities"]) == []
    assert json.loads(row["waived_capabilities"]) == ["sqlite"]
    assert row["ready"] == 1


def test_capability_check_report_requires_existing_sprint_plan(conn, config):
    with pytest.raises(ValueError, match="sprint plan not found"):
        create_capability_check_report(
            conn,
            config,
            CapabilityCheckReportCreate(sprint_plan_id="missing"),
        )
