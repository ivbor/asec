from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Callable

from asec.graph import GraphRunResult
from asec.graph.main.results import MainTickActionResult, MainTickResult
from asec.model_clients.base import ModelClient
from asec.runtime.config import Config


ClientFactory = Callable[[], ModelClient]


@dataclass(frozen=True)
class MainTickOptions:
    project_id: str | None = None
    actor: str = "orchestrator"
    dispatch_workers: bool = False
    client_factory: ClientFactory | None = None
    team_lead_client_factory: ClientFactory | None = None
    architecture_client_factory: ClientFactory | None = None
    engineering_lead_client_factory: ClientFactory | None = None
    sprint_planner_client_factory: ClientFactory | None = None
    max_workers: int = 1
    max_tool_rounds: int = 3
    enforce_tool_loop: bool = True
    isolate_worktrees: bool = True
    async_worker_dispatch: bool = True
    background_async_worker_dispatch: bool = False
    automatic_team_recovery: bool = False
    execute_metadata: dict[str, object] | None = None

    def validate(self) -> "MainTickOptions":
        if self.dispatch_workers and self.client_factory is None:
            raise ValueError("dispatch_workers requires client_factory")
        if self.dispatch_workers and self.team_lead_client_factory is None:
            raise ValueError("dispatch_workers requires team_lead_client_factory")
        if self.dispatch_workers and self.project_id is None:
            raise ValueError("dispatch_workers requires project_id")
        if self.async_worker_dispatch and not self.dispatch_workers:
            raise ValueError("async_worker_dispatch requires dispatch_workers")
        if self.background_async_worker_dispatch and not self.async_worker_dispatch:
            raise ValueError("background_async_worker_dispatch requires async_worker_dispatch")
        return self


def build_main_tick_state(config: Config, options: MainTickOptions) -> dict[str, Any]:
    options.validate()
    return {
        "config": config,
        "project_id": options.project_id,
        "actor": options.actor,
        "dispatch_workers": options.dispatch_workers,
        "client_factory": options.client_factory,
        "team_lead_client_factory": options.team_lead_client_factory,
        "architecture_client_factory": options.architecture_client_factory,
        "engineering_lead_client_factory": options.engineering_lead_client_factory,
        "sprint_planner_client_factory": options.sprint_planner_client_factory,
        "max_workers": options.max_workers,
        "max_tool_rounds": options.max_tool_rounds,
        "enforce_tool_loop": options.enforce_tool_loop,
        "isolate_worktrees": options.isolate_worktrees,
        "async_worker_dispatch": options.async_worker_dispatch,
        "background_async_worker_dispatch": options.background_async_worker_dispatch,
        "automatic_team_recovery": options.automatic_team_recovery,
        "execute_metadata": options.execute_metadata or {"mode": "main_tick_server"},
    }


def main_tick_result_from_graph_result(graph_result: GraphRunResult, *, project_id: str | None) -> MainTickResult:
    return MainTickResult(
        project_id=project_id,
        actions=action_results_from_graph_state(graph_result.state),
        dispatch_result=graph_result.state.get("dispatch_result"),
    )


def action_results_from_graph_state(state: dict[str, Any]) -> list[MainTickActionResult]:
    actions = state.get("actions", [])
    if not isinstance(actions, list):
        raise ValueError("main graph state actions must be a list")
    return [
        MainTickActionResult(
            action_type=action["action_type"],
            target_type=action["target_type"],
            target_id=action["target_id"],
            status=action["status"],
            summary=action["summary"],
            metadata=action.get("metadata", {}),
        )
        for action in actions
    ]
