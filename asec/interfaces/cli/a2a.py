from __future__ import annotations

import argparse
import json

from asec.application import (
    A2aPushDeliveryWorker,
    A2aTaskService,
    AsecApplication,
    UrllibA2aPushTransport,
    runtime_ports_from_context,
)
from asec.interfaces.cli.context import config_from_args
from asec.runtime.app import AppContext
from asec.storage.db import connection_scope, init_db


def register_a2a_commands(sub: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
    a2a = sub.add_parser("a2a")
    a2a_sub = a2a.add_subparsers()

    deliver_push = a2a_sub.add_parser("deliver-push")
    deliver_push.add_argument("--actor", default="a2a-delivery")
    deliver_push.add_argument(
        "--allow-host",
        action="append",
        required=True,
        help="Exact HTTPS callback hostname allowed for A2A push delivery. Repeat to allow multiple hosts.",
    )
    deliver_push.add_argument("--shared-secret", help="Optional HMAC secret for X-ASEC-A2A-Signature.")
    deliver_push.add_argument("--limit", type=int, default=10, help="Maximum pending notifications to attempt.")
    deliver_push.add_argument("--timeout-seconds", type=float, default=10.0, help="Outbound callback timeout.")
    deliver_push.set_defaults(func=cmd_a2a_deliver_push)


def cmd_a2a_deliver_push(args: argparse.Namespace) -> None:
    config = config_from_args(args)
    init_db(config)
    app_context = AppContext(config)
    with connection_scope(config) as conn:
        ports = runtime_ports_from_context(app_context, conn, actor=args.actor)
        service = A2aTaskService(
            AsecApplication(ports),
            allowed_push_hosts=tuple(args.allow_host),
        )
        transport = UrllibA2aPushTransport(timeout_seconds=args.timeout_seconds)
        worker = A2aPushDeliveryWorker(
            service,
            transport,
            shared_secret=args.shared_secret,
            max_deliveries=args.limit,
        )
        result = worker.deliver_pending()
        conn.commit()
    print(json.dumps(result.to_dict(), indent=2, sort_keys=True))
