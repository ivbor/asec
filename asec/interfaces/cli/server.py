from __future__ import annotations

import argparse
import json

from ...model_clients.codex_cli import CodexCliClient
from ...graph.main import get_main_tick_status, run_main_loop, run_main_tick
from .context import conn_from_args


def register_server_commands(sub: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
    server = sub.add_parser("server")
    server_sub = server.add_subparsers()
    server_tick = server_sub.add_parser("tick")
    server_tick.add_argument("--project-id")
    server_tick.add_argument("--actor", default="orchestrator")
    server_tick.add_argument("--dispatch-workers", action="store_true")
    server_tick.add_argument(
        "--execute-model",
        action="store_true",
        help="Deprecated compatibility flag; dispatched workers always call Codex CLI",
    )
    _add_model_arguments(server_tick)
    server_tick.set_defaults(func=cmd_server_tick)

    server_run = server_sub.add_parser("run")
    server_run.add_argument("--project-id")
    server_run.add_argument("--actor", default="orchestrator")
    server_run.add_argument("--interval", type=float, default=30)
    server_run.add_argument("--max-ticks", type=int)
    server_run.add_argument("--dispatch-workers", action="store_true")
    server_run.add_argument(
        "--execute-model",
        action="store_true",
        help="Deprecated compatibility flag; dispatched workers always call Codex CLI",
    )
    _add_model_arguments(server_run)
    server_run.set_defaults(func=cmd_server_run)

    server_status = server_sub.add_parser("status")
    server_status.add_argument("--project-id")
    server_status.set_defaults(func=cmd_server_status)


def cmd_server_tick(args: argparse.Namespace) -> None:
    _validate_server_model_sandbox(args)
    config, conn = conn_from_args(args)
    with conn:
        result = run_main_tick(
            conn,
            config,
            project_id=args.project_id,
            actor=args.actor,
            dispatch_workers=args.dispatch_workers,
            client_factory=_server_client_factory(args) if args.dispatch_workers else None,
            team_lead_client_factory=_server_client_factory(args) if args.dispatch_workers else None,
            max_workers=args.max_workers,
            max_tool_rounds=args.max_tool_rounds,
            isolate_worktrees=not args.no_worktree_isolation,
        )
    print(json.dumps(result.to_dict(), indent=2, sort_keys=True))


def cmd_server_run(args: argparse.Namespace) -> None:
    _validate_server_model_sandbox(args)
    config, conn = conn_from_args(args)
    with conn:
        results = run_main_loop(
            conn,
            config,
            project_id=args.project_id,
            actor=args.actor,
            interval_seconds=args.interval,
            max_ticks=args.max_ticks,
            dispatch_workers=args.dispatch_workers,
            client_factory=_server_client_factory(args) if args.dispatch_workers else None,
            team_lead_client_factory=_server_client_factory(args) if args.dispatch_workers else None,
            max_workers=args.max_workers,
            max_tool_rounds=args.max_tool_rounds,
            isolate_worktrees=not args.no_worktree_isolation,
        )
    print(json.dumps([result.to_dict() for result in results], indent=2, sort_keys=True))


def cmd_server_status(args: argparse.Namespace) -> None:
    _, conn = conn_from_args(args)
    with conn:
        status = get_main_tick_status(conn, project_id=args.project_id)
    print(json.dumps(status.to_dict(), indent=2, sort_keys=True))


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
        "--no-worktree-isolation",
        action="store_true",
        help="Run dispatched workers in the main workspace instead of temporary git worktrees",
    )


def _server_client_factory(args: argparse.Namespace):
    return lambda: CodexCliClient(sandbox=args.model_sandbox, timeout_seconds=args.model_timeout_seconds)


def _validate_server_model_sandbox(args: argparse.Namespace) -> None:
    if args.dispatch_workers and args.model_sandbox != "read-only" and args.no_worktree_isolation:
        raise SystemExit(
            "server live workers requires worktree isolation when the Codex model sandbox is not read-only; "
            "enable worktree isolation or use read-only model sandbox"
        )
