import json

from asec.planning.architecture_versions import create_architecture_package_revision
from asec.monitoring.audit import list_events
from asec.control.capabilities import upsert_capability
from asec.control.capability_reports import create_capability_check_report
from asec.model_clients.invocation_events import MODEL_INVOCATION_COMPLETED_TOPIC, record_model_call_invocation
from asec.monitoring.events import LocalEventBroker
from asec.model_clients.base import ModelResponse
from asec.model_clients.errors import classify_model_response
from asec.model_clients.invocations import get_model_invocation_result
from asec.control.models import CapabilityCheckReportCreate
from asec.planning.models import ArchitecturePackageRevisionCreate
from asec.planning.sprint_plans import approve_sprint_plan, create_sprint_plan, get_sprint_plan
from asec.planning.sprint_tasks import create_sprint_task_candidate, promote_sprint_task_candidates
from asec.control.tasks import get_task
from tests.planning.test_architecture_versions import make_approved_package
from tests.planning.test_sprint_plans import sprint_plan_create, sprint_task_candidate_create


def test_phase1_phase2_phase3_flow_promotes_ready_sprint_task(conn, config):
    project_id, package_id = make_approved_package(conn, config)
    revision_id = create_architecture_package_revision(
        conn,
        config,
        ArchitecturePackageRevisionCreate(architecture_package_id=package_id),
        actor="architect",
    )
    plan_id = create_sprint_plan(
        conn,
        config,
        sprint_plan_create(project_id, package_id, revision_id),
        actor="planner",
    )
    candidate_id = create_sprint_task_candidate(
        conn,
        config,
        sprint_task_candidate_create(plan_id, project_id),
        actor="planner",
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
        actor="planner",
    )

    approved = approve_sprint_plan(conn, config, plan_id, actor="lead", reason="ready for execution")
    task_ids = promote_sprint_task_candidates(conn, config, plan_id, actor="planner")

    assert approved is True
    assert len(task_ids) == 1
    assert get_sprint_plan(conn, plan_id)["status"] == "approved"
    task = get_task(conn, task_ids[0])
    assert task["project_id"] == project_id
    assert task["sprint_id"] == plan_id
    assert task["status"] == "planned"
    assert json.loads(task["required_capabilities"]) == ["sqlite"]
    event_types = [event["event_type"] for event in list_events(conn, limit=25)]
    assert "requirements.approved" in event_types
    assert "architecture_package.approved" in event_types
    assert "architecture_package_revision.created" in event_types
    assert "sprint_plan.created" in event_types
    assert "sprint_task_candidate.created" in event_types
    assert "capability_check_report.created" in event_types
    assert "sprint_plan.approved" in event_types
    assert "task.created" in event_types
    assert "sprint_task_candidate.promoted" in event_types
    report_event = next(event for event in list_events(conn, limit=25) if event["target_id"] == report_id)
    assert json.loads(report_event["metadata"])["ready"] is True
    promote_event = next(event for event in list_events(conn, limit=25) if event["target_id"] == candidate_id)
    assert json.loads(promote_event["metadata"])["task_id"] == task_ids[0]


def test_phase3_model_error_is_classified_emitted_and_persisted_with_local_broker(conn, config):
    project_id, _ = make_approved_package(conn, config)
    response = ModelResponse(
        content="",
        exit_code=1,
        stderr="provider returned rate limit exceeded",
        model="static-test-model",
        token_usage={"prompt_tokens": 17, "completion_tokens": 0},
    )
    model_error = classify_model_response(response)
    broker = LocalEventBroker()
    observed = []
    broker.subscribe(MODEL_INVOCATION_COMPLETED_TOPIC, observed.append)

    invocation_id = record_model_call_invocation(
        conn,
        config,
        test_name="sprint_planning",
        role="sprint_planner",
        run_name="integration",
        fixture={
            "id": "rate-limit-fixture",
            "description": "rate limit classification",
            "inputs": {"project_id": project_id},
            "expected": {},
        },
        system_prompt="system",
        fixture_prompt="fixture",
        response=response,
        model_error=model_error,
        broker=broker,
    )

    assert model_error.error_class == "rate_limited"
    assert len(observed) == 1
    assert observed[0].payload["model_invocation_id"] == invocation_id
    assert observed[0].payload["error_class"] == "rate_limited"
    row = get_model_invocation_result(conn, invocation_id)
    assert row["project_id"] == project_id
    assert row["role"] == "sprint_planner"
    assert row["model"] == "static-test-model"
    assert row["exit_code"] == 1
    assert row["error_class"] == "rate_limited"
    assert row["retryable"] == 1
    assert row["resolution_strategy"] == "retry_same_task"
    assert json.loads(row["token_usage"]) == {"completion_tokens": 0, "prompt_tokens": 17}
    event = next(event for event in list_events(conn, limit=10) if event["target_id"] == invocation_id)
    assert event["event_type"] == "model_invocation.recorded"
    assert json.loads(event["metadata"])["error_class"] == "rate_limited"
