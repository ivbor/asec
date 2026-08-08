from __future__ import annotations

from contextlib import AbstractContextManager
from dataclasses import dataclass
from typing import Any

from .config import Config
from ..storage.db import connect, init_db
from ..graph.main import MainTickStatus, MainTickResult, get_main_tick_status, run_main_loop, run_main_tick


@dataclass(frozen=True)
class AppContext:
    config: Config

    @classmethod
    def from_root(cls, root: str | None = None) -> "AppContext":
        return cls(config=Config.from_root(root))

    def connect(self) -> AbstractContextManager[Any]:
        return connect(self.config)

    def init_storage(self) -> None:
        init_db(self.config)


def create_app(root: str | None = None) -> AppContext:
    return AppContext.from_root(root)


def get_status(app: AppContext, *, project_id: str | None = None) -> MainTickStatus:
    with app.connect() as conn:
        return get_main_tick_status(conn, project_id=project_id)


def tick(
    app: AppContext,
    *,
    project_id: str | None = None,
    actor: str = "orchestrator",
    dispatch_workers: bool = False,
    client_factory: Any = None,
    team_lead_client_factory: Any = None,
    max_workers: int = 1,
    max_tool_rounds: int = 3,
    isolate_worktrees: bool = True,
) -> MainTickResult:
    with app.connect() as conn:
        result = run_main_tick(
            conn,
            app.config,
            project_id=project_id,
            actor=actor,
            dispatch_workers=dispatch_workers,
            client_factory=client_factory,
            team_lead_client_factory=team_lead_client_factory,
            max_workers=max_workers,
            max_tool_rounds=max_tool_rounds,
            isolate_worktrees=isolate_worktrees,
        )
        conn.commit()
        return result


def run(
    app: AppContext,
    *,
    project_id: str | None = None,
    actor: str = "orchestrator",
    interval_seconds: float = 30,
    max_ticks: int | None = None,
    dispatch_workers: bool = False,
    client_factory: Any = None,
    team_lead_client_factory: Any = None,
    max_workers: int = 1,
    max_tool_rounds: int = 3,
    isolate_worktrees: bool = True,
) -> list[MainTickResult]:
    with app.connect() as conn:
        return run_main_loop(
            conn,
            app.config,
            project_id=project_id,
            actor=actor,
            interval_seconds=interval_seconds,
            max_ticks=max_ticks,
            dispatch_workers=dispatch_workers,
            client_factory=client_factory,
            team_lead_client_factory=team_lead_client_factory,
            max_workers=max_workers,
            max_tool_rounds=max_tool_rounds,
            isolate_worktrees=isolate_worktrees,
        )
