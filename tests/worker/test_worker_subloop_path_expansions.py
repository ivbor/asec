import asyncio
import json

from asec.model_clients.base import ModelRequest, ModelResponse
from asec.monitoring.audit import list_events
from asec.tools.executor import create_tool_request, run_tool_request as run_tool_request_call
from asec.tools.models import ToolRequestCreate
from asec.tracing import list_trace_events
from asec.worker.models import WorkerRunCreate
from asec.worker.path_expansions import (
    PathExpansionRequestCreate,
    approved_paths_for_task,
    create_path_expansion_request,
    get_path_expansion_request,
    revoke_path_expansion_request,
    review_path_expansion_request as review_path_expansion_request_async,
)
from asec.worker.worker_subloops import (
    complete_worker_subloop,
    create_worker_subloop,
    execute_worker_subloop_attempt_async,
    review_worker_subloop_attempt as review_worker_subloop_attempt_async,
)
from asec.worker.workers import create_worker_run, get_worker_run
from tests.worker.test_worker_execution import ToolRequestClient, _copy_worker_prompt
from tests.worker.test_workers import create_ready_task_with_context


def run_tool_request(*args, **kwargs):
    return asyncio.run(run_tool_request_call(*args, **kwargs))


def review_worker_subloop_attempt(*args, **kwargs):
    return asyncio.run(review_worker_subloop_attempt_async(*args, **kwargs))


def review_path_expansion_request(*args, **kwargs):
    return asyncio.run(review_path_expansion_request_async(*args, **kwargs))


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


def path_expansion_approval_client() -> ToolRequestClient:
    return ToolRequestClient(
        json.dumps(
            {
                "decision": "approve",
                "reason": "The requested path is narrow, in-repo, non-conflicting, and tied to the deliverable evidence.",
                "feedback": [],
            }
        )
    )


def test_worker_subloop_team_lead_model_approves_safe_path_expansion(conn, config):
    _copy_worker_prompt(config)
    _, task_id, _ = create_ready_task_with_context(conn, config)
    conn.execute("UPDATE tasks SET owned_paths = ? WHERE id = ?", (json.dumps(["pkg/module.py"]), task_id))
    content = json.dumps(
        {
            "worker_result": {
                "changed_files": [],
                "tests_run": [],
                "test_status": "not_run",
                "failures": [],
                "acceptance_criteria_coverage": [],
                "path_expansion_requests": [
                    {
                        "requested_paths": ["pkg/helper.py"],
                        "reason": "The assigned deliverable requires a helper import because pkg/module.py should delegate reusable behavior.",
                        "deliverable_ids": ["D1"],
                        "evidence": ["pkg/module.py needs a focused helper to keep the change bounded"],
                    }
                ],
                "notes": "Blocked until helper path is writable.",
            }
        }
    )
    result = execute_worker_subloop_attempt(
        conn,
        config,
        task_id=task_id,
        client=ToolRequestClient(content),
    )

    team_lead_client = path_expansion_approval_client()
    review_id = review_worker_subloop_attempt(
        conn,
        config,
        attempt_id=result.worker_attempt_id,
        actor="team_lead",
        team_lead_client=team_lead_client,
    )

    attempts = conn.execute("SELECT status, review_id, critique FROM worker_attempts WHERE worker_subloop_id = ?", (result.worker_subloop_id,)).fetchall()
    assert attempts[0]["status"] == "retry_requested"
    assert attempts[0]["review_id"] == review_id
    assert "Path expansion approved locally" in attempts[0]["critique"]
    review_event = next(
        event
        for event in list_events(conn)
        if event["event_type"] == "worker_attempt.reviewed" and event["target_id"] == result.worker_attempt_id
    )
    assert json.loads(review_event["metadata"])["policy_outcome"] == {
        "kind": "request_changes",
        "owner": "worker_team",
        "retryable": True,
        "reason": "path expansion local review",
    }
    assert approved_paths_for_task(conn, task_id) == ["pkg/helper.py"]
    assert len(team_lead_client.requests) == 1
    review = conn.execute("SELECT reviewer_role FROM reviews WHERE id = ?", (review_id,)).fetchone()
    assert review["reviewer_role"] == "team_lead"
    traces = list_trace_events(conn, task_id=task_id, event_type="path_expansion.decision.recorded")
    assert len(traces) == 1
    assert traces[0]["source"] == "path_expansion.review"
    assert traces[0]["status"] == "approved"
    assert traces[0]["target_type"] == "path_expansion_request"
    assert traces[0]["metadata"]["requested_paths"] == ["pkg/helper.py"]
    assert traces[0]["metadata"]["used_model_review"] is True


def test_worker_subloop_team_lead_model_can_approve_terse_path_expansion_argument(conn, config):
    _copy_worker_prompt(config)
    _, task_id, _ = create_ready_task_with_context(conn, config)
    conn.execute("UPDATE tasks SET owned_paths = ? WHERE id = ?", (json.dumps(["pkg/module.py"]), task_id))
    content = json.dumps(
        {
            "worker_result": {
                "changed_files": [],
                "tests_run": [],
                "test_status": "not_run",
                "failures": [],
                "acceptance_criteria_coverage": [],
                "path_expansion_requests": [
                    {
                        "requested_paths": ["pkg/helper.py"],
                        "reason": "needed",
                        "deliverable_ids": ["D1"],
                        "evidence": ["pkg/module.py imports pkg/helper.py for the deliverable implementation"],
                    }
                ],
                "notes": "Blocked until helper path is writable.",
            }
        }
    )
    result = execute_worker_subloop_attempt(
        conn,
        config,
        task_id=task_id,
        client=ToolRequestClient(content),
    )
    team_lead_client = ToolRequestClient(
        json.dumps(
            {
                "decision": "approve",
                "reason": "The evidence connects pkg/helper.py to the assigned deliverable and the request is narrow.",
                "feedback": [],
            }
        )
    )

    review_worker_subloop_attempt(
        conn,
        config,
        attempt_id=result.worker_attempt_id,
        actor="team_lead",
        team_lead_client=team_lead_client,
    )

    assert approved_paths_for_task(conn, task_id) == ["pkg/helper.py"]
    assert len(team_lead_client.requests) == 1
    assert team_lead_client.requests[0].metadata["purpose"] == "path_expansion_argument_review"


def test_path_expansion_without_team_lead_model_requires_operator_review(conn, config):
    _, task_id, _ = create_ready_task_with_context(conn, config)
    conn.execute("UPDATE tasks SET owned_paths = ? WHERE id = ?", (json.dumps(["pkg/module.py"]), task_id))
    run_id = create_worker_run(conn, config, WorkerRunCreate(task_id=task_id), actor="worker")
    expansion_id = create_path_expansion_request(
        conn,
        config,
        PathExpansionRequestCreate(
            task_id=task_id,
            worker_run_id=run_id,
            requested_paths=["pkg/helper.py"],
            reason="The assigned deliverable requires a helper import because pkg/module.py should delegate reusable behavior.",
            deliverable_ids=["D1"],
            evidence=["pkg/module.py needs a focused helper to keep the change bounded"],
        ),
    )

    reviewed = review_path_expansion_request(conn, config, expansion_id, actor="team_lead")

    assert reviewed["status"] == "operator_required"
    assert reviewed["review_reason"] == "Team lead model review is required to evaluate the path expansion argument."
    assert reviewed["policy_outcome"] == {
        "kind": "needs_operator",
        "owner": "operator",
        "retryable": True,
        "reason": "Team lead model review is required to evaluate the path expansion argument.",
    }
    traces = list_trace_events(conn, task_id=task_id, event_type="path_expansion.decision.recorded")
    assert traces[0]["metadata"]["used_model_review"] is False
    assert traces[0]["metadata"]["policy_outcome"]["kind"] == "needs_operator"


def test_tool_executor_allows_write_to_approved_expanded_path(conn, config):
    _, task_id, _ = create_ready_task_with_context(conn, config)
    conn.execute("UPDATE tasks SET owned_paths = ? WHERE id = ?", (json.dumps(["pkg/module.py"]), task_id))
    run_id = create_worker_run(conn, config, WorkerRunCreate(task_id=task_id), actor="worker")
    expansion_id = create_path_expansion_request(
        conn,
        config,
        PathExpansionRequestCreate(
            task_id=task_id,
            worker_run_id=run_id,
            requested_paths=["pkg/helper.py"],
            reason="The implementation needs this helper because the assigned deliverable requires reusable behavior.",
            deliverable_ids=["D1"],
            evidence=["helper keeps pkg/module.py focused"],
        ),
    )
    reviewed = review_path_expansion_request(
        conn,
        config,
        expansion_id,
        actor="team_lead",
        team_lead_client=path_expansion_approval_client(),
    )
    assert reviewed["status"] == "approved"
    assert reviewed["policy_outcome"]["kind"] == "accept"
    assert reviewed["policy_outcome"]["owner"] == "worker_team"
    request_id = create_tool_request(
        conn,
        config,
        ToolRequestCreate(
            requesting_agent="worker",
            tool_name="write_file",
            arguments={"path": "pkg/helper.py", "content": "def help():\n    return 1\n"},
            working_directory=".",
            project_id=get_worker_run(conn, run_id)["project_id"],
            task_id=task_id,
        ),
        actor="worker",
    )

    result = run_tool_request(conn, config, request_id)

    assert result.exit_code == 0
    assert (config.root / "pkg" / "helper.py").read_text(encoding="utf-8") == "def help():\n    return 1\n"


def test_revoked_path_expansion_no_longer_extends_effective_owned_paths(conn, config):
    _, task_id, _ = create_ready_task_with_context(conn, config)
    conn.execute("UPDATE tasks SET owned_paths = ? WHERE id = ?", (json.dumps(["pkg/module.py"]), task_id))
    run_id = create_worker_run(conn, config, WorkerRunCreate(task_id=task_id), actor="worker")
    expansion_id = create_path_expansion_request(
        conn,
        config,
        PathExpansionRequestCreate(
            task_id=task_id,
            worker_run_id=run_id,
            requested_paths=["pkg/helper.py"],
            reason="The implementation needs this helper because the assigned deliverable requires reusable behavior.",
            deliverable_ids=["D1"],
            evidence=["helper keeps pkg/module.py focused"],
        ),
    )
    assert (
        review_path_expansion_request(
            conn,
            config,
            expansion_id,
            actor="team_lead",
            team_lead_client=path_expansion_approval_client(),
        )["status"]
        == "approved"
    )

    revoked = revoke_path_expansion_request(
        conn,
        config,
        expansion_id,
        actor="operator",
        reason="scope no longer needed after team review",
    )

    assert revoked["status"] == "revoked"
    assert revoked["revoked_at"] is not None
    assert revoked["revocation_reason"] == "scope no longer needed after team review"
    assert revoked["policy_outcome"] == {
        "kind": "hard_block",
        "owner": "operator",
        "retryable": False,
        "reason": "scope no longer needed after team review",
    }
    assert approved_paths_for_task(conn, task_id) == []
    request_id = create_tool_request(
        conn,
        config,
        ToolRequestCreate(
            requesting_agent="worker",
            tool_name="write_file",
            arguments={"path": "pkg/helper.py", "content": "def help():\n    return 1\n"},
            working_directory=".",
            project_id=get_worker_run(conn, run_id)["project_id"],
            task_id=task_id,
        ),
        actor="worker",
    )
    result = run_tool_request(conn, config, request_id)
    assert result.exit_code == 1
    assert "not in task owned_paths" in result.stderr


def test_successful_team_lead_subloop_expires_approved_path_expansions(conn, config):
    _, task_id, _ = create_ready_task_with_context(conn, config)
    conn.execute("UPDATE tasks SET owned_paths = ? WHERE id = ?", (json.dumps(["pkg/module.py"]), task_id))
    subloop_id = create_worker_subloop(conn, config, task_id=task_id, started_by="orchestrator")
    run_id = create_worker_run(conn, config, WorkerRunCreate(task_id=task_id), actor="worker")
    expansion_id = create_path_expansion_request(
        conn,
        config,
        PathExpansionRequestCreate(
            task_id=task_id,
            worker_run_id=run_id,
            requested_paths=["pkg/helper.py"],
            reason="The implementation needs this helper because the assigned deliverable requires reusable behavior.",
            deliverable_ids=["D1"],
            evidence=["helper keeps pkg/module.py focused"],
        ),
    )
    assert (
        review_path_expansion_request(
            conn,
            config,
            expansion_id,
            actor="team_lead",
            team_lead_client=path_expansion_approval_client(),
        )["status"]
        == "approved"
    )
    assert approved_paths_for_task(conn, task_id) == ["pkg/helper.py"]

    complete_worker_subloop(conn, config, worker_subloop_id=subloop_id, status="succeeded", actor="team_lead")

    assert approved_paths_for_task(conn, task_id) == []
    row = conn.execute("SELECT status, expired_at, expiration_reason FROM path_expansion_requests WHERE id = ?", (expansion_id,)).fetchone()
    assert row["status"] == "expired"
    assert row["expired_at"] is not None
    assert "worker task completed" in row["expiration_reason"]
    expired = get_path_expansion_request(conn, expansion_id)
    assert expired["policy_outcome"]["kind"] == "accept"
    assert expired["policy_outcome"]["owner"] == "worker_team"
