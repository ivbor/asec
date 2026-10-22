import pytest

from asec.control.models import ProjectCreate, WorkflowGateCreate
from asec.control.projects import create_project
from asec.control.workflow_gates import ensure_workflow_gate
import json

from asec.control.tasks import get_task
from asec.control_plane.autonomy import apply_safe_review_decision
from asec.control_plane.reviews import apply_worker_run_decision
from asec.control_plane.scope_escalations import decide_scope_expansion, request_scope_expansion
from asec.control_plane.tasks import transition_task_status
from asec.control_plane.unblock import abandon_async_dispatch, pivot_worker_team_slice, recover_async_dispatch, retry_async_dispatch, retry_worker_team_slice
from asec.control_plane.work_queue import get_work_queue
from asec.worker.async_dispatch_jobs import (
    AsyncDispatchJobCreate,
    create_async_dispatch_job,
    get_async_dispatch_job,
    mark_async_dispatch_job_failed,
    mark_async_dispatch_job_started,
)
from asec.worker.workers import get_worker_run
from asec.worker.team_specs import WorkerTeamTaskSpec
from asec.worker.worker_teams import (
    complete_worker_team,
    complete_worker_team_task,
    create_worker_team,
    create_worker_team_tasks,
    get_worker_team,
    list_ready_worker_team_tasks,
    list_worker_team_tasks,
)
from tests.worker.test_workers import create_ready_task_with_context, reviewed_worker_run


def test_control_plane_transitions_task_status(conn, config):
    _, task_id, _ = create_ready_task_with_context(conn, config)

    result = transition_task_status(conn, config, task_id=task_id, status="cancelled", actor="operator")

    assert result == {
        "applied": True,
        "task_id": task_id,
        "from": "ready",
        "to": "cancelled",
    }
    assert get_task(conn, task_id)["status"] == "cancelled"


def test_scope_expansion_approval_only_enlarges_authorization(conn, config):
    _, task_id, _ = create_ready_task_with_context(conn, config)
    team_id = create_worker_team(conn, config, task_id=task_id)
    initial_team_status = get_worker_team(conn, team_id)["status"]
    initial_paths = json.loads(get_task(conn, task_id)["owned_paths"])

    first = request_scope_expansion(
        conn,
        config,
        worker_team_id=team_id,
        paths=["asec/control_plane"],
        capabilities=["repo_search"],
        evidence=["the repair needs the control-plane boundary"],
    )
    merged = request_scope_expansion(
        conn,
        config,
        worker_team_id=team_id,
        paths=["asec/control_plane", "tests/control_plane"],
        capabilities=["repo_search", "test_execution"],
        evidence=["the change needs a focused regression test"],
    )

    assert first["status"] == "pending_operator"
    assert merged["requested_paths"] == ["asec/control_plane", "tests/control_plane"]
    assert merged["requested_capabilities"] == ["repo_search", "test_execution"]

    approved = decide_scope_expansion(conn, config, worker_team_id=team_id, decision="approve")

    assert approved["status"] == "approved"
    assert json.loads(get_task(conn, task_id)["owned_paths"]) == sorted(
        [*initial_paths, "asec/control_plane", "tests/control_plane"]
    )
    # Approval must not silently restart a blocked team or replace any slice.
    assert get_worker_team(conn, team_id)["status"] == initial_team_status


def test_pivot_slice_replaces_only_the_blocked_node_and_preserves_dependencies(conn, config):
    _, task_id, _ = create_ready_task_with_context(conn, config)
    team_id = create_worker_team(conn, config, task_id=task_id)
    done_id, blocked_id, downstream_id = create_worker_team_tasks(
        conn,
        config,
        worker_team_id=team_id,
        specs=[
            WorkerTeamTaskSpec("Completed", "Keep this completed work.", ["pkg"], ["done"]),
            WorkerTeamTaskSpec("Broken contract", "This contract cannot succeed.", ["pkg"], ["broken"], dependencies=["Completed"]),
            WorkerTeamTaskSpec("Dependent", "Wait for the repaired contract.", ["pkg"], ["dependent"], dependencies=["Broken contract"]),
        ],
    )
    complete_worker_team_task(conn, config, worker_team_task_id=done_id, status="succeeded")
    complete_worker_team_task(conn, config, worker_team_task_id=blocked_id, status="blocked", blocker="contract is wrong")
    complete_worker_team(conn, config, worker_team_id=team_id, status="blocked")

    result = pivot_worker_team_slice(
        conn,
        config,
        worker_team_id=team_id,
        worker_team_task_id=blocked_id,
        replacement=WorkerTeamTaskSpec(
            "Corrected contract",
            "Perform the revised bounded repair.",
            ["pkg"],
            ["corrected behavior"],
            dependencies=["Completed"],
        ),
        reason="the original task mixed diagnosis and implementation",
    )

    assert result["action"] == "pivot_slice"
    assert get_task(conn, task_id)["status"] == "ready"
    assert get_worker_team(conn, team_id)["status"] == "planning"
    tasks = {task["id"]: task for task in list_worker_team_tasks(conn, team_id)}
    assert tasks[done_id]["status"] == "succeeded"
    assert tasks[blocked_id]["status"] == "skipped"
    assert tasks[blocked_id]["blocker"].startswith("pivoted by operator")
    replacement_id = result["replacement_worker_team_task_id"]
    assert tasks[replacement_id]["metadata"]["pivoted_from_worker_team_task_id"] == blocked_id
    assert [task["id"] for task in list_ready_worker_team_tasks(conn, team_id)] == [replacement_id]

    complete_worker_team_task(conn, config, worker_team_task_id=replacement_id, status="succeeded")

    assert [task["id"] for task in list_ready_worker_team_tasks(conn, team_id)] == [downstream_id]


def test_slice_scope_approval_authorizes_a_wider_pivot_without_expanding_parent(conn, config):
    _, task_id, _ = create_ready_task_with_context(conn, config)
    team_id = create_worker_team(conn, config, task_id=task_id)
    [blocked_id] = create_worker_team_tasks(
        conn, config, worker_team_id=team_id,
        specs=[WorkerTeamTaskSpec("Core", "Fix core only.", ["pkg/core.py"], ["works"])],
    )
    complete_worker_team_task(conn, config, worker_team_task_id=blocked_id, status="blocked", blocker="needs entry point")
    complete_worker_team(conn, config, worker_team_id=team_id, status="blocked")
    initial_parent_paths = json.loads(get_task(conn, task_id)["owned_paths"])
    request_scope_expansion(
        conn, config, worker_team_id=team_id, worker_team_task_id=blocked_id,
        paths=["pkg/__main__.py"], evidence=["CLI validation requires the package entry point"],
    )
    approved = decide_scope_expansion(conn, config, worker_team_id=team_id, decision="approve")
    assert approved["worker_team_task_id"] == blocked_id
    assert json.loads(get_task(conn, task_id)["owned_paths"]) == initial_parent_paths

    result = pivot_worker_team_slice(
        conn, config, worker_team_id=team_id, worker_team_task_id=blocked_id,
        replacement=WorkerTeamTaskSpec("Core and CLI", "Repair both surfaces.", ["pkg/core.py", "pkg/__main__.py"], ["works"]),
        reason="CLI validation needs the entry point",
    )
    replacement = next(task for task in list_worker_team_tasks(conn, team_id) if task["id"] == result["replacement_worker_team_task_id"])
    assert replacement["owned_paths"] == ["pkg/core.py", "pkg/__main__.py"]


def test_retry_slice_requeues_only_the_terminal_node(conn, config):
    _, task_id, _ = create_ready_task_with_context(conn, config)
    team_id = create_worker_team(conn, config, task_id=task_id)
    [blocked_id] = create_worker_team_tasks(
        conn, config, worker_team_id=team_id,
        specs=[WorkerTeamTaskSpec("Validation", "Rerun the focused check.", ["pkg"], ["evidence"])],
    )
    complete_worker_team_task(conn, config, worker_team_task_id=blocked_id, status="blocked", blocker="focused validation missing")
    complete_worker_team(conn, config, worker_team_id=team_id, status="blocked")

    result = retry_worker_team_slice(
        conn, config, worker_team_id=team_id, worker_team_task_id=blocked_id,
        reason="the diagnostic retry policy permits an unchanged slice",
    )

    assert result["action"] == "retry_slice"
    assert get_task(conn, task_id)["status"] == "ready"
    assert get_worker_team(conn, team_id)["status"] == "planning"
    assert list_worker_team_tasks(conn, team_id)[0]["status"] == "pending"


def test_control_plane_applies_worker_run_decision(conn, config):
    task_id, run_id, _ = reviewed_worker_run(conn, config, verdict="request_changes")

    result = apply_worker_run_decision(
        conn,
        config,
        worker_run_id=run_id,
        decision="request_changes",
        reason="review requested changes",
        actor="operator",
    )

    assert result["applied"] is True
    assert result["worker_run_id"] == run_id
    assert result["worker_run_status"] == "changes_requested"
    assert result["task_id"] == task_id
    assert result["approval_id"]
    assert get_task(conn, task_id)["status"] == "changes_requested"


def test_control_plane_safe_policy_accepts_approved_review(conn, config):
    task_id, run_id, _ = reviewed_worker_run(conn, config, verdict="approve")

    result = apply_safe_review_decision(conn, config, worker_run_id=run_id)

    assert result["applied"] is True
    assert result["decision"] == "accept"
    assert result["worker_run_status"] == "accepted"
    assert result["policy_outcome"] == {
        "kind": "accept",
        "owner": "autonomy",
        "retryable": False,
        "reason": "safe policy accepted approved worker result",
    }
    assert result["review_policy_outcome"]["kind"] == "accept"
    assert get_task(conn, task_id)["status"] == "merged"


def test_control_plane_safe_policy_requests_changes_for_blocking_review(conn, config):
    task_id, run_id, _ = reviewed_worker_run(conn, config, verdict="needs_human")

    result = apply_safe_review_decision(conn, config, worker_run_id=run_id)

    assert result["applied"] is True
    assert result["decision"] == "request_changes"
    assert result["worker_run_status"] == "changes_requested"
    assert result["policy_outcome"]["kind"] == "request_changes"
    assert result["policy_outcome"]["owner"] == "worker_team"
    assert result["review_policy_outcome"]["kind"] == "request_changes"
    assert get_task(conn, task_id)["status"] == "changes_requested"


def test_control_plane_safe_review_repeated_after_decision_is_idempotent(conn, config):
    _, run_id, _ = reviewed_worker_run(conn, config, verdict="approve")

    first = apply_safe_review_decision(conn, config, worker_run_id=run_id)
    second = apply_safe_review_decision(conn, config, worker_run_id=run_id)

    assert first["applied"] is True
    assert second == {
        "applied": False,
        "idempotent": True,
        "worker_run_id": run_id,
        "worker_run_status": "accepted",
        "reason": "worker run decision was already applied",
    }


def test_control_plane_safe_policy_does_not_apply_without_review(conn, config):
    _, task_id, _ = create_ready_task_with_context(conn, config)

    with pytest.raises(ValueError, match="worker run not found"):
        apply_safe_review_decision(conn, config, worker_run_id="missing-run")

    # A run with no review returns a non-applied outcome instead of touching state.
    from asec.worker.models import WorkerRunCreate
    from asec.worker.workers import create_worker_run

    bare_run_id = create_worker_run(conn, config, WorkerRunCreate(task_id=task_id))
    result = apply_safe_review_decision(conn, config, worker_run_id=bare_run_id)

    assert result["applied"] is False
    assert result["worker_run_id"] == bare_run_id
    assert result["reason"] == "worker run has no review"
    assert result["policy_outcome"]["kind"] == "needs_operator"


def test_control_plane_work_queue_summarizes_tasks_reviews_and_failed_jobs(conn, config):
    task_id, run_id, _ = reviewed_worker_run(conn, config, verdict="needs_human")
    run = get_worker_run(conn, run_id)
    job_id = create_async_dispatch_job(
        conn,
        config,
        AsyncDispatchJobCreate(project_id=run["project_id"], requested_by="operator"),
    )
    mark_async_dispatch_job_failed(conn, config, job_id, error="RuntimeError: failed")

    queue = get_work_queue(conn, project_id=run["project_id"])

    assert queue["status"]["project_id"] == run["project_id"]
    assert queue["status"]["failed_async_dispatch_jobs"] == 1
    task_items = {item["id"]: item for item in queue["tasks"]}
    assert task_items[task_id]["status"] == "needs_review"
    assert task_items[task_id]["has_context"] is True
    worker_items = {item["id"]: item for item in queue["worker_runs"]}
    assert worker_items[run_id]["status"] == "reviewed"
    assert worker_items[run_id]["review_verdict"] == "needs_human"
    assert worker_items[run_id]["review_policy_outcome"]["kind"] == "request_changes"
    job_items = {item["id"]: item for item in queue["async_dispatch_jobs"]}
    assert job_items[job_id]["status"] == "failed"
    assert job_items[job_id]["error"] == "RuntimeError: failed"


def test_control_plane_work_queue_uses_async_status_polling_only(conn, config):
    project_id = create_project(conn, config, ProjectCreate("Async Dispatch Polling", "Desc", "."))
    job_id = create_async_dispatch_job(
        conn,
        config,
        AsyncDispatchJobCreate(project_id=project_id, dispatch_options={"task_ids": ["task-1"]}),
    )

    queue = get_work_queue(conn, project_id=project_id)

    job_items = {item["id"]: item for item in queue["async_dispatch_jobs"]}
    job_item = job_items[job_id]
    assert job_item["status"] == "queued"
    assert job_item["dispatch_options"] == {"task_ids": ["task-1"]}
    assert "dispatch_mode" not in job_item
    assert "sync_worker_dispatch" not in job_item
    assert "blocking" not in job_item


def test_control_plane_work_queue_includes_open_workflow_gates(conn, config):
    project_id = create_project(conn, config, ProjectCreate("Gate Queue", "Desc", "."))
    gate_id = ensure_workflow_gate(
        conn,
        config,
        WorkflowGateCreate(
            project_id=project_id,
            gate_type="architecture_review",
            source="test",
            target_type="architecture_package",
            target_id="package-1",
            owner="operator",
            reason="Review architecture package.",
            allowed_actions=["approve_package", "request_architecture_revision"],
            recommended_action="approve_package",
        ),
    )

    queue = get_work_queue(conn, project_id=project_id)

    assert queue["workflow_gates"][0]["id"] == gate_id
    assert queue["workflow_gates"][0]["gate_type"] == "architecture_review"
    assert queue["workflow_gates"][0]["allowed_actions"] == ["approve_package", "request_architecture_revision"]


def test_control_plane_unblock_retries_failed_async_dispatch_job(conn, config):
    project_id = create_project(conn, config, ProjectCreate("Async Dispatch Retry", "Desc", "."))
    job_id = create_async_dispatch_job(
        conn,
        config,
        AsyncDispatchJobCreate(project_id=project_id, dispatch_options={"task_ids": ["task-1"]}),
    )
    mark_async_dispatch_job_failed(conn, config, job_id, error="TimeoutError: model timed out")

    result = retry_async_dispatch(conn, config, job_id=job_id, actor="operator")

    assert result["applied"] is True
    assert result["action"] == "retry_async_dispatch_job"
    assert result["retry_of"] == job_id
    assert result["status"] == "queued"
    assert result["policy_outcome"]["kind"] == "retryable_block"
    assert result["policy_outcome"]["owner"] == "worker_team"
    retry_job = get_async_dispatch_job(conn, result["job_id"])
    assert retry_job["project_id"] == project_id
    assert retry_job["dispatch_options"] == {"task_ids": ["task-1"]}
    assert retry_job["metadata"]["retry_of"] == job_id

    repeated = retry_async_dispatch(conn, config, job_id=job_id, actor="operator")
    assert repeated["job_id"] == result["job_id"]
    assert repeated["retry_of"] == job_id


def test_control_plane_unblock_abandons_async_dispatch_job(conn, config):
    project_id = create_project(conn, config, ProjectCreate("Async Dispatch Abandon", "Desc", "."))
    job_id = create_async_dispatch_job(conn, config, AsyncDispatchJobCreate(project_id=project_id))

    result = abandon_async_dispatch(conn, config, job_id=job_id, reason="stale queue item", actor="operator")

    assert result["applied"] is True
    assert result["action"] == "abandon_async_dispatch_job"
    assert result["job_id"] == job_id
    assert result["status"] == "abandoned"
    assert result["reason"] == "stale queue item"
    assert result["policy_outcome"]["kind"] == "failed"
    assert result["policy_outcome"]["owner"] == "operator"
    assert get_async_dispatch_job(conn, job_id)["status"] == "abandoned"


def test_control_plane_unblock_recovers_running_async_dispatch_job(conn, config):
    project_id = create_project(conn, config, ProjectCreate("Async Dispatch Recover", "Desc", "."))
    job_id = create_async_dispatch_job(
        conn,
        config,
        AsyncDispatchJobCreate(project_id=project_id, dispatch_options={"max_workers": 2}),
    )
    mark_async_dispatch_job_started(conn, config, job_id)

    result = recover_async_dispatch(conn, config, job_id=job_id, reason="server restarted", actor="operator")

    assert result["applied"] is True
    assert result["action"] == "recover_async_dispatch_job"
    assert result["recovery_of"] == job_id
    assert result["status"] == "queued"
    assert result["reason"] == "server restarted"
    assert result["policy_outcome"]["kind"] == "retryable_block"
    assert get_async_dispatch_job(conn, job_id)["status"] == "abandoned"
    recovery_job = get_async_dispatch_job(conn, result["job_id"])
    assert recovery_job["dispatch_options"] == {"max_workers": 2}
    assert recovery_job["metadata"]["recovery_of"] == job_id
