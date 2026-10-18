from __future__ import annotations

import argparse
import json

from ...model_clients.codex_cli import CodexCliClient
from ...worker.worker_dispatcher import dispatch_parallel_workers_async, get_sprint_worker_run, list_sprint_worker_runs
from .arguments import add_metadata_argument, parse_optional_json
from .context import conn_from_args
from .worker_execution_args import (
    add_worker_model_execution_arguments,
    validate_model_sandbox_with_isolation,
)


def register_worker_dispatch_commands(worker_sub: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
    worker_dispatch = worker_sub.add_parser("dispatch")
    worker_dispatch_sub = worker_dispatch.add_subparsers()
    worker_dispatch_run = worker_dispatch_sub.add_parser("run")
    worker_dispatch_run.add_argument("--task-id", action="append", default=[])
    worker_dispatch_run.add_argument("--project-id")
    worker_dispatch_run.add_argument("--sprint-plan-id")
    worker_dispatch_run.add_argument("--max-workers", type=int, default=2)
    worker_dispatch_run.add_argument("--plan")
    add_metadata_argument(worker_dispatch_run)
    worker_dispatch_run.add_argument("--actor", default="dispatcher")
    add_worker_model_execution_arguments(worker_dispatch_run, worktree_isolation_flag="disable")
    worker_dispatch_run.set_defaults(func=cmd_worker_dispatch_run)
    worker_dispatch_show = worker_dispatch_sub.add_parser("show")
    worker_dispatch_show.add_argument("sprint_worker_run_id")
    worker_dispatch_show.set_defaults(func=cmd_worker_dispatch_show)
    worker_dispatch_list = worker_dispatch_sub.add_parser("list")
    worker_dispatch_list.add_argument("--project-id")
    worker_dispatch_list.add_argument("--sprint-plan-id")
    worker_dispatch_list.add_argument("--status")
    worker_dispatch_list.set_defaults(func=cmd_worker_dispatch_list)


async def cmd_worker_dispatch_run(args: argparse.Namespace) -> None:
    if not args.task_id and not args.project_id and not args.sprint_plan_id:
        raise SystemExit("worker dispatch run requires --task-id, --project-id, or --sprint-plan-id")
    validate_model_sandbox_with_isolation(
        execute_model=True,
        enforce_tool_loop=not args.allow_direct_edits,
        model_sandbox=args.sandbox,
        isolate_worktrees=not args.no_worktree_isolation,
        command_name="worker dispatch run",
    )
    config, conn = conn_from_args(args)
    with conn:
        result = await dispatch_parallel_workers_async(
            conn,
            config,
            client_factory=lambda: CodexCliClient(
                model=args.model,
                sandbox=args.sandbox,
                timeout_seconds=args.model_timeout_seconds,
            ),
            team_lead_client_factory=lambda: CodexCliClient(
                model=args.model,
                sandbox=args.sandbox,
                timeout_seconds=args.model_timeout_seconds,
            ),
            task_ids=args.task_id,
            project_id=args.project_id,
            sprint_plan_id=args.sprint_plan_id,
            max_workers=args.max_workers,
            plan=parse_optional_json(args.plan),
            actor=args.actor,
            execute_metadata=json.loads(args.metadata),
            isolate_worktrees=not args.no_worktree_isolation,
            worktree_base_ref=args.worktree_base_ref,
            enforce_tool_loop=not args.allow_direct_edits,
            max_tool_rounds=args.max_tool_rounds,
        )
    print(json.dumps(result.to_dict(), indent=2, sort_keys=True))


def cmd_worker_dispatch_show(args: argparse.Namespace) -> None:
    _, conn = conn_from_args(args)
    with conn:
        print(json.dumps(get_sprint_worker_run(conn, args.sprint_worker_run_id), indent=2, sort_keys=True))


def cmd_worker_dispatch_list(args: argparse.Namespace) -> None:
    _, conn = conn_from_args(args)
    with conn:
        print(
            json.dumps(
                list_sprint_worker_runs(
                    conn,
                    project_id=args.project_id,
                    sprint_plan_id=args.sprint_plan_id,
                    status=args.status,
                ),
                indent=2,
                sort_keys=True,
            )
        )
