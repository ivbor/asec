import json
import asyncio

from asec.control.approvals import list_approvals
from asec.planning.architecture_versions import create_architecture_package_revision
from asec.monitoring.artifacts import read_artifact
from asec.monitoring.audit import list_events
from asec.control.capabilities import upsert_capability
from asec.control.capability_reports import create_capability_check_report
from asec.code_intelligence import assemble_task_context, list_codebase_maps, scan_codebase_map
from asec.control.models import CapabilityCheckReportCreate
from asec.planning.models import ArchitecturePackageRevisionCreate, SprintTaskCandidateCreate
from asec.tools.models import ToolRequestCreate
from asec.worker.models import WorkerDecisionCreate, WorkerResultCreate, WorkerReviewCreate, WorkerRunCreate
from asec.planning.sprint_plans import approve_sprint_plan, create_sprint_plan
from asec.planning.sprint_tasks import create_sprint_task_candidate, promote_sprint_task_candidates
from asec.control.states import transition_task
from asec.control.tasks import get_task
from asec.tools.executor import create_tool_request, get_tool_request_trace, run_tool_request as run_tool_request_call
from asec.worker.workers import create_worker_review, create_worker_run, decide_worker_run, get_worker_run
from asec.worker.workers import submit_worker_result
from tests.planning.test_architecture_versions import make_approved_package
from tests.planning.test_sprint_plans import sprint_plan_create


def run_tool_request(*args, **kwargs):
    return asyncio.run(run_tool_request_call(*args, **kwargs))


def phase6_worker_task_candidate(sprint_plan_id: str, project_id: str) -> SprintTaskCandidateCreate:
    return SprintTaskCandidateCreate(
        sprint_plan_id=sprint_plan_id,
        project_id=project_id,
        title="Deliver worker implementation artifact",
        goal="Use a supervised worker run to create a reviewed implementation artifact",
        owner_role="platform",
        owned_paths=["src"],
        acceptance_criteria=["worker implementation artifact is delivered"],
        test_expectations=["python -m pytest --version"],
        dependencies=[],
        required_capabilities=["sqlite"],
        risk_notes=["worker output must not bypass review gates"],
    )


def test_phase6_worker_flow_accepts_reviewed_result_and_merges_task(conn, config):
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
        phase6_worker_task_candidate(plan_id, project_id),
        actor="planner",
    )
    upsert_capability(conn, project_id=project_id, name="sqlite", kind="database", status="available")
    create_capability_check_report(conn, config, CapabilityCheckReportCreate(sprint_plan_id=plan_id))
    approve_sprint_plan(conn, config, plan_id, actor="lead", reason="ready for supervised worker execution")
    task_id = promote_sprint_task_candidates(conn, config, plan_id, actor="planner")[0]
    map_id = list_codebase_maps(conn, project_id=project_id)[0]["id"]
    scan_codebase_map(conn, config, map_id, actor="scanner")
    context = assemble_task_context(conn, config, task_id, actor="planner")
    transition_task(conn, config, task_id=task_id, new_status="ready", actor="lead")

    run_id = create_worker_run(
        conn,
        config,
        WorkerRunCreate(
            task_id=task_id,
            plan={"summary": "Create the scoped artifact and record test evidence.", "paths": ["src"]},
            started_by="worker",
        ),
        actor="worker",
    )
    write_request_id = create_tool_request(
        conn,
        config,
        ToolRequestCreate(
            requesting_agent="worker",
            tool_name="write_file",
            arguments={"path": "src/phase6-worker.txt", "content": "phase6 worker result\n"},
            working_directory=".",
            project_id=project_id,
            task_id=task_id,
        ),
        actor="worker",
    )
    test_request_id = create_tool_request(
        conn,
        config,
        ToolRequestCreate(
            requesting_agent="worker",
            tool_name="test_command",
            arguments={"command": ["python", "-m", "pytest", "--version"]},
            working_directory=".",
            project_id=project_id,
            task_id=task_id,
        ),
        actor="worker",
    )
    write_result = run_tool_request(conn, config, write_request_id)
    test_result = run_tool_request(conn, config, test_request_id)

    result_ref = submit_worker_result(
        conn,
        config,
        WorkerResultCreate(
            worker_run_id=run_id,
            changed_files=["src/phase6-worker.txt"],
            tool_request_ids=[write_request_id, test_request_id],
            tests_run=["python -m pytest --version"],
            test_status="passed",
            failures=[],
            acceptance_criteria_coverage=["worker implementation artifact is delivered"],
            notes="Created the reviewed worker artifact.",
        ),
        actor="worker",
    )
    review_id = create_worker_review(
        conn,
        config,
        WorkerReviewCreate(
            worker_run_id=run_id,
            verdict="approve",
            findings=["Worker result is scoped and test evidence is present"],
            required_changes=[],
            tests_reviewed=["python -m pytest --version"],
            architecture_alignment="Aligned with sprint task scope",
        ),
        actor="engineering_lead",
    )
    approval_id = decide_worker_run(
        conn,
        config,
        WorkerDecisionCreate(
            worker_run_id=run_id,
            decision="accept",
            actor="operator",
            reason="engineering lead approved the worker result",
        ),
    )

    assert write_result.exit_code == 0
    assert test_result.exit_code == 0
    assert (config.root / "src" / "phase6-worker.txt").read_text(encoding="utf-8") == "phase6 worker result\n"
    assert get_task(conn, task_id)["status"] == "merged"
    run = get_worker_run(conn, run_id)
    assert run["status"] == "accepted"
    assert run["context_bundle_id"] == context["context_bundle_id"]
    assert run["result_ref"] == result_ref
    assert run["tool_request_ids"] == [write_request_id, test_request_id]
    artifact = conn.execute("SELECT * FROM artifacts WHERE id = ?", (result_ref,)).fetchone()
    payload = json.loads(read_artifact(config, artifact["content_ref"]))
    assert payload["changed_files"] == ["src/phase6-worker.txt"]
    assert payload["test_status"] == "passed"
    assert payload["acceptance_criteria_coverage"] == ["worker implementation artifact is delivered"]
    approvals = list_approvals(conn, target_type="worker_run", target_id=run_id)
    assert approvals[0]["id"] == approval_id
    assert approvals[0]["decision"] == "approved"
    metadata = json.loads(approvals[0]["metadata"])
    assert metadata["review_id"] == review_id
    assert metadata["review_verdict"] == "approve"
    assert get_tool_request_trace(conn, write_request_id)["request"]["status"] == "succeeded"
    assert get_tool_request_trace(conn, test_request_id)["result"]["error_class"] == "none"
    event_types = [event["event_type"] for event in list_events(conn, limit=80)]
    assert "sprint_task_candidate.promoted" in event_types
    assert "task_context.assembled" in event_types
    assert "worker_run.created" in event_types
    assert "worker_result.submitted" in event_types
    assert "worker_review.created" in event_types
    assert "worker_run.decided" in event_types
    assert event_types.count("task.transitioned") >= 4
    promote_event = next(event for event in list_events(conn, limit=80) if event["target_id"] == candidate_id)
    assert json.loads(promote_event["metadata"])["task_id"] == task_id
