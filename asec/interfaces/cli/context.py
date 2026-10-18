from __future__ import annotations

from asec.storage.types import DatabaseConnection

from contextlib import AbstractContextManager
from typing import Any

from ...runtime.config import Config
from ...storage.db import connection_scope, init_db
from ...storage.types import DatabaseConnection


def config_from_args(args: Any) -> Config:
    database_backend = "sqlite" if getattr(args, "sqlite", False) else None
    return Config.from_root(args.root, database_backend=database_backend)


def conn_from_args(args: Any) -> tuple[Config, AbstractContextManager[DatabaseConnection]]:
    config = config_from_args(args)
    init_db(config)
    return config, connection_scope(config)
