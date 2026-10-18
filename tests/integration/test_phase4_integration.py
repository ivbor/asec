import json
import asyncio

from asec.planning.architecture_versions import create_architecture_package_revision
from asec.monitoring.audit import list_events
from asec.control.capabilities import upsert_capability
from asec.control.capability_reports import create_capability_check_report
from asec.code_intelligence import assemble_task_context, list_codebase_maps, scan_codebase_map
from asec.control.models import CapabilityCheckReportCreate
from asec.planning.models import ArchitecturePackageRevisionCreate, SprintTaskCandidateCreate
from asec.tools.models import ToolRequestCreate
from asec.planning.sprint_plans import approve_sprint_plan, create_sprint_plan
from asec.planning.sprint_tasks import create_sprint_task_candidate, promote_sprint_task_candidates
from asec.control.states import transition_task
from asec.control.tasks import get_task
from asec.tools.executor import create_tool_request, get_tool_request_trace, run_tool_request as run_tool_request_call
from tests.planning.test_architecture_versions import make_approved_package
from tests.planning.test_sprint_plans import sprint_plan_create


def run_tool_request(*args, **kwargs):
    return asyncio.run(run_tool_request_call(*args, **kwargs))


def phase4_tool_task_candidate(sprint_plan_id: str, project_id: str) -> SprintTaskCandidateCreate:
    return SprintTaskCandidateCreate(
        sprint_plan_id=sprint_plan_id,
        project_id=project_id,
        title="Write tool execution artifact",
        goal="Create a file through a task-scoped Phase 4 tool request",
        owner_role="platform",
        owned_paths=["src"],
        acceptance_criteria=["file is written through approved task execution"],
        test_expectations=["pytest tests/test_phase4_integration.py"],
        dependencies=[],
        required_capabilities=["sqlite"],
        risk_notes=["tool audit trail must stay replayable"],
    )


def test_approved_phase3_task_executes_tool_and_records_audit_trace(conn, config):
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
        phase4_tool_task_candidate(plan_id, project_id),
        actor="planner",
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
        actor="planner",
    )
    approve_sprint_plan(conn, config, plan_id, actor="lead", reason="ready for tool execution")
    task_id = promote_sprint_task_candidates(conn, config, plan_id, actor="planner")[0]
    map_id = list_codebase_maps(conn, project_id=project_id)[0]["id"]
    scan_codebase_map(conn, config, map_id)
    assemble_task_context(conn, config, task_id, actor="planner")
    transition_task(conn, config, task_id=task_id, new_status="ready", actor="lead")
    transition_task(conn, config, task_id=task_id, new_status="running", actor="worker")

    request_id = create_tool_request(
        conn,
        config,
        ToolRequestCreate(
            requesting_agent="worker",
            tool_name="write_file",
            arguments={"path": "src/phase4-integration.txt", "content": "phase4 integration\n"},
            working_directory=".",
            project_id=project_id,
            task_id=task_id,
        ),
        actor="worker",
    )
    result = run_tool_request(conn, config, request_id)
    trace = get_tool_request_trace(conn, request_id)

    assert result.exit_code == 0
    assert result.error_class == "none"
    assert (config.root / "src" / "phase4-integration.txt").read_text(encoding="utf-8") == "phase4 integration\n"
    task = get_task(conn, task_id)
    assert task["sprint_id"] == plan_id
    assert json.loads(task["owned_paths"]) == ["src"]
    assert json.loads(task["required_capabilities"]) == ["sqlite"]
    assert trace["request"]["project_id"] == project_id
    assert trace["request"]["task_id"] == task_id
    assert trace["request"]["tool_name"] == "write_file"
    assert trace["request"]["permission_class"] == "workspace_write"
    assert trace["request"]["approval_status"] == "not_required"
    assert trace["request"]["status"] == "succeeded"
    assert trace["request"]["lock_keys"] == ["path:src/phase4-integration.txt"]
    assert trace["request"]["arguments"] == {
        "path": "src/phase4-integration.txt",
        "content": "phase4 integration\n",
    }
    assert trace["result"]["tool_request_id"] == request_id
    assert trace["result"]["exit_code"] == 0
    assert trace["result"]["error_class"] == "none"
    assert trace["result"]["result_summary"] == "wrote src/phase4-integration.txt"
    assert trace["result"]["stdout_ref"] in trace["result"]["artifacts"]
    assert trace["result"]["stderr_ref"] in trace["result"]["artifacts"]
    assert trace["approvals"] == []
    trace_event_types = [event["event_type"] for event in trace["events"]]
    assert trace_event_types == ["tool.requested", "tool.executed"]
    all_event_types = [event["event_type"] for event in list_events(conn, limit=50)]
    assert "architecture_package_revision.created" in all_event_types
    assert "sprint_plan.approved" in all_event_types
    assert "sprint_task_candidate.promoted" in all_event_types
    promote_event = next(event for event in list_events(conn, limit=50) if event["target_id"] == candidate_id)
    assert json.loads(promote_event["metadata"])["task_id"] == task_id
