import json
import asyncio

from asec.cli import build_parser
from asec.interfaces.cli.worker_subloops import (
    cmd_worker_subloop_create,
    cmd_worker_subloop_extend_attempts,
    cmd_worker_subloop_list,
)
from tests.worker.test_workers import create_ready_task_with_context


def test_worker_subloop_cli_is_registered():
    parser = build_parser()
    create_args = parser.parse_args( ["debug", "worker", "subloop", "create", "--task-id", "task-1"])
    execute_args = parser.parse_args(
        [
            "debug",
            "worker",
            "subloop",
            "execute-attempt",
            "--task-id",
            "task-1",
            "--worker-subloop-id",
            "subloop-1",
            "--plan",
            '{"summary": "do one attempt"}',
            "--started-by",
            "orchestrator",
            "--metadata",
            '{"mode": "subloop"}',
            "--actor",
            "worker",
            "--execute",
            "--sandbox",
            "workspace-write",
            "--model",
            "gpt-5-codex",
            "--worktree-isolation",
            "--worktree-base-ref",
            "HEAD",
            "--max-edits",
            "4",
            "--model-timeout-seconds",
            "12.5",
            "--allow-direct-edits",
        ]
    )
    show_args = parser.parse_args( ["debug", "worker", "subloop", "show", "subloop-1"])
    list_args = parser.parse_args( ["debug", "worker", "subloop", "list", "--project-id", "project-1"])
    attempts_args = parser.parse_args( ["debug", "worker", "subloop", "attempts", "subloop-1"])
    review_attempt_args = parser.parse_args(
        [
            "debug",
            "worker",
            "subloop",
            "review-attempt",
            "attempt-1",
            "--sprint-plan-id",
            "plan-1",
            "--actor",
            "lead",
        ]
    )
    retry_args = parser.parse_args(
        [
            "debug",
            "worker",
            "subloop",
            "retry",
            "subloop-1",
            "--plan",
            '{"summary": "retry"}',
            "--started-by",
            "orchestrator",
            "--metadata",
            '{"mode": "retry"}',
            "--actor",
            "worker",
            "--execute",
            "--sandbox",
            "workspace-write",
            "--model",
            "codex-mini-latest",
            "--worktree-isolation",
            "--worktree-base-ref",
            "HEAD",
            "--max-tool-rounds",
            "4",
            "--model-timeout-seconds",
            "13",
            "--allow-direct-edits",
        ]
    )
    run_local_args = parser.parse_args(
        [
            "debug",
            "worker",
            "subloop",
            "run-local",
            "--task-id",
            "task-1",
            "--worker-subloop-id",
            "subloop-1",
            "--plan",
            '{"summary": "local loop"}',
            "--sprint-plan-id",
            "plan-1",
            "--started-by",
            "orchestrator",
            "--metadata",
            '{"mode": "local"}',
            "--actor",
            "worker",
            "--review-actor",
            "lead",
            "--execute",
            "--sandbox",
            "workspace-write",
            "--model",
            "gpt-5-codex",
            "--worktree-isolation",
            "--worktree-base-ref",
            "HEAD",
            "--max-tool-rounds",
            "4",
            "--model-timeout-seconds",
            "14",
            "--allow-direct-edits",
        ]
    )
    complete_args = parser.parse_args( ["debug", "worker", "subloop", "complete", "subloop-1", "--status", "succeeded"])
    extend_args = parser.parse_args(
        ["debug", "worker", "subloop", "extend-attempts", "subloop-1", "--max-attempts", "5", "--actor", "operator"]
    )
    escalate_args = parser.parse_args( ["debug", "worker", "subloop", "escalate", "subloop-1", "--actor", "server"])

    assert create_args.func.__name__ == "cmd_worker_subloop_create"
    assert execute_args.func.__name__ == "cmd_worker_subloop_execute_attempt"
    assert execute_args.task_id == "task-1"
    assert execute_args.worker_subloop_id == "subloop-1"
    assert execute_args.plan == '{"summary": "do one attempt"}'
    assert execute_args.started_by == "orchestrator"
    assert execute_args.metadata == '{"mode": "subloop"}'
    assert execute_args.actor == "worker"
    assert execute_args.execute is True
    assert execute_args.sandbox == "workspace-write"
    assert execute_args.model == "gpt-5-codex"
    assert execute_args.worktree_isolation is True
    assert execute_args.worktree_base_ref == "HEAD"
    assert execute_args.max_tool_rounds == 4
    assert execute_args.model_timeout_seconds == 12.5
    assert execute_args.allow_direct_edits is True
    assert show_args.func.__name__ == "cmd_worker_subloop_show"
    assert list_args.func.__name__ == "cmd_worker_subloop_list"
    assert attempts_args.func.__name__ == "cmd_worker_subloop_attempts"
    assert review_attempt_args.func.__name__ == "cmd_worker_subloop_review_attempt"
    assert review_attempt_args.worker_attempt_id == "attempt-1"
    assert review_attempt_args.sprint_plan_id == "plan-1"
    assert review_attempt_args.actor == "lead"
    assert retry_args.func.__name__ == "cmd_worker_subloop_retry"
    assert retry_args.worker_subloop_id == "subloop-1"
    assert retry_args.plan == '{"summary": "retry"}'
    assert retry_args.started_by == "orchestrator"
    assert retry_args.metadata == '{"mode": "retry"}'
    assert retry_args.actor == "worker"
    assert retry_args.execute is True
    assert retry_args.sandbox == "workspace-write"
    assert retry_args.model == "codex-mini-latest"
    assert retry_args.worktree_isolation is True
    assert retry_args.worktree_base_ref == "HEAD"
    assert retry_args.max_tool_rounds == 4
    assert retry_args.model_timeout_seconds == 13
    assert retry_args.allow_direct_edits is True
    assert run_local_args.func.__name__ == "cmd_worker_subloop_run_local"
    assert run_local_args.task_id == "task-1"
    assert run_local_args.worker_subloop_id == "subloop-1"
    assert run_local_args.plan == '{"summary": "local loop"}'
    assert run_local_args.sprint_plan_id == "plan-1"
    assert run_local_args.started_by == "orchestrator"
    assert run_local_args.metadata == '{"mode": "local"}'
    assert run_local_args.actor == "worker"
    assert run_local_args.review_actor == "lead"
    assert run_local_args.execute is True
    assert run_local_args.sandbox == "workspace-write"
    assert run_local_args.model == "gpt-5-codex"
    assert run_local_args.worktree_isolation is True
    assert run_local_args.worktree_base_ref == "HEAD"
    assert run_local_args.max_tool_rounds == 4
    assert run_local_args.model_timeout_seconds == 14
    assert run_local_args.allow_direct_edits is True
    assert complete_args.func.__name__ == "cmd_worker_subloop_complete"
    assert extend_args.func.__name__ == "cmd_worker_subloop_extend_attempts"
    assert extend_args.worker_subloop_id == "subloop-1"
    assert extend_args.max_attempts == 5
    assert extend_args.actor == "operator"
    assert escalate_args.func.__name__ == "cmd_worker_subloop_escalate"
    assert escalate_args.worker_subloop_id == "subloop-1"
    assert escalate_args.actor == "server"


def test_worker_subloop_run_local_requires_task_or_subloop():
    parser = build_parser()
    args = parser.parse_args( ["debug", "worker", "subloop", "run-local"])

    try:
        asyncio.run(args.func(args))
    except SystemExit as exc:
        assert "requires --task-id or --worker-subloop-id" in str(exc)
    else:
        raise AssertionError("expected SystemExit")


def test_worker_subloop_cli_create_and_list(conn, config, capsys):
    project_id, task_id, _ = create_ready_task_with_context(conn, config)
    conn.commit()
    parser = build_parser()
    create_args = parser.parse_args(
        [
            "--root",
            str(config.root),
            "debug",
                "worker",
            "subloop",
            "create",
            "--task-id",
            task_id,
            "--metadata",
            '{"source":"cli-test"}',
        ]
    )

    cmd_worker_subloop_create(create_args)

    subloop_id = capsys.readouterr().out.strip()
    list_args = parser.parse_args(
        [
            "--root",
            str(config.root),
            "debug",
                "worker",
            "subloop",
            "list",
            "--project-id",
            project_id,
        ]
    )

    cmd_worker_subloop_list(list_args)

    output = json.loads(capsys.readouterr().out)
    assert [item["id"] for item in output] == [subloop_id]
    assert output[0]["task_id"] == task_id
    assert output[0]["metadata"] == {"source": "cli-test"}


def test_worker_subloop_cli_extends_attempt_limit(conn, config, capsys):
    _, task_id, _ = create_ready_task_with_context(conn, config)
    conn.commit()
    parser = build_parser()
    create_args = parser.parse_args(
        [
            "--root",
            str(config.root),
            "debug",
            "worker",
            "subloop",
            "create",
            "--task-id",
            task_id,
        ]
    )
    cmd_worker_subloop_create(create_args)
    subloop_id = capsys.readouterr().out.strip()
    extend_args = parser.parse_args(
        [
            "--root",
            str(config.root),
            "debug",
            "worker",
            "subloop",
            "extend-attempts",
            subloop_id,
            "--max-attempts",
            "5",
        ]
    )

    cmd_worker_subloop_extend_attempts(extend_args)

    output = json.loads(capsys.readouterr().out)
    assert output["id"] == subloop_id
    assert output["max_attempts"] == 5
