from __future__ import annotations

import argparse
import asyncio
import inspect
import sys

from .interfaces.cli.registry import (
    register_debug_namespace_commands,
    register_public_commands,
)


def main(argv: list[str] | None = None) -> None:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        result = args.func(args)
        if inspect.isawaitable(result):
            asyncio.run(result)
    except AttributeError:
        parser.print_help()
    except Exception as exc:
        print(f"error: {exc}", file=sys.stderr)
        raise SystemExit(1) from exc


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="asec")
    parser.add_argument("--root", default=".", help="Project root")
    parser.add_argument("--sqlite", action="store_true", help="Use optional local SQLite state instead of the default PostgreSQL backend")
    sub = parser.add_subparsers()

    register_public_commands(sub)
    register_debug_namespace_commands(sub)

    return parser


if __name__ == "__main__":
    main()
