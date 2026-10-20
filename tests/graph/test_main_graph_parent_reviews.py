from __future__ import annotations

import json

from asec.control.tasks import get_task
from asec.planning.models import InterviewTurnCreate
from asec.planning.pm import create_interview_turn
from asec.worker.team_specs import WorkerTeamTaskSpec
from asec.worker.team_results import aggregate_worker_team_result
from asec.worker.worker_teams import (
    complete_worker_team,
    complete_worker_team_task,
    create_worker_team,
    create_worker_team_tasks,
    list_worker_team_tasks,
    list_worker_teams,
)
from tests.graph.test_main_graph_nodes import create_worker_team_parent_review, run_main_tick as _run_main_tick
from tests.integration.test_main_tick import _planned_task


def run_main_tick(*args, **kwargs):
    """Legacy parent-review cases opt into the compatibility behavior."""
    kwargs.setdefault("automatic_team_recovery", True)
    return _run_main_tick(*args, **kwargs)


def test_flat_recovery_escalates_terminal_team_without_creating_continuations(conn, config):
    project_id, task_id = _planned_task(conn, config)
    team_id = create_worker_team(conn, config, task_id=task_id)
    [team_task_id] = create_worker_team_tasks(
        conn,
        config,
        worker_team_id=team_id,
        specs=[WorkerTeamTaskSpec(title="Blocked slice", goal="Do bounded work.", owned_paths=["pkg"], acceptance_criteria=["done"])],
    )
    complete_worker_team_task(conn, config, worker_team_task_id=team_task_id, status="blocked", blocker="scope missing")
    complete_worker_team(conn, config, worker_team_id=team_id, status="blocked")

    first = run_main_tick(conn, config, project_id=project_id, automatic_team_recovery=False)
    second = run_main_tick(conn, config, project_id=project_id, automatic_team_recovery=False)

    assert any(action.action_type == "operator_escalation.create" for action in first.actions)
    assert any(action.action_type == "operator_escalation.skip" for action in second.actions)
    team = list_worker_teams(conn, task_id=task_id)[0]
    assert team["status"] == "blocked"
    assert get_task(conn, task_id)["status"] == "blocked"
    assert team["metadata"]["operator_escalation"]["available_actions"] == [
        "retry_node", "replan_parent", "expand_scope_and_replan", "accept_with_exception", "abandon"
    ]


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

def test_main_tick_finalizes_reopened_team_after_accepted_parent_review(conn, config):
    project_id, task_id = _planned_task(conn, config)
    team_id = create_worker_team(conn, config, task_id=task_id)
    team_task_ids = create_worker_team_tasks(
        conn,
        config,
        worker_team_id=team_id,
        specs=[
            WorkerTeamTaskSpec(
                title="Accepted stale slice",
                goal="Already accepted.",
                owned_paths=["pkg"],
                acceptance_criteria=["accepted"],
                metadata={"validation_scope": "deferred_parent"},
            ),
            WorkerTeamTaskSpec(
                title="Run Parent Acceptance Validation",
                goal="Validate the parent task.",
                owned_paths=["pkg"],
                acceptance_criteria=["accepted"],
                metadata={"validation_scope": "parent"},
            )
        ],
    )
    review = {
        "worker_team_id": team_id,
        "schema_version": 4,
        "task_id": task_id,
        "project_id": project_id,
        "team_status": "planning",
        "recommended_action": "retry_all",
        "retry_internal_task_ids": [team_task_ids[0]],
        "internal_tasks": [{"id": team_task_ids[0], "blocker": "old blocker"}],
    }
    conn.execute(
        "UPDATE worker_teams SET status = ?, metadata = ? WHERE id = ?",
        (
            "planning",
            json.dumps(
                {
                    "last_parent_review_decision": {
                        "decision": "accept",
                        "review": review,
                        "retry_internal_task_ids": [],
                    }
                },
                sort_keys=True,
            ),
            team_id,
        ),
    )
    conn.commit()

    result = run_main_tick(conn, config, project_id=project_id)

    finalize_action = next(action for action in result.actions if action.action_type == "worker_team.finalize")
    assert finalize_action.status == "done"
    skip_action = next(action for action in result.actions if action.action_type == "worker_team_review.skip")
    assert skip_action.metadata["parent_task_transitioned"] is False
    team = list_worker_teams(conn, task_id=task_id)[0]
    assert team["status"] == "succeeded"
    task = conn.execute("SELECT status FROM tasks WHERE id = ?", (task_id,)).fetchone()
    assert task["status"] == "ready"


def test_main_tick_blocks_repeated_stale_parent_retry_signature(conn, config):
    project_id, task_id = _planned_task(conn, config)
    team_id = create_worker_team(conn, config, task_id=task_id)
    team_task_ids = create_worker_team_tasks(
        conn,
        config,
        worker_team_id=team_id,
        specs=[
            WorkerTeamTaskSpec(
                title="Blocked slice",
                goal="Do blocked slice.",
                owned_paths=["pkg"],
                acceptance_criteria=["blocked reason recorded"],
            )
        ],
    )
    blocker = "same stale validation blocker"
    complete_worker_team_task(
        conn,
        config,
        worker_team_task_id=team_task_ids[0],
        status="blocked",
        blocker=blocker,
    )
    complete_worker_team(conn, config, worker_team_id=team_id, status="blocked")
    repeated_review = {
        "recommended_action": "retry_all",
        "retry_internal_task_ids": [team_task_ids[0]],
        "internal_tasks": [{"id": team_task_ids[0], "blocker": blocker}],
    }
    conn.execute(
        "UPDATE worker_teams SET metadata = ? WHERE id = ?",
        (
            json.dumps(
                {
                    "parent_review_history": [
                        {"decision": "retry_all", "review": repeated_review},
                        {"decision": "retry_all", "review": repeated_review},
                    ]
                },
                sort_keys=True,
            ),
            team_id,
        ),
    )
    conn.commit()

    result = run_main_tick(conn, config, project_id=project_id)

    apply_action = next(action for action in result.actions if action.action_type == "worker_team_review.apply")
    assert apply_action.status == "blocked"
    assert apply_action.metadata["decision"] == "blocked_stale_retry_loop"
    team = list_worker_teams(conn, task_id=task_id)[0]
    assert team["status"] == "blocked"
    assert "pending_replan" not in team["metadata"]
    assert "parent_review" not in team["metadata"]
    assert team["metadata"]["last_parent_review_decision"]["decision"] == "blocked_stale_retry_loop"
    assert get_task(conn, task_id)["status"] == "blocked"
    tool_count = conn.execute("SELECT COUNT(*) AS count FROM tool_requests WHERE task_id = ?", (task_id,)).fetchone()[
        "count"
    ]

    second_result = run_main_tick(conn, config, project_id=project_id)

    assert all(action.action_type != "parent_validation.reconcile" for action in second_result.actions)
    assert any(
        action.action_type == "worker_team_review.skip"
        and action.metadata.get("decision") == "blocked_stale_retry_loop"
        for action in second_result.actions
    )
    assert (
        conn.execute("SELECT COUNT(*) AS count FROM tool_requests WHERE task_id = ?", (task_id,)).fetchone()["count"]
        == tool_count
    )


def test_main_tick_replays_terminal_team_block_to_parent_task(conn, config):
    project_id, task_id = _planned_task(conn, config)
    team_id = create_worker_team(conn, config, task_id=task_id)
    team_task_ids = create_worker_team_tasks(
        conn,
        config,
        worker_team_id=team_id,
        specs=[
            WorkerTeamTaskSpec(
                title="Blocked slice",
                goal="Do blocked slice.",
                owned_paths=["pkg"],
                acceptance_criteria=["blocked reason recorded"],
            )
        ],
    )
    complete_worker_team_task(
        conn,
        config,
        worker_team_task_id=team_task_ids[0],
        status="blocked",
        blocker="same stale validation blocker",
    )
    complete_worker_team(conn, config, worker_team_id=team_id, status="blocked")
    conn.execute(
        "UPDATE worker_teams SET metadata = ? WHERE id = ?",
        (
            json.dumps(
                {
                    "last_parent_review_decision": {
                        "decision": "blocked_stale_retry_loop",
                        "review": {
                            "task_id": task_id,
                            "recommended_action": "retry_some",
                            "retry_internal_task_ids": [team_task_ids[0]],
                        },
                        "retry_internal_task_ids": [team_task_ids[0]],
                    }
                },
                sort_keys=True,
            ),
            team_id,
        ),
    )
    conn.commit()

    result = run_main_tick(conn, config, project_id=project_id)

    skip_action = next(action for action in result.actions if action.action_type == "worker_team_review.skip")
    assert skip_action.status == "blocked"
    assert skip_action.metadata["parent_task_transitioned"] is True
    assert get_task(conn, task_id)["status"] == "blocked"


def test_restart_after_terminal_team_result_reopens_or_blocks_parent_without_orphaning_running_state(conn, config):
    """Simulate an interruption after terminal team persistence but before parent review."""
    project_id, task_id = _planned_task(conn, config)
    run_main_tick(conn, config, project_id=project_id)
    conn.execute("UPDATE tasks SET status = 'running' WHERE id = ?", (task_id,))
    team_id = create_worker_team(conn, config, task_id=task_id)
    team_task_id = create_worker_team_tasks(
        conn,
        config,
        worker_team_id=team_id,
        specs=[
            WorkerTeamTaskSpec(
                title="Interrupted terminal slice",
                goal="Persist a terminal blocker before the orchestrator restarts.",
                owned_paths=["pkg"],
                acceptance_criteria=["terminal blocker is escalated"],
            )
        ],
    )[0]
    complete_worker_team_task(
        conn,
        config,
        worker_team_task_id=team_task_id,
        status="blocked",
        blocker="blocker_type:transport_failure; worker model invocation ended before producing implementation evidence",
    )
    aggregate_worker_team_result(conn, config, worker_team_id=team_id, status="blocked")
    complete_worker_team(conn, config, worker_team_id=team_id, status="blocked")
    conn.commit()

    # New tick/connection ownership starts after the simulated interruption.
    first_restart = run_main_tick(conn, config, project_id=project_id)
    apply = next(action for action in first_restart.actions if action.action_type == "worker_team_review.apply")
    recovered_team = list_worker_teams(conn, task_id=task_id)[0]
    parent = get_task(conn, task_id)

    assert apply.status == "done"
    assert parent["status"] in {"running", "blocked"}
    assert not (parent["status"] == "running" and recovered_team["status"] in {"blocked", "failed", "succeeded"})
    if parent["status"] == "running":
        assert recovered_team["status"] in {"planning", "running"}
        assert recovered_team["metadata"].get("pending_replan") or any(
            task["status"] in {"pending", "running"}
            for task in list_worker_team_tasks(conn, team_id)
        )

    second_restart = run_main_tick(conn, config, project_id=project_id)
    assert all(action.action_type != "worker_team_review.apply" for action in second_restart.actions)
    final_team = list_worker_teams(conn, task_id=task_id)[0]
    history = final_team["metadata"].get("parent_review_history", [])
    assert len(history) == 1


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


def test_main_tick_does_not_advance_blocked_team_with_stale_acceptance_metadata(conn, config):
    project_id, task_id = _planned_task(conn, config)
    team_id = create_worker_team(conn, config, task_id=task_id)
    team_task_ids = create_worker_team_tasks(
        conn,
        config,
        worker_team_id=team_id,
        specs=[
            WorkerTeamTaskSpec(
                title="Blocked slice",
                goal="Do blocked slice.",
                owned_paths=["pkg"],
                acceptance_criteria=["blocked reason recorded"],
            )
        ],
    )
    complete_worker_team_task(
        conn,
        config,
        worker_team_task_id=team_task_ids[0],
        status="blocked",
        blocker="missing required evidence",
    )
    complete_worker_team(conn, config, worker_team_id=team_id, status="blocked")
    conn.execute(
        "UPDATE worker_teams SET metadata = ? WHERE id = ?",
        (
            json.dumps(
                {
                    "final_result_ref": "result-1",
                    "last_parent_review_decision": {
                        "decision": "accept",
                        "review": {"final_result_ref": "result-1"},
                    },
                },
                sort_keys=True,
            ),
            team_id,
        ),
    )
    conn.commit()

    result = run_main_tick(conn, config, project_id=project_id)

    assert any(action.action_type == "worker_team_review.skip" for action in result.actions)
    assert get_task(conn, task_id)["status"] != "needs_review"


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
