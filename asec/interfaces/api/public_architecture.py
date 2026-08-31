from __future__ import annotations

import json
from typing import Any

from asec.planning.architecture import (
    approve_architecture_package,
    create_architecture_decision,
    create_architecture_package,
    get_architecture_decision,
    get_architecture_package,
    get_latest_architecture_package,
    list_architecture_decisions,
    list_architecture_packages,
    request_architecture_revision,
    update_architecture_decision_status,
)
from asec.planning.architecture_approval_flow import approve_architecture_for_sprint_planning
from asec.planning.architecture_reviews import create_architecture_review, list_architecture_reviews
from asec.planning.architecture_versions import create_architecture_package_revision, get_architecture_package_revision, list_architecture_package_revisions
from asec.planning.team_boundaries import create_team_boundary, list_team_boundaries
from asec.runtime.app import AppContext
from asec.storage.db import transaction

from . import parsing
from .errors import NotFound
from .requests import (
    ArchitectureDecisionRequest,
    ArchitecturePackageRequest,
    ArchitectureRevisionRequest,
    architecture_record_request,
)
from .types import ApiResponse


def architecture_packages(app: AppContext, query: dict[str, list[str]]) -> ApiResponse:
    with app.connect() as conn:
        rows = list_architecture_packages(conn, parsing.query_one(query, "project_id"))
    return ApiResponse(200, {"packages": [_architecture_package_payload(row) for row in rows]})


def latest_architecture_package(app: AppContext, query: dict[str, list[str]]) -> ApiResponse:
    project_id = parsing.required_query_string(query, "project_id")
    with app.connect() as conn:
        row = get_latest_architecture_package(conn, project_id)
    if row is None:
        raise NotFound("architecture package not found")
    return ApiResponse(200, _architecture_package_payload(row))


def architecture_package(app: AppContext, package_id: str) -> ApiResponse:
    with app.connect() as conn:
        return ApiResponse(200, _architecture_package_payload(get_architecture_package(conn, package_id)))


def create_architecture_package_route(app: AppContext, body: dict[str, Any]) -> ApiResponse:
    request = ArchitecturePackageRequest.from_body(body)
    with app.connect() as conn, transaction(conn):
        package_id = create_architecture_package(conn, app.config, request.package, actor=request.actor)
        return ApiResponse(201, {"package_id": package_id})


def architecture_package_action(app: AppContext, package_id: str, action: str, body: dict[str, Any]) -> ApiResponse:
    actor = parsing.body_string(body, "actor") or "operator"
    reason = parsing.body_string(body, "reason")
    with app.connect() as conn, transaction(conn):
        if action == "approve":
            changed = approve_architecture_package(conn, app.config, package_id, actor=actor, reason=reason)
        else:
            changed = request_architecture_revision(conn, app.config, package_id, actor=actor, reason=reason)
        return ApiResponse(200, {"package_id": package_id, "changed": changed, "action": action})


def architecture_decisions(app: AppContext, query: dict[str, list[str]]) -> ApiResponse:
    with app.connect() as conn:
        rows = list_architecture_decisions(conn, parsing.query_one(query, "project_id"))
    return ApiResponse(200, {"decisions": [_architecture_decision_payload(row) for row in rows]})


def architecture_decision(app: AppContext, decision_id: str) -> ApiResponse:
    with app.connect() as conn:
        return ApiResponse(200, _architecture_decision_payload(get_architecture_decision(conn, decision_id)))


def create_architecture_decision_route(app: AppContext, body: dict[str, Any]) -> ApiResponse:
    request = ArchitectureDecisionRequest.from_body(body)
    with app.connect() as conn, transaction(conn):
        decision_id = create_architecture_decision(conn, app.config, request.decision, actor=request.actor)
    return ApiResponse(201, {"decision_id": decision_id})


def update_architecture_decision_status_route(app: AppContext, decision_id: str, body: dict[str, Any]) -> ApiResponse:
    status = parsing.required_body_string(body, "status")
    with app.connect() as conn, transaction(conn):
        changed = update_architecture_decision_status(
            conn,
            app.config,
            decision_id,
            status,
            actor=parsing.body_string(body, "actor") or "operator",
        )
    return ApiResponse(200, {"decision_id": decision_id, "status": status, "changed": changed})


def architecture_package_records(app: AppContext, package_id: str, record_type: str) -> ApiResponse:
    with app.connect() as conn:
        if record_type == "reviews":
            rows = list_architecture_reviews(conn, package_id)
            return ApiResponse(200, {"reviews": [_architecture_review_payload(row) for row in rows]})
        rows = list_team_boundaries(conn, package_id)
        return ApiResponse(200, {"boundaries": [_team_boundary_payload(row) for row in rows]})


def create_architecture_package_record(app: AppContext, package_id: str, record_type: str, body: dict[str, Any]) -> ApiResponse:
    request = architecture_record_request(package_id, record_type, body)
    with app.connect() as conn, transaction(conn):
        if record_type == "reviews":
            record_id = create_architecture_review(conn, app.config, request.record, actor=request.actor)
            return ApiResponse(201, {"review_id": record_id})
        record_id = create_team_boundary(conn, app.config, request.record, actor=request.actor)
        return ApiResponse(201, {"boundary_id": record_id})


def architecture_revisions(app: AppContext, query: dict[str, list[str]]) -> ApiResponse:
    with app.connect() as conn:
        rows = list_architecture_package_revisions(
            conn,
            project_id=parsing.query_one(query, "project_id"),
            architecture_package_id=parsing.query_one(query, "package_id"),
        )
    return ApiResponse(200, {"revisions": [_row_dict(row) for row in rows]})


def architecture_revision(app: AppContext, revision_id: str) -> ApiResponse:
    with app.connect() as conn:
        return ApiResponse(200, _row_dict(get_architecture_package_revision(conn, revision_id)))


def create_architecture_revision_route(app: AppContext, body: dict[str, Any]) -> ApiResponse:
    request = ArchitectureRevisionRequest.from_body(body)
    with app.connect() as conn, transaction(conn):
        revision_id = create_architecture_package_revision(
            conn,
            app.config,
            request.revision,
            actor=request.actor,
        )
    return ApiResponse(201, {"revision_id": revision_id})


def approve_architecture_for_sprint(app: AppContext, package_id: str, body: dict[str, Any]) -> ApiResponse:
    with app.connect() as conn, transaction(conn):
        result = approve_architecture_for_sprint_planning(
            conn,
            app.config,
            package_id,
            actor=parsing.body_string(body, "actor") or "operator",
            reason=parsing.body_string(body, "reason"),
        )
    return ApiResponse(200, result.to_dict())


def _architecture_package_payload(row: Any) -> dict[str, Any]:
    if row is None:
        raise NotFound("architecture package not found")
    payload = {key: row[key] for key in row.keys()}
    for key in [
        "api_boundaries", "deployment_assumptions", "security_assumptions",
        "observability_assumptions", "integration_list",
    ]:
        payload[key] = json.loads(payload[key] or "[]")
    return payload


def _architecture_decision_payload(row: Any) -> dict[str, Any]:
    if row is None:
        raise NotFound("architecture decision not found")
    payload = {key: row[key] for key in row.keys()}
    payload["alternatives_considered"] = json.loads(payload["alternatives_considered"] or "[]")
    return payload


def _architecture_review_payload(row: Any) -> dict[str, Any]:
    payload = {key: row[key] for key in row.keys()}
    for key in ["findings", "required_changes", "risks"]:
        payload[key] = json.loads(payload[key] or "[]")
    return payload


def _team_boundary_payload(row: Any) -> dict[str, Any]:
    payload = {key: row[key] for key in row.keys()}
    for key in ["responsibilities", "owned_paths", "interfaces", "dependencies", "risks"]:
        payload[key] = json.loads(payload[key] or "[]")
    return payload


def _row_dict(row: Any) -> dict[str, Any]:
    if row is None:
        raise NotFound("record not found")
    return {key: row[key] for key in row.keys()}
