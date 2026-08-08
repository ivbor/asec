from __future__ import annotations

import argparse

from .worker_handlers import (
    cmd_worker_review_create as _cmd_worker_review_create,
    cmd_worker_review_list as _cmd_worker_review_list,
    register_worker_review_commands,
)
from .context import conn_from_args


def register_worker_review_cli_commands(worker_sub: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
    register_worker_review_commands(
        worker_sub,
        create_handler=cmd_worker_review_create,
        list_handler=cmd_worker_review_list,
    )


def cmd_worker_review_create(args: argparse.Namespace) -> None:
    _cmd_worker_review_create(args, conn_factory=conn_from_args)


def cmd_worker_review_list(args: argparse.Namespace) -> None:
    _cmd_worker_review_list(args, conn_factory=conn_from_args)
