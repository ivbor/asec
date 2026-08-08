from __future__ import annotations

from typing import Any

from asec.runtime.config import Config
from asec.graph import GraphState
from asec.model_clients.base import ModelClient


def state_config(state: GraphState) -> Config:
    config = state.get("config")
    if not isinstance(config, Config):
        raise ValueError("worker-team graph node requires Config in state['config']")
    return config


def state_task_id(state: GraphState) -> str:
    task_id = state.get("task_id")
    if not isinstance(task_id, str) or not task_id.strip():
        raise ValueError("worker-team graph node requires state['task_id']")
    return task_id


def state_actor(state: GraphState) -> str:
    actor = state.get("actor", "orchestrator")
    if not isinstance(actor, str) or not actor.strip():
        raise ValueError("state['actor'] must be a non-empty string")
    return actor


def state_client(state: GraphState, key: str) -> ModelClient:
    client = state.get(key)
    if client is None or not hasattr(client, "complete"):
        raise ValueError(f"worker-team graph node requires state['{key}']")
    return client


def state_plan(state: GraphState) -> str | dict[str, Any] | list[Any] | None:
    plan = state.get("plan")
    if plan is None or isinstance(plan, (str, dict, list)):
        return plan
    raise ValueError("state['plan'] must be a string, dict, list, or None")


def state_bool(state: GraphState, key: str, default: bool) -> bool:
    return bool(state.get(key, default))


def state_int(state: GraphState, key: str, default: int) -> int:
    value = int(state.get(key, default))
    if value < 1:
        raise ValueError(f"state['{key}'] must be at least 1")
    return value
