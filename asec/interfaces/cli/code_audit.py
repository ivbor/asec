from __future__ import annotations

import argparse
import json
from typing import Any

from ...review.code_audits import (
    create_code_audit,
    create_follow_up_task_candidates_from_code_audit,
    evaluate_code_audit_trigger,
    get_code_audit,
    get_code_audit_trigger,
    list_code_audit_triggers,
    list_code_audits,
)
from ...storage.db import transaction
from asec.review.models import CodeAuditCreate
from .context import conn_from_args


def register_code_audit_commands(sub: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
    code_audit = sub.add_parser("code-audit")
    code_audit_sub = code_audit.add_subparsers()

    code_audit_trigger = code_audit_sub.add_parser("trigger")
    code_audit_trigger_sub = code_audit_trigger.add_subparsers()
    code_audit_trigger_evaluate = code_audit_trigger_sub.add_parser("evaluate")
    code_audit_trigger_evaluate.add_argument("--worker-run-id", required=True)
    code_audit_trigger_evaluate.add_argument("--actor", default="operator")
    code_audit_trigger_evaluate.set_defaults(func=cmd_code_audit_trigger_evaluate)
    code_audit_trigger_show = code_audit_trigger_sub.add_parser("show")
    code_audit_trigger_show.add_argument("trigger_id")
    code_audit_trigger_show.set_defaults(func=cmd_code_audit_trigger_show)
    code_audit_trigger_list = code_audit_trigger_sub.add_parser("list")
    code_audit_trigger_list.add_argument("--project-id")
    code_audit_trigger_list.add_argument("--status")
    code_audit_trigger_list.set_defaults(func=cmd_code_audit_trigger_list)

    code_audit_report = code_audit_sub.add_parser("report")
    code_audit_report_sub = code_audit_report.add_subparsers()
    code_audit_report_create = code_audit_report_sub.add_parser("create")
    code_audit_report_create.add_argument("--project-id", required=True)
    code_audit_report_create.add_argument("--reviewer-role", default="engineering_lead")
    code_audit_report_create.add_argument("--verdict", required=True)
    code_audit_report_create.add_argument("--trigger-id")
    code_audit_report_create.add_argument("--summary")
    code_audit_report_create.add_argument("--finding-json", action="append", default=[])
    code_audit_report_create.add_argument("--recommendation", action="append", default=[])
    code_audit_report_create.add_argument("--follow-up-json", action="append", default=[])
    code_audit_report_create.add_argument("--changed-file", action="append", default=[])
    code_audit_report_create.add_argument("--worker-run-id", action="append", default=[])
    code_audit_report_create.add_argument("--notes")
    code_audit_report_create.add_argument("--actor", default="engineering_lead")
    code_audit_report_create.set_defaults(func=cmd_code_audit_report_create)
    code_audit_report_show = code_audit_report_sub.add_parser("show")
    code_audit_report_show.add_argument("audit_id")
    code_audit_report_show.set_defaults(func=cmd_code_audit_report_show)
    code_audit_report_list = code_audit_report_sub.add_parser("list")
    code_audit_report_list.add_argument("--project-id")
    code_audit_report_list.add_argument("--trigger-id")
    code_audit_report_list.set_defaults(func=cmd_code_audit_report_list)

    code_audit_follow_up = code_audit_sub.add_parser("follow-up")
    code_audit_follow_up_sub = code_audit_follow_up.add_subparsers()
    code_audit_follow_up_create = code_audit_follow_up_sub.add_parser("create")
    code_audit_follow_up_create.add_argument("--audit-id", required=True)
    code_audit_follow_up_create.add_argument("--sprint-plan-id", required=True)
    code_audit_follow_up_create.add_argument("--actor", default="engineering_lead")
    code_audit_follow_up_create.set_defaults(func=cmd_code_audit_follow_up_create)


def cmd_code_audit_trigger_evaluate(args: argparse.Namespace) -> None:
    config, conn = conn_from_args(args)
    with conn, transaction(conn):
        trigger_id = evaluate_code_audit_trigger(
            conn,
            config,
            worker_run_id=args.worker_run_id,
            actor=args.actor,
        )
    print(trigger_id or "")


def cmd_code_audit_trigger_show(args: argparse.Namespace) -> None:
    _, conn = conn_from_args(args)
    with conn:
        print(json.dumps(get_code_audit_trigger(conn, args.trigger_id), indent=2, sort_keys=True))


def cmd_code_audit_trigger_list(args: argparse.Namespace) -> None:
    _, conn = conn_from_args(args)
    with conn:
        print(
            json.dumps(
                list_code_audit_triggers(conn, project_id=args.project_id, status=args.status),
                indent=2,
                sort_keys=True,
            )
        )


def cmd_code_audit_report_create(args: argparse.Namespace) -> None:
    config, conn = conn_from_args(args)
    with conn, transaction(conn):
        audit_id = create_code_audit(
            conn,
            config,
            CodeAuditCreate(
                project_id=args.project_id,
                reviewer_role=args.reviewer_role,
                verdict=args.verdict,
                trigger_id=args.trigger_id,
                summary=args.summary,
                findings=_parse_json_objects(args.finding_json, "finding-json"),
                recommendations=args.recommendation,
                follow_up_proposals=_parse_json_objects(args.follow_up_json, "follow-up-json"),
                changed_files_reviewed=args.changed_file,
                worker_run_ids_reviewed=args.worker_run_id,
                notes=args.notes,
            ),
            actor=args.actor,
        )
    print(audit_id)


def cmd_code_audit_report_show(args: argparse.Namespace) -> None:
    _, conn = conn_from_args(args)
    with conn:
        print(json.dumps(get_code_audit(conn, args.audit_id), indent=2, sort_keys=True))


def cmd_code_audit_report_list(args: argparse.Namespace) -> None:
    _, conn = conn_from_args(args)
    with conn:
        print(
            json.dumps(
                list_code_audits(conn, project_id=args.project_id, trigger_id=args.trigger_id),
                indent=2,
                sort_keys=True,
            )
        )


def cmd_code_audit_follow_up_create(args: argparse.Namespace) -> None:
    config, conn = conn_from_args(args)
    with conn, transaction(conn):
        candidate_ids = create_follow_up_task_candidates_from_code_audit(
            conn,
            config,
            audit_id=args.audit_id,
            sprint_plan_id=args.sprint_plan_id,
            actor=args.actor,
        )
    print("\n".join(candidate_ids))


def _parse_json_objects(values: list[str], flag_name: str) -> list[dict[str, Any]]:
    parsed = []
    for value in values:
        item = json.loads(value)
        if not isinstance(item, dict):
            raise ValueError(f"{flag_name} must be a JSON object")
        parsed.append(item)
    return parsed
