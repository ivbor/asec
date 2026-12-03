from __future__ import annotations

from dataclasses import dataclass
from contextlib import AbstractContextManager

from .config import Config
from ..storage.db import connection_scope, init_db
from ..storage.types import DatabaseConnection


@dataclass(frozen=True)
class AppContext:
    config: Config
    local_control_enabled: bool = True
    api_auth_token: str | None = None

    @classmethod
    def from_root(cls, root: str | None = None) -> "AppContext":
        return cls(config=Config.from_root(root))

    def connect(self) -> AbstractContextManager[DatabaseConnection]:
        return connection_scope(self.config)

    def init_storage(self) -> None:
        init_db(self.config)


def create_app(root: str | None = None) -> AppContext:
    return AppContext.from_root(root)
