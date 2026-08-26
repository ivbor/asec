from __future__ import annotations

import argparse
import json
from typing import Any

from ...control.approvals import list_approvals
from ...monitoring.change_costs import list_accepted_change_costs
from ...model_clients.invocations import backfill_model_invocation_token_usage
from ...monitoring.audit import list_events
from ...monitoring.runtime_logs import get_runtime_log, list_runtime_logs
from ...storage.db import transaction
from ...tools.locks import list_locks
from ...tracing import get_trace_event, list_trace_events
from .context import conn_from_args


def register_inspection_commands(sub: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
    cost = sub.add_parser("cost")
    cost_sub = cost.add_subparsers()
    accepted_changes = cost_sub.add_parser("accepted-changes")
    accepted_changes.add_argument("--project-id")
    accepted_changes.add_argument(
        "--include-no-change",
        action="store_true",
        help="Include accepted runs that recorded no changed files",
    )
    accepted_changes.set_defaults(func=cmd_cost_accepted_changes)

    model_invocation = sub.add_parser("model-invocation")
    model_invocation_sub = model_invocation.add_subparsers()
    backfill_usage = model_invocation_sub.add_parser("backfill-token-usage")
    backfill_usage.set_defaults(func=cmd_model_invocation_backfill_token_usage)

    audit = sub.add_parser("audit")
    audit_sub = audit.add_subparsers()
    audit_show = audit_sub.add_parser("show")
    audit_show.add_argument("--limit", type=int, default=20)
    audit_show.set_defaults(func=cmd_audit_show)

    approval = sub.add_parser("approval")
    approval_sub = approval.add_subparsers()
    approval_list = approval_sub.add_parser("list")
    approval_list.add_argument("--target-type")
    approval_list.add_argument("--target-id")
    approval_list.add_argument("--project-id")
    approval_list.add_argument("--task-id")
    approval_list.set_defaults(func=cmd_approval_list)

    lock = sub.add_parser("lock")
    lock_sub = lock.add_subparsers()
    lock_list = lock_sub.add_parser("list")
    lock_list.set_defaults(func=cmd_lock_list)

    trace = sub.add_parser("trace")
    trace_sub = trace.add_subparsers()
    trace_list = trace_sub.add_parser("list")
    trace_list.add_argument("--graph-run-id")
    trace_list.add_argument("--subgraph-run-id")
    trace_list.add_argument("--node-run-id")
    trace_list.add_argument("--event-type")
    trace_list.add_argument("--project-id")
    trace_list.add_argument("--task-id")
    trace_list.add_argument("--worker-run-id")
    trace_list.add_argument("--model-invocation-id")
    trace_list.add_argument("--tool-execution-id")
    trace_list.add_argument("--lock-id")
    trace_list.add_argument("--limit", type=int, default=50)
    trace_list.set_defaults(func=cmd_trace_list)
    trace_show = trace_sub.add_parser("show")
    trace_show.add_argument("event_id")
    trace_show.set_defaults(func=cmd_trace_show)


def cmd_model_invocation_backfill_token_usage(args: argparse.Namespace) -> None:
    config, conn = conn_from_args(args)
    with conn:
        print(json.dumps(backfill_model_invocation_token_usage(conn, config), sort_keys=True))


def cmd_cost_accepted_changes(args: argparse.Namespace) -> None:
    config, conn = conn_from_args(args)
    with conn:
        report = list_accepted_change_costs(
            conn,
            config,
            project_id=args.project_id,
            include_no_change=args.include_no_change,
        )
    print(json.dumps(report, indent=2, sort_keys=True))


def register_runtime_log_inspection_commands(sub: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
    runtime_log = sub.add_parser("runtime-log")
    runtime_log_sub = runtime_log.add_subparsers()
    runtime_log_list = runtime_log_sub.add_parser("list")
    runtime_log_list.add_argument("--project-id")
    runtime_log_list.add_argument("--task-id")
    runtime_log_list.add_argument("--run-id")
    runtime_log_list.add_argument("--log-type")
    runtime_log_list.add_argument("--action-type")
    runtime_log_list.add_argument("--status")
    runtime_log_list.set_defaults(func=cmd_runtime_log_list)
    runtime_log_show = runtime_log_sub.add_parser("show")
    runtime_log_show.add_argument("log_id")
    runtime_log_show.set_defaults(func=cmd_runtime_log_show)


def cmd_audit_show(args: argparse.Namespace) -> None:
    _, conn = conn_from_args(args)
    with conn:
        _print_rows(list_events(conn, args.limit))


def cmd_approval_list(args: argparse.Namespace) -> None:
    _, conn = conn_from_args(args)
    with conn:
        _print_rows(
            list_approvals(
                conn,
                target_type=args.target_type,
                target_id=args.target_id,
                project_id=args.project_id,
                task_id=args.task_id,
            )
        )


def cmd_lock_list(args: argparse.Namespace) -> None:
    _, conn = conn_from_args(args)
    with conn, transaction(conn):
        _print_rows(list_locks(conn))


def cmd_trace_list(args: argparse.Namespace) -> None:
    _, conn = conn_from_args(args)
    with conn:
        events = list_trace_events(
            conn,
            graph_run_id=args.graph_run_id,
            subgraph_run_id=args.subgraph_run_id,
            node_run_id=args.node_run_id,
            event_type=args.event_type,
            project_id=args.project_id,
            task_id=args.task_id,
            worker_run_id=args.worker_run_id,
            model_invocation_id=args.model_invocation_id,
            tool_execution_id=args.tool_execution_id,
            lock_id=args.lock_id,
        )
    print(json.dumps(events[: args.limit], indent=2, sort_keys=True))


def cmd_trace_show(args: argparse.Namespace) -> None:
    _, conn = conn_from_args(args)
    with conn:
        event = get_trace_event(conn, args.event_id)
    print(json.dumps(event, indent=2, sort_keys=True))


def cmd_runtime_log_list(args: argparse.Namespace) -> None:
    _, conn = conn_from_args(args)
    with conn:
        logs = list_runtime_logs(
            conn,
            project_id=args.project_id,
            task_id=args.task_id,
            run_id=args.run_id,
            log_type=args.log_type,
            action_type=args.action_type,
            status=args.status,
        )
    print(json.dumps(logs, indent=2, sort_keys=True))


def cmd_runtime_log_show(args: argparse.Namespace) -> None:
    _, conn = conn_from_args(args)
    with conn:
        log = get_runtime_log(conn, args.log_id)
    print(json.dumps(log, indent=2, sort_keys=True))


def _print_rows(rows: list[Any]) -> None:
    for row in rows:
        _print_row(row)


def _print_row(row: Any) -> None:
    if hasattr(row, "keys"):
        print(json.dumps({key: row[key] for key in row.keys()}, indent=2, sort_keys=True))
    else:
        print(row)
