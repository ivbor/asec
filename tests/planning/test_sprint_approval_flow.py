import json

from asec.control.capabilities import upsert_capability
from asec.control.capability_reports import create_capability_check_report
from asec.control.approvals import list_approvals
from asec.control.models import CapabilityCheckReportCreate
from asec.control.tasks import get_task
from asec.planning.sprint_approval_flow import approve_sprint_for_execution
from asec.planning.sprint_plans import get_sprint_plan
from asec.planning.sprint_tasks import create_sprint_task_candidate, get_sprint_task_candidate
from tests.planning.test_sprint_plans import sprint_task_candidate_create
from tests.planning.test_sprint_tasks import make_sprint_plan


def test_sprint_approval_flow_approves_plan_and_promotes_candidates(conn, config):
    project_id, _, plan_id = make_sprint_plan(conn, config)
    candidate_id = create_sprint_task_candidate(
        conn,
        config,
        sprint_task_candidate_create(plan_id, project_id),
    )
    upsert_capability(conn, project_id=project_id, name="sqlite", kind="database", status="available")
    create_capability_check_report(conn, config, CapabilityCheckReportCreate(sprint_plan_id=plan_id))

    result = approve_sprint_for_execution(
        conn,
        config,
        plan_id,
        actor="operator",
        reason="Ready for supervised execution.",
    )

    assert result.sprint_plan_id == plan_id
    assert result.approval_changed is True
    assert len(result.task_ids) == 1
    assert get_sprint_plan(conn, plan_id)["status"] == "approved"
    assert get_sprint_task_candidate(conn, candidate_id)["promoted_task_id"] == result.task_ids[0]
    task = get_task(conn, result.task_ids[0])
    assert task["title"] == "Add sprint task persistence"
    assert task["status"] == "planned"


def test_sprint_approval_flow_reuses_promoted_tasks(conn, config):
    project_id, _, plan_id = make_sprint_plan(conn, config)
    create_sprint_task_candidate(conn, config, sprint_task_candidate_create(plan_id, project_id))
    upsert_capability(conn, project_id=project_id, name="sqlite", kind="database", status="available")
    create_capability_check_report(conn, config, CapabilityCheckReportCreate(sprint_plan_id=plan_id))
    first = approve_sprint_for_execution(conn, config, plan_id)

    second = approve_sprint_for_execution(conn, config, plan_id)

    assert second.approval_changed is False
    assert second.task_ids == first.task_ids


def test_sprint_approval_flow_copies_capability_waivers_to_promoted_tasks(conn, config):
    project_id, _, plan_id = make_sprint_plan(conn, config)
    create_sprint_task_candidate(conn, config, sprint_task_candidate_create(plan_id, project_id))
    create_capability_check_report(
        conn,
        config,
        CapabilityCheckReportCreate(sprint_plan_id=plan_id, waived_capabilities=["sqlite"]),
    )

    result = approve_sprint_for_execution(conn, config, plan_id)

    waivers = list_approvals(conn, target_type="capability_waiver", task_id=result.task_ids[0])
    assert len(waivers) == 1
    assert waivers[0]["reason"]
    metadata = json.loads(waivers[0]["metadata"])
    assert metadata["capability"] == "sqlite"
    assert metadata["action"] == "implement_missing_capability"
