from __future__ import annotations

import argparse
import json

from asec.monitoring.artifact_maintenance import check_artifacts, repair_missing_context_bundles

from .context import conn_from_args


def register_artifact_commands(sub: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
    artifact = sub.add_parser("artifact")
    artifact_sub = artifact.add_subparsers()

    check = artifact_sub.add_parser("check")
    check.add_argument("--project-id")
    check.add_argument("--artifact-type")
    check.set_defaults(func=cmd_artifact_check)

    repair_context = artifact_sub.add_parser("repair-context")
    repair_context.add_argument("--project-id")
    repair_context.add_argument("--actor", default="operator:artifact-repair")
    repair_context.set_defaults(func=cmd_artifact_repair_context)


def cmd_artifact_check(args: argparse.Namespace) -> None:
    config, conn = conn_from_args(args)
    with conn:
        result = check_artifacts(
            conn,
            config,
            project_id=args.project_id,
            artifact_type=args.artifact_type,
        )
    print(json.dumps(result, indent=2, sort_keys=True))


def cmd_artifact_repair_context(args: argparse.Namespace) -> None:
    config, conn = conn_from_args(args)
    with conn:
        result = repair_missing_context_bundles(
            conn,
            config,
            project_id=args.project_id,
            actor=args.actor,
        )
    print(json.dumps(result, indent=2, sort_keys=True))
