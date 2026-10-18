import json

from asec.worker.team_results import aggregate_worker_team_result
from asec.worker.team_specs import WorkerTeamTaskSpec
from asec.worker.worker_teams import (
    complete_worker_team_task,
    create_worker_team,
    create_worker_team_tasks,
    get_worker_team,
    get_worker_team_task,
)
from tests.worker.dispatcher_helpers import create_ready_dispatch_task


def test_succeeded_team_records_contract_reconciliation_gap_escalation(conn, config):
    task_id = create_ready_dispatch_task(
        conn,
        config,
        "pkg",
        "Parent contract task",
        acceptance_criteria=["first behavior", "second behavior"],
    )
    conn.execute("UPDATE tasks SET test_expectations = ? WHERE id = ?", (json.dumps(["pytest tests"]), task_id))
    team_id = create_worker_team(conn, config, task_id=task_id)
    task_ids = create_worker_team_tasks(
        conn,
        config,
        worker_team_id=team_id,
        specs=[
            WorkerTeamTaskSpec(
                title="First behavior",
                goal="Implement only the first behavior.",
                owned_paths=["pkg"],
                acceptance_criteria=["first behavior"],
                metadata={
                    "estimated_writes": 1,
                    "validation_contract": {
                        "parent_acceptance_owned": ["first behavior"],
                        "requires_focused_validation": True,
                    },
                },
            )
        ],
    )
    complete_worker_team_task(conn, config, worker_team_task_id=task_ids[0], status="succeeded")

    aggregate_worker_team_result(conn, config, worker_team_id=team_id, status="succeeded")

    team = get_worker_team(conn, team_id)
    reconciliation = team["metadata"]["parent_contract_reconciliation"]
    assert reconciliation["unassigned_acceptance_ids"] == ["AC2"]
    assert team["metadata"]["terminal_escalation"]["reason_code"] == "contract_or_validation_gap"


def test_failed_team_task_records_structured_escalation(conn, config):
    task_id = create_ready_dispatch_task(
        conn,
        config,
        "pkg",
        "Parent contract task",
        acceptance_criteria=["validated behavior"],
    )
    team_id = create_worker_team(conn, config, task_id=task_id)
    task_ids = create_worker_team_tasks(
        conn,
        config,
        worker_team_id=team_id,
        specs=[
            WorkerTeamTaskSpec(
                title="Validate behavior",
                goal="Implement and validate behavior.",
                owned_paths=["pkg"],
                acceptance_criteria=["validated behavior"],
                metadata={"validation_scope": "parent"},
            )
        ],
    )

    complete_worker_team_task(
        conn,
        config,
        worker_team_task_id=task_ids[0],
        status="failed",
        blocker="validation obligation was not proven by passed verifier evidence: VO1",
    )

    team_task = get_worker_team_task(conn, task_ids[0])
    escalation = team_task["metadata"]["escalation"]
    assert escalation["status"] == "blocked"
    assert escalation["reason_code"] == "contract_or_validation_gap"
    assert escalation["owner"] == "architect"
    assert escalation["evidence"]["worker_team_task_id"] == task_ids[0]
    assert escalation["evidence"]["status"] == "failed"
