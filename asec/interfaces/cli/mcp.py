from __future__ import annotations

import argparse
import sys

from asec.application import AsecApplication, runtime_ports_from_context
from asec.interfaces.cli.context import config_from_args
from asec.interfaces.mcp import create_mcp_server
from asec.interfaces.mcp.stdio import serve_stdio_async
from asec.runtime.app import AppContext
from asec.storage.db import connection_scope, init_db


def register_mcp_commands(sub: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
    mcp = sub.add_parser("mcp")
    mcp_sub = mcp.add_subparsers()
    serve = mcp_sub.add_parser("serve")
    serve.add_argument("--actor", default="mcp")
    serve.add_argument(
        "--allow-generic-mutation-tools",
        action="store_true",
        help="Expose generic MCP state/artifact write tools for trusted local development.",
    )
    serve.add_argument(
        "--allow-generic-state-collection",
        action="append",
        default=[],
        help="Permit generic MCP state tools to access an additional named collection.",
    )
    serve.set_defaults(func=cmd_mcp_serve)


async def cmd_mcp_serve(args: argparse.Namespace) -> None:
    config = config_from_args(args)
    init_db(config)
    app_context = AppContext(config)
    with connection_scope(config) as conn:
        ports = runtime_ports_from_context(app_context, conn, actor=args.actor)
        server = create_mcp_server(
            AsecApplication(ports),
            allow_generic_mutation_tools=args.allow_generic_mutation_tools,
            generic_state_collections=tuple(args.allow_generic_state_collection),
        )
        await serve_stdio_async(server, stdin=sys.stdin, stdout=sys.stdout)
