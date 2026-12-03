from __future__ import annotations

import argparse
import asyncio
import json

from ...decision_graph import Choice, execute_case_choice, get_case_projection, record_case_stop
from ...model_clients.codex_cli import CodexCliClient
from ...storage.db import transaction
from .context import conn_from_args


def register_control_plane_commands(sub: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
    case = sub.add_parser("case")
    case_sub = case.add_subparsers()
    case_show = case_sub.add_parser("show")
    case_show.add_argument("task_id")
    case_show.set_defaults(func=cmd_case_show)
    case_step = case_sub.add_parser("step")
    case_step.add_argument("task_id")
    case_step.add_argument("choice", choices=[choice.value for choice in Choice])
    case_step.add_argument("--model", help="Codex model ID; required for implement and repair")
    case_step.add_argument("--model-timeout-seconds", type=float, default=300)
    case_step.add_argument("--max-tool-rounds", type=int, default=3)
    case_step.set_defaults(func=cmd_case_step)
    case_stop = case_sub.add_parser("stop")
    case_stop.add_argument("task_id")
    case_stop.add_argument("--reason", required=True)
    case_stop.add_argument("--actor", default="operator")
    case_stop.set_defaults(func=cmd_case_stop)


def cmd_case_show(args: argparse.Namespace) -> None:
    config, conn = conn_from_args(args)
    with conn:
        print(json.dumps(get_case_projection(conn, config, task_id=args.task_id), indent=2, sort_keys=True))


def cmd_case_step(args: argparse.Namespace) -> None:
    choice = Choice(args.choice)
    if choice in {Choice.IMPLEMENT, Choice.REPAIR} and not args.model:
        raise ValueError("--model is required for implement and repair")
    config, conn = conn_from_args(args)
    client = (
        CodexCliClient(model=args.model, timeout_seconds=args.model_timeout_seconds)
        if choice in {Choice.IMPLEMENT, Choice.REPAIR} else None
    )
    with conn, transaction(conn):
        result = asyncio.run(execute_case_choice(
            conn,
            config,
            task_id=args.task_id,
            choice_id=choice.value,
            client=client,
            max_tool_rounds=args.max_tool_rounds,
        ))
    print(json.dumps({
        "choice": result.choice.value,
        "worker_run_id": result.worker_run_id,
        "verification_artifact_id": result.verification_artifact_id,
        "request_artifact_id": result.request_artifact_id,
        "case": result.projection,
    }, indent=2, sort_keys=True))


def cmd_case_stop(args: argparse.Namespace) -> None:
    config, conn = conn_from_args(args)
    with conn, transaction(conn):
        artifact_id = record_case_stop(conn, config, task_id=args.task_id, reason=args.reason, actor=args.actor)
        projection = get_case_projection(conn, config, task_id=args.task_id)
    print(json.dumps({"stop_artifact_id": artifact_id, "case": projection}, indent=2, sort_keys=True))
