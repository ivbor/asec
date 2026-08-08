from __future__ import annotations

from typing import Any

from asec.runtime.config import Config
from asec.graph import GraphState, NodeResult
from asec.graph.main.results import MainTickActionResult


def node_result(action_name: str, actions: list[MainTickActionResult]) -> NodeResult:
    return NodeResult(
        status=_node_status(actions),
        summary=f"{action_name} produced {len(actions)} action(s)",
        output={"actions": [_action_dict(action) for action in actions]},
        metadata={
            "action_count": len(actions),
            "actions": [_action_summary(action) for action in actions],
        },
    )


def state_config(state: GraphState) -> Config:
    config = state.get("config")
    if not isinstance(config, Config):
        raise ValueError("main graph node requires Config in state['config']")
    return config


def state_project_id(state: GraphState) -> str | None:
    project_id = state.get("project_id")
    if project_id is not None and not isinstance(project_id, str):
        raise ValueError("state['project_id'] must be a string when provided")
    return project_id


def state_actor(state: GraphState) -> str:
    actor = state.get("actor", "orchestrator")
    if not isinstance(actor, str) or not actor.strip():
        raise ValueError("state['actor'] must be a non-empty string")
    return actor


def collect_actions(state: GraphState) -> list[dict[str, Any]]:
    actions = state.setdefault("actions", [])
    if not isinstance(actions, list):
        raise ValueError("state['actions'] must be a list when provided")
    return actions


def append_actions(state: GraphState, actions: list[MainTickActionResult]) -> None:
    collect_actions(state).extend(_action_dict(action) for action in actions)


def _node_status(actions: list[MainTickActionResult]) -> str:
    if any(action.status == "failed" for action in actions):
        return "failed"
    if any(action.status == "blocked" for action in actions):
        return "blocked"
    if any(action.status == "skipped" for action in actions):
        return "partial"
    return "succeeded"


def _action_dict(action: MainTickActionResult) -> dict[str, Any]:
    return {
        "action_type": action.action_type,
        "target_type": action.target_type,
        "target_id": action.target_id,
        "status": action.status,
        "summary": action.summary,
        "metadata": action.metadata,
    }


def _action_summary(action: MainTickActionResult) -> dict[str, str]:
    return {
        "action_type": action.action_type,
        "target_type": action.target_type,
        "target_id": action.target_id,
        "status": action.status,
    }
