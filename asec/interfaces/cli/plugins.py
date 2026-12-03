from __future__ import annotations

import argparse
import json

from asec.tools.plugins import discover_tool_plugins


def register_plugin_commands(sub: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
    plugin = sub.add_parser("plugin", help="Inspect installed local tool plugins")
    commands = plugin.add_subparsers()
    discover = commands.add_parser("discover", help="List validated plugin descriptors without enabling them")
    discover.set_defaults(func=cmd_plugin_discover)


def cmd_plugin_discover(args: argparse.Namespace) -> None:
    print(json.dumps([descriptor.__dict__ for descriptor in discover_tool_plugins()], indent=2, sort_keys=True, default=list))
