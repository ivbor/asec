from __future__ import annotations

import argparse
import json

from ...storage.db import transaction
from ...tools.allowlist import (
    approve_test_command_allowlist_request,
    list_test_command_allowlist_requests,
    reject_test_command_allowlist_request,
)
from asec.tools.models import ToolRequestCreate
from ...tools.executor import (
    approve_tool_request,
    create_tool_request,
    get_tool_request_trace,
    list_tool_request_summaries,
    run_tool_request,
)
from .context import conn_from_args


def register_tool_commands(sub: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
    tool = sub.add_parser("tool")
    tool_sub = tool.add_subparsers()
    tool_request = tool_sub.add_parser("request")
    tool_request.add_argument("--tool-name", required=True)
    tool_request.add_argument("--agent", default="operator")
    tool_request.add_argument("--working-directory", default=".")
    tool_request.add_argument("--project-id")
    tool_request.add_argument("--task-id")
    tool_request.add_argument("--arguments", default="{}")
    tool_request.set_defaults(func=cmd_tool_request)
    tool_approve = tool_sub.add_parser("approve")
    tool_approve.add_argument("request_id")
    tool_approve.set_defaults(func=cmd_tool_approve)
    tool_run = tool_sub.add_parser("run")
    tool_run.add_argument("request_id")
    tool_run.set_defaults(func=cmd_tool_run)
    tool_show = tool_sub.add_parser("show")
    tool_show.add_argument("request_id")
    tool_show.set_defaults(func=cmd_tool_show)
    tool_list = tool_sub.add_parser("list")
    tool_list.add_argument("--project-id")
    tool_list.add_argument("--task-id")
    tool_list.set_defaults(func=cmd_tool_list)

    allowlist = tool_sub.add_parser("allowlist")
    allowlist_sub = allowlist.add_subparsers()
    allowlist_list = allowlist_sub.add_parser("list")
    allowlist_list.add_argument("--project-id")
    allowlist_list.add_argument("--task-id")
    allowlist_list.add_argument("--status")
    allowlist_list.set_defaults(func=cmd_tool_allowlist_list)
    allowlist_approve = allowlist_sub.add_parser("approve")
    allowlist_approve.add_argument("request_id")
    allowlist_approve.add_argument("--actor", default="operator")
    allowlist_approve.set_defaults(func=cmd_tool_allowlist_approve)
    allowlist_reject = allowlist_sub.add_parser("reject")
    allowlist_reject.add_argument("request_id")
    allowlist_reject.add_argument("--actor", default="operator")
    allowlist_reject.set_defaults(func=cmd_tool_allowlist_reject)


def cmd_tool_request(args: argparse.Namespace) -> None:
    config, conn = conn_from_args(args)
    parsed_args = json.loads(args.arguments)
    with conn, transaction(conn):
        request_id = create_tool_request(
            conn,
            config,
            ToolRequestCreate(
                requesting_agent=args.agent,
                tool_name=args.tool_name,
                arguments=parsed_args,
                working_directory=args.working_directory,
                project_id=args.project_id,
                task_id=args.task_id,
            ),
        )
    print(request_id)


def cmd_tool_approve(args: argparse.Namespace) -> None:
    config, conn = conn_from_args(args)
    with conn, transaction(conn):
        approve_tool_request(conn, config, args.request_id)
    print(f"approved {args.request_id}")


async def cmd_tool_run(args: argparse.Namespace) -> None:
    config, conn = conn_from_args(args)
    with conn:
        result = await run_tool_request(conn, config, args.request_id)
        conn.commit()
    print(json.dumps(result.__dict__, indent=2, sort_keys=True))


def cmd_tool_show(args: argparse.Namespace) -> None:
    _, conn = conn_from_args(args)
    with conn:
        print(json.dumps(get_tool_request_trace(conn, args.request_id), indent=2, sort_keys=True))


def cmd_tool_list(args: argparse.Namespace) -> None:
    _, conn = conn_from_args(args)
    with conn:
        print(
            json.dumps(
                list_tool_request_summaries(conn, project_id=args.project_id, task_id=args.task_id),
                indent=2,
                sort_keys=True,
            )
        )


def cmd_tool_allowlist_list(args: argparse.Namespace) -> None:
    _, conn = conn_from_args(args)
    with conn:
        print(
            json.dumps(
                list_test_command_allowlist_requests(
                    conn,
                    project_id=args.project_id,
                    task_id=args.task_id,
                    status=args.status,
                ),
                indent=2,
                sort_keys=True,
            )
        )


def cmd_tool_allowlist_approve(args: argparse.Namespace) -> None:
    config, conn = conn_from_args(args)
    with conn, transaction(conn):
        approval_id = approve_test_command_allowlist_request(conn, config, args.request_id, actor=args.actor)
    print(f"{args.request_id} -> approved ({approval_id})")


def cmd_tool_allowlist_reject(args: argparse.Namespace) -> None:
    config, conn = conn_from_args(args)
    with conn, transaction(conn):
        reject_test_command_allowlist_request(conn, config, args.request_id, actor=args.actor)
    print(f"{args.request_id} -> rejected")
