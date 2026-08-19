from __future__ import annotations

from typing import Any

from asec.graph import GraphState
from asec.graph.main.results import MainTickActionResult
from asec.runtime.config import Config


def state_config(state: GraphState) -> Config:
    config = state.get("config")
    if not isinstance(config, Config):
        raise ValueError("PM interview graph node requires Config in state['config']")
    return config


def state_project_id(state: GraphState) -> str:
    project_id = state.get("project_id")
    if not isinstance(project_id, str) or not project_id.strip():
        raise ValueError("PM interview graph node requires state['project_id']")
    return project_id


def state_actor(state: GraphState) -> str:
    actor = state.get("actor", "pm")
    if not isinstance(actor, str) or not actor.strip():
        raise ValueError("state['actor'] must be a non-empty string")
    return actor


def append_pm_action(state: GraphState, action: MainTickActionResult) -> None:
    actions = state.setdefault("pm_interview_actions", [])
    if not isinstance(actions, list):
        raise ValueError("state['pm_interview_actions'] must be a list when provided")
    actions.append(_action_dict(action))


def pm_actions(state: GraphState) -> list[dict[str, Any]]:
    actions = state.get("pm_interview_actions", [])
    if not isinstance(actions, list):
        raise ValueError("state['pm_interview_actions'] must be a list when provided")
    return actions


def _action_dict(action: MainTickActionResult) -> dict[str, Any]:
    return {
        "action_type": action.action_type,
        "target_type": action.target_type,
        "target_id": action.target_id,
        "status": action.status,
        "summary": action.summary,
        "metadata": action.metadata,
    }
