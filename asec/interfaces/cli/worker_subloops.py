from __future__ import annotations

import argparse
import asyncio
import json

from .worker_handlers import (
    cmd_worker_subloop_attempts as _cmd_worker_subloop_attempts,
    cmd_worker_subloop_list as _cmd_worker_subloop_list,
    cmd_worker_subloop_show as _cmd_worker_subloop_show,
    register_worker_subloop_inspection_commands,
)
from ...storage.db import transaction
from ...model_clients.codex_cli import CodexCliClient
from ...worker.worker_subloops import (
    complete_worker_subloop,
    create_worker_subloop,
    escalate_worker_subloop_terminal,
    execute_worker_subloop_attempt_async,
    extend_worker_subloop_attempt_limit,
    review_worker_subloop_attempt,
    retry_worker_subloop_attempt_async,
    run_worker_subloop_until_terminal_async,
)
from .arguments import add_metadata_argument, parse_optional_json
from .context import conn_from_args
from .worker_execution_args import (
    add_worker_model_execution_arguments,
    validate_model_sandbox_with_isolation,
)


def register_worker_subloop_commands(worker_sub: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
    worker_subloop = worker_sub.add_parser("subloop")
    worker_subloop_sub = worker_subloop.add_subparsers()
    worker_subloop_create = worker_subloop_sub.add_parser("create")
    worker_subloop_create.add_argument("--task-id", required=True)
    worker_subloop_create.add_argument("--max-attempts", type=int)
    worker_subloop_create.add_argument("--started-by", default="orchestrator")
    add_metadata_argument(worker_subloop_create)
    worker_subloop_create.add_argument("--actor", default="orchestrator")
    worker_subloop_create.set_defaults(func=cmd_worker_subloop_create)
    worker_subloop_execute = worker_subloop_sub.add_parser("execute-attempt")
    worker_subloop_execute.add_argument("--task-id", required=True)
    worker_subloop_execute.add_argument("--worker-subloop-id")
    worker_subloop_execute.add_argument("--plan")
    worker_subloop_execute.add_argument("--started-by", default="orchestrator")
    add_metadata_argument(worker_subloop_execute)
    worker_subloop_execute.add_argument("--actor", default="worker")
    add_worker_model_execution_arguments(worker_subloop_execute, worktree_isolation_flag="enable")
    worker_subloop_execute.set_defaults(func=cmd_worker_subloop_execute_attempt)
    register_worker_subloop_inspection_commands(
        worker_subloop_sub,
        show_handler=cmd_worker_subloop_show,
        list_handler=cmd_worker_subloop_list,
        attempts_handler=cmd_worker_subloop_attempts,
    )
    worker_subloop_review_attempt = worker_subloop_sub.add_parser("review-attempt")
    worker_subloop_review_attempt.add_argument("worker_attempt_id")
    worker_subloop_review_attempt.add_argument("--sprint-plan-id")
    worker_subloop_review_attempt.add_argument("--actor", default="engineering_lead")
    worker_subloop_review_attempt.set_defaults(func=cmd_worker_subloop_review_attempt)
    worker_subloop_retry = worker_subloop_sub.add_parser("retry")
    worker_subloop_retry.add_argument("worker_subloop_id")
    worker_subloop_retry.add_argument("--plan")
    worker_subloop_retry.add_argument("--started-by", default="orchestrator")
    add_metadata_argument(worker_subloop_retry)
    worker_subloop_retry.add_argument("--actor", default="worker")
    add_worker_model_execution_arguments(worker_subloop_retry, worktree_isolation_flag="enable")
    worker_subloop_retry.set_defaults(func=cmd_worker_subloop_retry)
    worker_subloop_run_local = worker_subloop_sub.add_parser("run-local")
    worker_subloop_run_local.add_argument("--task-id")
    worker_subloop_run_local.add_argument("--worker-subloop-id")
    worker_subloop_run_local.add_argument("--plan")
    worker_subloop_run_local.add_argument("--sprint-plan-id")
    worker_subloop_run_local.add_argument("--started-by", default="orchestrator")
    add_metadata_argument(worker_subloop_run_local)
    worker_subloop_run_local.add_argument("--actor", default="worker")
    worker_subloop_run_local.add_argument("--review-actor", default="engineering_lead")
    add_worker_model_execution_arguments(worker_subloop_run_local, worktree_isolation_flag="enable")
    worker_subloop_run_local.set_defaults(func=cmd_worker_subloop_run_local)
    worker_subloop_complete = worker_subloop_sub.add_parser("complete")
    worker_subloop_complete.add_argument("worker_subloop_id")
    worker_subloop_complete.add_argument("--status", required=True)
    worker_subloop_complete.add_argument("--actor", default="orchestrator")
    worker_subloop_complete.set_defaults(func=cmd_worker_subloop_complete)
    worker_subloop_extend = worker_subloop_sub.add_parser("extend-attempts")
    worker_subloop_extend.add_argument("worker_subloop_id")
    worker_subloop_extend.add_argument("--max-attempts", type=int, required=True)
    worker_subloop_extend.add_argument("--actor", default="operator")
    worker_subloop_extend.set_defaults(func=cmd_worker_subloop_extend_attempts)
    worker_subloop_escalate = worker_subloop_sub.add_parser("escalate")
    worker_subloop_escalate.add_argument("worker_subloop_id")
    worker_subloop_escalate.add_argument("--actor", default="orchestrator")
    worker_subloop_escalate.set_defaults(func=cmd_worker_subloop_escalate)


def cmd_worker_subloop_create(args: argparse.Namespace) -> None:
    config, conn = conn_from_args(args)
    with conn, transaction(conn):
        subloop_id = create_worker_subloop(
            conn,
            config,
            task_id=args.task_id,
            max_attempts=args.max_attempts,
            started_by=args.started_by,
            metadata=json.loads(args.metadata),
            actor=args.actor,
        )
    print(subloop_id)


async def cmd_worker_subloop_execute_attempt(args: argparse.Namespace) -> None:
    validate_model_sandbox_with_isolation(
        execute_model=True,
        enforce_tool_loop=not args.allow_direct_edits,
        model_sandbox=args.sandbox,
        isolate_worktrees=args.worktree_isolation,
        command_name="worker subloop execute-attempt",
    )
    config, conn = conn_from_args(args)
    with conn:
        result = await execute_worker_subloop_attempt_async(
            conn,
            config,
            task_id=args.task_id,
            worker_subloop_id=args.worker_subloop_id,
            client=CodexCliClient(
                model=args.model,
                sandbox=args.sandbox,
                timeout_seconds=args.model_timeout_seconds,
            ),
            plan=parse_optional_json(args.plan),
            actor=args.actor,
            started_by=args.started_by,
            metadata=json.loads(args.metadata),
            isolate_worktree=args.worktree_isolation,
            worktree_base_ref=args.worktree_base_ref,
            enforce_tool_loop=not args.allow_direct_edits,
            max_tool_rounds=args.max_tool_rounds,
        )
    print(json.dumps(result.to_dict(), indent=2, sort_keys=True))


def cmd_worker_subloop_show(args: argparse.Namespace) -> None:
    _cmd_worker_subloop_show(args, conn_factory=conn_from_args)


def cmd_worker_subloop_list(args: argparse.Namespace) -> None:
    _cmd_worker_subloop_list(args, conn_factory=conn_from_args)


def cmd_worker_subloop_attempts(args: argparse.Namespace) -> None:
    _cmd_worker_subloop_attempts(args, conn_factory=conn_from_args)


def cmd_worker_subloop_review_attempt(args: argparse.Namespace) -> None:
    config, conn = conn_from_args(args)
    with conn:
        review_id = asyncio.run(review_worker_subloop_attempt(
            conn,
            config,
            attempt_id=args.worker_attempt_id,
            sprint_plan_id=args.sprint_plan_id,
            actor=args.actor,
        ))
    print(review_id)


async def cmd_worker_subloop_retry(args: argparse.Namespace) -> None:
    validate_model_sandbox_with_isolation(
        execute_model=True,
        enforce_tool_loop=not args.allow_direct_edits,
        model_sandbox=args.sandbox,
        isolate_worktrees=args.worktree_isolation,
        command_name="worker subloop retry",
    )
    config, conn = conn_from_args(args)
    with conn:
        result = await retry_worker_subloop_attempt_async(
            conn,
            config,
            worker_subloop_id=args.worker_subloop_id,
            client=CodexCliClient(
                model=args.model,
                sandbox=args.sandbox,
                timeout_seconds=args.model_timeout_seconds,
            ),
            plan=parse_optional_json(args.plan),
            actor=args.actor,
            started_by=args.started_by,
            metadata=json.loads(args.metadata),
            isolate_worktree=args.worktree_isolation,
            worktree_base_ref=args.worktree_base_ref,
            enforce_tool_loop=not args.allow_direct_edits,
            max_tool_rounds=args.max_tool_rounds,
        )
    print(json.dumps(result.to_dict(), indent=2, sort_keys=True))


async def cmd_worker_subloop_run_local(args: argparse.Namespace) -> None:
    if not args.task_id and not args.worker_subloop_id:
        raise SystemExit("worker subloop run-local requires --task-id or --worker-subloop-id")
    validate_model_sandbox_with_isolation(
        execute_model=True,
        enforce_tool_loop=not args.allow_direct_edits,
        model_sandbox=args.sandbox,
        isolate_worktrees=args.worktree_isolation,
        command_name="worker subloop run-local",
    )
    config, conn = conn_from_args(args)
    with conn:
        result = await run_worker_subloop_until_terminal_async(
            conn,
            config,
            task_id=args.task_id,
            worker_subloop_id=args.worker_subloop_id,
            client=CodexCliClient(
                model=args.model,
                sandbox=args.sandbox,
                timeout_seconds=args.model_timeout_seconds,
            ),
            plan=parse_optional_json(args.plan),
            sprint_plan_id=args.sprint_plan_id,
            actor=args.actor,
            started_by=args.started_by,
            review_actor=args.review_actor,
            metadata=json.loads(args.metadata),
            isolate_worktree=args.worktree_isolation,
            worktree_base_ref=args.worktree_base_ref,
            enforce_tool_loop=not args.allow_direct_edits,
            max_tool_rounds=args.max_tool_rounds,
        )
    print(json.dumps(result.to_dict(), indent=2, sort_keys=True))


def cmd_worker_subloop_complete(args: argparse.Namespace) -> None:
    config, conn = conn_from_args(args)
    with conn, transaction(conn):
        complete_worker_subloop(
            conn,
            config,
            worker_subloop_id=args.worker_subloop_id,
            status=args.status,
            actor=args.actor,
        )
    print(f"{args.worker_subloop_id} -> {args.status}")


def cmd_worker_subloop_extend_attempts(args: argparse.Namespace) -> None:
    config, conn = conn_from_args(args)
    with conn, transaction(conn):
        result = extend_worker_subloop_attempt_limit(
            conn,
            config,
            worker_subloop_id=args.worker_subloop_id,
            max_attempts=args.max_attempts,
            actor=args.actor,
        )
    print(json.dumps(result, indent=2, sort_keys=True))


def cmd_worker_subloop_escalate(args: argparse.Namespace) -> None:
    config, conn = conn_from_args(args)
    with conn, transaction(conn):
        result = escalate_worker_subloop_terminal(
            conn,
            config,
            worker_subloop_id=args.worker_subloop_id,
            actor=args.actor,
        )
    print(json.dumps(result.to_dict(), indent=2, sort_keys=True))
