from __future__ import annotations

import shutil
from pathlib import Path

from asec.graph import run_graph
from asec.graph.main.edges import MAIN_TICK_EDGES
from asec.graph.main import build_main_tick_graph, run_main_tick
from asec.graph.main.review_actions import _deterministic_triage_review, _deterministic_worker_review
from asec.control.tasks import get_task
from asec.model_clients.base import ModelRequest, ModelResponse
from asec.control.capability_reports import list_capability_check_reports
from asec.planning.architecture_approval_flow import approve_architecture_for_sprint_planning
from asec.planning.architecture import create_architecture_package, list_architecture_decisions, list_architecture_packages
from asec.planning.architecture_reviews import create_architecture_review, list_architecture_reviews
from asec.planning.architecture_versions import create_architecture_package_revision
from asec.planning.models import ArchitecturePackageRevisionCreate, ArchitectureReviewCreate, TeamBoundaryCreate
from asec.planning.models import InterviewTurnCreate
from asec.planning.pm import answer_interview_turn, create_interview_turn
from asec.planning.sprint_approval_flow import approve_sprint_for_execution
from asec.planning.sprint_plans import list_sprint_plans
from asec.planning.sprint_tasks import list_sprint_task_candidates
from asec.planning.team_boundaries import list_team_boundaries
from asec.planning.team_boundaries import create_team_boundary
from asec.tracing import list_trace_events
from asec.worker.team_specs import WorkerTeamTaskSpec
from asec.worker.task_intent import task_intent_metadata
from asec.worker.worker_teams import (
    complete_worker_team,
    complete_worker_team_task,
    create_worker_team,
    create_worker_team_parent_review,
    create_worker_team_tasks,
    list_worker_team_tasks,
    list_worker_teams,
)
from tests.planning.test_architecture import approve_project_requirements, make_project, package_create
from tests.planning.test_architecture_versions import make_approved_package_for_project
from tests.integration.test_main_tick import _planned_task


def test_deterministic_triage_review_requests_retry_for_model_timeout():
    review = _deterministic_triage_review(
        "worker-run-timeout",
        {
            "recommended_action": "retry_model_invocation",
            "reason": "model invocation timed out before producing a worker result",
            "policy_outcome": {
                "kind": "retryable_block",
                "owner": "worker_team",
                "retryable": True,
            },
        },
    )

    assert review.verdict == "request_changes"
    assert review.required_changes == [
        "Retry the worker-team subloop with the bounded model timeout; preserve the task scope and submit evidence"
    ]
    assert review.policy_outcome["kind"] == "retryable_block"


def test_deterministic_worker_review_rejects_false_success_for_implementation_task():
    review = _deterministic_worker_review(
        "worker-run-1",
        {
            "recommended_action": "implementation_review",
            "reason": "worker completed a no-change task with acceptance evidence",
            "policy_outcome": {"kind": "request_changes", "owner": "team_lead", "retryable": True},
            "repo_regression_benchmarks": {},
            "related_work_packet": {
                "subject": {
                    "metadata": {
                        "task_intent": task_intent_metadata(
                            task_kind="implementation",
                            deliverable_types=["code_change"],
                            estimated_writes=1,
                            requires_code_change=True,
                            allows_no_change=False,
                            requires_discovery=True,
                            scope_kind="implementation_slice",
                        )
                    },
                    "result": {
                        "changed_files": [],
                        "failures": [],
                        "test_status": "passed",
                        "tests_run": ["pytest tests/example.py"],
                        "acceptance_criteria_coverage": ["claimed done"],
                    },
                }
            },
        },
    )

    assert review.verdict == "request_changes"
    assert any("without recorded code changes" in change for change in review.required_changes)
    assert any("Product acceptance: false_success" in finding for finding in review.findings)


class ArchitectureRuntimeClient:
    def __init__(self) -> None:
        self.requests: list[ModelRequest] = []

    def complete(self, request: ModelRequest) -> ModelResponse:
        self.requests.append(request)
        if request.metadata["role"] == "software_architect":
            return ModelResponse(content=_architect_output(), exit_code=0, model="fake-architect")
        return ModelResponse(content=_engineering_lead_output(), exit_code=0, model="fake-lead")


class ArchitectureReentryRuntimeClient(ArchitectureRuntimeClient):
    def complete(self, request: ModelRequest) -> ModelResponse:
        self.requests.append(request)
        if request.metadata.get("model_call") == "architecture_reentry_gate":
            return ModelResponse(
                content='{"decision":"rerun_architecture","reason":"PM answer changes architecture assumptions.","required_changes":["Revise retention assumptions."]}',
                exit_code=0,
                model="fake-reentry-gate",
            )
        if request.metadata["role"] == "software_architect":
            return ModelResponse(content=_architect_output(), exit_code=0, model="fake-architect")
        return ModelResponse(content=_engineering_lead_output(), exit_code=0, model="fake-lead")


class SprintPlanningRuntimeClient:
    def __init__(self, *, project_id: str, package_id: str, revision_id: str, boundary_id: str) -> None:
        self.project_id = project_id
        self.package_id = package_id
        self.revision_id = revision_id
        self.boundary_id = boundary_id
        self.requests: list[ModelRequest] = []

    def complete(self, request: ModelRequest) -> ModelResponse:
        self.requests.append(request)
        return ModelResponse(
            content=_sprint_planner_output(self.project_id, self.package_id, self.revision_id, self.boundary_id),
            exit_code=0,
            model="fake-sprint-planner",
        )


def test_main_tick_graph_topology_is_declared_in_edges_module():
    graph = build_main_tick_graph()

    assert graph.edges == MAIN_TICK_EDGES
    assert [edge.name for edge in MAIN_TICK_EDGES] == [
        "pm_interview_to_planning_subgraphs",
        "planning_subgraphs_to_scan",
        "scan_to_context",
        "context_to_ready",
        "ready_to_review",
        "review_to_finalize",
        "finalize_to_escalate",
        "escalate_to_code_audit_gate",
        "code_audit_gate_to_dispatch",
    ]
    assert [edge.source for edge in MAIN_TICK_EDGES] == [
        "pm_interview",
        "planning_subgraphs",
        "scan_code_maps",
        "assemble_task_contexts",
        "promote_ready_tasks",
        "review_worker_results",
        "finalize_subloops",
        "escalate_subloops",
        "gate_code_audits",
    ]


def test_main_tick_graph_runs_basic_actions(conn, config):
    project_id, task_id = _planned_task(conn, config)

    result = run_graph(
        conn,
        build_main_tick_graph(),
        state={"config": config, "project_id": project_id, "actor": "orchestrator"},
    )

    assert result.visited_nodes == [
        "pm_interview",
        "planning_subgraphs",
        "scan_code_maps",
        "assemble_task_contexts",
        "promote_ready_tasks",
        "review_worker_results",
        "finalize_subloops",
        "escalate_subloops",
        "gate_code_audits",
    ]
    assert [action["action_type"] for action in result.state["actions"]] == [
        "code_map.scan",
        "task_context.assemble",
        "task.ready",
    ]
    task = get_task(conn, task_id)
    assert task["status"] == "ready"
    assert task["context_bundle_id"] is not None

    events = list_trace_events(conn, graph_run_id=result.trace_context.graph_run_id)
    assert "node.started" in [event["event_type"] for event in events]
    assert [event["source"] for event in events if event["event_type"] == "node.started"] == [
        "main_tick.pm_interview",
        "main_tick.planning_subgraphs",
        "main_tick.scan_code_maps",
        "main_tick.assemble_task_contexts",
        "main_tick.promote_ready_tasks",
        "main_tick.review_worker_results",
        "main_tick.finalize_subloops",
        "main_tick.escalate_subloops",
        "main_tick.gate_code_audits",
    ]


def test_main_tick_graph_skips_dispatch_without_dispatch_flag(conn, config):
    project_id, _ = _planned_task(conn, config)

    result = run_graph(conn, build_main_tick_graph(), state={"config": config, "project_id": project_id})

    assert "dispatch_workers" not in result.visited_nodes
    assert "code_audit_gate_to_dispatch" not in result.selected_edges


def test_main_tick_creates_parent_review_for_completed_worker_team(conn, config):
    project_id, task_id = _planned_task(conn, config)
    team_id = create_worker_team(conn, config, task_id=task_id)
    team_task_ids = create_worker_team_tasks(
        conn,
        config,
        worker_team_id=team_id,
        specs=[
            WorkerTeamTaskSpec(title="Finished slice", goal="Do first slice.", owned_paths=["pkg"], acceptance_criteria=["first done"]),
            WorkerTeamTaskSpec(title="Stalled slice", goal="Do second slice.", owned_paths=["pkg"], acceptance_criteria=["second done"]),
        ],
    )
    complete_worker_team_task(conn, config, worker_team_task_id=team_task_ids[0], status="succeeded")
    complete_worker_team_task(conn, config, worker_team_task_id=team_task_ids[1], status="failed", blocker="missing evidence")
    complete_worker_team(conn, config, worker_team_id=team_id, status="failed")

    result = run_main_tick(conn, config, project_id=project_id)

    action = next(action for action in result.actions if action.action_type == "worker_team_review.create")
    assert action.metadata["review"]["recommended_action"] == "retry_some"
    assert action.metadata["policy_outcome"]["kind"] == "retryable_block"
    assert action.metadata["policy_outcome"]["owner"] == "worker_team"
    assert action.metadata["review"]["retry_internal_task_ids"] == [team_task_ids[1]]
    apply_action = next(action for action in result.actions if action.action_type == "worker_team_review.apply")
    assert apply_action.metadata["decision"] == "retry_some"
    assert apply_action.metadata["policy_outcome"]["kind"] == "retryable_block"
    team = list_worker_teams(conn, task_id=task_id)[0]
    assert team["status"] == "planning"
    assert "parent_review" not in team["metadata"]
    assert team["metadata"]["last_parent_review_decision"]["decision"] == "retry_some"
    assert team["metadata"]["pending_replan"]["retry_internal_task_ids"] == [team_task_ids[1]]
    team_tasks = list_worker_team_tasks(conn, team_id)
    assert [task["status"] for task in team_tasks] == ["succeeded", "failed"]


def test_main_tick_applies_existing_parent_review_for_stale_team_state(conn, config):
    project_id, task_id = _planned_task(conn, config)
    team_id = create_worker_team(conn, config, task_id=task_id)
    team_task_ids = create_worker_team_tasks(
        conn,
        config,
        worker_team_id=team_id,
        specs=[
            WorkerTeamTaskSpec(title="Finished slice", goal="Do first slice.", owned_paths=["pkg"], acceptance_criteria=["first done"]),
            WorkerTeamTaskSpec(title="Stalled slice", goal="Do second slice.", owned_paths=["pkg"], acceptance_criteria=["second done"]),
        ],
    )
    complete_worker_team_task(conn, config, worker_team_task_id=team_task_ids[0], status="succeeded")
    complete_worker_team_task(conn, config, worker_team_task_id=team_task_ids[1], status="failed", blocker="missing evidence")
    complete_worker_team(conn, config, worker_team_id=team_id, status="failed")
    create_worker_team_parent_review(conn, config, worker_team_id=team_id)

    result = run_main_tick(conn, config, project_id=project_id)

    resume_action = next(action for action in result.actions if action.action_type == "worker_team_review.resume")
    assert resume_action.metadata["review"]["recommended_action"] == "retry_some"
    assert resume_action.metadata["policy_outcome"]["kind"] == "retryable_block"
    apply_action = next(action for action in result.actions if action.action_type == "worker_team_review.apply")
    assert apply_action.metadata["decision"] == "retry_some"
    team = list_worker_teams(conn, task_id=task_id)[0]
    assert team["status"] == "planning"
    assert "parent_review" not in team["metadata"]
    assert team["metadata"]["pending_replan"]["retry_internal_task_ids"] == [team_task_ids[1]]


def test_main_tick_skips_parent_team_review_after_acceptance_was_applied(conn, config):
    project_id, task_id = _planned_task(conn, config)
    team_id = create_worker_team(conn, config, task_id=task_id)
    team_task_ids = create_worker_team_tasks(
        conn,
        config,
        worker_team_id=team_id,
        specs=[
            WorkerTeamTaskSpec(
                title="Finished slice",
                goal="Do first slice.",
                owned_paths=["pkg"],
                acceptance_criteria=["first done"],
            )
        ],
    )
    complete_worker_team_task(conn, config, worker_team_task_id=team_task_ids[0], status="succeeded")
    complete_worker_team(conn, config, worker_team_id=team_id, status="succeeded")

    first_result = run_main_tick(conn, config, project_id=project_id)

    first_apply = next(action for action in first_result.actions if action.action_type == "worker_team_review.apply")
    assert first_apply.metadata["decision"] == "accept"
    assert get_task(conn, task_id)["status"] == "needs_review"

    second_result = run_main_tick(conn, config, project_id=project_id)

    second_actions = [action.action_type for action in second_result.actions]
    assert "worker_team_review.skip" in second_actions
    assert "worker_team_review.create" not in second_actions
    assert "worker_team_review.apply" not in second_actions


def test_main_tick_applies_parent_review_retry_when_pm_clarification_is_unrelated(conn, config):
    project_id, task_id = _planned_task(conn, config)
    create_interview_turn(
        conn,
        config,
        InterviewTurnCreate(
            project_id=project_id,
            question="Which spreadsheet formula behavior should be preserved?",
            source="engineering_lead:worker-run-1",
        ),
    )
    team_id = create_worker_team(conn, config, task_id=task_id)
    team_task_ids = create_worker_team_tasks(
        conn,
        config,
        worker_team_id=team_id,
        specs=[
            WorkerTeamTaskSpec(title="Stalled slice", goal="Do first slice.", owned_paths=["pkg"], acceptance_criteria=["first done"]),
        ],
    )
    complete_worker_team_task(conn, config, worker_team_task_id=team_task_ids[0], status="failed", blocker="unclear requirements")
    complete_worker_team(conn, config, worker_team_id=team_id, status="failed")

    result = run_main_tick(conn, config, project_id=project_id)

    create_action = next(action for action in result.actions if action.action_type == "worker_team_review.create")
    assert create_action.metadata["review"]["recommended_action"] == "retry_all"
    assert create_action.metadata["policy_outcome"]["kind"] == "retryable_block"
    apply_action = next(action for action in result.actions if action.action_type == "worker_team_review.apply")
    assert apply_action.status == "done"
    team = list_worker_teams(conn, task_id=task_id)[0]
    assert team["status"] == "planning"
    assert "parent_review" not in team["metadata"]
    assert team["metadata"]["pending_replan"]["retry_internal_task_ids"] == team_task_ids
    team_tasks = list_worker_team_tasks(conn, team_id)
    assert [task["status"] for task in team_tasks] == ["failed"]


def test_main_tick_runs_architecture_council_after_requirements_approval(conn, config):
    project_id = make_project(conn, config)
    approve_project_requirements(conn, config, project_id)

    result = run_graph(
        conn,
        build_main_tick_graph(),
        state={"config": config, "project_id": project_id, "actor": "orchestrator"},
    )

    action = next(action for action in result.state["actions"] if action["action_type"] == "architecture_council.run")
    assert action["status"] == "done"
    assert action["target_id"] == project_id
    assert action["metadata"]["implementation_state"] == "skeleton_handoff"
    assert action["metadata"]["graph_name"] == "architecture_council"
    assert action["metadata"]["visited_nodes"] == [
        "pm_context_summary",
        "engineering_lead_analysis",
        "software_architect_proposal",
        "pm_constraints_review",
        "architecture_debate",
        "architecture_decision_record",
        "architecture_approval_gate",
    ]


def test_main_tick_architecture_council_persists_model_backed_architecture(conn, config):
    _copy_architecture_prompts(config)
    project_id = make_project(conn, config)
    approve_project_requirements(conn, config, project_id)
    client = ArchitectureRuntimeClient()

    result = run_main_tick(
        conn,
        config,
        project_id=project_id,
        architecture_client_factory=lambda: client,
        engineering_lead_client_factory=lambda: client,
    )

    action = next(action for action in result.actions if action.action_type == "architecture_council.run")
    assert action.status == "done"
    assert action.metadata["implementation_state"] == "model_backed_persistence"
    packages = list_architecture_packages(conn, project_id)
    assert len(packages) == 1
    assert packages[0]["summary"] == "Local supervised control-plane architecture."
    decisions = list_architecture_decisions(conn, project_id)
    assert [decision["title"] for decision in decisions] == ["Use modular Python domains with SQLite state"]
    boundaries = list_team_boundaries(conn, packages[0]["id"])
    assert [boundary["name"] for boundary in boundaries] == ["Planning"]
    reviews = list_architecture_reviews(conn, packages[0]["id"])
    assert [(review["reviewer_role"], review["verdict"]) for review in reviews] == [
        ("engineering_lead", "request_changes")
    ]
    assert [request.metadata["role"] for request in client.requests] == ["software_architect", "engineering_lead"]
    assert '"project_kind": "implementation"' in client.requests[0].prompt
    project_repo_path = conn.execute("SELECT repo_path FROM projects WHERE id = ?", (project_id,)).fetchone()["repo_path"]
    assert client.requests[0].working_directory == project_repo_path

    second = run_main_tick(
        conn,
        config,
        project_id=project_id,
        architecture_client_factory=lambda: client,
        engineering_lead_client_factory=lambda: client,
    )

    assert "architecture_council.run" not in [action.action_type for action in second.actions]
    assert len(list_architecture_packages(conn, project_id)) == 1


def test_main_tick_gates_architecture_reentry_after_review_changes(conn, config):
    project_id = make_project(conn, config)
    approve_project_requirements(conn, config, project_id)
    package_id = create_architecture_package(conn, config, package_create(project_id))
    create_architecture_review(
        conn,
        config,
        ArchitectureReviewCreate(
            architecture_package_id=package_id,
            reviewer_role="engineering_lead",
            verdict="request_changes",
            findings=["Clarify retention policy."],
            required_changes=["Operator must decide whether the package is acceptable."],
        ),
    )
    turn_id = create_interview_turn(
        conn,
        config,
        InterviewTurnCreate(
            project_id=project_id,
            question="What retention policy should architecture assume?",
            source=f"architecture_council:{project_id}:1",
        ),
    )
    answer_interview_turn(conn, config, turn_id, "Use compact normalized records by default.")

    result = run_main_tick(conn, config, project_id=project_id)

    action = next(action for action in result.actions if action.action_type == "architecture_council.review_required")
    assert action.status == "blocked"
    assert action.metadata == {
        "package_id": package_id,
        "reason": "model_review_required",
        "model_invocation_id": None,
        "required_changes": ["Operator must decide whether the package is acceptable."],
        "should_run": False,
        "available_actions": ["approve_package", "request_architecture_revision"],
        "review_verdict": "request_changes",
        "review_findings": ["Clarify retention policy."],
        "review_required_changes": ["Operator must decide whether the package is acceptable."],
        "review_risks": [],
        "recommended_action": "request_architecture_revision",
        "recommended_reason": "Engineering-lead review requested changes: Operator must decide whether the package is acceptable.",
    }


def test_main_tick_model_gate_can_authorize_architecture_reentry(conn, config):
    _copy_architecture_prompts(config)
    project_id = make_project(conn, config)
    approve_project_requirements(conn, config, project_id)
    package_id = create_architecture_package(conn, config, package_create(project_id))
    create_architecture_review(
        conn,
        config,
        ArchitectureReviewCreate(
            architecture_package_id=package_id,
            reviewer_role="engineering_lead",
            verdict="request_changes",
            findings=["Clarify retention policy."],
            required_changes=["Operator must decide whether the package is acceptable."],
        ),
    )
    turn_id = create_interview_turn(
        conn,
        config,
        InterviewTurnCreate(
            project_id=project_id,
            question="What retention policy should architecture assume?",
            source=f"architecture_council:{project_id}:1",
        ),
    )
    answer_interview_turn(conn, config, turn_id, "Use compact normalized records by default.")
    client = ArchitectureReentryRuntimeClient()

    result = run_main_tick(
        conn,
        config,
        project_id=project_id,
        architecture_client_factory=lambda: client,
        engineering_lead_client_factory=lambda: client,
    )

    action = next(action for action in result.actions if action.action_type == "architecture_council.run")
    assert action.metadata["implementation_state"] == "model_backed_persistence"
    assert len(list_architecture_packages(conn, project_id)) == 2
    assert [request.metadata["model_call"] for request in client.requests] == [
        "architecture_reentry_gate",
        "architecture_runtime",
        "architecture_runtime",
    ]


def test_main_tick_runs_sprint_planning_after_approved_architecture_revision(conn, config):
    project_id = make_project(conn, config)
    approve_project_requirements(conn, config, project_id)
    package_id = make_approved_package_for_project(conn, config, project_id)
    create_architecture_package_revision(
        conn,
        config,
        ArchitecturePackageRevisionCreate(architecture_package_id=package_id),
    )

    result = run_graph(
        conn,
        build_main_tick_graph(),
        state={"config": config, "project_id": project_id, "actor": "orchestrator"},
    )

    action = next(action for action in result.state["actions"] if action["action_type"] == "sprint_planning.run")
    assert action["status"] == "done"
    assert action["target_id"] == project_id
    assert action["metadata"]["implementation_state"] == "skeleton_handoff"
    assert action["metadata"]["graph_name"] == "sprint_planning"
    assert action["metadata"]["visited_nodes"] == [
        "review_project_goal",
        "review_architecture",
        "review_previous_sprint_results",
        "engineering_lead_generates_candidate_tasks",
        "pm_reviews_scope",
        "estimate_sprint_capacity",
        "assign_owners",
        "capability_requirement_extraction",
        "sprint_plan_approval",
    ]


def test_main_tick_approved_requirements_ignore_stale_pm_pending_turns(conn, config):
    project_id = make_project(conn, config)
    approve_project_requirements(conn, config, project_id)
    create_interview_turn(
        conn,
        config,
        InterviewTurnCreate(
            project_id=project_id,
            question="Who are the target users?",
            source="pm",
        ),
    )

    result = run_main_tick(conn, config, project_id=project_id)

    action_types = [action.action_type for action in result.actions]
    assert "pm_interview.receive_client_answer" not in action_types
    assert "architecture_council.run" in action_types


def test_main_tick_sprint_planning_ignores_newer_draft_when_approved_revision_exists(conn, config):
    project_id = make_project(conn, config)
    approve_project_requirements(conn, config, project_id)
    approved_package_id = make_approved_package_for_project(conn, config, project_id)
    create_architecture_package_revision(
        conn,
        config,
        ArchitecturePackageRevisionCreate(architecture_package_id=approved_package_id),
    )
    create_architecture_package(conn, config, package_create(project_id))

    result = run_main_tick(conn, config, project_id=project_id)

    action_types = [action.action_type for action in result.actions]
    assert "sprint_planning.run" in action_types
    assert "architecture_council.run" not in action_types


def test_main_tick_sprint_planning_persists_model_backed_draft_plan(conn, config):
    _copy_sprint_prompt(config)
    project_id = make_project(conn, config)
    approve_project_requirements(conn, config, project_id)
    package_id = make_approved_package_for_project(conn, config, project_id)
    revision_id = create_architecture_package_revision(
        conn,
        config,
        ArchitecturePackageRevisionCreate(architecture_package_id=package_id),
    )
    boundary_id = create_team_boundary(
        conn,
        config,
        TeamBoundaryCreate(
            architecture_package_id=package_id,
            name="Planning",
            responsibilities=["Planning services"],
            owned_paths=["asec/planning"],
            interfaces=["Graph nodes call planning services"],
        ),
    )
    client = SprintPlanningRuntimeClient(
        project_id=project_id,
        package_id=package_id,
        revision_id=revision_id,
        boundary_id=boundary_id,
    )

    result = run_main_tick(
        conn,
        config,
        project_id=project_id,
        sprint_planner_client_factory=lambda: client,
    )

    action = next(action for action in result.actions if action.action_type == "sprint_planning.run")
    assert action.status == "done"
    assert action.metadata["implementation_state"] == "model_backed_persistence"
    plans = list_sprint_plans(conn, project_id=project_id)
    assert len(plans) == 1
    assert plans[0]["architecture_package_id"] == package_id
    assert plans[0]["architecture_revision_id"] == revision_id
    assert plans[0]["goal"] == "Prepare model-backed sprint planning persistence."
    candidates = list_sprint_task_candidates(conn, sprint_plan_id=plans[0]["id"])
    assert [candidate["title"] for candidate in candidates] == ["Persist generated sprint plans"]
    assert candidates[0]["team_boundary_id"] == boundary_id
    reports = list_capability_check_reports(conn, sprint_plan_id=plans[0]["id"])
    assert len(reports) == 1
    assert client.requests[0].metadata == {"role": "sprint_planner", "model_call": "sprint_planning_runtime"}

    second = run_main_tick(
        conn,
        config,
        project_id=project_id,
        sprint_planner_client_factory=lambda: client,
    )

    assert "sprint_planning.run" not in [action.action_type for action in second.actions]
    assert len(list_sprint_plans(conn, project_id=project_id)) == 1


def test_main_tick_full_planning_path_promotes_approved_sprint_tasks(conn, config):
    _copy_architecture_prompts(config)
    _copy_sprint_prompt(config)
    project_id = make_project(conn, config)
    approve_project_requirements(conn, config, project_id)
    architecture_client = ArchitectureRuntimeClient()

    architecture_tick = run_main_tick(
        conn,
        config,
        project_id=project_id,
        architecture_client_factory=lambda: architecture_client,
        engineering_lead_client_factory=lambda: architecture_client,
    )

    assert [action.action_type for action in architecture_tick.actions if action.action_type.endswith(".run")] == [
        "architecture_council.run"
    ]
    package = list_architecture_packages(conn, project_id)[0]
    architecture_approval = approve_architecture_for_sprint_planning(
        conn,
        config,
        package["id"],
        actor="operator",
        reason="Architecture package is acceptable for sprint planning.",
    )
    boundary = list_team_boundaries(conn, package["id"])[0]
    sprint_client = SprintPlanningRuntimeClient(
        project_id=project_id,
        package_id=package["id"],
        revision_id=architecture_approval.revision_id,
        boundary_id=boundary["id"],
    )

    sprint_tick = run_main_tick(
        conn,
        config,
        project_id=project_id,
        sprint_planner_client_factory=lambda: sprint_client,
    )

    assert [action.action_type for action in sprint_tick.actions if action.action_type.endswith(".run")] == [
        "sprint_planning.run"
    ]
    plan = list_sprint_plans(conn, project_id=project_id)[0]
    candidates = list_sprint_task_candidates(conn, sprint_plan_id=plan["id"])
    assert [candidate["status"] for candidate in candidates] == ["draft"]

    sprint_approval = approve_sprint_for_execution(
        conn,
        config,
        plan["id"],
        actor="operator",
        reason="Sprint scope is ready for execution.",
    )

    assert len(sprint_approval.task_ids) == 1
    task = get_task(conn, sprint_approval.task_ids[0])
    assert task["project_id"] == project_id
    assert task["sprint_id"] == plan["id"]
    assert task["status"] == "planned"
    assert get_task(conn, sprint_approval.task_ids[0])["title"] == "Persist generated sprint plans"
    assert list_sprint_task_candidates(conn, sprint_plan_id=plan["id"])[0]["status"] == "promoted"

    second_architecture_approval = approve_architecture_for_sprint_planning(conn, config, package["id"])
    second_sprint_approval = approve_sprint_for_execution(conn, config, plan["id"])
    second_tick = run_main_tick(conn, config, project_id=project_id)

    assert second_architecture_approval.revision_id == architecture_approval.revision_id
    assert second_architecture_approval.revision_created is False
    assert second_sprint_approval.task_ids == sprint_approval.task_ids
    assert "architecture_council.run" not in [action.action_type for action in second_tick.actions]
    assert "sprint_planning.run" not in [action.action_type for action in second_tick.actions]


def test_main_tick_graph_action_order_matches_tick_entrypoint_for_basic_case(conn, config):
    graph_project_id, _ = _planned_task(conn, config)
    graph_result = run_graph(
        conn,
        build_main_tick_graph(),
        state={"config": config, "project_id": graph_project_id, "actor": "orchestrator"},
    )

    shutil.rmtree(config.root / "pkg")
    tick_project_id, _ = _planned_task(conn, config)
    tick_result = run_main_tick(conn, config, project_id=tick_project_id)

    assert [action["action_type"] for action in graph_result.state["actions"]] == [
        action.action_type for action in tick_result.actions
    ]


def _architect_output() -> str:
    return """
{
  "architecture_package": {
    "summary": "Local supervised control-plane architecture.",
    "stack_direction": "Python domain modules with CLI and future UI interfaces",
    "data_model_direction": "SQLite/PostgreSQL-compatible relational state behind repositories",
    "api_boundaries": ["Interfaces call runtime app services", "Graph nodes call planning and worker services"],
    "testing_strategy": "Domain tests plus main tick integration tests for graph handoffs",
    "deployment_assumptions": ["Local development container"],
    "security_assumptions": ["No secrets in prompts", "Human approval gates for sensitive actions"],
    "observability_assumptions": ["Trace graph nodes and model invocations"],
    "integration_list": ["Codex CLI model client"]
  },
  "adrs": [
    {
      "title": "Use modular Python domains with SQLite state",
      "context": "The project needs a local supervised development control plane.",
      "decision": "Keep domain services in Python and persist structured state through repository modules.",
      "consequences": "The runtime remains local-first while keeping storage swappable.",
      "alternatives_considered": ["Single monolithic CLI file", "Immediate web service rewrite"],
      "owner": "architect",
      "status": "proposed"
    }
  ],
  "team_boundaries": [
    {
      "name": "Planning",
      "responsibilities": ["Requirements, architecture, sprint planning"],
      "owned_paths": ["asec/planning"],
      "interfaces": ["Planning services called by graph nodes"],
      "dependencies": ["control", "monitoring"],
      "risks": ["Planning services can become too broad"]
    }
  ],
  "risks": ["Architecture still requires human approval before sprint planning."],
  "approval_readiness": {
    "ready": true,
    "blockers": [],
    "required_reviews": ["engineering_lead"]
  },
  "next_action": "request_engineering_lead_review"
}
"""


def _copy_architecture_prompts(config) -> None:
    config.prompts_dir.mkdir(parents=True, exist_ok=True)
    for name in ["software_architect.md", "engineering_lead.md", "architecture_reentry_gate.md"]:
        (config.prompts_dir / name).write_text(Path("prompts", name).read_text(encoding="utf-8"), encoding="utf-8")


def _copy_sprint_prompt(config) -> None:
    config.prompts_dir.mkdir(parents=True, exist_ok=True)
    (config.prompts_dir / "sprint_planner.md").write_text(
        Path("prompts", "sprint_planner.md").read_text(encoding="utf-8"),
        encoding="utf-8",
    )


def _sprint_planner_output(project_id: str, package_id: str, revision_id: str, boundary_id: str) -> str:
    return f"""
{{
  "sprint_plan": {{
    "project_id": "{project_id}",
    "architecture_package_id": "{package_id}",
    "architecture_revision_id": "{revision_id}",
    "number": 1,
    "goal": "Prepare model-backed sprint planning persistence.",
    "capacity_budget": "one bounded planning task",
    "token_budget": 1000
  }},
  "task_candidates": [
    {{
      "title": "Persist generated sprint plans",
      "goal": "Create draft sprint plans, task candidates, and capability reports from sprint planner output.",
      "owner_role": "planning",
      "team_boundary_id": "{boundary_id}",
      "owned_paths": ["asec/planning"],
      "dependencies": [],
      "required_capabilities": ["pytest"],
      "acceptance_criteria": ["generated sprint plan is persisted as draft"],
      "test_expectations": ["pytest tests/graph/test_main_graph_nodes.py"],
      "risk_notes": ["keep sprint approval as a human gate"]
    }}
  ],
  "capability_review": {{
    "required_capabilities": ["pytest"],
    "known_gaps": [],
    "waiver_recommendations": []
  }},
  "risks": ["Draft plans must not be promoted automatically."],
  "next_action": "create_draft_sprint_plan"
}}
"""


def _engineering_lead_output() -> str:
    return """
{
  "review": {
    "reviewer_role": "engineering_lead",
    "verdict": "request_changes",
    "findings": ["Testing strategy should name migration and repository coverage."],
    "required_changes": ["Add migration/repository test expectations before human approval."],
    "risks": ["Storage compatibility can drift without explicit tests."]
  },
  "architecture_alignment": {
    "aligned": false,
    "concerns": ["Repository migration expectations need more detail."]
  },
  "team_boundary_feedback": [
    {
      "name": "Planning",
      "concerns": [],
      "suggested_changes": ["Keep prompt development out of runtime planning services."]
    }
  ],
  "sprint_planning_readiness": {
    "ready": false,
    "blockers": ["Human architecture approval is still required."]
  },
  "questions_for_pm": [],
  "next_action": "operator_architecture_approval"
}
"""
