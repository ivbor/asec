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
    max_workers: int = 1
    max_tool_rounds: int = 3
    isolate_worktrees: bool = True

    def validate(self) -> "MainTickOptions":
        if self.dispatch_workers and self.client_factory is None:
            raise ValueError("dispatch_workers requires client_factory")
        if self.dispatch_workers and self.team_lead_client_factory is None:
            raise ValueError("dispatch_workers requires team_lead_client_factory")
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
        "max_workers": options.max_workers,
        "max_tool_rounds": options.max_tool_rounds,
        "isolate_worktrees": options.isolate_worktrees,
        "execute_metadata": {"mode": "main_tick_server"},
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
