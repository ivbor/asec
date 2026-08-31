from __future__ import annotations

import json
from typing import Any

from asec.control.projects import create_project, list_projects
from asec.control.tasks import create_task, replace_task_owned_paths
from asec.control_plane.tasks import transition_task_status
from asec.planning.requirements import (
    approve_requirements,
    check_completeness,
    get_requirements,
    reject_requirements,
    summarize_requirements,
    update_requirements,
)
from asec.planning.requirements_history import list_requirements_history
from asec.runtime.app import AppContext
from asec.storage.db import transaction

from . import parsing
from .requests import ProjectCreateRequest, RequirementsUpdateRequest, TaskCreateRequest
from .types import ApiResponse


def projects(app: AppContext) -> ApiResponse:
    with app.connect() as conn:
        rows = list_projects(conn)
    return ApiResponse(200, {"projects": [_row_dict(row) for row in rows]})


def init_storage(app: AppContext) -> ApiResponse:
    app.init_storage()
    return ApiResponse(200, {"state_dir": str(app.config.state_dir), "initialized": True})


def create_project_route(app: AppContext, body: dict[str, Any]) -> ApiResponse:
    request = ProjectCreateRequest.from_body(body)
    with app.connect() as conn, transaction(conn):
        project_id = create_project(conn, app.config, request.project, actor=request.actor)
    return ApiResponse(201, {"project_id": project_id})


def create_task_route(app: AppContext, body: dict[str, Any]) -> ApiResponse:
    request = TaskCreateRequest.from_body(body)
    with app.connect() as conn, transaction(conn):
        task_id = create_task(conn, app.config, request.task, actor=request.actor)
    return ApiResponse(201, {"task_id": task_id})


def task_action(app: AppContext, task_id: str, action: str, body: dict[str, Any]) -> ApiResponse:
    actor = parsing.body_string(body, "actor") or "operator"
    with app.connect() as conn, transaction(conn):
        if action == "transition":
            return ApiResponse(
                200,
                transition_task_status(
                    conn,
                    app.config,
                    task_id=task_id,
                    status=parsing.required_body_string(body, "status"),
                    actor=actor,
                ),
            )
        owned_paths = parsing.body_list_required(body, "owned_paths")
        replace_task_owned_paths(
            conn,
            app.config,
            task_id=task_id,
            owned_paths=owned_paths,
            actor=actor,
        )
    return ApiResponse(200, {"task_id": task_id, "owned_paths": owned_paths})


def requirements(app: AppContext, project_id: str) -> ApiResponse:
    with app.connect() as conn:
        return ApiResponse(200, _requirements_payload(get_requirements(conn, project_id)))


def requirements_check(app: AppContext, project_id: str) -> ApiResponse:
    with app.connect() as conn:
        return ApiResponse(200, check_completeness(conn, project_id))


def requirements_history(app: AppContext, project_id: str) -> ApiResponse:
    with app.connect() as conn:
        rows = list_requirements_history(conn, project_id)
    return ApiResponse(200, {"history": [_history_row_dict(row) for row in rows]})


def update_requirements_route(app: AppContext, project_id: str, body: dict[str, Any]) -> ApiResponse:
    request = RequirementsUpdateRequest.from_body(project_id, body)
    with app.connect() as conn, transaction(conn):
        update_requirements(conn, app.config, request.update, actor=request.actor)
        return ApiResponse(200, _requirements_payload(get_requirements(conn, project_id)))


def decide_requirements(app: AppContext, project_id: str, decision: str, body: dict[str, Any]) -> ApiResponse:
    actor = parsing.body_string(body, "actor") or "operator"
    with app.connect() as conn, transaction(conn):
        if decision == "approve":
            approve_requirements(conn, app.config, project_id, actor=actor)
        else:
            reject_requirements(conn, app.config, project_id, actor=actor)
        return ApiResponse(200, _requirements_payload(get_requirements(conn, project_id)))


def summarize_requirements_route(app: AppContext, project_id: str, body: dict[str, Any]) -> ApiResponse:
    with app.connect() as conn, transaction(conn):
        summary = summarize_requirements(
            conn,
            app.config,
            project_id,
            actor=parsing.body_string(body, "actor") or "operator",
        )
    return ApiResponse(200, {"project_id": project_id, "summary": summary})


def _requirements_payload(row: Any) -> dict[str, Any]:
    payload = {key: row[key] for key in row.keys()}
    for key in [
        "target_users", "core_workflows", "data_model_expectations", "integrations",
        "confirmed_requirements", "assumptions", "open_questions", "acceptance_criteria",
        "non_functional_requirements", "out_of_scope",
    ]:
        payload[key] = json.loads(payload[key] or "[]")
    return payload


def _history_row_dict(row: Any) -> dict[str, Any]:
    payload = {key: row[key] for key in row.keys()}
    for key in ["changed_fields", "before_values", "after_values"]:
        payload[key] = json.loads(payload[key] or "{}")
    return payload


def _row_dict(row: Any) -> dict[str, Any]:
    return {key: row[key] for key in row.keys()}
