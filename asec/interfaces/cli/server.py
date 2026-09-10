from __future__ import annotations

import argparse
import asyncio
import json

from ...model_clients.codex_cli import CodexCliClient
from ...graph.main import get_main_tick_status, run_main_loop, run_main_loop_async, run_main_tick
from ...worker.async_dispatch_jobs import (
    abandon_async_dispatch_job,
    list_async_dispatch_jobs,
    recover_running_async_dispatch_job,
    retry_failed_async_dispatch_job,
)
from .context import conn_from_args


def register_server_commands(sub: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
    server = sub.add_parser("server")
    server_sub = server.add_subparsers()
    server_tick = server_sub.add_parser("tick")
    server_tick.add_argument("--project-id")
    server_tick.add_argument("--actor", default="orchestrator")
    server_tick.add_argument("--dispatch-workers", action="store_true")
    server_tick.add_argument("--async-worker-dispatch", action="store_true")
    server_tick.add_argument(
        "--execute-model",
        action="store_true",
        help="Deprecated compatibility flag; dispatched workers always call Codex CLI",
    )
    server_tick.add_argument(
        "--execute-planning-models",
        action="store_true",
        help="Call Codex CLI for architecture-council and sprint-planning model nodes",
    )
    _add_model_arguments(server_tick)
    server_tick.set_defaults(func=cmd_server_tick)

    server_run = server_sub.add_parser("run")
    server_run.add_argument("--project-id")
    server_run.add_argument("--actor", default="orchestrator")
    server_run.add_argument("--interval", type=float, default=30)
    server_run.add_argument("--max-ticks", type=int)
    server_run.add_argument("--dispatch-workers", action="store_true")
    server_run.add_argument("--async-worker-dispatch", action="store_true")
    server_run.add_argument(
        "--background-async-worker-dispatch",
        action="store_true",
        help="Deprecated compatibility flag; server run uses background async dispatch by default when workers dispatch",
    )
    server_run.add_argument(
        "--sync-worker-dispatch",
        action="store_true",
        help="Run dispatched workers synchronously in the server loop instead of the default background async path",
    )
    server_run.add_argument(
        "--execute-model",
        action="store_true",
        help="Deprecated compatibility flag; dispatched workers always call Codex CLI",
    )
    server_run.add_argument(
        "--execute-planning-models",
        action="store_true",
        help="Call Codex CLI for architecture-council and sprint-planning model nodes",
    )
    _add_model_arguments(server_run)
    server_run.set_defaults(func=cmd_server_run)

    server_status = server_sub.add_parser("status")
    server_status.add_argument("--project-id")
    server_status.set_defaults(func=cmd_server_status)

    server_jobs = server_sub.add_parser("async-jobs")
    server_jobs.add_argument("--project-id")
    server_jobs.add_argument("--status", choices=["queued", "running", "completed", "failed", "abandoned"])
    server_jobs.set_defaults(func=cmd_server_async_jobs)

    server_job = server_sub.add_parser("async-job")
    server_job_sub = server_job.add_subparsers()
    server_job_retry = server_job_sub.add_parser("retry")
    server_job_retry.add_argument("job_id")
    server_job_retry.add_argument("--actor", default="operator")
    server_job_retry.set_defaults(func=cmd_server_async_job_retry)

    server_job_abandon = server_job_sub.add_parser("abandon")
    server_job_abandon.add_argument("job_id")
    server_job_abandon.add_argument("--reason", required=True)
    server_job_abandon.add_argument("--actor", default="operator")
    server_job_abandon.set_defaults(func=cmd_server_async_job_abandon)

    server_job_recover = server_job_sub.add_parser("recover")
    server_job_recover.add_argument("job_id")
    server_job_recover.add_argument("--reason", required=True)
    server_job_recover.add_argument("--actor", default="operator")
    server_job_recover.set_defaults(func=cmd_server_async_job_recover)


def cmd_server_tick(args: argparse.Namespace) -> None:
    _validate_server_model_sandbox(args)
    config, connection_scope = conn_from_args(args)
    with connection_scope as conn:
        result = run_main_tick(
            conn,
            config,
            project_id=args.project_id,
            actor=args.actor,
            dispatch_workers=args.dispatch_workers,
            client_factory=_server_client_factory(args) if args.dispatch_workers else None,
            team_lead_client_factory=_server_client_factory(args) if args.dispatch_workers else None,
            architecture_client_factory=_server_client_factory(args) if args.execute_planning_models else None,
            engineering_lead_client_factory=_server_client_factory(args) if args.execute_planning_models else None,
            sprint_planner_client_factory=_server_client_factory(args) if args.execute_planning_models else None,
            max_workers=args.max_workers,
            max_tool_rounds=args.max_tool_rounds,
            enforce_tool_loop=not args.allow_direct_edits,
            isolate_worktrees=not args.no_worktree_isolation,
            async_worker_dispatch=args.async_worker_dispatch,
            execute_metadata={
                "mode": "server_tick",
                "model_timeout_seconds": args.model_timeout_seconds,
            },
        )
    print(json.dumps(result.to_dict(), indent=2, sort_keys=True))


def cmd_server_run(args: argparse.Namespace) -> None:
    _validate_server_model_sandbox(args)
    config, connection_scope = conn_from_args(args)
    with connection_scope as conn:
        background_async_worker_dispatch = _effective_background_async_worker_dispatch(args)
        async_worker_dispatch = args.async_worker_dispatch or background_async_worker_dispatch
        common_kwargs = {
            "project_id": args.project_id,
            "actor": args.actor,
            "interval_seconds": args.interval,
            "max_ticks": args.max_ticks,
            "dispatch_workers": args.dispatch_workers,
            "client_factory": _server_client_factory(args) if args.dispatch_workers else None,
            "team_lead_client_factory": _server_client_factory(args) if args.dispatch_workers else None,
            "architecture_client_factory": _server_client_factory(args) if args.execute_planning_models else None,
            "engineering_lead_client_factory": _server_client_factory(args) if args.execute_planning_models else None,
            "sprint_planner_client_factory": _server_client_factory(args) if args.execute_planning_models else None,
            "max_workers": args.max_workers,
            "max_tool_rounds": args.max_tool_rounds,
            "enforce_tool_loop": not args.allow_direct_edits,
            "isolate_worktrees": not args.no_worktree_isolation,
            "async_worker_dispatch": async_worker_dispatch,
            "execute_metadata": {
                "mode": "server_loop",
                "model_timeout_seconds": args.model_timeout_seconds,
            },
        }
        if background_async_worker_dispatch:
            results = asyncio.run(
                run_main_loop_async(
                    conn,
                    config,
                    **common_kwargs,
                    background_async_worker_dispatch=True,
                )
            )
        else:
            results = run_main_loop(conn, config, **common_kwargs)
    print(json.dumps([result.to_dict() for result in results], indent=2, sort_keys=True))


def cmd_server_status(args: argparse.Namespace) -> None:
    config, connection_scope = conn_from_args(args)
    with connection_scope as conn:
        status = get_main_tick_status(conn, config, project_id=args.project_id)
    print(json.dumps(status.to_dict(), indent=2, sort_keys=True))


def cmd_server_async_jobs(args: argparse.Namespace) -> None:
    _, connection_scope = conn_from_args(args)
    with connection_scope as conn:
        jobs = list_async_dispatch_jobs(conn, project_id=args.project_id, status=args.status)
    print(json.dumps(jobs, indent=2, sort_keys=True))


def cmd_server_async_job_retry(args: argparse.Namespace) -> None:
    config, connection_scope = conn_from_args(args)
    with connection_scope as conn:
        retry_job_id = retry_failed_async_dispatch_job(conn, config, args.job_id, actor=args.actor)
    print(json.dumps({"job_id": retry_job_id, "retry_of": args.job_id}, indent=2, sort_keys=True))


def cmd_server_async_job_abandon(args: argparse.Namespace) -> None:
    config, connection_scope = conn_from_args(args)
    with connection_scope as conn:
        abandon_async_dispatch_job(conn, config, args.job_id, reason=args.reason, actor=args.actor)
    print(json.dumps({"job_id": args.job_id, "status": "abandoned"}, indent=2, sort_keys=True))


def cmd_server_async_job_recover(args: argparse.Namespace) -> None:
    config, connection_scope = conn_from_args(args)
    with connection_scope as conn:
        recovery_job_id = recover_running_async_dispatch_job(conn, config, args.job_id, reason=args.reason, actor=args.actor)
    print(json.dumps({"job_id": recovery_job_id, "recovery_of": args.job_id}, indent=2, sort_keys=True))


def _add_model_arguments(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "--model-sandbox",
        default="danger-full-access",
        choices=["read-only", "workspace-write", "danger-full-access"],
        help="Codex CLI sandbox mode for live model calls; repository writes still go through supervised tool requests",
    )
    parser.add_argument("--max-workers", type=int, default=1)
    parser.add_argument(
        "--max-edits",
        "--max-tool-rounds",
        dest="max_tool_rounds",
        type=int,
        default=3,
        help=(
            "Maximum supervised write_file/edit_file attempts per worker; read-only discovery and validation "
            "rounds do not consume this budget. --max-tool-rounds is retained as a compatibility alias."
        ),
    )
    parser.add_argument(
        "--model-timeout-seconds",
        type=float,
        default=300,
        help="Timeout for each Codex CLI model invocation, separate from server tick and tool execution timeouts",
    )
    parser.add_argument(
        "--model",
        help="Codex model ID to use for every live Codex CLI invocation in this command",
    )
    parser.add_argument(
        "--no-worktree-isolation",
        action="store_true",
        help="Run dispatched workers in the main workspace instead of temporary git worktrees",
    )
    parser.add_argument(
        "--allow-direct-edits",
        action="store_true",
        help="Allow worker model filesystem edits instead of requiring supervised tool requests",
    )


def _server_client_factory(args: argparse.Namespace):
    return lambda: CodexCliClient(
        model=args.model,
        sandbox=args.model_sandbox,
        timeout_seconds=args.model_timeout_seconds,
    )


def _validate_server_model_sandbox(args: argparse.Namespace) -> None:
    if getattr(args, "sync_worker_dispatch", False) and getattr(args, "async_worker_dispatch", False):
        raise SystemExit("--sync-worker-dispatch cannot be combined with --async-worker-dispatch")
    if getattr(args, "sync_worker_dispatch", False) and getattr(args, "background_async_worker_dispatch", False):
        raise SystemExit("--sync-worker-dispatch cannot be combined with --background-async-worker-dispatch")
    if getattr(args, "background_async_worker_dispatch", False) and not args.dispatch_workers:
        raise SystemExit("background async worker dispatch requires --dispatch-workers")
    if getattr(args, "dispatch_workers", False) and not getattr(args, "project_id", None):
        raise SystemExit("worker dispatch requires --project-id")
    if args.dispatch_workers and args.model_sandbox != "read-only" and args.no_worktree_isolation:
        raise SystemExit(
            "server live workers requires worktree isolation when the Codex model sandbox is not read-only; "
            "enable worktree isolation or use read-only model sandbox"
        )


def _effective_background_async_worker_dispatch(args: argparse.Namespace) -> bool:
    return bool(
        getattr(args, "dispatch_workers", False)
        and not getattr(args, "sync_worker_dispatch", False)
        and hasattr(args, "background_async_worker_dispatch")
    )
