from __future__ import annotations

import argparse
import inspect
import json
import sys

from asec.application import AsecApplication, runtime_ports_from_context
from asec.interfaces.cli.context import config_from_args
from asec.interfaces.mcp import create_mcp_server
from asec.runtime.app import AppContext
from asec.storage.db import connection_scope, init_db


def register_tool_gap_commands(sub: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
    tool_gap = sub.add_parser("tool-gap")
    tool_gap_sub = tool_gap.add_subparsers()

    propose = tool_gap_sub.add_parser("propose")
    propose.add_argument("--project-id", required=True)
    propose.add_argument("--task-id")
    propose.add_argument("--tool-name", required=True)
    propose.add_argument("--reason", required=True)
    propose.add_argument("--capability", action="append", default=[])
    propose.add_argument("--risk-note", action="append", default=[])
    propose.add_argument("--actor", default="operator")
    propose.set_defaults(func=cmd_tool_gap_propose)

    list_cmd = tool_gap_sub.add_parser("list")
    list_cmd.add_argument("--project-id")
    list_cmd.add_argument("--status")
    list_cmd.add_argument("--actor", default="operator")
    list_cmd.set_defaults(func=cmd_tool_gap_list)

    show = tool_gap_sub.add_parser("show")
    show.add_argument("proposal_artifact_id")
    show.add_argument("--actor", default="operator")
    show.set_defaults(func=cmd_tool_gap_show)

    approve = tool_gap_sub.add_parser("approve")
    approve.add_argument("proposal_artifact_id")
    approve.add_argument("--approved-by", default="operator")
    approve.add_argument("--reason")
    approve.add_argument("--owned-path", action="append", default=[])
    approve.add_argument("--acceptance-criterion", action="append", default=[])
    approve.add_argument("--test-expectation", action="append", default=[])
    approve.add_argument("--actor", default="operator")
    approve.set_defaults(func=cmd_tool_gap_approve)

    reject = tool_gap_sub.add_parser("reject")
    reject.add_argument("proposal_artifact_id")
    reject.add_argument("--rejected-by", default="operator")
    reject.add_argument("--reason", required=True)
    reject.add_argument("--actor", default="operator")
    reject.set_defaults(func=cmd_tool_gap_reject)

    implemented = tool_gap_sub.add_parser("mark-implemented")
    implemented.add_argument("proposal_artifact_id")
    implemented.add_argument("--implemented-by", default="operator")
    implemented.add_argument("--implementation-task-id")
    implemented.add_argument("--notes")
    implemented.add_argument("--actor", default="operator")
    implemented.set_defaults(func=cmd_tool_gap_mark_implemented)

    enable = tool_gap_sub.add_parser("enable")
    enable.add_argument("proposal_artifact_id")
    enable.add_argument("--enabled-by", default="operator")
    enable.add_argument("--reason")
    enable.add_argument("--actor", default="operator")
    enable.set_defaults(func=cmd_tool_gap_enable)

    disable = tool_gap_sub.add_parser("disable")
    disable.add_argument("proposal_artifact_id")
    disable.add_argument("--disabled-by", default="operator")
    disable.add_argument("--reason")
    disable.add_argument("--actor", default="operator")
    disable.set_defaults(func=cmd_tool_gap_disable)

    registry = tool_gap_sub.add_parser("registry")
    registry_sub = registry.add_subparsers()

    registry_list = registry_sub.add_parser("list")
    registry_list.add_argument("--project-id")
    registry_list.add_argument("--tool-name")
    registry_list.add_argument("--lifecycle-status")
    registry_list.add_argument("--actor", default="operator")
    registry_list.set_defaults(func=cmd_tool_gap_registry_list)

    registry_show = registry_sub.add_parser("show")
    registry_show.add_argument("registry_id")
    registry_show.add_argument("--actor", default="operator")
    registry_show.set_defaults(func=cmd_tool_gap_registry_show)

    registry_update = registry_sub.add_parser("update")
    registry_update.add_argument("registry_id")
    registry_update.add_argument("--updated-by", default="operator")
    registry_update.add_argument("--entry-point")
    registry_update.add_argument("--input-schema-ref")
    registry_update.add_argument("--output-schema-ref")
    registry_update.add_argument("--implementation-version")
    registry_update.add_argument("--compatibility-json")
    registry_update.add_argument("--disable-reason")
    registry_update.add_argument("--actor", default="operator")
    registry_update.set_defaults(func=cmd_tool_gap_registry_update)


async def cmd_tool_gap_propose(args: argparse.Namespace) -> None:
    await _print_tool_result(
        args,
        "asec.tool_gap.propose",
        {
            "project_id": args.project_id,
            "task_id": args.task_id,
            "tool_name": args.tool_name,
            "reason": args.reason,
            "capabilities": args.capability,
            "risk_notes": args.risk_note,
        },
    )


async def cmd_tool_gap_list(args: argparse.Namespace) -> None:
    await _print_tool_result(
        args,
        "asec.tool_gap.list",
        {
            "project_id": args.project_id,
            "status": args.status,
        },
    )


async def cmd_tool_gap_show(args: argparse.Namespace) -> None:
    await _print_tool_result(args, "asec.tool_gap.show", {"proposal_artifact_id": args.proposal_artifact_id})


async def cmd_tool_gap_approve(args: argparse.Namespace) -> None:
    await _print_tool_result(
        args,
        "asec.tool_gap.approve_implementation",
        {
            "proposal_artifact_id": args.proposal_artifact_id,
            "approved_by": args.approved_by,
            "reason": args.reason,
            "owned_paths": args.owned_path,
            "acceptance_criteria": args.acceptance_criterion,
            "test_expectations": args.test_expectation,
        },
    )


async def cmd_tool_gap_reject(args: argparse.Namespace) -> None:
    await _print_tool_result(
        args,
        "asec.tool_gap.reject",
        {
            "proposal_artifact_id": args.proposal_artifact_id,
            "rejected_by": args.rejected_by,
            "reason": args.reason,
        },
    )


async def cmd_tool_gap_mark_implemented(args: argparse.Namespace) -> None:
    await _print_tool_result(
        args,
        "asec.tool_gap.mark_implemented",
        {
            "proposal_artifact_id": args.proposal_artifact_id,
            "implemented_by": args.implemented_by,
            "implementation_task_id": args.implementation_task_id,
            "notes": args.notes,
        },
    )


async def cmd_tool_gap_enable(args: argparse.Namespace) -> None:
    await _print_tool_result(
        args,
        "asec.tool_gap.enable",
        {
            "proposal_artifact_id": args.proposal_artifact_id,
            "enabled_by": args.enabled_by,
            "reason": args.reason,
        },
    )


async def cmd_tool_gap_disable(args: argparse.Namespace) -> None:
    await _print_tool_result(
        args,
        "asec.tool_gap.disable",
        {
            "proposal_artifact_id": args.proposal_artifact_id,
            "disabled_by": args.disabled_by,
            "reason": args.reason,
        },
    )


async def cmd_tool_gap_registry_list(args: argparse.Namespace) -> None:
    await _print_tool_result(
        args,
        "asec.tool_gap.registry.list",
        {
            "project_id": args.project_id,
            "tool_name": args.tool_name,
            "lifecycle_status": args.lifecycle_status,
        },
    )


async def cmd_tool_gap_registry_show(args: argparse.Namespace) -> None:
    await _print_tool_result(args, "asec.tool_gap.registry.show", {"registry_id": args.registry_id})


async def cmd_tool_gap_registry_update(args: argparse.Namespace) -> None:
    await _print_tool_result(
        args,
        "asec.tool_gap.registry.update",
        {
            "registry_id": args.registry_id,
            "updated_by": args.updated_by,
            "entry_point": args.entry_point,
            "input_schema_ref": args.input_schema_ref,
            "output_schema_ref": args.output_schema_ref,
            "implementation_version": args.implementation_version,
            "compatibility": _json_object_argument(args.compatibility_json, "--compatibility-json"),
            "disable_reason": args.disable_reason,
        },
    )


async def _print_tool_result(args: argparse.Namespace, tool_name: str, arguments: dict[str, object]) -> None:
    config = config_from_args(args)
    init_db(config)
    app_context = AppContext(config)
    with connection_scope(config) as conn:
        ports = runtime_ports_from_context(app_context, conn, actor=args.actor)
        server = create_mcp_server(AsecApplication(ports))
        result = server.call_tool(tool_name, {key: value for key, value in arguments.items() if value is not None})
        if inspect.isawaitable(result):
            result = await result
    content = json.loads(result["content"][0]["text"])
    if result.get("isError"):
        print(json.dumps(content, indent=2, sort_keys=True), file=sys.stderr)
        raise SystemExit(1)
    print(json.dumps(content, indent=2, sort_keys=True))


def _json_object_argument(value: str | None, flag: str) -> dict[str, object] | None:
    if value is None:
        return None
    try:
        decoded = json.loads(value)
    except json.JSONDecodeError as exc:
        raise SystemExit(f"{flag} must be a JSON object: {exc}") from exc
    if not isinstance(decoded, dict):
        raise SystemExit(f"{flag} must be a JSON object")
    return decoded
