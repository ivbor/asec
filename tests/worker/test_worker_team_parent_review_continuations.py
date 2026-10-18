from __future__ import annotations

import asyncio

from asec.control.states import transition_task
from asec.control.tasks import get_task
from asec.model_clients.base import ModelResponse
from asec.worker.team_specs import WorkerTeamTaskSpec
from asec.worker.tool_contracts import MAX_READ_ONLY_ANALYSIS_READ_FILE_REQUESTS, MAX_WORKER_READ_FILE_REQUESTS
from asec.worker.models import WorkerRunCreate
from asec.worker.worker_subloops import (
    create_worker_subloop,
    get_worker_subloop,
    list_worker_attempts,
    record_worker_attempt,
    run_worker_subloop_until_terminal_async,
)
from asec.worker.workers import create_worker_run
from asec.worker.worker_teams import (
    _continue_worker_team_tasks,
    apply_worker_team_parent_review as apply_worker_team_parent_review_async,
    complete_worker_team,
    complete_worker_team_task,
    create_worker_team,
    create_worker_team_parent_review as create_worker_team_parent_review_async,
    create_worker_team_tasks,
    list_ready_worker_team_tasks,
    list_worker_team_tasks,
    list_worker_teams,
    replan_worker_team_if_requested as replan_worker_team_if_requested_async,
)
from tests.worker.dispatcher_helpers import create_ready_dispatch_task


def create_worker_team_parent_review(*args, **kwargs):
    return asyncio.run(create_worker_team_parent_review_async(*args, **kwargs))


def apply_worker_team_parent_review(*args, **kwargs):
    return asyncio.run(apply_worker_team_parent_review_async(*args, **kwargs))


def replan_worker_team_if_requested(*args, **kwargs):
    return asyncio.run(replan_worker_team_if_requested_async(*args, **kwargs))


class ImplementationRepairClassifier:
    async def complete(self, request):
        return ModelResponse(
            content='{"failure_subtype":"missing_export","reason":"focused pytest shows a missing implementation"}',
            exit_code=0,
            model="fake-failure-classifier",
        )


class UnexpectedWorkerModelCall:
    requests: list = []

    async def complete(self, request):
        self.requests.append(request)
        raise AssertionError("proof-shape-only retry should be settled without another worker model call")


def test_parent_validation_repair_continues_without_model_replan(conn, config):
    task_id = create_ready_dispatch_task(conn, config, "pkg", "Build feature")
    team_id = create_worker_team(conn, config, task_id=task_id)
    implementation_id, validation_id = create_worker_team_tasks(
        conn,
        config,
        worker_team_id=team_id,
        specs=[
            WorkerTeamTaskSpec(
                title="Implementation slice",
                goal="Implement the feature.",
                owned_paths=["pkg"],
                acceptance_criteria=["feature works"],
                metadata={"validation_scope": "deferred_parent", "estimated_writes": 1},
            ),
            WorkerTeamTaskSpec(
                title="Run Parent Acceptance Validation",
                goal="Run parent specs.",
                owned_paths=["pkg"],
                acceptance_criteria=["parent specs pass"],
                test_expectations=["python -m pytest specs"],
                dependencies=["Implementation slice"],
                metadata={"validation_scope": "parent", "verification_only": True, "estimated_writes": 0},
            ),
        ],
    )
    complete_worker_team_task(conn, config, worker_team_task_id=implementation_id, status="succeeded")
    complete_worker_team_task(
        conn,
        config,
        worker_team_task_id=validation_id,
        status="failed",
        blocker=(
            "tool request failed (command_failed): stdout=specs/spec_feature.py FF [100%]\n"
            "E AssertionError: expected repaired behavior\n"
            "FAILED specs/spec_feature.py::test_feature"
        ),
    )
    complete_worker_team(conn, config, worker_team_id=team_id, status="failed")
    transition_task(conn, config, task_id=task_id, new_status="running")
    transition_task(conn, config, task_id=task_id, new_status="needs_review")
    apply_worker_team_parent_review(conn, config, worker_team_id=team_id, decision="retry_some")

    class UnexpectedModelCall:
        async def complete(self, request):
            raise AssertionError("parent validation repair should continue without model replan")

    replacement_ids = replan_worker_team_if_requested(
        conn,
        config,
        worker_team_id=team_id,
        team_lead_client=UnexpectedModelCall(),
    )

    assert len(replacement_ids) == 1
    team = list_worker_teams(conn, task_id=task_id)[0]
    assert "pending_replan" not in team["metadata"]
    assert team["metadata"]["replan_history"][0]["status"] == "continued_parent_validation_retry"
    tasks = list_worker_team_tasks(conn, team_id)
    assert [task["status"] for task in tasks] == ["succeeded", "skipped", "pending"]
    repair = tasks[2]
    assert repair["title"] == "Repair Parent Acceptance Failure continuation"
    assert repair["metadata"]["continued_from_worker_team_task_id"] == validation_id
    assert repair["metadata"]["repair_task_for_worker_team_task_id"] == validation_id
    assert repair["metadata"]["validation_scope"] == "deferred_parent"
    assert repair["metadata"]["verification_only"] is False
    assert repair["metadata"]["estimated_writes"] == 1
    assert repair["metadata"]["task_intent"]["requires_code_change"] is True
    assert "Repair the implementation defect revealed by parent acceptance validation" in repair["goal"]


def test_parent_validation_continuation_proof_shape_loop_finishes_without_live_retry(conn, config):
    task_id = create_ready_dispatch_task(
        conn,
        config,
        "billing_platform",
        "Enterprise billing stress regression",
        acceptance_criteria=["billing contract behavior is proven by parent validation"],
    )
    team_id = create_worker_team(conn, config, task_id=task_id)
    foundation_id, dependent_id = create_worker_team_tasks(
        conn,
        config,
        worker_team_id=team_id,
        specs=[
            WorkerTeamTaskSpec(
                title="Implement billing entity contracts",
                goal="Implement the shared billing entity contracts.",
                owned_paths=["billing_platform"],
                acceptance_criteria=["billing entity contracts are implemented"],
                metadata={
                    "validation_scope": "deferred_parent",
                    "estimated_writes": 2,
                    "prior_changed_files": ["billing_platform/entities.py"],
                    "task_intent": {
                        "task_kind": "implementation",
                        "deliverable_types": ["code_change"],
                        "requires_code_change": True,
                    },
                },
            ),
            WorkerTeamTaskSpec(
                title="Implement subscription proration",
                goal="Implement proration after billing contracts exist.",
                owned_paths=["billing_platform"],
                acceptance_criteria=["subscription proration uses billing contracts"],
                dependencies=["Implement billing entity contracts"],
                metadata={"validation_scope": "deferred_parent", "estimated_writes": 2},
            ),
        ],
    )
    continuation_id = _continue_worker_team_tasks(
        conn,
        config,
        worker_team_id=team_id,
        retry_internal_task_ids=[foundation_id],
        review={
            "reason": "verify prior billing contract changes before dependents can run",
            "retry_policies": {foundation_id: {"mode": "validation_only", "retryable": True}},
        },
        actor="team_lead",
    )[0]
    continuation = list_worker_team_tasks(conn, team_id)[2]
    assert continuation["id"] == continuation_id
    assert continuation["metadata"]["verification_only"] is True
    assert continuation["metadata"]["prior_changed_files"] == ["billing_platform/entities.py"]

    subloop_id = create_worker_subloop(
        conn,
        config,
        task_id=task_id,
        metadata={"worker_team_id": team_id, "worker_team_task_id": continuation_id},
    )
    failures = [
        "result_contract_error: worker claimed acceptance coverage outside assigned task criteria: parent billing validation",
        "result_contract_error: deliverable D1 claimed satisfied analysis_report without prose evidence",
    ]
    for _ in range(2):
        run_id = create_worker_run(conn, config, WorkerRunCreate(task_id=task_id), actor="worker")
        record_worker_attempt(
            conn,
            config,
            worker_subloop_id=subloop_id,
            worker_run_id=run_id,
            status="retry_requested",
            metadata={
                "changed_files": [],
                "prior_changed_files": ["billing_platform/entities.py"],
                "failure_count": len(failures),
                "failures": failures,
                "validation_scope": "deferred_parent",
                "worker_team_task_id": continuation_id,
                "worker_team_task_metadata": continuation["metadata"],
            },
        )

    client = UnexpectedWorkerModelCall()
    result = asyncio.run(run_worker_subloop_until_terminal_async(conn, config, worker_subloop_id=subloop_id, client=client))

    attempts = list_worker_attempts(conn, subloop_id)
    ready = [task["id"] for task in list_ready_worker_team_tasks(conn, team_id)]
    assert result.status == "succeeded"
    assert get_worker_subloop(conn, subloop_id)["status"] == "succeeded"
    assert attempts[-1]["status"] == "succeeded"
    assert "parent-synthesized proof" in attempts[-1]["critique"]
    assert client.requests == []
    assert dependent_id not in ready


def test_result_contract_blocked_prerequisite_continues_before_dependents(conn, config):
    task_id = create_ready_dispatch_task(conn, config, "billing_platform", "Build billing platform")
    team_id = create_worker_team(conn, config, task_id=task_id)
    contract_id, validation_id = create_worker_team_tasks(
        conn,
        config,
        worker_team_id=team_id,
        specs=[
            WorkerTeamTaskSpec(
                title="Publish billing entity and error contracts",
                goal="Publish public contracts.",
                owned_paths=["billing_platform"],
                acceptance_criteria=["contracts are importable"],
                metadata={"validation_scope": "deferred_parent", "estimated_writes": 2},
            ),
            WorkerTeamTaskSpec(
                title="Implement entity validation and reference checks",
                goal="Implement validation.",
                owned_paths=["billing_platform"],
                acceptance_criteria=["validation works"],
                dependencies=["Publish billing entity and error contracts"],
                metadata={"validation_scope": "deferred_parent", "estimated_writes": 2},
            ),
        ],
    )
    complete_worker_team_task(
        conn,
        config,
        worker_team_task_id=contract_id,
        status="blocked",
        blocker=(
            "result_contract_error: worker claimed acceptance coverage outside assigned task criteria; "
            "result_contract_error: deliverable D1 claimed satisfied code_change without recorded changed files"
        ),
    )
    complete_worker_team(conn, config, worker_team_id=team_id, status="blocked")
    transition_task(conn, config, task_id=task_id, new_status="running")
    transition_task(conn, config, task_id=task_id, new_status="needs_review")

    review = apply_worker_team_parent_review(conn, config, worker_team_id=team_id)

    assert review["recommended_action"] == "continue_some"

    tasks = list_worker_team_tasks(conn, team_id)
    assert [task["status"] for task in tasks] == ["skipped", "pending", "pending"]
    continuation = tasks[2]
    assert continuation["metadata"]["continued_from_worker_team_task_id"] == contract_id
    assert continuation["metadata"]["retry_mode"] == "same_slice"
    ready = [task["id"] for task in list_ready_worker_team_tasks(conn, team_id)]
    assert ready == [continuation["id"]]
    assert validation_id not in ready


def test_blocked_continuation_keeps_downstream_dependents_blocked(conn, config):
    task_id = create_ready_dispatch_task(conn, config, "billing_platform", "Build billing platform")
    team_id = create_worker_team(conn, config, task_id=task_id)
    foundation_id, dependent_id = create_worker_team_tasks(
        conn,
        config,
        worker_team_id=team_id,
        specs=[
            WorkerTeamTaskSpec(
                title="Implement entity validation and domain contracts",
                goal="Implement foundation.",
                owned_paths=["billing_platform"],
                acceptance_criteria=["foundation works"],
                metadata={"validation_scope": "deferred_parent", "estimated_writes": 2},
            ),
            WorkerTeamTaskSpec(
                title="Implement daily subscription proration",
                goal="Implement proration.",
                owned_paths=["billing_platform"],
                acceptance_criteria=["proration works"],
                dependencies=["Implement entity validation and domain contracts"],
                metadata={"validation_scope": "deferred_parent", "estimated_writes": 2},
            ),
        ],
    )
    continuation_id = _continue_worker_team_tasks(
        conn,
        config,
        worker_team_id=team_id,
        retry_internal_task_ids=[foundation_id],
        review={"reason": "continue foundation"},
        actor="team_lead",
    )[0]
    complete_worker_team_task(
        conn,
        config,
        worker_team_task_id=continuation_id,
        status="blocked",
        blocker="verification contract still unproven",
    )

    ready = [task["id"] for task in list_ready_worker_team_tasks(conn, team_id)]

    assert ready == []
    assert dependent_id not in ready

    complete_worker_team_task(conn, config, worker_team_task_id=continuation_id, status="succeeded")

    ready_after_repair = [task["id"] for task in list_ready_worker_team_tasks(conn, team_id)]

    assert ready_after_repair == [dependent_id]


def test_worker_team_parent_review_recommends_retry_all_when_every_slice_stalls(conn, config):
    task_id = create_ready_dispatch_task(conn, config, "pkg", "Task one")
    team_id = create_worker_team(conn, config, task_id=task_id)
    team_task_ids = create_worker_team_tasks(
        conn,
        config,
        worker_team_id=team_id,
        specs=[
            WorkerTeamTaskSpec(title="First stalled slice", goal="Do first slice.", owned_paths=["pkg"], acceptance_criteria=["first done"]),
            WorkerTeamTaskSpec(title="Second stalled slice", goal="Do second slice.", owned_paths=["pkg"], acceptance_criteria=["second done"]),
        ],
    )
    complete_worker_team_task(conn, config, worker_team_task_id=team_task_ids[0], status="blocked", blocker="missing input")
    complete_worker_team_task(conn, config, worker_team_task_id=team_task_ids[1], status="failed", blocker="test evidence missing")
    complete_worker_team(conn, config, worker_team_id=team_id, status="failed")

    review = create_worker_team_parent_review(conn, config, worker_team_id=team_id)

    assert review["recommended_action"] == "retry_all"
    assert review["policy_outcome"]["kind"] == "retryable_block"
    assert review["policy_outcome"]["owner"] == "worker_team"
    assert review["policy_outcome"]["retryable"] is True
    assert set(review["retry_internal_task_ids"]) == set(team_task_ids)
    assert review["accepted_internal_task_ids"] == []


def test_worker_team_parent_review_retry_all_excludes_pending_slices(conn, config):
    task_id = create_ready_dispatch_task(conn, config, "pkg", "Task one")
    team_id = create_worker_team(conn, config, task_id=task_id)
    team_task_ids = create_worker_team_tasks(
        conn,
        config,
        worker_team_id=team_id,
        specs=[
            WorkerTeamTaskSpec(title="Failed first slice", goal="Do first slice.", owned_paths=["pkg"], acceptance_criteria=["first done"]),
            WorkerTeamTaskSpec(title="Unstarted second slice", goal="Do second slice.", owned_paths=["pkg"], acceptance_criteria=["second done"]),
        ],
    )
    complete_worker_team_task(conn, config, worker_team_task_id=team_task_ids[0], status="failed", blocker="test evidence missing")
    complete_worker_team(conn, config, worker_team_id=team_id, status="failed")

    review = create_worker_team_parent_review(conn, config, worker_team_id=team_id)

    assert review["recommended_action"] == "retry_all"
    assert review["retry_internal_task_ids"] == [team_task_ids[0]]


def test_apply_worker_team_parent_review_retry_some_reopens_only_stalled_slices(conn, config):
    task_id = create_ready_dispatch_task(conn, config, "pkg", "Task one")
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
    failed_subloop_id = create_worker_subloop(
        conn,
        config,
        task_id=task_id,
        metadata={"worker_team_id": team_id, "worker_team_task_id": team_task_ids[1]},
    )
    complete_worker_team_task(
        conn,
        config,
        worker_team_task_id=team_task_ids[1],
        status="failed",
        worker_subloop_id=failed_subloop_id,
        blocker="missing evidence",
    )
    complete_worker_team(conn, config, worker_team_id=team_id, status="failed")
    transition_task(conn, config, task_id=task_id, new_status="running")
    transition_task(conn, config, task_id=task_id, new_status="needs_review")

    review = apply_worker_team_parent_review(conn, config, worker_team_id=team_id, decision="retry_some")

    assert review["recommended_action"] == "retry_some"
    team = list_worker_teams(conn, task_id=task_id)[0]
    assert team["status"] == "planning"
    assert "parent_review" not in team["metadata"]
    assert team["metadata"]["pending_replan"]["retry_internal_task_ids"] == [team_task_ids[1]]
    assert team["metadata"]["last_parent_review_decision"]["decision"] == "retry_some"
    assert team["metadata"]["last_parent_review_decision"]["policy_outcome"]["kind"] == "retryable_block"
    tasks = list_worker_team_tasks(conn, team_id)
    assert tasks[0]["status"] == "succeeded"
    assert tasks[1]["status"] == "failed"
    assert tasks[1]["worker_subloop_id"] == failed_subloop_id
    assert tasks[1]["blocker"] == "missing evidence"
    assert get_task(conn, task_id)["status"] == "running"


def test_apply_worker_team_parent_review_continue_some_appends_same_slice_without_replan(conn, config):
    task_id = create_ready_dispatch_task(conn, config, "pkg", "Task one")
    team_id = create_worker_team(conn, config, task_id=task_id)
    team_task_ids = create_worker_team_tasks(
        conn,
        config,
        worker_team_id=team_id,
        specs=[
            WorkerTeamTaskSpec(title="Finished slice", goal="Do first slice.", owned_paths=["pkg"], acceptance_criteria=["first done"]),
            WorkerTeamTaskSpec(
                title="Inspect slice",
                goal="Inspect the current implementation.",
                owned_paths=["pkg"],
                acceptance_criteria=["findings reported"],
                metadata={"estimated_writes": 0},
            ),
        ],
    )
    complete_worker_team_task(conn, config, worker_team_task_id=team_task_ids[0], status="succeeded")
    complete_worker_team_task(
        conn,
        config,
        worker_team_task_id=team_task_ids[1],
        status="failed",
        blocker="read_file request limit exceeded after focused read attempts",
    )
    complete_worker_team(conn, config, worker_team_id=team_id, status="failed")
    transition_task(conn, config, task_id=task_id, new_status="running")
    transition_task(conn, config, task_id=task_id, new_status="needs_review")

    review = apply_worker_team_parent_review(conn, config, worker_team_id=team_id)

    assert review["recommended_action"] == "continue_some"
    team = list_worker_teams(conn, task_id=task_id)[0]
    assert team["status"] == "planning"
    assert "pending_replan" not in team["metadata"]
    assert team["metadata"]["last_parent_review_decision"]["decision"] == "continue_some"
    tasks = list_worker_team_tasks(conn, team_id)
    assert [task["status"] for task in tasks] == ["succeeded", "skipped", "pending"]
    assert tasks[2]["title"] == "Inspect slice continuation"
    assert tasks[2]["metadata"]["continued_from_worker_team_task_id"] == team_task_ids[1]
    assert tasks[2]["metadata"]["max_read_file_requests"] == MAX_READ_ONLY_ANALYSIS_READ_FILE_REQUESTS
    assert get_task(conn, task_id)["status"] == "running"


def test_implementation_repair_continues_same_slice_without_model_replan(conn, config):
    task_id = create_ready_dispatch_task(conn, config, "pkg", "Repair bounded implementation failure")
    team_id = create_worker_team(conn, config, task_id=task_id)
    team_task_ids = create_worker_team_tasks(
        conn,
        config,
        worker_team_id=team_id,
        specs=[
            WorkerTeamTaskSpec(
                title="Finished foundation",
                goal="Implement the foundation.",
                owned_paths=["pkg"],
                acceptance_criteria=["foundation works"],
                metadata={"estimated_writes": 1, "validation_scope": "deferred_parent"},
            ),
            WorkerTeamTaskSpec(
                title="Referential integrity",
                goal="Repair referential integrity.",
                owned_paths=["pkg"],
                acceptance_criteria=["referential integrity works"],
                metadata={"estimated_writes": 2, "validation_scope": "deferred_parent"},
            ),
        ],
    )
    complete_worker_team_task(conn, config, worker_team_task_id=team_task_ids[0], status="succeeded")
    complete_worker_team_task(
        conn,
        config,
        worker_team_task_id=team_task_ids[1],
        status="failed",
        blocker=(
            "tool request failed (command_failed): stdout=FAILED specs/spec_pkg.py::test_referential_integrity\n"
            "E ImportError: cannot import name validate_references"
        ),
    )
    complete_worker_team(conn, config, worker_team_id=team_id, status="failed")
    transition_task(conn, config, task_id=task_id, new_status="running")
    transition_task(conn, config, task_id=task_id, new_status="needs_review")

    review = create_worker_team_parent_review(
        conn,
        config,
        worker_team_id=team_id,
        failure_classifier_client=ImplementationRepairClassifier(),
    )
    assert review["recommended_action"] == "continue_some"
    assert review["retry_policies"][team_task_ids[1]]["mode"] == "implementation_repair"

    applied = apply_worker_team_parent_review(conn, config, worker_team_id=team_id)

    assert applied["recommended_action"] == "continue_some"
    team = list_worker_teams(conn, task_id=task_id)[0]
    assert "pending_replan" not in team["metadata"]
    tasks = list_worker_team_tasks(conn, team_id)
    assert [task["status"] for task in tasks] == ["succeeded", "skipped", "pending"]
    repair = tasks[2]
    assert repair["title"] == "Referential integrity continuation"
    assert repair["metadata"]["continued_from_worker_team_task_id"] == team_task_ids[1]
    assert repair["metadata"]["retry_mode"] == "implementation_repair"
    assert repair["metadata"]["estimated_writes"] == 2
    assert repair["metadata"]["task_intent"]["requires_code_change"] is True
    assert repair["goal"].startswith("Repair the implementation failure in this slice.")


def test_implementation_repair_overrides_verification_continuation_heuristic(conn, config):
    task_id = create_ready_dispatch_task(conn, config, "pkg", "Repair broken implementation")
    team_id = create_worker_team(conn, config, task_id=task_id)
    task_ids = create_worker_team_tasks(
        conn,
        config,
        worker_team_id=team_id,
        specs=[
            WorkerTeamTaskSpec(
                title="Repair slice",
                goal="Repair the implementation contract.",
                owned_paths=["pkg"],
                acceptance_criteria=["the implementation contract is repaired"],
                metadata={
                    "estimated_writes": 0,
                    "task_intent": {
                        "task_kind": "implementation",
                        "deliverable_types": ["code_change"],
                        "requires_code_change": True,
                    },
                },
            ),
        ],
    )
    complete_worker_team_task(
        conn,
        config,
        worker_team_task_id=task_ids[0],
        status="failed",
        blocker="test command failed after an incomplete implementation",
    )

    _continue_worker_team_tasks(
        conn,
        config,
        worker_team_id=team_id,
        retry_internal_task_ids=task_ids,
        review={
            "reason": "repair the implementation contract, then run focused validation",
            "retry_policies": {
                task_ids[0]: {
                    "blocker_type": "implementation_repair",
                    "mode": "implementation_repair",
                    "retryable": True,
                },
            },
        },
        actor="team_lead",
    )

    continuation = list_worker_team_tasks(conn, team_id)[1]
    metadata = continuation["metadata"]
    assert metadata["verification_only"] is False
    assert metadata["implementation_pressure"] is True
    assert metadata["estimated_writes"] == 1
    assert metadata["max_read_file_requests"] == MAX_WORKER_READ_FILE_REQUESTS
    assert metadata["task_intent"]["requires_code_change"] is True
    assert continuation["goal"].startswith("Repair the implementation failure in this slice.")
    assert continuation["metadata"]["repair_failure"].startswith("test command failed")

    repair_task_id = continuation["id"]
    reused = _continue_worker_team_tasks(
        conn,
        config,
        worker_team_id=team_id,
        retry_internal_task_ids=[repair_task_id],
        review={
            "reason": "retry the focused repair",
            "retry_policies": {
                repair_task_id: {
                    "blocker_type": "implementation_repair",
                    "mode": "implementation_repair",
                    "retryable": True,
                },
            },
        },
        actor="team_lead",
    )
    assert reused == [repair_task_id]
    assert len(list_worker_team_tasks(conn, team_id)) == 2


def test_continue_some_reuses_existing_continuation_task(conn, config):
    task_id = create_ready_dispatch_task(conn, config, "pkg", "Retry continued documentation")
    team_id = create_worker_team(conn, config, task_id=task_id)
    task_ids = create_worker_team_tasks(
        conn,
        config,
        worker_team_id=team_id,
        specs=[
            WorkerTeamTaskSpec(
                title="Document CLI contract",
                goal="Document the CLI contract.",
                owned_paths=["README.md"],
                acceptance_criteria=["README documents the CLI contract"],
                metadata={"estimated_writes": 1},
            ),
        ],
    )
    complete_worker_team_task(
        conn,
        config,
        worker_team_task_id=task_ids[0],
        status="failed",
        blocker="documentation still needs review evidence",
    )
    first_continuation_ids = _continue_worker_team_tasks(
        conn,
        config,
        worker_team_id=team_id,
        retry_internal_task_ids=task_ids,
        review={"reason": "continue documentation repair"},
        actor="team_lead",
    )
    continuation_id = first_continuation_ids[0]
    complete_worker_team_task(
        conn,
        config,
        worker_team_task_id=continuation_id,
        status="failed",
        blocker="documentation still needs review evidence",
    )

    reused_ids = _continue_worker_team_tasks(
        conn,
        config,
        worker_team_id=team_id,
        retry_internal_task_ids=[continuation_id],
        review={"reason": "continue documentation repair again"},
        actor="team_lead",
    )

    tasks = list_worker_team_tasks(conn, team_id)
    assert reused_ids == [continuation_id]
    assert len(tasks) == 2
    assert tasks[1]["status"] == "pending"
    assert tasks[1]["worker_subloop_id"] is None
    assert not any("continuation continuation" in task["title"] for task in tasks)
    assert list_worker_team_tasks(conn, team_id)[1]["status"] == "pending"


def test_apply_continue_some_blocks_failed_existing_continuation(conn, config):
    task_id = create_ready_dispatch_task(conn, config, "pkg", "Stop repeated continuation")
    team_id = create_worker_team(conn, config, task_id=task_id)
    task_ids = create_worker_team_tasks(
        conn,
        config,
        worker_team_id=team_id,
        specs=[
            WorkerTeamTaskSpec(
                title="Completed foundation",
                goal="Complete foundation.",
                owned_paths=["pkg"],
                acceptance_criteria=["foundation works"],
                metadata={"estimated_writes": 1, "validation_scope": "deferred_parent"},
            ),
            WorkerTeamTaskSpec(
                title="Repair payout state",
                goal="Repair payout state.",
                owned_paths=["pkg"],
                acceptance_criteria=["payout state works"],
                metadata={"estimated_writes": 1, "validation_scope": "deferred_parent"},
            ),
        ],
    )
    complete_worker_team_task(conn, config, worker_team_task_id=task_ids[0], status="succeeded")
    complete_worker_team_task(
        conn,
        config,
        worker_team_task_id=task_ids[1],
        status="failed",
        blocker="implementation still fails payout acceptance",
    )
    first_continuation_ids = _continue_worker_team_tasks(
        conn,
        config,
        worker_team_id=team_id,
        retry_internal_task_ids=[task_ids[1]],
        review={"reason": "continue payout repair"},
        actor="team_lead",
    )
    continuation_id = first_continuation_ids[0]
    complete_worker_team_task(
        conn,
        config,
        worker_team_task_id=continuation_id,
        status="failed",
        blocker="implementation still fails payout acceptance",
    )
    complete_worker_team(conn, config, worker_team_id=team_id, status="failed")
    transition_task(conn, config, task_id=task_id, new_status="running")
    transition_task(conn, config, task_id=task_id, new_status="needs_review")

    review = apply_worker_team_parent_review(conn, config, worker_team_id=team_id)

    assert review["recommended_action"] == "retry_some"
    team = list_worker_teams(conn, task_id=task_id)[0]
    assert team["status"] == "failed"
    assert team["metadata"]["last_parent_review_decision"]["decision"] == "blocked_stale_retry_loop"
    tasks = list_worker_team_tasks(conn, team_id)
    assert tasks[2]["id"] == continuation_id
    assert tasks[2]["status"] == "failed"


def test_existing_continuation_reused_when_parent_validation_import_failure_needs_repair(conn, config):
    task_id = create_ready_dispatch_task(conn, config, "billing_platform", "Repair import surface")
    team_id = create_worker_team(conn, config, task_id=task_id)
    continuation_id = create_worker_team_tasks(
        conn,
        config,
        worker_team_id=team_id,
        specs=[
            WorkerTeamTaskSpec(
                title="Implement entity validation and core contracts continuation",
                goal="Verify previous contract changes.",
                owned_paths=["billing_platform"],
                acceptance_criteria=["parent specs import the public API"],
                metadata={
                    "continued_from_worker_team_task_id": "original-contract-task",
                    "estimated_writes": 0,
                    "validation_scope": "deferred_parent",
                    "verification_only": True,
                },
            ),
        ],
    )[0]
    complete_worker_team_task(
        conn,
        config,
        worker_team_task_id=continuation_id,
        status="blocked",
        blocker=(
            "blocker_type:validation_contract_error; tool request failed (command_failed): "
            "ERROR collecting specs/spec_billing_platform.py\n"
            "ImportError: cannot import name 'BillingPlatform' from 'billing_platform'"
        ),
    )
    complete_worker_team(conn, config, worker_team_id=team_id, status="blocked")
    transition_task(conn, config, task_id=task_id, new_status="running")
    transition_task(conn, config, task_id=task_id, new_status="needs_review")

    review = apply_worker_team_parent_review(conn, config, worker_team_id=team_id)

    assert review["recommended_action"] == "continue_some"
    assert review["retry_policies"][continuation_id]["mode"] == "implementation_repair"
    team = list_worker_teams(conn, task_id=task_id)[0]
    assert team["status"] == "planning"
    assert team["metadata"]["last_parent_review_decision"]["decision"] == "continue_some"
    tasks = list_worker_team_tasks(conn, team_id)
    assert len(tasks) == 1
    assert tasks[0]["id"] == continuation_id
    assert tasks[0]["status"] == "pending"
    assert tasks[0]["metadata"]["retry_mode"] == "implementation_repair"
    assert tasks[0]["metadata"]["verification_only"] is False
    assert tasks[0]["metadata"]["task_intent"]["requires_code_change"] is True


def test_existing_continuation_with_ownership_boundary_blocks_for_repair_path(conn, config):
    task_id = create_ready_dispatch_task(conn, config, "billing_platform", "Repair import surface ownership")
    team_id = create_worker_team(conn, config, task_id=task_id)
    completed_id, continuation_id = create_worker_team_tasks(
        conn,
        config,
        worker_team_id=team_id,
        specs=[
            WorkerTeamTaskSpec(
                title="Implement billing models",
                goal="Implement model contracts.",
                owned_paths=["billing_platform/models"],
                acceptance_criteria=["models are available"],
                metadata={"estimated_writes": 1},
            ),
            WorkerTeamTaskSpec(
                title="Implement billing public API continuation",
                goal="Repair public API export.",
                owned_paths=["billing_platform/models"],
                acceptance_criteria=["parent specs import the public API"],
                metadata={
                    "continued_from_worker_team_task_id": "original-contract-task",
                    "estimated_writes": 1,
                    "validation_scope": "deferred_parent",
                    "retry_mode": "implementation_repair",
                },
            ),
        ],
    )
    complete_worker_team_task(conn, config, worker_team_task_id=completed_id, status="succeeded")
    complete_worker_team_task(
        conn,
        config,
        worker_team_task_id=continuation_id,
        status="blocked",
        blocker=(
            "ImportError: cannot import name 'BillingPlatform' from 'billing_platform'. "
            "The required package initializer billing_platform/__init__.py is outside owned paths; "
            "path expansion required before retry."
        ),
    )
    complete_worker_team(conn, config, worker_team_id=team_id, status="blocked")
    transition_task(conn, config, task_id=task_id, new_status="running")

    review = apply_worker_team_parent_review(conn, config, worker_team_id=team_id)

    assert review["recommended_action"] == "retry_some"
    assert review["failure_triages"][continuation_id]["failure_class"] == "ownership_boundary"
    assert get_task(conn, task_id)["status"] == "blocked"
    team = list_worker_teams(conn, task_id=task_id)[0]
    assert team["status"] == "blocked"
    assert team["metadata"]["last_parent_review_decision"]["decision"] == "blocked_state_change_required"
    escalation = team["metadata"]["state_change_repair_escalation"]
    assert escalation["reason_code"] == "ownership_boundary_requires_repair"
    assert escalation["failure_triages"][continuation_id]["requires_state_change_before_retry"] is True
    tasks = list_worker_team_tasks(conn, team_id)
    assert tasks[1]["status"] == "blocked"
    assert len(tasks) == 2


def test_pending_replan_reuses_existing_deferred_parent_validation_continuation(conn, config):
    task_id = create_ready_dispatch_task(conn, config, "billing_platform", "Retry validation continuation")
    team_id = create_worker_team(conn, config, task_id=task_id)
    continuation_id = create_worker_team_tasks(
        conn,
        config,
        worker_team_id=team_id,
        specs=[
            WorkerTeamTaskSpec(
                title="Implement entity contracts continuation",
                goal="Verify entity contracts.",
                owned_paths=["billing_platform"],
                acceptance_criteria=["verification report is accepted"],
                metadata={
                    "continued_from_worker_team_task_id": "original-contract-task",
                    "estimated_writes": 0,
                    "validation_scope": "deferred_parent",
                    "verification_only": True,
                    "retry_mode": "validation_only",
                },
            ),
        ],
    )[0]
    complete_worker_team_task(
        conn,
        config,
        worker_team_task_id=continuation_id,
        status="blocked",
        blocker="result_contract_error: verification report did not satisfy the continuation contract",
    )
    complete_worker_team(conn, config, worker_team_id=team_id, status="failed")
    transition_task(conn, config, task_id=task_id, new_status="running")
    transition_task(conn, config, task_id=task_id, new_status="needs_review")
    apply_worker_team_parent_review(conn, config, worker_team_id=team_id, decision="retry_all")

    class UnexpectedModelCall:
        async def complete(self, request):
            raise AssertionError("existing continuation should be reused without model replan")

    replacement_ids = replan_worker_team_if_requested(
        conn,
        config,
        worker_team_id=team_id,
        team_lead_client=UnexpectedModelCall(),
    )

    assert replacement_ids == [continuation_id]
    team = list_worker_teams(conn, task_id=task_id)[0]
    assert team["status"] == "planning"
    assert team["metadata"]["replan_history"][0]["status"] == "continued_parent_validation_retry"
    assert "pending_replan" not in team["metadata"]
    tasks = list_worker_team_tasks(conn, team_id)
    assert len(tasks) == 1
    assert tasks[0]["id"] == continuation_id
    assert tasks[0]["status"] == "pending"
    assert tasks[0]["worker_subloop_id"] is None
    assert list_ready_worker_team_tasks(conn, team_id)[0]["id"] == continuation_id


def test_reused_continuation_refreshes_retry_mode_metadata(conn, config):
    task_id = create_ready_dispatch_task(conn, config, "pkg", "Retry reclassified continuation")
    team_id = create_worker_team(conn, config, task_id=task_id)
    task_ids = create_worker_team_tasks(
        conn,
        config,
        worker_team_id=team_id,
        specs=[
            WorkerTeamTaskSpec(
                title="Inventory Reservation Engine continuation",
                goal="Verify inventory behavior.",
                owned_paths=["pkg"],
                acceptance_criteria=["inventory validation passes"],
                metadata={
                    "validation_scope": "deferred_parent",
                    "continued_from_worker_team_task_id": "original-task",
                    "retry_mode": "human_review",
                    "estimated_writes": 0,
                    "verification_only": True,
                },
            ),
        ],
    )
    complete_worker_team_task(
        conn,
        config,
        worker_team_task_id=task_ids[0],
        status="blocked",
        blocker=(
            "tool request failed (command_failed): stdout=FAILED specs/spec_marketplace_ops.py::"
            "test_validation_and_deterministic_reservations\n"
            "E       TypeError: '<' not supported between instances of 'dict' and 'dict'"
        ),
    )

    reused = _continue_worker_team_tasks(
        conn,
        config,
        worker_team_id=team_id,
        retry_internal_task_ids=task_ids,
        review={
            "reason": "retry concrete parent-spec failure",
            "retry_policies": {
                task_ids[0]: {
                    "blocker_type": "implementation_repair",
                    "mode": "implementation_repair",
                    "retryable": True,
                },
            },
        },
        actor="team_lead",
    )

    task = list_worker_team_tasks(conn, team_id)[0]
    assert reused == [task_ids[0]]
    assert task["status"] == "pending"
    assert task["metadata"]["retry_mode"] == "implementation_repair"
    assert task["metadata"]["retry_policy"]["blocker_type"] == "implementation_repair"
    assert task["metadata"]["task_intent"]["requires_code_change"] is True
    assert task["metadata"]["estimated_writes"] == 1
