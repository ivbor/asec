from __future__ import annotations

from dataclasses import dataclass
from contextlib import AbstractContextManager
from typing import Any

from .config import Config
from ..storage.db import connection_scope, init_db
from ..storage.types import DatabaseConnection
from ..graph.main import (
    MainTickStatus,
    MainTickResult,
    get_main_tick_status,
    run_main_loop,
    run_main_loop_async,
    run_main_tick,
)


@dataclass(frozen=True)
class AppContext:
    config: Config

    @classmethod
    def from_root(cls, root: str | None = None) -> "AppContext":
        return cls(config=Config.from_root(root))

    def connect(self) -> AbstractContextManager[DatabaseConnection]:
        return connection_scope(self.config)

    def init_storage(self) -> None:
        init_db(self.config)


def create_app(root: str | None = None) -> AppContext:
    return AppContext.from_root(root)


def get_status(app: AppContext, *, project_id: str | None = None) -> MainTickStatus:
    with app.connect() as conn:
        return get_main_tick_status(conn, app.config, project_id=project_id)


def tick(
    app: AppContext,
    *,
    project_id: str | None = None,
    actor: str = "orchestrator",
    dispatch_workers: bool = False,
    client_factory: Any = None,
    team_lead_client_factory: Any = None,
    architecture_client_factory: Any = None,
    engineering_lead_client_factory: Any = None,
    sprint_planner_client_factory: Any = None,
    max_workers: int = 1,
    max_tool_rounds: int = 3,
    enforce_tool_loop: bool = True,
    isolate_worktrees: bool = True,
    async_worker_dispatch: bool = False,
    background_async_worker_dispatch: bool = False,
    execute_metadata: dict[str, object] | None = None,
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
            architecture_client_factory=architecture_client_factory,
            engineering_lead_client_factory=engineering_lead_client_factory,
            sprint_planner_client_factory=sprint_planner_client_factory,
            max_workers=max_workers,
            max_tool_rounds=max_tool_rounds,
            enforce_tool_loop=enforce_tool_loop,
            isolate_worktrees=isolate_worktrees,
            async_worker_dispatch=async_worker_dispatch,
            background_async_worker_dispatch=background_async_worker_dispatch,
            execute_metadata=execute_metadata,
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
    architecture_client_factory: Any = None,
    engineering_lead_client_factory: Any = None,
    sprint_planner_client_factory: Any = None,
    max_workers: int = 1,
    max_tool_rounds: int = 3,
    enforce_tool_loop: bool = True,
    isolate_worktrees: bool = True,
    async_worker_dispatch: bool = False,
    background_async_worker_dispatch: bool = False,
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
            architecture_client_factory=architecture_client_factory,
            engineering_lead_client_factory=engineering_lead_client_factory,
            sprint_planner_client_factory=sprint_planner_client_factory,
            max_workers=max_workers,
            max_tool_rounds=max_tool_rounds,
            enforce_tool_loop=enforce_tool_loop,
            isolate_worktrees=isolate_worktrees,
            async_worker_dispatch=async_worker_dispatch,
            background_async_worker_dispatch=background_async_worker_dispatch,
        )


async def run_async(
    app: AppContext,
    *,
    project_id: str | None = None,
    actor: str = "orchestrator",
    interval_seconds: float = 30,
    max_ticks: int | None = None,
    dispatch_workers: bool = False,
    client_factory: Any = None,
    team_lead_client_factory: Any = None,
    architecture_client_factory: Any = None,
    engineering_lead_client_factory: Any = None,
    sprint_planner_client_factory: Any = None,
    max_workers: int = 1,
    max_tool_rounds: int = 3,
    enforce_tool_loop: bool = True,
    isolate_worktrees: bool = True,
    async_worker_dispatch: bool = False,
    background_async_worker_dispatch: bool = False,
) -> list[MainTickResult]:
    with app.connect() as conn:
        return await run_main_loop_async(
            conn,
            app.config,
            project_id=project_id,
            actor=actor,
            interval_seconds=interval_seconds,
            max_ticks=max_ticks,
            dispatch_workers=dispatch_workers,
            client_factory=client_factory,
            team_lead_client_factory=team_lead_client_factory,
            architecture_client_factory=architecture_client_factory,
            engineering_lead_client_factory=engineering_lead_client_factory,
            sprint_planner_client_factory=sprint_planner_client_factory,
            max_workers=max_workers,
            max_tool_rounds=max_tool_rounds,
            enforce_tool_loop=enforce_tool_loop,
            isolate_worktrees=isolate_worktrees,
            async_worker_dispatch=async_worker_dispatch,
            background_async_worker_dispatch=background_async_worker_dispatch,
        )
