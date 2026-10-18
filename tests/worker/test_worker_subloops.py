import asyncio
import json

import pytest

from asec.monitoring.audit import list_events
from asec.code_intelligence import assemble_task_context
from asec.control.models import TaskCreate
from asec.worker.models import WorkerDecisionCreate, WorkerResultCreate, WorkerReviewCreate, WorkerRunCreate
from asec.control.states import transition_task
from asec.control.tasks import create_task, get_task
from asec.worker.worker_subloops import (
    complete_worker_subloop,
    create_worker_subloop,
    escalate_worker_subloop_terminal,
    execute_worker_subloop_attempt_async,
    extend_worker_subloop_attempt_limit,
    get_worker_subloop,
    list_worker_attempts,
    list_worker_subloops,
    record_worker_attempt,
    review_worker_subloop_attempt,
    retry_worker_subloop_attempt_async,
    run_worker_subloop_until_terminal_async,
    update_worker_attempt_review,
)
from asec.worker.workers import (
    create_worker_review,
    create_worker_run,
    decide_worker_run,
    submit_worker_result,
)
from asec.model_clients.base import ModelRequest, ModelResponse
from tests.worker.test_worker_execution import EditingClient, FailingClient, _copy_worker_prompt
from tests.worker.test_workers import create_ready_task_with_context


_review_worker_subloop_attempt_async = review_worker_subloop_attempt


def review_worker_subloop_attempt(*args, **kwargs):
    return asyncio.run(_review_worker_subloop_attempt_async(*args, **kwargs))


class SequenceClient:
    def __init__(self, contents: list[str], edits: list[dict[str, str]] | None = None, root=None) -> None:
        self.contents = contents
        self.edits = edits or []
        self.root = root
        self.requests: list[ModelRequest] = []

    async def complete(self, request: ModelRequest) -> ModelResponse:
        self.requests.append(request)
        call_index = len(self.requests) - 1
        index = min(call_index, len(self.contents) - 1)
        if self.root is not None and self.edits:
            edit_index = min(call_index, len(self.edits) - 1)
            for relative_path, content in self.edits[edit_index].items():
                path = self.root / relative_path
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(content, encoding="utf-8")
        return ModelResponse(content=self.contents[index], exit_code=0, model="fake-worker")


class AsyncSequenceClient(SequenceClient):
    async def complete(self, request: ModelRequest) -> ModelResponse:
        return await super().complete(request)


class _AsyncClientAdapter:
    def __init__(self, client):
        self.client = client

    async def complete(self, request: ModelRequest) -> ModelResponse:
        return await self.client.complete(request)


def _async_client(client):
    return client if hasattr(client, "complete") else _AsyncClientAdapter(client)


def execute_worker_subloop_attempt(*args, **kwargs):
    if "client" in kwargs:
        kwargs["client"] = _async_client(kwargs["client"])
    return asyncio.run(execute_worker_subloop_attempt_async(*args, **kwargs))


def retry_worker_subloop_attempt(*args, **kwargs):
    if "client" in kwargs:
        kwargs["client"] = _async_client(kwargs["client"])
    return asyncio.run(retry_worker_subloop_attempt_async(*args, **kwargs))


def run_worker_subloop_until_terminal(*args, **kwargs):
    if "client" in kwargs:
        kwargs["client"] = _async_client(kwargs["client"])
    return asyncio.run(run_worker_subloop_until_terminal_async(*args, **kwargs))


def test_no_change_deferred_parent_implementation_retry_completes_subloop_blocked(conn, config):
    _, task_id, _ = create_ready_task_with_context(conn, config)
    subloop_id = create_worker_subloop(conn, config, task_id=task_id)
    run_id = create_worker_run(conn, config, WorkerRunCreate(task_id=task_id), actor="worker")
    record_worker_attempt(
        conn,
        config,
        worker_subloop_id=subloop_id,
        worker_run_id=run_id,
        status="retry_requested",
        metadata={
            "changed_files": [],
            "failure_count": 1,
            "failures": [
                "result_contract_error: deliverable D1 claimed satisfied docs_change without recorded changed files"
            ],
            "validation_scope": "deferred_parent",
            "worker_team_task_metadata": {
                "validation_scope": "deferred_parent",
                "implementation_pressure": True,
                "task_intent": {"requires_code_change": True, "requires_implementation": True},
            },
        },
    )
    client = SequenceClient([json.dumps({"worker_result": {"changed_files": []}})])

    result = run_worker_subloop_until_terminal(conn, config, worker_subloop_id=subloop_id, client=client)

    attempts = list_worker_attempts(conn, subloop_id)
    assert result.status == "blocked"
    assert get_worker_subloop(conn, subloop_id)["status"] == "blocked"
    assert attempts[-1]["status"] == "blocked"
    assert client.requests == []


def test_repeated_deferred_parent_proof_shape_retry_synthesizes_success(conn, config):
    _, task_id, _ = create_ready_task_with_context(conn, config)
    subloop_id = create_worker_subloop(conn, config, task_id=task_id)
    failures = [
        "result_contract_error: worker claimed acceptance coverage outside assigned task criteria: scoped report",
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
                "prior_changed_files": ["billing_platform/validation.py"],
                "failure_count": len(failures),
                "failures": failures,
                "validation_scope": "deferred_parent",
                "worker_team_task_metadata": {
                    "validation_scope": "deferred_parent",
                    "verification_only": True,
                    "task_intent": {
                        "task_kind": "verification",
                        "requires_code_change": False,
                        "requires_implementation": False,
                    },
                },
            },
        )
    client = SequenceClient([json.dumps({"worker_result": {"changed_files": []}})])

    result = run_worker_subloop_until_terminal(conn, config, worker_subloop_id=subloop_id, client=client)

    attempts = list_worker_attempts(conn, subloop_id)
    assert result.status == "succeeded"
    assert get_worker_subloop(conn, subloop_id)["status"] == "succeeded"
    assert attempts[-1]["status"] == "succeeded"
    assert "parent-synthesized proof" in attempts[-1]["critique"]
    assert client.requests == []


def test_repeated_proof_shape_retry_without_prior_changes_still_blocks(conn, config):
    _, task_id, _ = create_ready_task_with_context(conn, config)
    subloop_id = create_worker_subloop(conn, config, task_id=task_id)
    failures = [
        "result_contract_error: worker claimed acceptance coverage outside assigned task criteria: scoped report",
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
                "prior_changed_files": [],
                "failure_count": len(failures),
                "failures": failures,
                "validation_scope": "deferred_parent",
                "worker_team_task_metadata": {
                    "validation_scope": "deferred_parent",
                    "verification_only": True,
                    "task_intent": {
                        "task_kind": "verification",
                        "requires_code_change": False,
                        "requires_implementation": False,
                    },
                },
            },
        )
    client = SequenceClient([json.dumps({"worker_result": {"changed_files": []}})])

    result = run_worker_subloop_until_terminal(conn, config, worker_subloop_id=subloop_id, client=client)

    attempts = list_worker_attempts(conn, subloop_id)
    assert result.status == "blocked"
    assert attempts[-1]["status"] == "blocked"
    assert "parent-synthesized proof" not in (attempts[-1]["critique"] or "")
    assert client.requests == []


def test_repeated_proof_shape_retry_mixed_with_real_test_failure_still_blocks(conn, config):
    _, task_id, _ = create_ready_task_with_context(conn, config)
    subloop_id = create_worker_subloop(conn, config, task_id=task_id)
    failures = [
        "result_contract_error: worker claimed acceptance coverage outside assigned task criteria: scoped report",
        "tool request failed (command_failed): stdout=FAILED specs/test_billing.py::test_validation",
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
                "prior_changed_files": ["billing_platform/validation.py"],
                "failure_count": len(failures),
                "failures": failures,
                "validation_scope": "deferred_parent",
                "worker_team_task_metadata": {
                    "validation_scope": "deferred_parent",
                    "verification_only": True,
                    "task_intent": {
                        "task_kind": "verification",
                        "requires_code_change": False,
                        "requires_implementation": False,
                    },
                },
            },
        )
    client = SequenceClient([json.dumps({"worker_result": {"changed_files": []}})])

    result = run_worker_subloop_until_terminal(conn, config, worker_subloop_id=subloop_id, client=client)

    attempts = list_worker_attempts(conn, subloop_id)
    assert result.status == "blocked"
    assert attempts[-1]["status"] == "blocked"
    assert "parent-synthesized proof" not in (attempts[-1]["critique"] or "")
    assert client.requests == []


def test_verification_slice_claiming_implementation_pressure_still_blocks(conn, config):
    _, task_id, _ = create_ready_task_with_context(conn, config)
    subloop_id = create_worker_subloop(conn, config, task_id=task_id)
    failures = [
        "result_contract_error: deliverable D1 claimed satisfied code_change without recorded changed files"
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
                "prior_changed_files": ["billing_platform/validation.py"],
                "failure_count": len(failures),
                "failures": failures,
                "validation_scope": "deferred_parent",
                "worker_team_task_metadata": {
                    "validation_scope": "deferred_parent",
                    "verification_only": True,
                    "implementation_pressure": True,
                    "task_intent": {
                        "task_kind": "implementation",
                        "requires_code_change": True,
                        "requires_implementation": True,
                    },
                },
            },
        )
    client = SequenceClient([json.dumps({"worker_result": {"changed_files": []}})])

    result = run_worker_subloop_until_terminal(conn, config, worker_subloop_id=subloop_id, client=client)

    attempts = list_worker_attempts(conn, subloop_id)
    assert result.status == "blocked"
    assert attempts[-1]["status"] == "blocked"
    assert "parent-synthesized proof" not in (attempts[-1]["critique"] or "")
    assert client.requests == []


def test_worker_subloop_groups_worker_run_attempts(conn, config):
    project_id, task_id, _ = create_ready_task_with_context(conn, config)
    subloop_id = create_worker_subloop(
        conn,
        config,
        task_id=task_id,
        started_by="orchestrator",
        metadata={"mode": "v2_subloop"},
    )
    first_run_id = create_worker_run(conn, config, WorkerRunCreate(task_id=task_id), actor="worker")
    first_attempt_id = record_worker_attempt(
        conn,
        config,
        worker_subloop_id=subloop_id,
        worker_run_id=first_run_id,
        actor="orchestrator",
    )

    update_worker_attempt_review(
        conn,
        config,
        attempt_id=first_attempt_id,
        status="retry_requested",
        critique="Add regression test evidence before final submission.",
        actor="engineering_lead",
    )
    second_run_id = create_worker_run(conn, config, WorkerRunCreate(task_id=task_id), actor="worker")
    second_attempt_id = record_worker_attempt(
        conn,
        config,
        worker_subloop_id=subloop_id,
        worker_run_id=second_run_id,
        status="submitted",
        actor="orchestrator",
    )
    update_worker_attempt_review(
        conn,
        config,
        attempt_id=second_attempt_id,
        status="succeeded",
        critique="Attempt satisfies local review.",
        actor="engineering_lead",
    )
    complete_worker_subloop(conn, config, worker_subloop_id=subloop_id, status="succeeded", actor="orchestrator")

    subloop = get_worker_subloop(conn, subloop_id)
    assert subloop["project_id"] == project_id
    assert subloop["task_id"] == task_id
    assert subloop["status"] == "succeeded"
    assert subloop["max_attempts"] == 3
    assert subloop["metadata"] == {"mode": "v2_subloop"}
    assert subloop["completed_at"] is not None

    attempts = list_worker_attempts(conn, subloop_id)
    assert [attempt["worker_run_id"] for attempt in attempts] == [first_run_id, second_run_id]
    assert [attempt["attempt_number"] for attempt in attempts] == [1, 2]
    assert attempts[0]["status"] == "retry_requested"
    assert attempts[0]["critique"] == "Add regression test evidence before final submission."
    assert attempts[0]["completed_at"] is None
    assert attempts[1]["status"] == "succeeded"
    assert attempts[1]["completed_at"] is not None

    event_types = [event["event_type"] for event in list_events(conn)]
    assert "worker_subloop.created" in event_types
    assert "worker_attempt.recorded" in event_types
    assert "worker_attempt.reviewed" in event_types
    assert "worker_subloop.completed" in event_types


def test_worker_subloop_list_filters(conn, config):
    project_id, task_id, _ = create_ready_task_with_context(conn, config)
    subloop_id = create_worker_subloop(conn, config, task_id=task_id)

    assert [subloop["id"] for subloop in list_worker_subloops(conn, project_id=project_id)] == [subloop_id]
    assert [subloop["id"] for subloop in list_worker_subloops(conn, task_id=task_id)] == [subloop_id]
    assert [subloop["id"] for subloop in list_worker_subloops(conn, status="created")] == [subloop_id]

    with pytest.raises(ValueError, match="invalid worker subloop status"):
        list_worker_subloops(conn, status="unknown")


def test_worker_subloop_attempt_limit_is_enforced(conn, config):
    _, task_id, _ = create_ready_task_with_context(conn, config)
    subloop_id = create_worker_subloop(conn, config, task_id=task_id, max_attempts=1)
    first_run_id = create_worker_run(conn, config, WorkerRunCreate(task_id=task_id), actor="worker")
    second_run_id = create_worker_run(conn, config, WorkerRunCreate(task_id=task_id), actor="worker")

    record_worker_attempt(conn, config, worker_subloop_id=subloop_id, worker_run_id=first_run_id)

    with pytest.raises(ValueError, match="worker subloop attempt limit reached"):
        record_worker_attempt(conn, config, worker_subloop_id=subloop_id, worker_run_id=second_run_id)


def test_worker_subloop_rejects_attempt_for_other_task(conn, config):
    project_id, first_task_id, _ = create_ready_task_with_context(conn, config)
    second_task_id = create_task(
        conn,
        config,
        TaskCreate(
            project_id=project_id,
            title="Update other module",
            goal="Change another module",
            owner_role="platform",
            owned_paths=["pkg/other.py"],
            acceptance_criteria=["other module is updated"],
        ),
    )
    assemble_task_context(conn, config, second_task_id)
    transition_task(conn, config, task_id=second_task_id, new_status="ready")
    subloop_id = create_worker_subloop(conn, config, task_id=first_task_id)
    other_run_id = create_worker_run(conn, config, WorkerRunCreate(task_id=second_task_id), actor="worker")

    with pytest.raises(ValueError, match="worker attempt run does not belong to subloop task"):
        record_worker_attempt(conn, config, worker_subloop_id=subloop_id, worker_run_id=other_run_id)


def test_worker_subloop_schema_exists_after_init(conn):
    tables = {
        row["name"]
        for row in conn.execute(
            "SELECT name FROM sqlite_master WHERE type = 'table' AND name LIKE 'worker_%'"
        ).fetchall()
    }

    assert "worker_subloops" in tables
    assert "worker_attempts" in tables


def test_worker_subloop_records_json_metadata(conn, config):
    _, task_id, _ = create_ready_task_with_context(conn, config)
    subloop_id = create_worker_subloop(conn, config, task_id=task_id, metadata={"source": "test"})
    run_id = create_worker_run(conn, config, WorkerRunCreate(task_id=task_id), actor="worker")
    attempt_id = record_worker_attempt(
        conn,
        config,
        worker_subloop_id=subloop_id,
        worker_run_id=run_id,
        metadata={"tool_rounds": 2},
    )

    raw_subloop = conn.execute("SELECT metadata FROM worker_subloops WHERE id = ?", (subloop_id,)).fetchone()
    raw_attempt = conn.execute("SELECT metadata FROM worker_attempts WHERE id = ?", (attempt_id,)).fetchone()
    assert json.loads(raw_subloop["metadata"]) == {"source": "test"}
    assert json.loads(raw_attempt["metadata"]) == {"tool_rounds": 2}


def test_worker_subloop_executes_single_attempt_and_records_worker_run(conn, config):
    _copy_worker_prompt(config)
    _, task_id, _ = create_ready_task_with_context(conn, config)
    client = EditingClient(config.root, {"pkg/module.py": "def run():\n    return 'subloop'\n"})

    result = execute_worker_subloop_attempt(
        conn,
        config,
        task_id=task_id,
        client=client,
        plan={"summary": "Change module return value."},
        enforce_tool_loop=False,
    )

    assert result.attempt_status == "submitted"
    subloop = get_worker_subloop(conn, result.worker_subloop_id)
    assert subloop["status"] == "running"
    attempts = list_worker_attempts(conn, result.worker_subloop_id)
    assert len(attempts) == 1
    assert attempts[0]["id"] == result.worker_attempt_id
    assert attempts[0]["worker_run_id"] == result.worker_execution.worker_run_id
    assert attempts[0]["status"] == "submitted"
    assert attempts[0]["metadata"]["changed_files"] == ["pkg/module.py"]
    assert attempts[0]["metadata"]["failure_count"] == 0
    assert result.to_dict()["worker_execution"]["changed_files"] == ["pkg/module.py"]


def test_worker_subloop_executes_attempt_for_existing_subloop(conn, config):
    _copy_worker_prompt(config)
    _, task_id, _ = create_ready_task_with_context(conn, config)
    subloop_id = create_worker_subloop(conn, config, task_id=task_id)
    client = EditingClient(config.root, {"pkg/module.py": "def run():\n    return 'existing'\n"})

    result = execute_worker_subloop_attempt(
        conn,
        config,
        task_id=task_id,
        worker_subloop_id=subloop_id,
        client=client,
        enforce_tool_loop=False,
    )

    assert result.worker_subloop_id == subloop_id
    assert list_worker_attempts(conn, subloop_id)[0]["worker_run_id"] == result.worker_execution.worker_run_id


def test_worker_subloop_attempt_records_failed_model_execution(conn, config):
    _copy_worker_prompt(config)
    _, task_id, _ = create_ready_task_with_context(conn, config)

    result = execute_worker_subloop_attempt(
        conn,
        config,
        task_id=task_id,
        client=FailingClient(),
        enforce_tool_loop=False,
    )

    assert result.attempt_status == "failed"
    attempts = list_worker_attempts(conn, result.worker_subloop_id)
    assert attempts[0]["status"] == "failed"
    assert attempts[0]["metadata"]["failure_count"] >= 1
    assert result.worker_execution.exit_code == 1


def test_worker_subloop_escalates_success_to_operator_gate(conn, config):
    _copy_worker_prompt(config)
    _, task_id, _ = create_ready_task_with_context(conn, config)
    complete = json.dumps(
        {
            "worker_result": {
                "changed_files": [],
                "tests_run": ["pytest tests/test_workers.py"],
                "test_status": "passed",
                "failures": [],
                "acceptance_criteria_coverage": ["task is already satisfied"],
            }
        }
    )
    result = run_worker_subloop_until_terminal(
        conn,
        config,
        task_id=task_id,
        client=SequenceClient([complete]),
        enforce_tool_loop=False,
    )

    escalation = escalate_worker_subloop_terminal(conn, config, worker_subloop_id=result.worker_subloop_id)

    assert escalation.status == "succeeded"
    assert escalation.recommended_next_action == "operator_worker_decision"
    assert escalation.recommended_operator_decision == "accept"
    assert escalation.operator_decision_options == ["accept", "request_changes", "reject"]
    assert escalation.worker_run_id == result.attempt_results[-1].worker_execution.worker_run_id
    assert escalation.already_escalated is False
    subloop = get_worker_subloop(conn, result.worker_subloop_id)
    assert subloop["metadata"]["escalation"]["worker_run_id"] == escalation.worker_run_id
    assert "worker_subloop.escalated" in [event["event_type"] for event in list_events(conn)]

    repeated = escalate_worker_subloop_terminal(conn, config, worker_subloop_id=result.worker_subloop_id)

    assert repeated.to_dict() == {**escalation.to_dict(), "already_escalated": True}


def test_worker_subloop_escalates_after_operator_acceptance(conn, config):
    _copy_worker_prompt(config)
    _, task_id, _ = create_ready_task_with_context(conn, config)
    complete = json.dumps(
        {
            "worker_result": {
                "changed_files": [],
                "tests_run": ["pytest tests/test_workers.py"],
                "test_status": "passed",
                "failures": [],
                "acceptance_criteria_coverage": ["task is already satisfied"],
            }
        }
    )
    result = run_worker_subloop_until_terminal(
        conn,
        config,
        task_id=task_id,
        client=SequenceClient([complete]),
        enforce_tool_loop=False,
    )
    worker_run_id = result.attempt_results[-1].worker_execution.worker_run_id
    decide_worker_run(
        conn,
        config,
        WorkerDecisionCreate(
            worker_run_id=worker_run_id,
            decision="accept",
            actor="operator",
            reason="local review approved before subloop escalation",
        ),
    )

    escalation = escalate_worker_subloop_terminal(conn, config, worker_subloop_id=result.worker_subloop_id)

    assert escalation.status == "succeeded"
    assert escalation.worker_run_id == worker_run_id
    assert escalation.recommended_operator_decision == "accept"


def test_worker_subloop_escalates_failed_attempt_limit_to_operator_gate(conn, config):
    _copy_worker_prompt(config)
    _, task_id, _ = create_ready_task_with_context(conn, config)
    incomplete = json.dumps(
        {
            "worker_result": {
                "changed_files": ["pkg/module.py"],
                "tests_run": [],
                "test_status": "not_run",
                "failures": [],
                "acceptance_criteria_coverage": ["implementation changed"],
            }
        }
    )
    subloop_id = create_worker_subloop(conn, config, task_id=task_id, max_attempts=1)
    result = run_worker_subloop_until_terminal(
        conn,
        config,
        worker_subloop_id=subloop_id,
        client=SequenceClient([incomplete], edits=[{"pkg/module.py": "def run():\n    return 'attempt'\n"}], root=config.root),
        metadata={"source": "limit-test"},
        enforce_tool_loop=False,
    )

    escalation = escalate_worker_subloop_terminal(conn, config, worker_subloop_id=result.worker_subloop_id)

    assert escalation.status == "failed"
    assert escalation.recommended_next_action == "operator_worker_decision"
    assert escalation.recommended_operator_decision == "request_changes"
    assert escalation.operator_decision_options == ["request_changes", "reject"]


def test_worker_subloop_escalates_blocked_terminal_state(conn, config):
    _, task_id, _ = create_ready_task_with_context(conn, config)
    run_id = create_worker_run(conn, config, WorkerRunCreate(task_id=task_id), actor="worker")
    submit_worker_result(
        conn,
        config,
        WorkerResultCreate(
            worker_run_id=run_id,
            test_status="blocked",
            failures=["missing approved dependency"],
            acceptance_criteria_coverage=["worker identified the blocker"],
        ),
        actor="worker",
    )
    review_id = create_worker_review(
        conn,
        config,
        WorkerReviewCreate(
            worker_run_id=run_id,
            verdict="block",
            findings=["dependency is unavailable"],
            required_changes=["approve or replace dependency"],
        ),
    )
    subloop_id = create_worker_subloop(conn, config, task_id=task_id)
    attempt_id = record_worker_attempt(conn, config, worker_subloop_id=subloop_id, worker_run_id=run_id, status="blocked")
    update_worker_attempt_review(
        conn,
        config,
        attempt_id=attempt_id,
        status="blocked",
        review_id=review_id,
        critique="approve or replace dependency",
    )
    complete_worker_subloop(conn, config, worker_subloop_id=subloop_id, status="blocked")

    escalation = escalate_worker_subloop_terminal(conn, config, worker_subloop_id=subloop_id)

    assert escalation.status == "blocked"
    assert escalation.summary == "Subloop ended on a blocker; operator should decide whether to repair scope/tooling or reject."
    assert escalation.recommended_operator_decision == "request_changes"


def test_worker_subloop_escalates_needs_operator_terminal_state(conn, config):
    _, task_id, _ = create_ready_task_with_context(conn, config)
    run_id = create_worker_run(conn, config, WorkerRunCreate(task_id=task_id), actor="worker")
    submit_worker_result(
        conn,
        config,
        WorkerResultCreate(
            worker_run_id=run_id,
            tests_run=["pytest tests/test_worker_subloops.py"],
            test_status="passed",
            acceptance_criteria_coverage=["operator approval is required"],
        ),
        actor="worker",
    )
    review_id = create_worker_review(
        conn,
        config,
        WorkerReviewCreate(
            worker_run_id=run_id,
            verdict="needs_human",
            findings=["permission decision is required"],
        ),
    )
    subloop_id = create_worker_subloop(conn, config, task_id=task_id)
    attempt_id = record_worker_attempt(conn, config, worker_subloop_id=subloop_id, worker_run_id=run_id, status="blocked")
    update_worker_attempt_review(
        conn,
        config,
        attempt_id=attempt_id,
        status="blocked",
        review_id=review_id,
        critique="permission decision is required",
    )
    complete_worker_subloop(conn, config, worker_subloop_id=subloop_id, status="needs_operator")

    escalation = escalate_worker_subloop_terminal(conn, config, worker_subloop_id=subloop_id)

    assert escalation.status == "needs_operator"
    assert escalation.recommended_next_action == "operator_intervention"
    assert escalation.summary == "Subloop requires operator intervention before further execution."


def test_worker_subloop_escalation_rejects_nonterminal_or_unreviewed_state(conn, config):
    _, task_id, _ = create_ready_task_with_context(conn, config)
    subloop_id = create_worker_subloop(conn, config, task_id=task_id)

    with pytest.raises(ValueError, match="not terminal"):
        escalate_worker_subloop_terminal(conn, config, worker_subloop_id=subloop_id)

    complete_worker_subloop(conn, config, worker_subloop_id=subloop_id, status="failed")
    with pytest.raises(ValueError, match="requires at least one attempt"):
        escalate_worker_subloop_terminal(conn, config, worker_subloop_id=subloop_id)

    other_subloop_id = create_worker_subloop(conn, config, task_id=task_id)
    run_id = create_worker_run(conn, config, WorkerRunCreate(task_id=task_id), actor="worker")
    record_worker_attempt(conn, config, worker_subloop_id=other_subloop_id, worker_run_id=run_id, status="submitted")
    complete_worker_subloop(conn, config, worker_subloop_id=other_subloop_id, status="succeeded")
    with pytest.raises(ValueError, match="final worker run status reviewed or accepted"):
        escalate_worker_subloop_terminal(conn, config, worker_subloop_id=other_subloop_id)

    with pytest.raises(ValueError, match="worker subloop not found"):
        escalate_worker_subloop_terminal(conn, config, worker_subloop_id="missing")

    with pytest.raises(ValueError, match="invalid terminal"):
        complete_worker_subloop(conn, config, worker_subloop_id=other_subloop_id, status="running")

    with pytest.raises(ValueError, match="worker subloop not found"):
        complete_worker_subloop(conn, config, worker_subloop_id="missing", status="failed")


def test_worker_subloop_creation_validation(conn, config):
    _, task_id, _ = create_ready_task_with_context(conn, config)

    with pytest.raises(ValueError, match="max_attempts must be at least 1"):
        create_worker_subloop(conn, config, task_id=task_id, max_attempts=0)

    with pytest.raises(ValueError, match="task not found"):
        create_worker_subloop(conn, config, task_id="missing")


def test_worker_subloop_attempt_limit_can_be_extended_while_active(conn, config):
    _, task_id, _ = create_ready_task_with_context(conn, config)
    subloop_id = create_worker_subloop(conn, config, task_id=task_id, max_attempts=3)

    updated = extend_worker_subloop_attempt_limit(
        conn,
        config,
        worker_subloop_id=subloop_id,
        max_attempts=5,
        actor="operator",
    )

    assert updated["max_attempts"] == 5
    assert get_worker_subloop(conn, subloop_id)["max_attempts"] == 5
    event = next(event for event in list_events(conn) if event["event_type"] == "worker_subloop.max_attempts_extended")
    assert event["target_id"] == subloop_id
    assert json.loads(event["metadata"])["previous_max_attempts"] == 3


def test_worker_subloop_attempt_limit_extension_rejects_lower_or_terminal_subloops(conn, config):
    _, task_id, _ = create_ready_task_with_context(conn, config)
    subloop_id = create_worker_subloop(conn, config, task_id=task_id, max_attempts=3)

    with pytest.raises(ValueError, match="greater than current value 3"):
        extend_worker_subloop_attempt_limit(conn, config, worker_subloop_id=subloop_id, max_attempts=3)

    complete_worker_subloop(conn, config, worker_subloop_id=subloop_id, status="failed")
    with pytest.raises(ValueError, match="can only be extended while active"):
        extend_worker_subloop_attempt_limit(conn, config, worker_subloop_id=subloop_id, max_attempts=4)
