"""Backend-neutral database connection contracts."""

from __future__ import annotations

from typing import Any, Protocol, Self


class DatabaseConnection(Protocol):
    """Minimal connection surface shared by SQLite and PostgreSQL adapters."""

    def execute(self, query: str, params: tuple[Any, ...] = ()) -> Any:
        ...

    def executemany(self, query: str, params_seq: list[tuple[Any, ...]]) -> Any:
        ...

    def executescript(self, script: str) -> Any:
        ...

    def commit(self) -> None:
        ...

    def rollback(self) -> None:
        ...

    def close(self) -> None:
        ...

    def __enter__(self) -> Self:
        ...

    def __exit__(self, exc_type: Any, exc: Any, traceback: Any) -> bool | None:
        ...
