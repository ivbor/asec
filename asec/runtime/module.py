from __future__ import annotations

from .app import AppContext, create_app
from .config import Config


def create_runtime(root: str | None = None) -> AppContext:
    return create_app(root)


__all__ = ["AppContext", "Config", "create_app", "create_runtime"]

