from __future__ import annotations

__all__ = ["build_parser", "main"]


def build_parser():
    from ...cli import build_parser as _build_parser

    return _build_parser()


def main(argv: list[str] | None = None) -> None:
    from ...cli import main as _main

    _main(argv)
