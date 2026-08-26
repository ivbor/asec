from __future__ import annotations

import argparse

from asec.interfaces.api import serve_api
from asec.runtime.app import create_app


def register_api_commands(sub: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
    api = sub.add_parser("api")
    api_sub = api.add_subparsers()
    serve = api_sub.add_parser("serve")
    serve.add_argument("--host", default="127.0.0.1")
    serve.add_argument("--port", type=int, default=8765)
    serve.add_argument("--root")
    serve.set_defaults(func=cmd_api_serve)


def cmd_api_serve(args: argparse.Namespace) -> None:
    app = create_app(args.root)
    app.init_storage()
    serve_api(app, host=args.host, port=args.port)
