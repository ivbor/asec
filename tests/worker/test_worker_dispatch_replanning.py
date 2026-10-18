import asyncio
import json

from asec.control.tasks import get_task
from asec.control.states import transition_task
from asec.monitoring.audit import list_events
from asec.review.quality_benchmarks import regression_coverage_command_text
from asec.worker.storage.repositories import worker_teams as worker_team_repo
from asec.worker.team_specs import WorkerTeamTaskSpec
from asec.worker.worker_dispatcher import dispatch_parallel_workers_async
from asec.worker.worker_teams import (
    apply_worker_team_parent_review,
    complete_worker_team,
    complete_worker_team_task,
    create_worker_team,
    create_worker_team_tasks,
    list_worker_team_tasks,
    list_worker_teams,
    replan_worker_team_if_requested,
)
from tests.worker.dispatcher_fakes import DecompositionClient, NoCallTeamLeadClient, PromptEditingClient, QueuedDecompositionClient
from tests.worker.dispatcher_helpers import copy_worker_prompt, create_ready_dispatch_task


def dispatch_parallel_workers(*args, **kwargs):
    return asyncio.run(dispatch_parallel_workers_async(*args, **kwargs))


_apply_worker_team_parent_review_async = apply_worker_team_parent_review
_replan_worker_team_if_requested_async = replan_worker_team_if_requested


def apply_worker_team_parent_review(*args, **kwargs):
    return asyncio.run(_apply_worker_team_parent_review_async(*args, **kwargs))


def replan_worker_team_if_requested(*args, **kwargs):
    return asyncio.run(_replan_worker_team_if_requested_async(*args, **kwargs))


def test_dispatch_replans_parent_review_retry_before_running_replacement_slice(conn, config):
    copy_worker_prompt(config)
    task_id = create_ready_dispatch_task(conn, config, "pkg", "Task one")
    team_id = create_worker_team(conn, config, task_id=task_id)
    team_task_ids = create_worker_team_tasks(
        conn,
        config,
        worker_team_id=team_id,
        specs=[
            WorkerTeamTaskSpec(title="Finished slice", goal="Do first slice.", owned_paths=["pkg"], acceptance_criteria=["first done"]),
            WorkerTeamTaskSpec(title="Broad stalled slice", goal="Do too much at once.", owned_paths=["pkg"], acceptance_criteria=["second done"]),
        ],
    )
    complete_worker_team_task(conn, config, worker_team_task_id=team_task_ids[0], status="succeeded")
    complete_worker_team_task(conn, config, worker_team_task_id=team_task_ids[1], status="failed", blocker="too broad")
    complete_worker_team(conn, config, worker_team_id=team_id, status="failed")
    transition_task(conn, config, task_id=task_id, new_status="running")
    transition_task(conn, config, task_id=task_id, new_status="needs_review")
    apply_worker_team_parent_review(conn, config, worker_team_id=team_id, decision="retry_some")
    team_lead = DecompositionClient(
        {
            "internal_tasks": [
                {
                    "title": "Narrow retry slice",
                    "goal": "Retry only the narrow remaining work.",
                    "owned_paths": ["pkg"],
                    "acceptance_criteria": ["second done"],
                        "parent_acceptance_owned": ["pkg is updated"],
                    "test_expectations": [regression_coverage_command_text()],
                    "dependencies": ["Finished slice"],
                    "assigned_role": "worker",
                    "estimated_reads": 1,
                    "estimated_writes": 1,
                    "split_reason": "Replaces the broad stalled slice with one narrow task.",
                    "parallel_group": "retry",
                }
            ]
        }
    )

    result = dispatch_parallel_workers(
        conn,
        config,
        client_factory=lambda: PromptEditingClient(config.root),
        team_lead_client_factory=lambda: team_lead,
        task_ids=[task_id],
        max_workers=1,
        isolate_worktrees=False,
        enforce_tool_loop=False,
    )

    assert result.task_results[0].error is None
    assert len(team_lead.requests) == 1
    assert json.loads(team_lead.requests[0].prompt)["instruction"].startswith("Replan only the remaining stalled")
    team = list_worker_teams(conn, task_id=task_id)[0]
    assert "pending_replan" not in team["metadata"]
    assert team["metadata"]["replan_history"][0]["status"] == "completed"
    tasks = list_worker_team_tasks(conn, team_id)
    assert [task["title"] for task in tasks] == ["Finished slice", "Broad stalled slice", "Narrow retry slice"]
    assert [task["status"] for task in tasks] == ["succeeded", "skipped", "succeeded"]
    assert tasks[2]["metadata"]["replanned"] is True
    assert tasks[2]["metadata"]["replan_retry_internal_task_ids"] == [team_task_ids[1]]


def test_replan_validates_only_retry_contract_deficit(conn, config):
    copy_worker_prompt(config)
    task_id = create_ready_dispatch_task(
        conn,
        config,
        "pkg",
        "Task one",
        acceptance_criteria=["first done", "second done"],
    )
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
                    "estimated_writes": 1,
                    "validation_contract": {
                        "primary_validation": ["focused first evidence"],
                        "parent_acceptance_owned": ["first done"],
                    },
                },
            ),
            WorkerTeamTaskSpec(
                title="Failed slice",
                goal="Do second slice.",
                owned_paths=["pkg"],
                acceptance_criteria=["second done"],
                metadata={
                    "estimated_writes": 1,
                    "validation_contract": {
                        "primary_validation": ["focused second evidence"],
                        "parent_acceptance_owned": ["second done"],
                    },
                },
            ),
        ],
    )
    complete_worker_team_task(conn, config, worker_team_task_id=team_task_ids[0], status="succeeded")
    complete_worker_team_task(conn, config, worker_team_task_id=team_task_ids[1], status="failed", blocker="too broad")
    complete_worker_team(conn, config, worker_team_id=team_id, status="failed")
    transition_task(conn, config, task_id=task_id, new_status="running")
    transition_task(conn, config, task_id=task_id, new_status="needs_review")
    apply_worker_team_parent_review(conn, config, worker_team_id=team_id, decision="retry_some")
    team_lead = DecompositionClient(
        {
            "internal_tasks": [
                {
                    "title": "Narrow second retry",
                    "goal": "Retry only the second behavior.",
                    "owned_paths": ["pkg"],
                    "acceptance_criteria": ["second done"],
                    "parent_acceptance_owned": ["AC2"],
                    "focused_validation": ["focused second retry evidence"],
                    "test_expectations": [regression_coverage_command_text()],
                    "dependencies": ["Finished slice"],
                    "assigned_role": "worker",
                    "estimated_reads": 1,
                    "estimated_writes": 1,
                    "split_reason": "Replaces only the second failed slice.",
                }
            ]
        }
    )

    result = dispatch_parallel_workers(
        conn,
        config,
        client_factory=lambda: PromptEditingClient(config.root),
        team_lead_client_factory=lambda: team_lead,
        task_ids=[task_id],
        max_workers=1,
        isolate_worktrees=False,
        enforce_tool_loop=False,
    )

    assert result.task_results[0].error is None
    prompt_payload = json.loads(team_lead.requests[0].prompt)
    assert prompt_payload["repair_contract_deficit"][0]["id"] == "AC2"
    assert prompt_payload["repair_contract_deficit"][0]["text"] == "second done"
    tasks = list_worker_team_tasks(conn, team_id)
    assert tasks[-1]["metadata"]["validation_contract"]["parent_acceptance_owned"] == ["second done"]
    assert tasks[-1]["metadata"]["validation_contract"]["parent_acceptance_owned_ids"] == ["AC2"]


def test_second_parent_retry_reuses_slice_without_another_model_replan(conn, config):
    task_id = create_ready_dispatch_task(conn, config, "pkg", "Retry bounded task")
    team_id = create_worker_team(conn, config, task_id=task_id)
    internal_id = create_worker_team_tasks(
        conn,
        config,
        worker_team_id=team_id,
        specs=[WorkerTeamTaskSpec(title="Failed slice", goal="Retry it.", owned_paths=["pkg"], acceptance_criteria=["done"])],
    )[0]
    complete_worker_team_task(conn, config, worker_team_task_id=internal_id, status="failed", blocker="validation failed")
    worker_team_repo.update_worker_team_metadata(
        conn,
        worker_team_id=team_id,
        metadata_json=json.dumps(
            {
                "replan_history": [{"status": "completed", "replacement_task_ids": ["previous"]}],
                "pending_replan": {
                    "retry_internal_task_ids": [internal_id],
                    "review": {"reason": "retry failed slice"},
                },
            },
        ),
    )

    class UnexpectedModelCall:
        async def complete(self, request):
            raise AssertionError("second retry must not invoke the team lead model")

    replacement_ids = replan_worker_team_if_requested(
        conn,
        config,
        worker_team_id=team_id,
        team_lead_client=UnexpectedModelCall(),
    )

    assert len(replacement_ids) == 1
    tasks = list_worker_team_tasks(conn, team_id)
    assert tasks[0]["status"] == "skipped"
    assert tasks[0]["blocker"] == "continued by same-slice worker-team parent review"
    assert tasks[1]["metadata"]["continued_from_worker_team_task_id"] == internal_id


def test_replan_blocks_with_repair_escalation_when_legacy_contract_is_missing(conn, config):
    task_id = create_ready_dispatch_task(
        conn,
        config,
        "pkg",
        "Legacy retry task",
        acceptance_criteria=["done precisely"],
    )
    team_id = create_worker_team(conn, config, task_id=task_id)
    internal_id = create_worker_team_tasks(
        conn,
        config,
        worker_team_id=team_id,
        specs=[
            WorkerTeamTaskSpec(
                title="Legacy failed slice",
                goal="Do the work.",
                owned_paths=["pkg"],
                acceptance_criteria=["done precisely"],
            )
        ],
    )[0]
    complete_worker_team_task(conn, config, worker_team_task_id=internal_id, status="failed", blocker="old run failed")
    complete_worker_team(conn, config, worker_team_id=team_id, status="failed")
    worker_team_repo.update_worker_team_metadata(
        conn,
        worker_team_id=team_id,
        metadata_json=json.dumps(
            {
                "pending_replan": {
                    "retry_internal_task_ids": [internal_id],
                    "review": {"reason": "legacy review without ownership ledger"},
                }
            },
            sort_keys=True,
        ),
    )

    replacement_ids = replan_worker_team_if_requested(
        conn,
        config,
        worker_team_id=team_id,
        team_lead_client=NoCallTeamLeadClient(),
    )

    assert replacement_ids == []
    team = list_worker_teams(conn, task_id=task_id)[0]
    assert team["status"] == "blocked"
    assert "pending_replan" not in team["metadata"]
    assert team["metadata"]["replan_history"][0]["status"] == "blocked_missing_contract_metadata"
    escalation = team["metadata"]["contract_repair_escalation"]
    assert escalation["status"] == "blocked"
    assert escalation["retry_internal_task_ids"] == [internal_id]
    assert escalation["recommended_action"] == "repair_legacy_validation_contract_metadata"
    assert "parent acceptance ownership" in escalation["reason"]
    assert "worker_team.replan.blocked_missing_contract_metadata" in [
        event["event_type"] for event in list_events(conn, limit=20)
    ]


def test_replan_retries_with_feedback_then_blocks_team_with_escalation(conn, config):
    copy_worker_prompt(config)
    task_id = create_ready_dispatch_task(
        conn,
        config,
        "pkg",
        "Repair full parent contract",
        acceptance_criteria=["first behavior", "second behavior"],
    )
    team_id = create_worker_team(conn, config, task_id=task_id)
    internal_id = create_worker_team_tasks(
        conn,
        config,
        worker_team_id=team_id,
        specs=[
            WorkerTeamTaskSpec(
                title="Failed full slice",
                goal="Implement both behaviors.",
                owned_paths=["pkg"],
                acceptance_criteria=["first behavior", "second behavior"],
                metadata={
                    "estimated_writes": 1,
                    "validation_contract": {
                        "primary_validation": ["pytest tests"],
                        "parent_acceptance_owned": ["first behavior", "second behavior"],
                    },
                },
            )
        ],
    )[0]
    complete_worker_team_task(conn, config, worker_team_task_id=internal_id, status="failed", blocker="implementation failed")
    complete_worker_team(conn, config, worker_team_id=team_id, status="failed")
    transition_task(conn, config, task_id=task_id, new_status="running")
    transition_task(conn, config, task_id=task_id, new_status="needs_review")
    apply_worker_team_parent_review(conn, config, worker_team_id=team_id, decision="retry_all")
    bad_replan = {
        "internal_tasks": [
            {
                "title": "Retry only first behavior",
                "goal": "Retry only the first behavior.",
                "owned_paths": ["pkg"],
                "acceptance_criteria": ["first behavior"],
                "parent_acceptance_owned": ["AC1"],
                "focused_validation": ["pytest tests -k first"],
                "test_expectations": ["pytest tests -k first"],
                "assigned_role": "worker",
                "estimated_reads": 1,
                "estimated_writes": 1,
                "split_reason": "Still misses the second parent acceptance item.",
            }
        ]
    }
    team_lead = QueuedDecompositionClient([bad_replan, bad_replan])

    result = dispatch_parallel_workers(
        conn,
        config,
        client_factory=lambda: PromptEditingClient(config.root),
        team_lead_client_factory=lambda: team_lead,
        task_ids=[task_id],
        max_workers=1,
        isolate_worktrees=False,
        enforce_tool_loop=False,
    )

    assert result.task_results[0].worker_run_id is None
    assert "team lead replan failed validation" in result.task_results[0].error
    assert len(team_lead.requests) == 2
    retry_prompt = json.loads(team_lead.requests[1].prompt)
    assert "validation_feedback" in retry_prompt
    assert "second behavior" in retry_prompt["validation_feedback"]["instruction"]
    team = list_worker_teams(conn, task_id=task_id)[0]
    assert team["status"] == "blocked"
    assert "pending_replan" not in team["metadata"]
    assert team["metadata"]["replan_history"][-1]["status"] == "blocked_replan_validation_after_feedback"
    assert team["metadata"]["last_parent_review_decision"]["decision"] == "blocked_replan_validation_after_feedback"
    escalation = team["metadata"]["contract_repair_escalation"]
    assert escalation["reason_code"] == "team_decomposition_contract_invalid"
    assert escalation["recommended_action"] == "manual_repair_worker_team_replan_contract"
    assert escalation["evidence"]["validation_retry_attempted"] is True
    assert escalation["retry_internal_task_ids"] == [internal_id]
    repair_package = escalation["repair_task_package"]
    assert repair_package["worker_team_id"] == team_id
    assert repair_package["retry_internal_task_ids"] == [internal_id]
    assert "run dependency graph ordering validation" in repair_package["validation"]
    assert get_task(conn, task_id)["status"] == "blocked"
    assert "worker_team.replan.blocked_validation_after_feedback" in [
        event["event_type"] for event in list_events(conn, limit=20)
    ]


def test_replan_dependency_contract_feedback_then_escalates(conn, config):
    copy_worker_prompt(config)
    task_id = create_ready_dispatch_task(
        conn,
        config,
        "pkg",
        "Repair dependency contract",
        acceptance_criteria=["retry behavior works"],
    )
    team_id = create_worker_team(conn, config, task_id=task_id)
    internal_id = create_worker_team_tasks(
        conn,
        config,
        worker_team_id=team_id,
        specs=[
            WorkerTeamTaskSpec(
                title="Failed retry slice",
                goal="Retry behavior.",
                owned_paths=["pkg"],
                acceptance_criteria=["retry behavior works"],
                metadata={
                    "estimated_writes": 1,
                    "validation_contract": {
                        "primary_validation": ["pytest tests"],
                        "parent_acceptance_owned": ["retry behavior works"],
                    },
                },
            )
        ],
    )[0]
    complete_worker_team_task(conn, config, worker_team_task_id=internal_id, status="failed", blocker="implementation failed")
    complete_worker_team(conn, config, worker_team_id=team_id, status="failed")
    transition_task(conn, config, task_id=task_id, new_status="running")
    transition_task(conn, config, task_id=task_id, new_status="needs_review")
    apply_worker_team_parent_review(conn, config, worker_team_id=team_id, decision="retry_all")
    bad_replan = {
        "internal_tasks": [
            {
                "title": "Retry behavior",
                "goal": "Retry the behavior with a phantom prerequisite.",
                "owned_paths": ["pkg"],
                "acceptance_criteria": ["retry behavior works"],
                "parent_acceptance_owned": ["retry behavior works"],
                "focused_validation": ["pytest tests -k retry"],
                "test_expectations": ["pytest tests -k retry"],
                "dependencies": ["Missing foundation"],
                "assigned_role": "worker",
                "estimated_reads": 1,
                "estimated_writes": 1,
            }
        ]
    }
    team_lead = QueuedDecompositionClient([bad_replan, bad_replan])

    result = dispatch_parallel_workers(
        conn,
        config,
        client_factory=lambda: PromptEditingClient(config.root),
        team_lead_client_factory=lambda: team_lead,
        task_ids=[task_id],
        max_workers=1,
        isolate_worktrees=False,
        enforce_tool_loop=False,
    )

    assert result.task_results[0].worker_run_id is None
    assert "depends on unknown internal task" in result.task_results[0].error
    assert len(team_lead.requests) == 2
    retry_prompt = json.loads(team_lead.requests[1].prompt)
    assert retry_prompt["validation_feedback"]["reason"].endswith("Missing foundation")
    assert retry_prompt["validation_feedback"]["instruction"].startswith("Return corrected JSON only")
    team = list_worker_teams(conn, task_id=task_id)[0]
    assert team["status"] == "blocked"
    assert team["metadata"]["replan_history"][-1]["status"] == "blocked_replan_validation_after_feedback"
    assert team["metadata"]["last_parent_review_decision"]["decision"] == "blocked_replan_validation_after_feedback"
    assert team["metadata"]["contract_repair_escalation"]["reason_code"] == "team_decomposition_contract_invalid"
    assert "repair_task_package" in team["metadata"]["contract_repair_escalation"]
