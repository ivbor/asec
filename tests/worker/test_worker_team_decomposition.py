import asyncio
import json

from asec.control.tasks import get_task
from asec.control.states import transition_task
from asec.monitoring.audit import list_events
from asec.monitoring.runtime_logs import list_runtime_logs
from asec.model_clients.base import ModelRequest, ModelResponse
from asec.model_clients.invocations import get_model_invocation_result
from asec.review.quality_benchmarks import regression_coverage_command_text
from asec.storage.db import connection_scope
from asec.planning.parent_task_split import create_parent_split_tasks_from_model_output, parent_split_depth
from asec.tracing import list_trace_events
from asec.worker.team_decomposition import decompose_worker_team_task_with_model
from asec.worker.team_specs import (
    DEFAULT_MAX_ESTIMATED_READS_PER_WORKER_TASK,
    DEFAULT_MAX_ESTIMATED_WRITES_PER_WORKER_TASK,
)
from asec.worker.worker_dispatcher import dispatch_parallel_workers_async, get_sprint_worker_run
from asec.worker.worker_teams import list_worker_team_tasks, list_worker_teams
from tests.worker.dispatcher_fakes import (
    AsyncPromptEditingClient,
    DecompositionClient,
    PromptEditingClient,
    QueuedDecompositionClient,
)
from tests.worker.dispatcher_helpers import copy_worker_prompt, create_ready_dispatch_task


def dispatch_parallel_workers(*args, **kwargs):
    return asyncio.run(dispatch_parallel_workers_async(*args, **kwargs))


class OperatorInterrupt(BaseException):
    pass


class InterruptedTeamLeadClient:
    async def complete(self, request: ModelRequest) -> ModelResponse:
        await asyncio.sleep(0.02)
        raise OperatorInterrupt("operator requested stop")


def test_dispatch_parallel_workers_uses_model_assisted_team_decomposition(conn, config, monkeypatch):
    copy_worker_prompt(config)
    monkeypatch.setenv("ASEC_MODEL_FAST", "fast-model")
    monkeypatch.setenv("ASEC_MODEL_BALANCED", "balanced-model")
    monkeypatch.setenv("ASEC_MODEL_DEEP", "deep-model")
    task_id = create_ready_dispatch_task(
        conn,
        config,
        "pkg",
        "Refactor package",
        acceptance_criteria=["extract parser wiring", "extract handlers"],
    )
    team_lead = DecompositionClient(
        {
            "internal_tasks": [
                {
                    "title": "Extract parser wiring",
                    "goal": "Move only parser registration into a focused module.",
                    "owned_paths": ["pkg"],
                    "acceptance_criteria": ["extract parser wiring"],
                    "test_expectations": ["pytest tests/test_worker_dispatcher.py"],
                    "focused_validation": ["pytest tests/test_worker_dispatcher.py -k parser"],
                    "assigned_role": "cli_refactor_worker",
                },
                {
                    "title": "Extract handlers",
                    "goal": "Move only handlers after parser wiring is stable.",
                    "owned_paths": ["pkg"],
                    "acceptance_criteria": ["extract handlers"],
                    "focused_validation": ["pytest tests/test_worker_dispatcher.py -k handlers"],
                    "dependencies": ["Extract parser wiring"],
                    "assigned_role": "cli_refactor_worker",
                },
            ]
        }
    )
    worker = PromptEditingClient(config.root)

    result = dispatch_parallel_workers(
        conn,
        config,
        client_factory=lambda: worker,
        team_lead_client_factory=lambda: team_lead,
        task_ids=[task_id],
        max_workers=1,
        isolate_worktrees=False,
        enforce_tool_loop=False,
    )

    teams = list_worker_teams(conn, task_id=task_id)
    assert len(team_lead.requests) == 1
    assert team_lead.requests[0].model == "balanced-model"
    assert team_lead.requests[0].reasoning_effort == "medium"
    assert team_lead.requests[0].metadata["model_tier"] == "balanced"
    assert teams[0]["metadata"]["decomposition_source"] == "model"
    invocation_id = teams[0]["metadata"]["decomposition_model_invocation_id"]
    invocation = get_model_invocation_result(conn, invocation_id)
    assert invocation["role"] == "team_lead"
    assert invocation["error_class"] == "none"
    invocation_metadata = json.loads(invocation["metadata"])
    assert invocation_metadata["model_tier"] == "balanced"
    assert invocation_metadata["selected_model"] == "balanced-model"
    with connection_scope(config) as read_conn:
        runtime_logs = [
            log
            for log in list_runtime_logs(read_conn, log_type="model_call")
            if log["target_id"] == invocation_id
        ]
    assert [log["action_type"] for log in runtime_logs] == [
        "worker_team_decomposition_requested",
        "worker_team_decomposition_started",
    ]
    assert all(log["metadata"]["selected_model"] == "balanced-model" for log in runtime_logs)
    assert all(log["metadata"]["model_tier"] == "balanced" for log in runtime_logs)
    invocation_trace = list_trace_events(conn, model_invocation_id=invocation_id)
    assert [event["event_type"] for event in invocation_trace] == [
        "model.invocation.requested",
        "model.invocation.started",
        "model.invocation.finished",
    ]
    assert {event["source"] for event in invocation_trace} == {"model.team_lead"}
    team_tasks = list_worker_team_tasks(conn, teams[0]["id"])
    assert [item["title"] for item in team_tasks] == ["Extract parser wiring", "Extract handlers"]
    assert team_tasks[0]["metadata"]["estimated_reads"] == 1
    assert team_tasks[0]["metadata"]["estimated_writes"] == 1
    assert team_tasks[0]["metadata"]["split_reason"] == "within worker read/write budget"
    assert team_tasks[0]["status"] == "succeeded"
    assert team_tasks[1]["status"] == "pending"
    assert result.task_results[0].worker_team_task_id == team_tasks[0]["id"]
    prompt_payload = json.loads(worker.requests[0].prompt)
    assert prompt_payload["task"]["title"] == "Extract parser wiring"
    assert prompt_payload["task"]["acceptance_criteria"] == ["extract parser wiring"]
    assert prompt_payload["plan"]["worker_effort_budget"]["estimated_reads"] == 1
    assert prompt_payload["plan"]["worker_effort_budget"]["estimated_writes"] == 1

    second = dispatch_parallel_workers(
        conn,
        config,
        client_factory=lambda: worker,
        team_lead_client_factory=lambda: team_lead,
        task_ids=[task_id],
        max_workers=1,
        isolate_worktrees=False,
        enforce_tool_loop=False,
    )

    assert len(team_lead.requests) == 1
    assert second.task_results[0].worker_team_id == teams[0]["id"]
    assert second.task_results[0].worker_subloop_status == "succeeded"
    updated_team_tasks = list_worker_team_tasks(conn, teams[0]["id"])
    assert [item["status"] for item in updated_team_tasks] == ["succeeded", "succeeded"]
    completed_team = list_worker_teams(conn, task_id=task_id)[0]
    assert completed_team["metadata"]["final_result_status"] == "succeeded"
    assert completed_team["metadata"]["final_result_ref"]
    second_prompt_payload = json.loads(worker.requests[-1].prompt)
    assert second_prompt_payload["task"]["title"] == "Extract handlers"
    assert second_prompt_payload["task"]["acceptance_criteria"] == ["extract handlers"]


def test_team_lead_decomposition_records_full_interruption_debug_envelope(conn, config, monkeypatch):
    copy_worker_prompt(config)
    monkeypatch.setenv("ASEC_LIVE_MODEL_HEARTBEAT_SECONDS", "0.005")
    monkeypatch.setenv("ASEC_MODEL_FAST", "fast-model")
    monkeypatch.setenv("ASEC_MODEL_BALANCED", "balanced-model")
    monkeypatch.setenv("ASEC_MODEL_DEEP", "deep-model")
    task_id = create_ready_dispatch_task(
        conn,
        config,
        "pkg",
        "Build interrupted decomposition",
        acceptance_criteria=["interrupted decomposition is observable"],
    )

    async def run_call():
        try:
            await decompose_worker_team_task_with_model(
                conn,
                config,
                task_id=task_id,
                client=InterruptedTeamLeadClient(),
                max_internal_tasks=4,
            )
        except OperatorInterrupt:
            return
        raise AssertionError("team lead interruption should propagate")

    asyncio.run(run_call())

    with connection_scope(config) as read_conn:
        logs = list_runtime_logs(read_conn, log_type="model_call")
    interrupted = [log for log in logs if log["action_type"] == "worker_team_decomposition_interrupted"]
    assert interrupted
    metadata = interrupted[-1]["metadata"]
    assert metadata["role"] == "team_lead"
    assert metadata["operation"] == "worker_team_decomposition"
    assert metadata["task_id"] == task_id
    assert metadata["selected_model"] == "fast-model"
    assert metadata["request_model"] == "fast-model"
    assert metadata["interruption_class"] == "OperatorInterrupt"
    assert metadata["interruption_message"] == "operator requested stop"
    assert metadata["recommended_recovery_action"] == "retry_team_lead_model_invocation"
    assert metadata["result_persisted"] is False
    assert metadata["retryable"] is True
    assert metadata["prompt_sha256"]
    assert metadata["working_directory"] == str(config.root)
    assert metadata["heartbeat_count"] >= 1
    assert interrupted[-1]["payload_ref"] is not None


def test_parent_decomposition_selects_deep_model_for_greenfield_parent_task(conn, config, monkeypatch):
    copy_worker_prompt(config)
    monkeypatch.setenv("ASEC_MODEL_FAST", "fast-model")
    monkeypatch.setenv("ASEC_MODEL_BALANCED", "balanced-model")
    monkeypatch.setenv("ASEC_MODEL_DEEP", "deep-model")
    task_id = create_ready_dispatch_task(
        conn,
        config,
        "pkg",
        "Build greenfield API storage auth platform from scratch",
        acceptance_criteria=[
            "API workflow supports authenticated requests",
            "storage migration preserves existing data",
            "benchmark coverage documents performance",
        ],
    )
    team_lead = DecompositionClient(
        {
            "internal_tasks": [
                {
                    "title": "Build API storage auth slice",
                    "goal": "Implement the API, storage, and auth workflow.",
                    "owned_paths": ["pkg"],
                    "acceptance_criteria": ["API workflow supports authenticated requests"],
                    "test_expectations": ["pytest tests"],
                    "focused_validation": ["pytest tests"],
                    "assigned_role": "backend_worker",
                }
            ]
        }
    )
    worker = PromptEditingClient(config.root)

    dispatch_parallel_workers(
        conn,
        config,
        client_factory=lambda: worker,
        team_lead_client_factory=lambda: team_lead,
        task_ids=[task_id],
        max_workers=1,
        isolate_worktrees=False,
        enforce_tool_loop=False,
    )

    assert team_lead.requests[0].model == "deep-model"
    assert team_lead.requests[0].reasoning_effort == "high"
    assert team_lead.requests[0].metadata["model_tier"] == "deep"


def test_dispatch_parent_split_creates_validated_child_parent_tasks(conn, config):
    copy_worker_prompt(config)
    task_id = create_ready_dispatch_task(
        conn,
        config,
        "pkg",
        "Large platform migration",
        acceptance_criteria=["API workflow works", "CLI workflow works"],
    )
    team_lead = DecompositionClient(
        {
            "status": "requires_further_parent_split",
            "reason": "API and CLI workflows need separate parent tasks before worker slicing.",
            "suggested_parent_tasks": [
                {
                    "title": "Build API workflow",
                    "goal": "Implement the API workflow with bounded request handling.",
                    "owned_paths": ["pkg/api"],
                    "acceptance_criteria": ["API workflow handles requests deterministically"],
                    "test_expectations": ["pytest tests/api"],
                    "dependencies": [],
                    "owner_role": "backend",
                },
                {
                    "title": "Build CLI workflow",
                    "goal": "Implement the CLI workflow after the API contract exists.",
                    "owned_paths": ["pkg/cli"],
                    "acceptance_criteria": ["CLI workflow invokes the API contract"],
                    "test_expectations": ["pytest tests/cli"],
                    "dependencies": ["Build API workflow"],
                    "owner_role": "cli",
                },
            ],
        }
    )
    worker = PromptEditingClient(config.root)

    result = dispatch_parallel_workers(
        conn,
        config,
        client_factory=lambda: worker,
        team_lead_client_factory=lambda: team_lead,
        task_ids=[task_id],
        max_workers=1,
        isolate_worktrees=False,
        enforce_tool_loop=False,
    )

    assert result.task_results[0].worker_run_id is None
    assert "requires_further_parent_split" in result.task_results[0].error
    parent = get_task(conn, task_id)
    assert parent["status"] == "blocked"
    children = conn.execute(
        "SELECT * FROM tasks WHERE project_id = ? AND id != ? ORDER BY created_at",
        (parent["project_id"], task_id),
    ).fetchall()
    assert [child["title"] for child in children] == ["Build API workflow", "Build CLI workflow"]
    assert [child["status"] for child in children] == ["planned", "planned"]
    assert json.loads(children[0]["acceptance_criteria"]) == ["API workflow handles requests deterministically"]
    assert json.loads(children[0]["test_expectations"]) == ["pytest tests/api"]
    assert json.loads(children[1]["dependencies"]) == [f"source_task:{task_id}", children[0]["id"]]
    event = next(
        event for event in list_events(conn, limit=10)
        if event["event_type"] == "task.blocked_by_parent_split_required"
    )
    metadata = json.loads(event["metadata"])
    assert metadata["recommended_action"] == "split_parent_task_before_worker_dispatch"
    assert metadata["split_child_task_ids"] == [child["id"] for child in children]
    assert metadata["escalation"]["reason_code"] == "parent_split_required"
    assert metadata["escalation"]["repair_path"]


def test_dispatch_parent_split_can_recurse_until_child_is_worker_sized(conn, config):
    copy_worker_prompt(config)
    task_id = create_ready_dispatch_task(
        conn,
        config,
        "pkg",
        "Large platform migration",
        acceptance_criteria=["API workflow works"],
    )
    first_split = DecompositionClient(
        {
            "status": "requires_further_parent_split",
            "reason": "API workflow is still too large for one worker team.",
            "suggested_parent_tasks": [
                {
                    "title": "Build API workflow",
                    "goal": "Implement the API workflow with bounded request handling.",
                    "owned_paths": ["pkg/api"],
                    "acceptance_criteria": ["API workflow handles requests deterministically"],
                    "test_expectations": ["pytest tests/api"],
                }
            ],
        }
    )

    dispatch_parallel_workers(
        conn,
        config,
        client_factory=lambda: PromptEditingClient(config.root),
        team_lead_client_factory=lambda: first_split,
        task_ids=[task_id],
        max_workers=1,
        isolate_worktrees=False,
        enforce_tool_loop=False,
    )
    child = conn.execute(
        "SELECT * FROM tasks WHERE dependencies LIKE ?",
        (f"%source_task:{task_id}%",),
    ).fetchone()
    assert child is not None
    transition_task(conn, config, task_id=child["id"], new_status="ready")
    grandchild_ids = create_parent_split_tasks_from_model_output(
        conn,
        config,
        parent_task=get_task(conn, child["id"]),
        model_output=json.dumps({
            "status": "requires_further_parent_split",
            "reason": "auth and billing API slices need separate parent tasks.",
            "suggested_parent_tasks": [
                {
                    "title": "Build API auth workflow",
                    "goal": "Implement auth handling inside the API workflow.",
                    "owned_paths": ["pkg/api/auth"],
                    "acceptance_criteria": ["API auth handles requests deterministically"],
                    "test_expectations": ["pytest tests/api/auth"],
                }
            ],
        }),
    )
    assert len(grandchild_ids) == 1

    grandchild = conn.execute(
        "SELECT * FROM tasks WHERE id = ?",
        (grandchild_ids[0],),
    ).fetchone()
    assert grandchild is not None
    assert get_task(conn, task_id)["status"] == "blocked"
    assert parent_split_depth(conn, grandchild["id"]) == 2
    assert json.loads(grandchild["dependencies"]) == [f"source_task:{task_id}", f"source_task:{child['id']}"]
    assert json.loads(grandchild["acceptance_criteria"]) == ["API auth handles requests deterministically"]


def test_dispatch_parent_split_reuses_equivalent_existing_split(conn, config):
    copy_worker_prompt(config)
    task_id = create_ready_dispatch_task(
        conn,
        config,
        "pkg",
        "Large platform migration",
        acceptance_criteria=["API workflow works"],
    )
    split_output = {
        "status": "requires_further_parent_split",
        "reason": "API workflow needs its own parent task.",
        "suggested_parent_tasks": [
            {
                "title": "Build API workflow",
                "goal": "Implement the API workflow with bounded request handling.",
                "owned_paths": ["pkg/api"],
                "acceptance_criteria": ["API workflow handles requests deterministically"],
                "test_expectations": ["pytest tests/api"],
            }
        ],
    }
    team_lead = DecompositionClient(split_output)

    dispatch_parallel_workers(
        conn,
        config,
        client_factory=lambda: PromptEditingClient(config.root),
        team_lead_client_factory=lambda: team_lead,
        task_ids=[task_id],
        max_workers=1,
        isolate_worktrees=False,
        enforce_tool_loop=False,
    )
    first_children = conn.execute(
        "SELECT * FROM tasks WHERE dependencies LIKE ?",
        (f"%source_task:{task_id}%",),
    ).fetchall()

    conn.execute("UPDATE tasks SET status = 'ready' WHERE id = ?", (task_id,))
    conn.commit()
    team_lead = DecompositionClient(
        {
            **split_output,
            "suggested_parent_tasks": [
                {
                    **split_output["suggested_parent_tasks"][0],
                    "title": "Build API workflow duplicate title",
                    "goal": "Implement the same API workflow under a different title.",
                }
            ],
        }
    )
    dispatch_parallel_workers(
        conn,
        config,
        client_factory=lambda: PromptEditingClient(config.root),
        team_lead_client_factory=lambda: team_lead,
        task_ids=[task_id],
        max_workers=1,
        isolate_worktrees=False,
        enforce_tool_loop=False,
    )

    children = conn.execute(
        "SELECT * FROM tasks WHERE dependencies LIKE ?",
        (f"%source_task:{task_id}%",),
    ).fetchall()
    assert [child["id"] for child in children] == [child["id"] for child in first_children]
    assert any(event["event_type"] == "task.parent_split_duplicate_ignored" for event in list_events(conn, limit=20))


def test_dispatch_parent_split_rejects_overlapping_child_parent_paths(conn, config):
    copy_worker_prompt(config)
    task_id = create_ready_dispatch_task(
        conn,
        config,
        "pkg",
        "Large platform migration",
        acceptance_criteria=["API workflow works", "CLI workflow works"],
    )
    team_lead = DecompositionClient(
        {
            "status": "requires_further_parent_split",
            "reason": "needs split",
            "suggested_parent_tasks": [
                {
                    "title": "Build API workflow",
                    "goal": "Implement the API workflow with bounded request handling.",
                    "owned_paths": ["pkg/api"],
                    "acceptance_criteria": ["API workflow handles requests deterministically"],
                    "test_expectations": ["pytest tests/api"],
                },
                {
                    "title": "Build nested API workflow",
                    "goal": "Implement nested API behavior in the same API scope.",
                    "owned_paths": ["pkg/api/routes"],
                    "acceptance_criteria": ["Nested API routes return deterministic status"],
                    "test_expectations": ["pytest tests/api"],
                },
            ],
        }
    )

    dispatch_parallel_workers(
        conn,
        config,
        client_factory=lambda: PromptEditingClient(config.root),
        team_lead_client_factory=lambda: team_lead,
        task_ids=[task_id],
        max_workers=1,
        isolate_worktrees=False,
        enforce_tool_loop=False,
    )

    children = conn.execute(
        "SELECT * FROM tasks WHERE dependencies LIKE ?",
        (f"%source_task:{task_id}%",),
    ).fetchall()
    assert children == []
    event = next(
        event for event in list_events(conn, limit=10)
        if event["event_type"] == "task.blocked_by_parent_split_required"
    )
    metadata = json.loads(event["metadata"])
    assert "overlap sibling split path" in metadata["split_error"]
    assert metadata["recommended_action"] == "repair_parent_split_contract"
    assert metadata["escalation"]["reason_code"] == "parent_split_contract_invalid"
    assert any("non-overlapping sibling paths" in step for step in metadata["escalation"]["repair_path"])


def test_dispatch_parent_split_stops_when_recursion_budget_is_exhausted(conn, config):
    copy_worker_prompt(config)
    root_id = create_ready_dispatch_task(
        conn,
        config,
        "pkg",
        "Large platform root migration",
        acceptance_criteria=["root workflow works"],
    )
    first_child_id = create_ready_dispatch_task(
        conn,
        config,
        "pkg/child",
        "Large platform first child",
        dependencies=[f"source_task:{root_id}"],
        acceptance_criteria=["first child workflow works"],
    )
    second_child_id = create_ready_dispatch_task(
        conn,
        config,
        "pkg/child/grandchild",
        "Large platform second child",
        dependencies=[f"source_task:{first_child_id}"],
        acceptance_criteria=["second child workflow works"],
    )
    team_lead = DecompositionClient(
        {
            "status": "requires_further_parent_split",
            "reason": "still too large",
            "suggested_parent_tasks": [
                {
                    "title": "Too deep child",
                    "goal": "Implement a child beyond the allowed split depth.",
                    "owned_paths": ["pkg/child/grandchild/deeper"],
                    "acceptance_criteria": ["Deep child has deterministic behavior"],
                    "test_expectations": ["pytest tests/deeper"],
                }
            ],
        }
    )

    dispatch_parallel_workers(
        conn,
        config,
        client_factory=lambda: PromptEditingClient(config.root),
        team_lead_client_factory=lambda: team_lead,
        task_ids=[second_child_id],
        max_workers=1,
        isolate_worktrees=False,
        enforce_tool_loop=False,
    )

    event = next(
        event for event in list_events(conn, limit=10)
        if event["event_type"] == "task.blocked_by_parent_split_required"
    )
    metadata = json.loads(event["metadata"])
    assert "recursion budget exhausted" in metadata["split_error"]
    assert metadata["split_child_task_ids"] == []
    assert metadata["recommended_action"] == "increase_parent_split_budget_or_request_architect_rescope"
    assert metadata["escalation"]["reason_code"] == "parent_split_recursion_budget_exhausted"
    assert any("increase the parent split recursion budget" in step for step in metadata["escalation"]["repair_path"])


def test_dispatch_rolls_up_parent_split_when_children_are_merged(conn, config):
    copy_worker_prompt(config)
    task_id = create_ready_dispatch_task(
        conn,
        config,
        "pkg",
        "Large platform migration",
        acceptance_criteria=["API workflow works"],
    )
    team_lead = DecompositionClient(
        {
            "status": "requires_further_parent_split",
            "reason": "needs split",
            "suggested_parent_tasks": [
                {
                    "title": "Build API workflow",
                    "goal": "Implement the API workflow with bounded request handling.",
                    "owned_paths": ["pkg/api"],
                    "acceptance_criteria": ["API workflow handles requests deterministically"],
                    "test_expectations": ["pytest tests/api"],
                }
            ],
        }
    )
    dispatch_parallel_workers(
        conn,
        config,
        client_factory=lambda: PromptEditingClient(config.root),
        team_lead_client_factory=lambda: team_lead,
        task_ids=[task_id],
        max_workers=1,
        isolate_worktrees=False,
        enforce_tool_loop=False,
    )
    child = conn.execute(
        "SELECT * FROM tasks WHERE dependencies LIKE ?",
        (f"%source_task:{task_id}%",),
    ).fetchone()
    conn.execute("UPDATE tasks SET status = 'merged' WHERE id = ?", (child["id"],))
    conn.commit()

    dispatch_parallel_workers(
        conn,
        config,
        client_factory=lambda: PromptEditingClient(config.root),
        team_lead_client_factory=lambda: team_lead,
        task_ids=[task_id],
        max_workers=1,
        isolate_worktrees=False,
        enforce_tool_loop=False,
    )

    assert get_task(conn, task_id)["status"] == "merged"
    event = next(
        event for event in list_events(conn, limit=10)
        if event["event_type"] == "task.parent_split_rolled_up"
    )
    metadata = json.loads(event["metadata"])
    assert metadata["child_task_ids"] == [child["id"]]


def test_dispatch_blocks_parent_split_rollup_when_child_acceptance_does_not_cover_parent(conn, config):
    copy_worker_prompt(config)
    task_id = create_ready_dispatch_task(
        conn,
        config,
        "pkg",
        "Large platform migration",
        acceptance_criteria=["CLI workflow works"],
    )
    team_lead = DecompositionClient(
        {
            "status": "requires_further_parent_split",
            "reason": "needs split",
            "suggested_parent_tasks": [
                {
                    "title": "Build API workflow",
                    "goal": "Implement the API workflow with bounded request handling.",
                    "owned_paths": ["pkg/api"],
                    "acceptance_criteria": ["API workflow handles requests deterministically"],
                    "test_expectations": ["pytest tests/api"],
                }
            ],
        }
    )
    dispatch_parallel_workers(
        conn,
        config,
        client_factory=lambda: PromptEditingClient(config.root),
        team_lead_client_factory=lambda: team_lead,
        task_ids=[task_id],
        max_workers=1,
        isolate_worktrees=False,
        enforce_tool_loop=False,
    )
    child = conn.execute(
        "SELECT * FROM tasks WHERE dependencies LIKE ?",
        (f"%source_task:{task_id}%",),
    ).fetchone()
    conn.execute("UPDATE tasks SET status = 'merged' WHERE id = ?", (child["id"],))
    conn.commit()

    dispatch_parallel_workers(
        conn,
        config,
        client_factory=lambda: PromptEditingClient(config.root),
        team_lead_client_factory=lambda: team_lead,
        task_ids=[task_id],
        max_workers=1,
        isolate_worktrees=False,
        enforce_tool_loop=False,
    )

    assert get_task(conn, task_id)["status"] == "blocked"
    event = next(
        event for event in list_events(conn, limit=10)
        if event["event_type"] == "task.parent_split_rollup_blocked"
    )
    metadata = json.loads(event["metadata"])
    assert "CLI workflow works" in metadata["issues"][0]


def test_dispatch_parallel_workers_runs_independent_team_tasks_in_parallel(conn, config):
    copy_worker_prompt(config)
    task_id = create_ready_dispatch_task(
        conn,
        config,
        "pkg",
        "Refactor package",
        acceptance_criteria=["extract parser wiring", "extract command handlers"],
    )
    team_lead = QueuedDecompositionClient(
        [
            {
                "team_packages": [
                    {
                        "title": "Extract parser wiring",
                        "goal": "Move parser wiring into a focused module.",
                        "owned_paths": ["pkg/parser"],
                        "acceptance_criteria": ["extract parser wiring"],
                        "team_lead_role": "cli_refactor_team_lead",
                        "estimated_worker_slices": 2,
                        "max_estimated_reads_per_worker": DEFAULT_MAX_ESTIMATED_READS_PER_WORKER_TASK,
                        "max_estimated_writes_per_worker": DEFAULT_MAX_ESTIMATED_WRITES_PER_WORKER_TASK,
                        "split_reason": "Parser wiring can be handled by one small team.",
                        "integration_notes": ["Parser package must keep CLI registration behavior stable."],
                        "coordination_risks": ["Parser and handler packages must preserve public CLI behavior."],
                    },
                    {
                        "title": "Extract command handlers",
                        "goal": "Move command handlers into a focused module.",
                        "owned_paths": ["pkg/handlers"],
                        "acceptance_criteria": ["extract command handlers"],
                        "team_lead_role": "cli_refactor_team_lead",
                        "estimated_worker_slices": 2,
                        "max_estimated_reads_per_worker": DEFAULT_MAX_ESTIMATED_READS_PER_WORKER_TASK,
                        "max_estimated_writes_per_worker": DEFAULT_MAX_ESTIMATED_WRITES_PER_WORKER_TASK,
                        "split_reason": "Handler extraction is independent once CLI contract is preserved.",
                        "integration_notes": ["Handler package must integrate with parser package through CLI tests."],
                        "coordination_risks": ["Parser and handler packages must preserve public CLI behavior."],
                    },
                ],
                "rationale": "Parser and handler paths can run in separate teams.",
            },
            {
                "internal_tasks": [
                    {
                        "title": "Move parser registration",
                        "goal": "Move only parser registration into the parser package.",
                        "owned_paths": ["pkg/parser"],
                        "acceptance_criteria": ["extract parser wiring"],
                        "assigned_role": "parser_worker",
                        "estimated_reads": 2,
                        "estimated_writes": 1,
                        "split_reason": "One parser slice.",
                    }
                ]
            },
            {
                "internal_tasks": [
                    {
                        "title": "Move command handlers",
                        "goal": "Move only command handlers into the handlers package.",
                        "owned_paths": ["pkg/handlers"],
                        "acceptance_criteria": ["extract command handlers"],
                        "assigned_role": "handler_worker",
                        "estimated_reads": 2,
                        "estimated_writes": 1,
                        "split_reason": "One handler slice.",
                    }
                ]
            },
        ]
    )

    result = dispatch_parallel_workers(
        conn,
        config,
        client_factory=lambda: PromptEditingClient(config.root),
        team_lead_client_factory=lambda: team_lead,
        task_ids=[task_id],
        max_workers=2,
        isolate_worktrees=False,
        enforce_tool_loop=False,
    )

    teams = list_worker_teams(conn, task_id=task_id)
    team_tasks = [list_worker_team_tasks(conn, team["id"])[0] for team in teams]
    assert result.selected_task_ids == [task_id]
    assert len(team_lead.requests) >= 1
    assert json.loads(team_lead.requests[0].prompt)["output_contract"].keys() == {
        "oversized_response",
        "rationale",
        "shared_invariants",
        "integration_plan",
        "team_packages",
    }
    assert len(teams) == 2
    assert len(result.task_results) == 2
    assert [task_result.worker_subloop_status for task_result in result.task_results] == [
        "succeeded",
        "succeeded",
    ], [task_result.error for task_result in result.task_results]
    assert [task_result.worker_team_task_id for task_result in result.task_results] == [
        team_tasks[0]["id"],
        team_tasks[1]["id"],
    ]
    assert [item["status"] for item in team_tasks] == ["succeeded", "succeeded"]
    node_sources = [
        event["source"]
        for event in list_trace_events(conn, event_type="node.started")
        if event["source"].startswith("worker_team_task.")
    ]
    assert node_sources.count("worker_team_task.execute_worker_subloop") == 2
    assert node_sources.count("worker_team_task.record_team_result") == 2
    trace_events = list_trace_events(conn, task_id=task_id)
    engineering_plan_traces = [
        event
        for event in trace_events
        if event["source"] == "model.engineering_lead"
        and event["metadata"].get("operation") == "engineering_team_plan"
    ]
    assert [event["event_type"] for event in engineering_plan_traces].count("model.invocation.requested") == 1
    assert [event["event_type"] for event in engineering_plan_traces].count("model.invocation.started") == 1
    assert [event["event_type"] for event in engineering_plan_traces].count("model.invocation.finished") == 1
    assert len({event["model_invocation_id"] for event in engineering_plan_traces}) == 1
    package_decomposition_traces = [
        event
        for event in trace_events
        if event["source"] == "model.team_lead"
        and event["metadata"].get("operation") == "worker_team_package_decomposition"
    ]
    assert [event["event_type"] for event in package_decomposition_traces].count("model.invocation.requested") == 2
    assert [event["event_type"] for event in package_decomposition_traces].count("model.invocation.started") == 2
    assert [event["event_type"] for event in package_decomposition_traces].count("model.invocation.finished") == 2
    parallel_event_types = [event["event_type"] for event in trace_events if event["event_type"].startswith("parallel.")]
    assert parallel_event_types.count("parallel.group.started") == 1
    assert parallel_event_types.count("parallel.group.join.started") == 1
    assert parallel_event_types.count("parallel.branch.started") == 2
    assert parallel_event_types.count("parallel.branch.finished") == 2
    assert parallel_event_types.count("parallel.group.join.finished") == 1
    graph_run_ids = {event["graph_run_id"] for event in trace_events if event["event_type"].startswith("parallel.")}
    assert len(graph_run_ids) == 1
    assert [team["status"] for team in teams] == ["succeeded", "succeeded"]
    assert [task["title"] for task in team_tasks] == [
        "Move parser registration",
        "Move command handlers",
    ]
    plan = conn.execute("SELECT * FROM engineering_team_plans WHERE task_id = ?", (task_id,)).fetchone()
    assert plan["status"] == "succeeded"
    plan_metadata = json.loads(plan["metadata"])
    ledger = plan_metadata["coordination_ledger"]
    assert ledger["parent_title"] == "Refactor package"
    assert ledger["parent_objective"] == "Update pkg"
    assert ledger["worker_sizing_budget"]["max_reads_per_worker_slice"] == DEFAULT_MAX_ESTIMATED_READS_PER_WORKER_TASK
    assert ledger["worker_sizing_budget"]["max_writes_per_worker_slice"] == DEFAULT_MAX_ESTIMATED_WRITES_PER_WORKER_TASK
    assert ledger["shared_invariants"] == ["Parser and handler packages must preserve public CLI behavior."]
    assert [package["status"] for package in ledger["packages"]] == ["succeeded", "succeeded"]
    assert {package["worker_team_id"] for package in ledger["packages"]} == {team["id"] for team in teams}
    assert all(package["result_ref"] for package in ledger["packages"])
    assert len(ledger["completed_evidence"]) == 2
    assert ledger["unresolved_blockers"] == []
    packages = conn.execute(
        "SELECT title, status, worker_team_id, metadata FROM engineering_team_plan_packages WHERE engineering_team_plan_id = ? ORDER BY sequence",
        (plan["id"],),
    ).fetchall()
    assert [package["status"] for package in packages] == ["succeeded", "succeeded"]
    assert {package["worker_team_id"] for package in packages} == {team["id"] for team in teams}
    first_package_metadata = json.loads(packages[0]["metadata"])
    assert first_package_metadata["estimated_worker_slices"] == 2
    assert first_package_metadata["split_reason"] == "Parser wiring can be handled by one small team."
    assert [team["metadata"]["decomposition_source"] for team in teams] == ["model_package", "model_package"]
    assert [team["max_internal_tasks"] for team in teams] == [3, 3]
    assert [json.loads(team_lead.requests[index].prompt)["max_internal_tasks"] for index in (1, 2)] == [3, 3]
    assert [task["metadata"]["package_title"] for task in team_tasks] == [
        "Extract parser wiring",
        "Extract command handlers",
    ]
    assert get_task(conn, task_id)["status"] == "needs_review"


def test_dispatch_parallel_workers_async_runs_independent_team_tasks(conn, config):
    copy_worker_prompt(config)
    task_id = create_ready_dispatch_task(
        conn,
        config,
        "pkg",
        "Refactor package",
        acceptance_criteria=["extract parser wiring", "extract command handlers"],
    )
    team_lead = QueuedDecompositionClient(
        [
            {
                "team_packages": [
                    {
                        "title": "Extract parser wiring",
                        "goal": "Move parser wiring into a focused module.",
                        "owned_paths": ["pkg/parser"],
                        "acceptance_criteria": ["extract parser wiring"],
                        "team_lead_role": "cli_refactor_team_lead",
                        "estimated_worker_slices": 2,
                        "max_estimated_reads_per_worker": DEFAULT_MAX_ESTIMATED_READS_PER_WORKER_TASK,
                        "max_estimated_writes_per_worker": DEFAULT_MAX_ESTIMATED_WRITES_PER_WORKER_TASK,
                        "split_reason": "Parser wiring can be handled by one small team.",
                        "integration_notes": ["Parser package must keep CLI registration behavior stable."],
                        "coordination_risks": ["Parser and handler packages must preserve public CLI behavior."],
                    },
                    {
                        "title": "Extract command handlers",
                        "goal": "Move command handlers into a focused module.",
                        "owned_paths": ["pkg/handlers"],
                        "acceptance_criteria": ["extract command handlers"],
                        "team_lead_role": "cli_refactor_team_lead",
                        "estimated_worker_slices": 2,
                        "max_estimated_reads_per_worker": DEFAULT_MAX_ESTIMATED_READS_PER_WORKER_TASK,
                        "max_estimated_writes_per_worker": DEFAULT_MAX_ESTIMATED_WRITES_PER_WORKER_TASK,
                        "split_reason": "Handler extraction is independent once CLI contract is preserved.",
                        "integration_notes": ["Handler package must integrate with parser package through CLI tests."],
                        "coordination_risks": ["Parser and handler packages must preserve public CLI behavior."],
                    },
                ],
                "rationale": "Parser and handler paths can run in separate teams.",
            },
            {
                "internal_tasks": [
                    {
                        "title": "Move parser registration",
                        "goal": "Move only parser registration into the parser package.",
                        "owned_paths": ["pkg/parser"],
                        "acceptance_criteria": ["extract parser wiring"],
                        "assigned_role": "parser_worker",
                        "estimated_reads": 2,
                        "estimated_writes": 1,
                        "split_reason": "One parser slice.",
                    }
                ]
            },
            {
                "internal_tasks": [
                    {
                        "title": "Move command handlers",
                        "goal": "Move only command handlers into the handlers package.",
                        "owned_paths": ["pkg/handlers"],
                        "acceptance_criteria": ["extract command handlers"],
                        "assigned_role": "handler_worker",
                        "estimated_reads": 2,
                        "estimated_writes": 1,
                        "split_reason": "One handler slice.",
                    }
                ]
            },
        ]
    )

    result = asyncio.run(
        dispatch_parallel_workers_async(
            conn,
            config,
            client_factory=lambda: AsyncPromptEditingClient(config.root),
            team_lead_client_factory=lambda: team_lead,
            task_ids=[task_id],
            max_workers=2,
            isolate_worktrees=False,
            enforce_tool_loop=False,
        )
    )

    teams = list_worker_teams(conn, task_id=task_id)
    team_tasks = [list_worker_team_tasks(conn, team["id"])[0] for team in teams]
    assert result.selected_task_ids == [task_id]
    assert len(team_lead.requests) >= 1
    assert len(teams) == 2
    assert len(result.task_results) == 2
    assert [task_result.worker_subloop_status for task_result in result.task_results] == ["succeeded", "succeeded"]
    assert [task_result.worker_team_task_id for task_result in result.task_results] == [
        team_tasks[0]["id"],
        team_tasks[1]["id"],
    ]
    assert [item["status"] for item in team_tasks] == ["succeeded", "succeeded"]
    assert get_sprint_worker_run(conn, result.sprint_worker_run_id)["metadata"] == {
        "mode": "async_parallel_dispatch",
        "execution_mode": "async",
    }
    trace_events = list_trace_events(conn, task_id=task_id)
    assert any(event["source"] == "worker_dispatcher.async_parallel_team_assignments" for event in trace_events)
    assert any(event["source"] == "worker_dispatcher.async_worker_team_branch" for event in trace_events)
    assert get_task(conn, task_id)["status"] == "needs_review"


def test_dispatch_parallel_workers_fails_when_team_decomposition_is_invalid(conn, config):
    copy_worker_prompt(config)
    task_id = create_ready_dispatch_task(
        conn,
        config,
        "pkg",
        "Refactor package",
        acceptance_criteria=["first slice", "second slice"],
    )
    team_lead = DecompositionClient({"internal_tasks": [{"title": "Unsafe", "goal": "Edit elsewhere", "owned_paths": ["other"]}]})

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
    assert result.task_results[0].error is not None
    assert "team lead decomposition failed validation" in result.task_results[0].error
    assert len(result.task_results[0].model_invocation_ids) == 2
    invocation = get_model_invocation_result(conn, result.task_results[0].model_invocation_ids[-1])
    assert invocation is not None
    assert invocation["role"] == "team_lead"
    assert invocation["error_class"] == "schema_invalid"
    assert get_task(conn, task_id)["status"] == "blocked"
    assert list_worker_teams(conn, task_id=task_id) == []
    event = next(
        event for event in list_events(conn, limit=20)
        if event["event_type"] == "task.blocked_by_decomposition_validation"
        and event["target_id"] == task_id
    )
    metadata = json.loads(event["metadata"])
    assert metadata["recommended_action"] == "repair_team_decomposition_contract"
    assert metadata["escalation"]["reason_code"] == "team_decomposition_contract_invalid"
    assert metadata["escalation"]["evidence"]["model_invocation_ids"] == result.task_results[0].model_invocation_ids


def test_dispatch_parallel_workers_blocks_and_records_invalid_package_decomposition(conn, config):
    copy_worker_prompt(config)
    task_id = create_ready_dispatch_task(
        conn,
        config,
        "pkg",
        "Refactor package",
        acceptance_criteria=["extract parser wiring"],
    )
    invalid_package_decomposition = {
        "internal_tasks": [
            {
                "title": "Unsafe parser move",
                "goal": "Edit outside the package bounds.",
                "owned_paths": ["other"],
                "acceptance_criteria": ["extract parser wiring"],
                "assigned_role": "parser_worker",
                "estimated_reads": 1,
                "estimated_writes": 1,
                "split_reason": "Invalid package slice.",
            }
        ]
    }
    team_lead = QueuedDecompositionClient(
        [
            {
                "team_packages": [
                    {
                        "title": "Extract parser wiring",
                        "goal": "Move parser wiring into a focused module.",
                        "owned_paths": ["pkg/parser"],
                        "acceptance_criteria": ["extract parser wiring"],
                        "team_lead_role": "cli_refactor_team_lead",
                        "estimated_worker_slices": 1,
                        "max_estimated_reads_per_worker": DEFAULT_MAX_ESTIMATED_READS_PER_WORKER_TASK,
                        "max_estimated_writes_per_worker": DEFAULT_MAX_ESTIMATED_WRITES_PER_WORKER_TASK,
                        "split_reason": "Parser wiring can be handled by one small team.",
                    }
                ],
                "rationale": "One package is enough.",
            },
            invalid_package_decomposition,
            invalid_package_decomposition,
        ]
    )

    result = dispatch_parallel_workers(
        conn,
        config,
        client_factory=lambda: PromptEditingClient(config.root),
        team_lead_client_factory=lambda: team_lead,
        task_ids=[task_id],
        max_workers=2,
        isolate_worktrees=False,
        enforce_tool_loop=False,
    )

    assert result.task_results[0].worker_run_id is None
    assert result.task_results[0].error is not None
    assert "team lead package decomposition failed validation" in result.task_results[0].error
    assert len(result.task_results[0].model_invocation_ids) == 2
    invocation = get_model_invocation_result(conn, result.task_results[0].model_invocation_ids[-1])
    assert invocation is not None
    assert invocation["role"] == "team_lead"
    assert invocation["error_class"] == "schema_invalid"
    assert get_task(conn, task_id)["status"] == "blocked"
    event = next(
        event for event in list_events(conn, limit=20)
        if event["event_type"] == "task.blocked_by_decomposition_validation"
        and event["target_id"] == task_id
    )
    metadata = json.loads(event["metadata"])
    assert metadata["recommended_action"] == "repair_team_decomposition_contract"
    assert metadata["escalation"]["reason_code"] == "team_decomposition_contract_invalid"


def test_dispatch_parallel_workers_blocks_and_records_invalid_engineering_team_plan(conn, config):
    copy_worker_prompt(config)
    task_id = create_ready_dispatch_task(
        conn,
        config,
        "pkg",
        "Large platform migration",
        acceptance_criteria=["API workflow works", "CLI workflow works"],
    )
    team_lead = DecompositionClient(
        {
            "status": "requires_further_parent_split",
            "reason": "Two teams cannot cover this parent safely.",
        }
    )

    result = dispatch_parallel_workers(
        conn,
        config,
        client_factory=lambda: PromptEditingClient(config.root),
        team_lead_client_factory=lambda: team_lead,
        task_ids=[task_id],
        max_workers=2,
        isolate_worktrees=False,
        enforce_tool_loop=False,
    )

    assert result.task_results[0].worker_run_id is None
    assert result.task_results[0].error is not None
    assert "engineering team plan failed validation" in result.task_results[0].error
    assert len(result.task_results[0].model_invocation_ids) == 1
    invocation = get_model_invocation_result(conn, result.task_results[0].model_invocation_ids[0])
    assert invocation is not None
    assert invocation["role"] == "engineering_lead"
    assert invocation["error_class"] == "schema_invalid"
    assert get_task(conn, task_id)["status"] == "blocked"
    event = next(
        event for event in list_events(conn, limit=20)
        if event["event_type"] == "task.blocked_by_parent_split_required"
        and event["target_id"] == task_id
    )
    metadata = json.loads(event["metadata"])
    assert metadata["recommended_action"] == "repair_parent_split_contract"
    assert metadata["escalation"]["reason_code"] == "parent_split_contract_invalid"


def test_dispatch_parallel_workers_rejects_oversized_team_decomposition_slice(conn, config):
    copy_worker_prompt(config)
    task_id = create_ready_dispatch_task(
        conn,
        config,
        "pkg",
        "Refactor package",
        acceptance_criteria=["split a broad implementation into bounded worker slices"],
    )
    team_lead = DecompositionClient(
        {
            "internal_tasks": [
                {
                    "title": "Oversized slice",
                    "goal": "Touch too much code in one worker task.",
                    "owned_paths": ["pkg"],
                    "acceptance_criteria": ["broad implementation is complete"],
                    "estimated_reads": DEFAULT_MAX_ESTIMATED_READS_PER_WORKER_TASK + 1,
                    "estimated_writes": 1,
                    "split_reason": "Still too broad.",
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

    assert result.task_results[0].worker_run_id is None
    assert result.task_results[0].error is not None
    assert "estimated_reads exceeds max_reads_per_worker" in result.task_results[0].error
    assert list_worker_teams(conn, task_id=task_id) == []


def test_dispatch_parallel_workers_retries_discovery_only_slice_for_refactor_parent(conn, config):
    copy_worker_prompt(config)
    task_id = create_ready_dispatch_task(
        conn,
        config,
        "pkg",
        "Refactor package",
        acceptance_criteria=["extract parser wiring into a focused module"],
    )
    team_lead = QueuedDecompositionClient(
        [
            {
                "internal_tasks": [
                    {
                        "title": "Find parser candidate files",
                        "goal": "Locate files that may contain parser wiring.",
                        "owned_paths": ["pkg"],
                        "acceptance_criteria": ["candidate files are identified"],
                        "estimated_reads": 4,
                        "estimated_writes": 0,
                    }
                ]
            },
            {
                "internal_tasks": [
                    {
                        "title": "Extract parser wiring",
                        "goal": "Inspect the parser wiring, decide the minimal extraction, and implement it or report a blocker.",
                        "owned_paths": ["pkg"],
                        "acceptance_criteria": ["extract parser wiring into a focused module"],
                        "test_expectations": [regression_coverage_command_text()],
                        "estimated_reads": 4,
                        "estimated_writes": 1,
                        "split_reason": "Combines bounded inspection with implementation responsibility.",
                    }
                ]
            },
        ]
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
    assert result.task_results[0].worker_run_id is not None
    assert len(team_lead.requests) == 2
    retry_prompt = json.loads(team_lead.requests[1].prompt)
    assert "validation_feedback" in retry_prompt
    assert "discovery-only" in retry_prompt["validation_feedback"]["reason"]
    team_tasks = list_worker_team_tasks(conn, result.task_results[0].worker_team_id)
    assert [task["title"] for task in team_tasks] == ["Extract parser wiring"]


def test_dispatch_parallel_workers_orders_forward_team_decomposition_dependency(conn, config):
    copy_worker_prompt(config)
    task_id = create_ready_dispatch_task(
        conn,
        config,
        "pkg",
        "Refactor package",
        acceptance_criteria=["first slice", "second slice"],
    )
    team_lead = DecompositionClient(
        {
            "internal_tasks": [
                {
                    "title": "First slice",
                    "goal": "Implement the first slice.",
                    "owned_paths": ["pkg"],
                    "acceptance_criteria": ["first slice"],
                    "focused_validation": ["focused evidence for first slice"],
                    "dependencies": ["Second slice"],
                },
                {
                    "title": "Second slice",
                    "goal": "Implement the second slice.",
                    "owned_paths": ["pkg"],
                    "acceptance_criteria": ["second slice"],
                    "focused_validation": ["focused evidence for second slice"],
                },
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
    teams = list_worker_teams(conn, task_id=task_id)
    assert len(teams) == 1
    team_tasks = list_worker_team_tasks(conn, teams[0]["id"])
    assert [task["title"] for task in team_tasks] == ["Second slice", "First slice"]
    assert team_tasks[0]["status"] == "succeeded"
