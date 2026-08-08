from __future__ import annotations

import argparse
import json

from ...storage.db import init_db
from .context import config_from_args


def register_core_commands(sub: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
    init_cmd = sub.add_parser("init")
    init_cmd.set_defaults(func=cmd_init)


def register_database_commands(sub: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
    database = sub.add_parser("database")
    database_sub = database.add_subparsers()
    database_status = database_sub.add_parser("status")
    database_status.set_defaults(func=cmd_database_status)


def cmd_init(args: argparse.Namespace) -> None:
    config = config_from_args(args)
    init_db(config)
    print(f"initialized {config.state_dir}")


def cmd_database_status(args: argparse.Namespace) -> None:
    config = config_from_args(args)
    print(json.dumps(config.database.as_dict(), indent=2, sort_keys=True))
