from __future__ import annotations

from typing import Any

from ...runtime.config import Config
from ...storage.db import connect, init_db


def config_from_args(args: Any) -> Config:
    return Config.from_root(args.root)


def conn_from_args(args: Any) -> tuple[Config, "_ClosingConnection"]:
    config = config_from_args(args)
    init_db(config)
    return config, _ClosingConnection(connect(config))


class _ClosingConnection:
    def __init__(self, conn: Any):
        self._conn = conn

    def __getattr__(self, name: str) -> Any:
        return getattr(self._conn, name)

    def __enter__(self) -> "_ClosingConnection":
        self._conn.__enter__()
        return self

    def __exit__(self, exc_type: Any, exc: Any, traceback: Any) -> bool | None:
        try:
            return self._conn.__exit__(exc_type, exc, traceback)
        finally:
            self._conn.close()
