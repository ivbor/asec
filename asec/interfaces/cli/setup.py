from __future__ import annotations

import argparse
import json
from typing import Any

from ...control.approvals import list_approvals
from ...control.capabilities import list_capabilities, upsert_capability
from ...storage.db import transaction
from ...prompt_contracts.registry import list_prompts, register_prompt_seeds
from .context import conn_from_args


def register_setup_commands(sub: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
    capability = sub.add_parser("capability")
    capability_sub = capability.add_subparsers()
    capability_check = capability_sub.add_parser("check")
    capability_check.add_argument("--project-id")
    capability_check.set_defaults(func=cmd_capability_check)
    capability_set = capability_sub.add_parser("set")
    capability_set.add_argument("--name", required=True)
    capability_set.add_argument("--kind", required=True)
    capability_set.add_argument("--status", required=True)
    capability_set.add_argument("--project-id")
    capability_set.set_defaults(func=cmd_capability_set)
    capability_waiver_list = capability_sub.add_parser("waiver-list")
    capability_waiver_list.add_argument("--task-id", required=True)
    capability_waiver_list.set_defaults(func=cmd_capability_waiver_list)

    prompt = sub.add_parser("prompt")
    prompt_sub = prompt.add_subparsers()
    prompt_register = prompt_sub.add_parser("register-seeds")
    prompt_register.set_defaults(func=cmd_prompt_register)
    prompt_list = prompt_sub.add_parser("list")
    prompt_list.set_defaults(func=cmd_prompt_list)


def cmd_capability_check(args: argparse.Namespace) -> None:
    _, conn = conn_from_args(args)
    with conn:
        _print_rows(list_capabilities(conn, args.project_id))


def cmd_capability_set(args: argparse.Namespace) -> None:
    config, conn = conn_from_args(args)
    with conn, transaction(conn):
        cap_id = upsert_capability(
            conn,
            name=args.name,
            kind=args.kind,
            status=args.status,
            project_id=args.project_id,
            config=config,
        )
    print(cap_id)


def cmd_capability_waiver_list(args: argparse.Namespace) -> None:
    _, conn = conn_from_args(args)
    with conn:
        _print_rows(list_approvals(conn, target_type="capability_waiver", task_id=args.task_id))


def cmd_prompt_register(args: argparse.Namespace) -> None:
    config, conn = conn_from_args(args)
    with conn, transaction(conn):
        ids = register_prompt_seeds(conn, config)
    print("\n".join(ids))


def cmd_prompt_list(args: argparse.Namespace) -> None:
    _, conn = conn_from_args(args)
    with conn:
        _print_rows(list_prompts(conn))


def _print_rows(rows: list[Any]) -> None:
    for row in rows:
        if hasattr(row, "keys"):
            print(json.dumps({key: row[key] for key in row.keys()}, indent=2, sort_keys=True))
        else:
            print(row)
