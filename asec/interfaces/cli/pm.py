from __future__ import annotations

import argparse
import json
from typing import Any

from ...storage.db import transaction
from asec.planning.models import InterviewTurnCreate
from ...planning.pm import answer_interview_turn, ask_next_questions, create_interview_turn, list_interview_turns
from .context import conn_from_args


def register_pm_commands(sub: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
    pm = sub.add_parser("pm")
    pm_sub = pm.add_subparsers()
    pm_ask = pm_sub.add_parser("ask")
    pm_ask.add_argument("--project-id", required=True)
    pm_ask.add_argument("--limit", type=int, default=3)
    pm_ask.set_defaults(func=cmd_pm_ask)
    pm_record = pm_sub.add_parser("record")
    pm_record.add_argument("--project-id", required=True)
    pm_record.add_argument("--question", required=True)
    pm_record.add_argument("--answer")
    pm_record.set_defaults(func=cmd_pm_record)
    pm_answer = pm_sub.add_parser("answer")
    pm_answer.add_argument("turn_id")
    pm_answer.add_argument("--answer", required=True)
    pm_answer.set_defaults(func=cmd_pm_answer)
    pm_list = pm_sub.add_parser("list")
    pm_list.add_argument("--project-id", required=True)
    pm_list.set_defaults(func=cmd_pm_list)


def cmd_pm_ask(args: argparse.Namespace) -> None:
    config, conn = conn_from_args(args)
    with conn, transaction(conn):
        questions = ask_next_questions(conn, config, args.project_id, limit=args.limit)
    print("\n".join(questions))


def cmd_pm_record(args: argparse.Namespace) -> None:
    config, conn = conn_from_args(args)
    with conn, transaction(conn):
        turn_id = create_interview_turn(
            conn,
            config,
            InterviewTurnCreate(project_id=args.project_id, question=args.question, answer=args.answer),
        )
    print(turn_id)


def cmd_pm_answer(args: argparse.Namespace) -> None:
    config, conn = conn_from_args(args)
    with conn, transaction(conn):
        answer_interview_turn(conn, config, args.turn_id, args.answer)
    print(f"answered {args.turn_id}")


def cmd_pm_list(args: argparse.Namespace) -> None:
    _, conn = conn_from_args(args)
    with conn:
        _print_rows(list_interview_turns(conn, args.project_id))


def _print_rows(rows: list[Any]) -> None:
    for row in rows:
        if hasattr(row, "keys"):
            print(json.dumps({key: row[key] for key in row.keys()}, indent=2, sort_keys=True))
        else:
            print(row)
