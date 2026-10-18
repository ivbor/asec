from __future__ import annotations

import asyncio
import json

from asec.monitoring.audit import list_events
from asec.tools.results import ToolExecutionResult
from asec.control.states import transition_task
from asec.control.tasks import get_task
from asec.worker.worker_subloops import create_worker_subloop
from asec.worker.dispatch_team_results import handle_worker_team_without_ready_tasks as handle_worker_team_without_ready_tasks_async
from asec.worker.team_specs import WorkerTeamTaskSpec
from asec.worker.direct_validation import _failure_message
from asec.worker.worker_teams import (
    apply_worker_team_parent_review as apply_worker_team_parent_review_async,
    complete_worker_team,
    complete_worker_team_task,
    create_worker_team,
    create_worker_team_parent_review as create_worker_team_parent_review_async,
    create_worker_team_tasks,
    list_ready_worker_team_tasks,
    list_worker_team_tasks,
    list_worker_teams,
)
from tests.worker.dispatcher_helpers import create_ready_dispatch_task


def create_worker_team_parent_review(*args, **kwargs):
    return asyncio.run(create_worker_team_parent_review_async(*args, **kwargs))


def apply_worker_team_parent_review(*args, **kwargs):
    return asyncio.run(apply_worker_team_parent_review_async(*args, **kwargs))


def handle_worker_team_without_ready_tasks(*args, **kwargs):
    return asyncio.run(handle_worker_team_without_ready_tasks_async(*args, **kwargs))


def test_worker_team_parent_review_recommends_accept_when_all_slices_succeed(conn, config):
    task_id = create_ready_dispatch_task(conn, config, "pkg", "Task one")
    team_id = create_worker_team(conn, config, task_id=task_id)
    team_task_ids = create_worker_team_tasks(
        conn,
        config,
        worker_team_id=team_id,
        specs=[
            WorkerTeamTaskSpec(title="First slice", goal="Do first slice.", owned_paths=["pkg"], acceptance_criteria=["first done"]),
            WorkerTeamTaskSpec(title="Second slice", goal="Do second slice.", owned_paths=["pkg"], acceptance_criteria=["second done"]),
        ],
    )
    complete_worker_team_task(conn, config, worker_team_task_id=team_task_ids[0], status="succeeded")
    complete_worker_team_task(conn, config, worker_team_task_id=team_task_ids[1], status="succeeded")
    complete_worker_team(conn, config, worker_team_id=team_id, status="succeeded")

    review = create_worker_team_parent_review(conn, config, worker_team_id=team_id)

    assert review["recommended_action"] == "accept"
    assert review["policy_outcome"]["kind"] == "accept"
    assert review["policy_outcome"]["owner"] == "operator"
    assert review["policy_outcome"]["retryable"] is False
    assert review["retry_internal_task_ids"] == []
    assert set(review["accepted_internal_task_ids"]) == set(team_task_ids)
    assert review["artifact_id"]
    assert list_worker_teams(conn, task_id=task_id)[0]["metadata"]["parent_review"]["recommended_action"] == "accept"


def test_blocked_team_with_dependency_blocked_pending_slices_appends_integration_repair(conn, config):
    task_id = create_ready_dispatch_task(conn, config, "pkg", "Build marketplace surface")
    team_id = create_worker_team(conn, config, task_id=task_id)
    team_task_ids = create_worker_team_tasks(
        conn,
        config,
        worker_team_id=team_id,
        specs=[
            WorkerTeamTaskSpec(
                title="Order Creation Workflow",
                goal="Implement orders.",
                owned_paths=["pkg"],
                acceptance_criteria=["orders work"],
                metadata={"validation_scope": "deferred_parent", "estimated_writes": 2},
            ),
            WorkerTeamTaskSpec(
                title="Return Eligibility and Refund Core continuation",
                goal="Repair returns.",
                owned_paths=["pkg"],
                acceptance_criteria=["returns work"],
                dependencies=["Order Creation Workflow"],
                metadata={"validation_scope": "deferred_parent", "estimated_writes": 2},
            ),
            WorkerTeamTaskSpec(
                title="Seller Payouts and Fraud Holds",
                goal="Implement payouts.",
                owned_paths=["pkg"],
                acceptance_criteria=["payout_statement exists"],
                dependencies=["Return Eligibility and Refund Core continuation"],
                metadata={"validation_scope": "deferred_parent", "estimated_writes": 2},
            ),
            WorkerTeamTaskSpec(
                title="Run Parent Acceptance Validation",
                goal="Run parent specs.",
                owned_paths=["pkg"],
                acceptance_criteria=["parent specs pass"],
                dependencies=["Seller Payouts and Fraud Holds"],
                metadata={"validation_scope": "parent", "verification_only": True, "estimated_writes": 0},
            ),
        ],
    )
    complete_worker_team_task(conn, config, worker_team_task_id=team_task_ids[0], status="succeeded")
    complete_worker_team_task(
        conn,
        config,
        worker_team_task_id=team_task_ids[1],
        status="blocked",
        blocker=(
            "worker tool loop reached max_tool_rounds before completion; "
            "FAILED specs/spec_marketplace_ops.py::test_returns_and_payouts_handle_holds_and_releases; "
            "AttributeError: 'MarketplaceOps' object has no attribute 'payout_statement'"
        ),
    )

    handled = handle_worker_team_without_ready_tasks(conn, config, worker_team_id=team_id)

    assert handled is True
    tasks = list_worker_team_tasks(conn, team_id)
    assert [task["title"] for task in tasks] == [
        "Order Creation Workflow",
        "Return Eligibility and Refund Core continuation",
        "Seller Payouts and Fraud Holds",
        "Run Parent Acceptance Validation",
        "Integration Surface Repair",
    ]
    assert [task["status"] for task in tasks] == ["succeeded", "skipped", "skipped", "pending", "pending"]
    assert tasks[1]["blocker"] == "superseded by integration surface repair"
    assert tasks[2]["blocker"] == "superseded by integration surface repair"
    repair = tasks[4]
    assert repair["metadata"]["integration_surface_repair"] is True
    assert "payout_statement" in repair["goal"]
    assert "CLI entrypoints" in repair["goal"]
    ready_titles = [task["title"] for task in list_ready_worker_team_tasks(conn, team_id, config=config)]
    assert ready_titles == ["Integration Surface Repair"]


def test_validation_contract_blocked_prerequisite_appends_repair_instead_of_stalling(conn, config):
    task_id = create_ready_dispatch_task(conn, config, "billing_platform", "Build billing platform")
    team_id = create_worker_team(conn, config, task_id=task_id)
    team_task_ids = create_worker_team_tasks(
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
            WorkerTeamTaskSpec(
                title="Run Parent Acceptance Validation",
                goal="Run parent specs.",
                owned_paths=["billing_platform"],
                acceptance_criteria=["parent specs pass"],
                dependencies=[
                    "Publish billing entity and error contracts",
                    "Implement entity validation and reference checks",
                ],
                metadata={"validation_scope": "parent", "verification_only": True, "estimated_writes": 0},
            ),
        ],
    )
    complete_worker_team_task(
        conn,
        config,
        worker_team_task_id=team_task_ids[0],
        status="blocked",
        blocker=(
            "result_contract_error: worker claimed acceptance coverage outside assigned task criteria; "
            "result_contract_error: deliverable D1 claimed satisfied code_change without recorded changed files"
        ),
    )

    handled = handle_worker_team_without_ready_tasks(conn, config, worker_team_id=team_id)

    assert handled is True
    tasks = list_worker_team_tasks(conn, team_id)
    assert [task["title"] for task in tasks] == [
        "Publish billing entity and error contracts",
        "Implement entity validation and reference checks",
        "Run Parent Acceptance Validation",
        "Integration Surface Repair",
    ]
    assert [task["status"] for task in tasks] == ["skipped", "skipped", "pending", "pending"]
    assert tasks[0]["blocker"] == "superseded by integration surface repair"
    assert tasks[1]["blocker"] == "superseded by integration surface repair"
    repair = tasks[3]
    assert repair["metadata"]["integration_surface_repair"] is True
    assert "deliverable D1" in repair["goal"]
    assert [task["title"] for task in list_ready_worker_team_tasks(conn, team_id, config=config)] == [
        "Integration Surface Repair"
    ]


def test_worker_team_parent_review_cache_is_invalidated_after_task_failure(conn, config):
    task_id = create_ready_dispatch_task(conn, config, "pkg", "Task one")
    team_id = create_worker_team(conn, config, task_id=task_id)
    team_task_ids = create_worker_team_tasks(
        conn,
        config,
        worker_team_id=team_id,
        specs=[
            WorkerTeamTaskSpec(title="First slice", goal="Do first slice.", owned_paths=["pkg"], acceptance_criteria=["first done"]),
            WorkerTeamTaskSpec(title="Second slice", goal="Do second slice.", owned_paths=["pkg"], acceptance_criteria=["second done"]),
        ],
    )
    complete_worker_team_task(conn, config, worker_team_task_id=team_task_ids[0], status="succeeded")
    complete_worker_team_task(conn, config, worker_team_task_id=team_task_ids[1], status="succeeded")
    complete_worker_team(conn, config, worker_team_id=team_id, status="succeeded")
    create_worker_team_parent_review(conn, config, worker_team_id=team_id)

    complete_worker_team_task(
        conn,
        config,
        worker_team_task_id=team_task_ids[1],
        status="failed",
        blocker="worker model interrupted",
    )
    review = create_worker_team_parent_review(conn, config, worker_team_id=team_id)

    assert review["recommended_action"] == "retry_some"
    assert review["retry_internal_task_ids"] == [team_task_ids[1]]


def test_worker_team_parent_review_records_validation_ownership(conn, config):
    task_id = create_ready_dispatch_task(conn, config, "pkg", "Task one")
    team_id = create_worker_team(conn, config, task_id=task_id)
    team_task_ids = create_worker_team_tasks(
        conn,
        config,
        worker_team_id=team_id,
        specs=[
            WorkerTeamTaskSpec(
                title="Subtotal slice",
                goal="Repair subtotal calculation.",
                owned_paths=["pkg/billing.py"],
                acceptance_criteria=["subtotal is deterministic"],
                test_expectations=["python -m pytest tests/test_billing.py::test_subtotal"],
                metadata={
                    "validation_scope": "slice",
                    "validation_contract": {
                        "primary_validation": ["python -m pytest tests/test_billing.py::test_subtotal"],
                        "parent_acceptance_owned": ["subtotal is deterministic"],
                        "parent_validation": ["python -m pytest tests/test_billing.py"],
                        "parent_validation_role": "final_integration",
                        "requires_focused_validation": True,
                    },
                },
            )
        ],
    )
    complete_worker_team_task(conn, config, worker_team_task_id=team_task_ids[0], status="succeeded")
    complete_worker_team(conn, config, worker_team_id=team_id, status="succeeded")

    review = create_worker_team_parent_review(conn, config, worker_team_id=team_id)

    ownership = review["validation_ownership"][team_task_ids[0]]
    assert ownership["validation_scope"] == "slice"
    assert ownership["primary_validation"] == ["python -m pytest tests/test_billing.py::test_subtotal"]
    assert ownership["parent_acceptance_owned"] == ["subtotal is deterministic"]
    assert ownership["parent_validation_role"] == "final_integration"
    cached = list_worker_teams(conn, task_id=task_id)[0]["metadata"]["parent_review"]
    assert cached["validation_ownership"] == review["validation_ownership"]


def test_worker_team_parent_review_records_parent_contract_ledger(conn, config):
    task_id = create_ready_dispatch_task(
        conn,
        config,
        "pkg",
        "Task one",
        acceptance_criteria=["subtotal is deterministic"],
    )
    conn.execute("UPDATE tasks SET test_expectations = ? WHERE id = ?", (json.dumps(["python -m pytest tests/test_billing.py"]), task_id))
    conn.commit()
    team_id = create_worker_team(conn, config, task_id=task_id)
    team_task_ids = create_worker_team_tasks(
        conn,
        config,
        worker_team_id=team_id,
        specs=[
            WorkerTeamTaskSpec(
                title="Subtotal slice",
                goal="Repair subtotal calculation.",
                owned_paths=["pkg/billing.py"],
                acceptance_criteria=["subtotal is deterministic"],
                metadata={
                    "estimated_writes": 1,
                    "validation_scope": "deferred_parent",
                    "validation_contract": {
                        "primary_validation": ["python -m pytest tests/test_billing.py::test_subtotal"],
                        "parent_acceptance_owned": ["subtotal is deterministic"],
                        "parent_acceptance_owned_ids": ["AC1"],
                        "parent_validation": ["python -m pytest tests/test_billing.py"],
                        "parent_validation_role": "diagnostic_only",
                        "requires_focused_validation": True,
                    },
                },
            ),
            WorkerTeamTaskSpec(
                title="Run Parent Acceptance Validation",
                goal="Run parent validation.",
                owned_paths=["pkg"],
                acceptance_criteria=["subtotal is deterministic"],
                test_expectations=["python -m pytest tests/test_billing.py"],
                dependencies=["Subtotal slice"],
                metadata={
                    "estimated_writes": 0,
                    "validation_scope": "parent",
                    "verification_only": True,
                    "validation_contract": {
                        "primary_validation": ["python -m pytest tests/test_billing.py"],
                        "parent_acceptance_owned": ["subtotal is deterministic"],
                        "parent_acceptance_owned_ids": ["AC1"],
                        "parent_validation": ["python -m pytest tests/test_billing.py"],
                        "parent_validation_role": "final_integration",
                        "requires_focused_validation": False,
                    },
                },
            ),
        ],
    )
    complete_worker_team_task(conn, config, worker_team_task_id=team_task_ids[0], status="succeeded")
    complete_worker_team_task(conn, config, worker_team_task_id=team_task_ids[1], status="succeeded")
    complete_worker_team(conn, config, worker_team_id=team_id, status="succeeded")

    review = create_worker_team_parent_review(conn, config, worker_team_id=team_id)

    ledger = review["parent_contract_ledger"]
    assert ledger["enforced"] is True
    assert ledger["parent_validation_expected"] is True
    assert ledger["acceptance"][0]["id"] == "AC1"
    assert ledger["acceptance"][0]["status"] == "verified"
    assert ledger["unverified_acceptance_ids"] == []


def test_worker_team_parent_review_retries_when_contract_ledger_lacks_parent_validation(conn, config):
    task_id = create_ready_dispatch_task(
        conn,
        config,
        "pkg",
        "Task one",
        acceptance_criteria=["subtotal is deterministic"],
    )
    conn.execute("UPDATE tasks SET test_expectations = ? WHERE id = ?", (json.dumps(["python -m pytest tests/test_billing.py"]), task_id))
    conn.commit()
    team_id = create_worker_team(conn, config, task_id=task_id)
    team_task_ids = create_worker_team_tasks(
        conn,
        config,
        worker_team_id=team_id,
        specs=[
            WorkerTeamTaskSpec(
                title="Subtotal slice",
                goal="Repair subtotal calculation.",
                owned_paths=["pkg/billing.py"],
                acceptance_criteria=["subtotal is deterministic"],
                metadata={
                    "estimated_writes": 1,
                    "validation_scope": "deferred_parent",
                    "validation_contract": {
                        "primary_validation": ["python -m pytest tests/test_billing.py::test_subtotal"],
                        "parent_acceptance_owned": ["subtotal is deterministic"],
                        "parent_acceptance_owned_ids": ["AC1"],
                        "parent_validation": ["python -m pytest tests/test_billing.py"],
                        "parent_validation_role": "diagnostic_only",
                        "requires_focused_validation": True,
                    },
                },
            )
        ],
    )
    complete_worker_team_task(conn, config, worker_team_task_id=team_task_ids[0], status="succeeded")
    complete_worker_team(conn, config, worker_team_id=team_id, status="succeeded")

    review = create_worker_team_parent_review(conn, config, worker_team_id=team_id)

    assert review["recommended_action"] == "retry_some"
    assert review["retry_internal_task_ids"] == [team_task_ids[0]]
    assert review["parent_contract_ledger"]["unverified_acceptance_ids"] == ["AC1"]


def test_worker_team_parent_review_does_not_retry_skipped_or_pending_history(conn, config):
    task_id = create_ready_dispatch_task(conn, config, "pkg", "Task one")
    team_id = create_worker_team(conn, config, task_id=task_id)
    team_task_ids = create_worker_team_tasks(
        conn,
        config,
        worker_team_id=team_id,
        specs=[
            WorkerTeamTaskSpec(title="Old slice", goal="Old slice.", owned_paths=["pkg"], acceptance_criteria=["old done"]),
            WorkerTeamTaskSpec(title="Failed slice", goal="Failed slice.", owned_paths=["pkg"], acceptance_criteria=["failed fixed"]),
            WorkerTeamTaskSpec(title="Queued slice", goal="Queued slice.", owned_paths=["pkg"], acceptance_criteria=["queued done"]),
        ],
    )
    complete_worker_team_task(
        conn,
        config,
        worker_team_task_id=team_task_ids[0],
        status="skipped",
        blocker="superseded by team-lead replan",
    )
    complete_worker_team_task(
        conn,
        config,
        worker_team_task_id=team_task_ids[1],
        status="failed",
        blocker="nested Codex subprocess interrupted",
    )
    complete_worker_team(conn, config, worker_team_id=team_id, status="failed")

    review = create_worker_team_parent_review(conn, config, worker_team_id=team_id)

    assert review["recommended_action"] == "retry_all"
    assert review["retry_internal_task_ids"] == [team_task_ids[1]]


def test_apply_worker_team_parent_review_accept_clears_pending_review(conn, config):
    task_id = create_ready_dispatch_task(conn, config, "pkg", "Task one")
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
    create_worker_team_parent_review(conn, config, worker_team_id=team_id)

    apply_worker_team_parent_review(conn, config, worker_team_id=team_id, decision="accept")

    team = list_worker_teams(conn, task_id=task_id)[0]
    assert "parent_review" not in team["metadata"]
    assert team["metadata"]["last_parent_review_decision"]["decision"] == "accept"
    assert team["metadata"]["last_parent_review_decision"]["policy_outcome"]["kind"] == "accept"
    event = next(
        event
        for event in list_events(conn)
        if event["event_type"] == "worker_team.parent_review.decision_applied"
    )
    assert json.loads(event["metadata"])["policy_outcome"]["kind"] == "accept"
    assert get_task(conn, task_id)["status"] == "needs_review"


def test_worker_team_parent_review_recommends_retry_some_for_partial_stall(conn, config):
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
    complete_worker_team_task(
        conn,
        config,
        worker_team_task_id=team_task_ids[1],
        status="failed",
        blocker="verification did not complete",
    )
    complete_worker_team(conn, config, worker_team_id=team_id, status="failed")

    review = create_worker_team_parent_review(conn, config, worker_team_id=team_id)

    assert review["recommended_action"] == "retry_some"
    assert review["policy_outcome"]["kind"] == "retryable_block"
    assert review["policy_outcome"]["owner"] == "worker_team"
    assert review["policy_outcome"]["retryable"] is True
    assert review["retry_internal_task_ids"] == [team_task_ids[1]]
    assert review["accepted_internal_task_ids"] == [team_task_ids[0]]
    assert "retry only the stalled slices" in review["reason"]


def test_worker_team_parent_review_recommends_continue_some_for_read_only_stall(conn, config):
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

    review = create_worker_team_parent_review(conn, config, worker_team_id=team_id)

    assert review["recommended_action"] == "continue_some"
    assert review["policy_outcome"]["kind"] == "retryable_block"
    assert review["policy_outcome"]["owner"] == "worker_team"
    assert review["policy_outcome"]["retryable"] is True
    assert review["retry_internal_task_ids"] == [team_task_ids[1]]
    assert "continue the same slices" in review["reason"]


def test_worker_team_parent_review_continues_validation_contract_error(conn, config):
    task_id = create_ready_dispatch_task(conn, config, "pkg", "Build feature")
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
                metadata={
                    "validation_scope": "deferred_parent",
                    "estimated_writes": 2,
                    "validation_contract": {
                        "primary_validation": ["python -m pytest specs -k 'state or persistence or roundtrip'"],
                        "parent_acceptance_owned": ["state persists deterministically"],
                        "requires_focused_validation": True,
                    },
                },
            ),
            WorkerTeamTaskSpec(
                title="Persistence slice",
                goal="Implement persistence.",
                owned_paths=["pkg"],
                acceptance_criteria=["state persists deterministically"],
                metadata={
                    "validation_scope": "deferred_parent",
                    "estimated_writes": 2,
                    "validation_contract": {
                        "primary_validation": ["python -m pytest specs -k 'state or persistence or roundtrip'"],
                        "parent_acceptance_owned": ["state persists deterministically"],
                        "requires_focused_validation": True,
                    },
                },
            ),
        ],
    )
    complete_worker_team_task(conn, config, worker_team_task_id=team_task_ids[0], status="succeeded")
    complete_worker_team_task(
        conn,
        config,
        worker_team_task_id=team_task_ids[1],
        status="blocked",
        blocker=(
            "blocker_type:validation_contract_error; tool request failed (command_failed): "
            "collected 3 items / 3 deselected / 0 selected; exit_code=5"
        ),
    )
    complete_worker_team(conn, config, worker_team_id=team_id, status="blocked")

    review = create_worker_team_parent_review(conn, config, worker_team_id=team_id)

    assert review["recommended_action"] == "continue_some"
    assert review["retry_internal_task_ids"] == [team_task_ids[1]]
    assert review["retry_policies"][team_task_ids[1]]["blocker_type"] == "validation_contract_error"
    assert review["retry_policies"][team_task_ids[1]]["mode"] == "validation_only"


def test_deferred_parent_validation_parent_spec_failure_becomes_implementation_repair(conn, config):
    task_id = create_ready_dispatch_task(conn, config, "pkg", "Build marketplace service")
    team_id = create_worker_team(conn, config, task_id=task_id)
    team_task_ids = create_worker_team_tasks(
        conn,
        config,
        worker_team_id=team_id,
        specs=[
            WorkerTeamTaskSpec(
                title="Accepted returns slice",
                goal="Implement returns.",
                owned_paths=["pkg"],
                acceptance_criteria=["returns work"],
                metadata={"validation_scope": "deferred_parent", "estimated_writes": 2},
            ),
            WorkerTeamTaskSpec(
                title="Inventory Reservation Engine continuation",
                goal="Verify parent specs after prior changes.",
                owned_paths=["pkg"],
                acceptance_criteria=["parent specs pass"],
                metadata={
                    "validation_scope": "deferred_parent",
                    "estimated_writes": 0,
                    "retry_mode": "validation_only",
                    "verification_only": True,
                },
            ),
        ],
    )
    complete_worker_team_task(conn, config, worker_team_task_id=team_task_ids[0], status="succeeded")
    complete_worker_team_task(
        conn,
        config,
        worker_team_task_id=team_task_ids[1],
        status="blocked",
        blocker=(
            "tool request failed (command_failed): stdout=specs/spec_marketplace_ops.py ..F. [100%]\n"
            "FAILED specs/spec_marketplace_ops.py::test_returns_and_payouts_handle_holds_and_releases\n"
            "E       AssertionError: restocked output contract includes warehouse_id"
        ),
    )
    complete_worker_team(conn, config, worker_team_id=team_id, status="blocked")

    review = create_worker_team_parent_review(conn, config, worker_team_id=team_id)

    assert review["recommended_action"] == "continue_some"
    assert review["retry_internal_task_ids"] == [team_task_ids[1]]
    assert review["retry_policies"][team_task_ids[1]]["blocker_type"] == "implementation_repair"
    assert review["retry_policies"][team_task_ids[1]]["mode"] == "implementation_repair"


def test_validation_contract_continuation_unblocks_dependent_pending_slices(conn, config):
    task_id = create_ready_dispatch_task(conn, config, "pkg", "Build feature")
    team_id = create_worker_team(conn, config, task_id=task_id)
    team_task_ids = create_worker_team_tasks(
        conn,
        config,
        worker_team_id=team_id,
        specs=[
            WorkerTeamTaskSpec(
                title="State persistence",
                goal="Implement persistence.",
                owned_paths=["pkg"],
                acceptance_criteria=["state persists deterministically"],
                metadata={
                    "validation_scope": "deferred_parent",
                    "estimated_writes": 2,
                    "validation_contract": {
                        "primary_validation": ["python -m pytest specs -k 'state or persistence or roundtrip'"],
                        "parent_acceptance_owned": ["state persists deterministically"],
                        "requires_focused_validation": True,
                    },
                },
            ),
            WorkerTeamTaskSpec(
                title="Invoice slice",
                goal="Implement invoices.",
                owned_paths=["pkg"],
                acceptance_criteria=["invoices are deterministic"],
                dependencies=["State persistence"],
            ),
        ],
    )
    complete_worker_team_task(
        conn,
        config,
        worker_team_task_id=team_task_ids[0],
        status="blocked",
        blocker=(
            "blocker_type:validation_contract_error; tool request failed (command_failed): "
            "collected 3 items / 3 deselected / 0 selected; exit_code=5"
        ),
    )
    complete_worker_team(conn, config, worker_team_id=team_id, status="blocked")
    transition_task(conn, config, task_id=task_id, new_status="running")
    transition_task(conn, config, task_id=task_id, new_status="needs_review")

    review = apply_worker_team_parent_review(conn, config, worker_team_id=team_id)

    assert review["recommended_action"] == "continue_some"
    tasks = list_worker_team_tasks(conn, team_id)
    assert tasks[0]["status"] == "skipped"
    ready_titles = [task["title"] for task in list_ready_worker_team_tasks(conn, team_id)]
    assert ready_titles == ["State persistence continuation"]


def test_worker_team_parent_review_replans_failed_parent_validation_tests(conn, config):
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
                metadata={"validation_scope": "deferred_parent"},
            ),
            WorkerTeamTaskSpec(
                title="Run Parent Acceptance Validation",
                goal="Run parent specs.",
                owned_paths=["pkg"],
                acceptance_criteria=["parent specs pass"],
                dependencies=["Implementation slice"],
                metadata={"validation_scope": "parent", "verification_only": True},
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

    review = create_worker_team_parent_review(conn, config, worker_team_id=team_id)

    assert review["recommended_action"] == "retry_some"
    assert review["retry_internal_task_ids"] == [validation_id]
    assert review["retry_policies"][validation_id]["mode"] == "implementation_repair"


def test_direct_parent_validation_failure_message_preserves_pytest_evidence():
    message = _failure_message(
        "tool-1",
        ToolExecutionResult(
            exit_code=1,
            stdout=(
                "============================= test session starts ==============================\n"
                "FAILED specs/spec_billing.py::test_duplicate_usage_is_billed_once\n"
                "E   AssertionError: assert 200 == 100\n"
                "=========================== short test summary info ============================"
            ),
            stderr="",
            summary="command failed",
            error_class="command_failed",
            duration_ms=12,
        ),
    )

    assert "(command_failed)" in message
    assert "exit_code=1" in message
    assert "FAILED specs/spec_billing.py::test_duplicate_usage_is_billed_once" in message
    assert "AssertionError" in message


def test_worker_team_parent_review_classifies_direct_validation_failure_output(conn, config):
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
                metadata={"validation_scope": "deferred_parent"},
            ),
            WorkerTeamTaskSpec(
                title="Run Parent Acceptance Validation",
                goal="Run parent specs.",
                owned_paths=["pkg"],
                acceptance_criteria=["parent specs pass"],
                dependencies=["Implementation slice"],
                metadata={"validation_scope": "parent", "verification_only": True},
            ),
        ],
    )
    complete_worker_team_task(conn, config, worker_team_task_id=implementation_id, status="succeeded")
    complete_worker_team_task(
        conn,
        config,
        worker_team_task_id=validation_id,
        status="failed",
        blocker=_failure_message(
            "tool-1",
            ToolExecutionResult(
                exit_code=1,
                stdout=(
                    "FAILED specs/spec_feature.py::test_feature\n"
                    "E   AssertionError: expected repaired behavior\n"
                ),
                stderr="",
                summary="command failed",
                error_class="command_failed",
                duration_ms=12,
            ),
        ),
    )
    complete_worker_team(conn, config, worker_team_id=team_id, status="failed")

    review = create_worker_team_parent_review(conn, config, worker_team_id=team_id)

    assert review["recommended_action"] == "retry_some"
    assert review["retry_internal_task_ids"] == [validation_id]
    assert review["retry_policies"][validation_id]["mode"] == "implementation_repair"

def test_apply_worker_team_parent_review_retry_all_reopens_only_failed_slices(conn, config):
    task_id = create_ready_dispatch_task(conn, config, "pkg", "Task one")
    team_id = create_worker_team(conn, config, task_id=task_id)
    team_task_ids = create_worker_team_tasks(
        conn,
        config,
        worker_team_id=team_id,
        specs=[
            WorkerTeamTaskSpec(title="Failed slice", goal="Do first slice.", owned_paths=["pkg"], acceptance_criteria=["first done"]),
            WorkerTeamTaskSpec(title="Unstarted slice", goal="Do second slice.", owned_paths=["pkg"], acceptance_criteria=["second done"]),
        ],
    )
    failed_subloop_id = create_worker_subloop(
        conn,
        config,
        task_id=task_id,
        metadata={"worker_team_id": team_id, "worker_team_task_id": team_task_ids[0]},
    )
    complete_worker_team_task(
        conn,
        config,
        worker_team_task_id=team_task_ids[0],
        status="failed",
        worker_subloop_id=failed_subloop_id,
        blocker="missing evidence",
    )
    complete_worker_team(conn, config, worker_team_id=team_id, status="failed")

    apply_worker_team_parent_review(conn, config, worker_team_id=team_id, decision="retry_all")

    team = list_worker_teams(conn, task_id=task_id)[0]
    assert team["status"] == "planning"
    assert team["metadata"]["last_parent_review_decision"]["retry_internal_task_ids"] == [team_task_ids[0]]
    assert team["metadata"]["pending_replan"]["retry_internal_task_ids"] == [team_task_ids[0]]
    tasks = list_worker_team_tasks(conn, team_id)
    assert [task["status"] for task in tasks] == ["failed", "pending"]
    assert tasks[0]["worker_subloop_id"] == failed_subloop_id
