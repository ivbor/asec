from __future__ import annotations

import argparse
import json
from typing import Any

from ...review.engineering_lead import triage_worker_result
from .context import conn_from_args


def register_lead_commands(sub: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
    lead = sub.add_parser("lead")
    lead_sub = lead.add_subparsers()
    lead_worker = lead_sub.add_parser("worker")
    lead_worker_sub = lead_worker.add_subparsers()
    lead_worker_triage = lead_worker_sub.add_parser("triage")
    lead_worker_triage.add_argument("--worker-run-id", required=True)
    lead_worker_triage.add_argument("--sprint-plan-id")
    lead_worker_triage.set_defaults(func=cmd_lead_worker_triage)


def cmd_lead_worker_triage(args: argparse.Namespace) -> None:
    config, conn = conn_from_args(args)
    with conn:
        _print_row(
            triage_worker_result(
                conn,
                config,
                worker_run_id=args.worker_run_id,
                sprint_plan_id=args.sprint_plan_id,
            )
        )


def _print_row(row: Any) -> None:
    if hasattr(row, "keys"):
        print(json.dumps({key: row[key] for key in row.keys()}, indent=2, sort_keys=True))
    else:
        print(json.dumps(row, indent=2, sort_keys=True))
