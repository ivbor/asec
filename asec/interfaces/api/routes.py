from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any
from urllib.parse import parse_qs, urlparse

from asec.control_plane.unblock import (
    abandon_async_dispatch,
    apply_safe_worker_review,
    apply_worker_team_review,
    recover_async_dispatch,
    retry_async_dispatch,
)
from asec.control_plane.inspection import get_task_inspection, get_worker_team_inspection
from asec.control_plane.evidence import get_artifact_inspection, get_evidence_views, get_trace_inspection
from asec.control_plane.work_queue import get_work_queue
from asec.control.models import ProjectCreate
from asec.control.projects import create_project, list_projects
from asec.graph.main.status import get_main_tick_status
from asec.graph.view import GRAPH_BUILDERS, get_graph_view
from asec.benchmarking import get_project_benchmark_snapshot
from asec.runtime.app import AppContext, tick
from asec.runtime.constants import TASK_STATUSES, WORKER_RUN_STATUSES, WORKER_TEAM_STATUSES
from asec.planning.models import (
    ArchitectureDecisionCreate,
    ArchitecturePackageCreate,
    ArchitectureReviewCreate,
    ArchitecturePackageRevisionCreate,
    RequirementsUpdate,
    TeamBoundaryCreate,
)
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
from asec.planning.architecture_reviews import create_architecture_review, list_architecture_reviews
from asec.planning.architecture_approval_flow import approve_architecture_for_sprint_planning
from asec.planning.architecture_versions import (
    create_architecture_package_revision,
    get_architecture_package_revision,
    list_architecture_package_revisions,
)
from asec.planning.team_boundaries import create_team_boundary, list_team_boundaries
from asec.planning.requirements import (
    approve_requirements,
    check_completeness,
    get_requirements,
    reject_requirements,
    update_requirements,
)
from asec.planning.requirements_history import list_requirements_history
from asec.storage.db import transaction


@dataclass(frozen=True)
class ApiRequest:
    method: str
    target: str
    body: bytes = b""


@dataclass(frozen=True)
class ApiResponse:
    status: int
    body: dict[str, Any]

    def to_json_bytes(self) -> bytes:
        return json.dumps(self.body, indent=2, sort_keys=True).encode("utf-8")


def handle_api_request(app: AppContext, request: ApiRequest) -> ApiResponse:
    parsed = urlparse(request.target)
    path_parts = [part for part in parsed.path.split("/") if part]
    query = parse_qs(parsed.query)
    method = request.method.upper()
    try:
        return _dispatch(app, method, path_parts, query, _json_body(request.body))
    except ValueError as exc:
        return _error(400, str(exc))
    except Exception:
        # Keep service failures from tearing down the HTTP adapter or exposing
        # implementation details to a local UI/client.
        return _error(500, "internal server error", code="internal_error")


def _dispatch(
    app: AppContext,
    method: str,
    path_parts: list[str],
    query: dict[str, list[str]],
    body: dict[str, Any],
) -> ApiResponse:
    if method == "GET" and path_parts == ["health"]:
        return ApiResponse(200, {"status": "ok"})
    if method == "GET" and path_parts == ["control-plane", "status"]:
        return _status(app, query)
    if method == "GET" and path_parts == ["control-plane", "queue"]:
        return _queue(app, query)
    if method == "GET" and path_parts == ["control-plane", "evidence"]:
        return _evidence(app, query)
    if method == "GET" and path_parts == ["control-plane", "graph"]:
        return _graph(app, query)
    if method == "GET" and path_parts == ["control-plane", "benchmarks"]:
        return _benchmarks(app, query)
    if method == "GET" and path_parts == ["control-plane", "projects"]:
        return _projects(app)
    if method == "GET" and path_parts == ["control-plane", "architecture", "packages"]:
        return _architecture_packages(app, query)
    if method == "GET" and path_parts == ["control-plane", "architecture", "packages", "latest"]:
        return _latest_architecture_package(app, query)
    if method == "GET" and len(path_parts) == 4 and path_parts[:3] == ["control-plane", "architecture", "packages"]:
        return _architecture_package(app, path_parts[3])
    if method == "GET" and path_parts == ["control-plane", "architecture", "decisions"]:
        return _architecture_decisions(app, query)
    if method == "GET" and len(path_parts) == 4 and path_parts[:3] == ["control-plane", "architecture", "decisions"]:
        return _architecture_decision(app, path_parts[3])
    if method == "GET" and len(path_parts) == 5 and path_parts[:3] == ["control-plane", "architecture", "packages"] and path_parts[4] in {"reviews", "boundaries"}:
        return _architecture_package_records(app, path_parts[3], path_parts[4])
    if method == "GET" and path_parts == ["control-plane", "architecture", "revisions"]:
        return _architecture_revisions(app, query)
    if method == "GET" and len(path_parts) == 4 and path_parts[:3] == ["control-plane", "architecture", "revisions"]:
        return _architecture_revision(app, path_parts[3])
    if method == "GET" and len(path_parts) == 4 and path_parts[:2] == ["control-plane", "projects"] and path_parts[3] == "requirements":
        return _requirements(app, path_parts[2])
    if method == "GET" and len(path_parts) == 5 and path_parts[:2] == ["control-plane", "projects"] and path_parts[3:5] == ["requirements", "check"]:
        return _requirements_check(app, path_parts[2])
    if method == "GET" and len(path_parts) == 5 and path_parts[:2] == ["control-plane", "projects"] and path_parts[3:5] == ["requirements", "history"]:
        return _requirements_history(app, path_parts[2])
    if method == "GET" and len(path_parts) == 3 and path_parts[:2] == ["control-plane", "artifacts"]:
        return _artifact_inspection(app, path_parts[2], query)
    if method == "GET" and len(path_parts) == 3 and path_parts[:2] == ["control-plane", "traces"]:
        return _trace_inspection(app, path_parts[2], query)
    if method == "GET" and len(path_parts) == 3 and path_parts[:2] == ["control-plane", "tasks"]:
        return _task_inspection(app, path_parts[2], query)
    if method == "GET" and len(path_parts) == 4 and path_parts[:2] == ["control-plane", "worker-teams"]:
        return _worker_team_inspection(app, path_parts[2], query)
    if method == "POST" and path_parts == ["control-plane", "tick"]:
        return _tick(app, body)
    if method == "POST" and path_parts == ["control-plane", "projects"]:
        return _create_project(app, body)
    if method == "POST" and path_parts == ["control-plane", "architecture", "packages"]:
        return _create_architecture_package(app, body)
    if method == "POST" and len(path_parts) == 5 and path_parts[:3] == ["control-plane", "architecture", "packages"] and path_parts[4] in {"approve", "request-revision"}:
        return _architecture_package_action(app, path_parts[3], path_parts[4], body)
    if method == "POST" and len(path_parts) == 4 and path_parts[:2] == ["control-plane", "projects"] and path_parts[3] == "requirements":
        return _update_requirements(app, path_parts[2], body)
    if method == "POST" and len(path_parts) == 5 and path_parts[:2] == ["control-plane", "projects"] and path_parts[3:5] in (["requirements", "approve"], ["requirements", "reject"]):
        return _decide_requirements(app, path_parts[2], path_parts[4], body)
    if method == "POST" and path_parts == ["control-plane", "architecture", "decisions"]:
        return _create_architecture_decision(app, body)
    if method == "POST" and len(path_parts) == 5 and path_parts[:3] == ["control-plane", "architecture", "decisions"] and path_parts[4] == "status":
        return _update_architecture_decision_status(app, path_parts[3], body)
    if method == "POST" and len(path_parts) == 5 and path_parts[:3] == ["control-plane", "architecture", "packages"] and path_parts[4] in {"reviews", "boundaries"}:
        return _create_architecture_package_record(app, path_parts[3], path_parts[4], body)
    if method == "POST" and path_parts == ["control-plane", "architecture", "revisions"]:
        return _create_architecture_revision(app, body)
    if method == "POST" and len(path_parts) == 5 and path_parts[:3] == ["control-plane", "architecture", "packages"] and path_parts[4] == "approve-for-sprint":
        return _approve_architecture_for_sprint(app, path_parts[3], body)
    if method == "POST" and len(path_parts) == 5 and path_parts[:3] == ["control-plane", "unblock", "async-jobs"]:
        return _async_job_unblock(app, path_parts[3], path_parts[4], body)
    if method == "POST" and len(path_parts) == 5 and path_parts[:3] == ["control-plane", "unblock", "worker-runs"]:
        return _worker_run_unblock(app, path_parts[3], path_parts[4], body)
    if method == "POST" and len(path_parts) == 5 and path_parts[:3] == ["control-plane", "unblock", "worker-teams"]:
        return _worker_team_unblock(app, path_parts[3], path_parts[4], body)
    return _error(404, "route not found")


def _queue(app: AppContext, query: dict[str, list[str]]) -> ApiResponse:
    project_id = _query_one(query, "project_id")
    limit = _limit(query)
    offset = _offset(query)
    task_status = _status_filter(query, "task_status", TASK_STATUSES)
    worker_run_status = _status_filter(query, "worker_run_status", WORKER_RUN_STATUSES)
    worker_team_status = _status_filter(query, "worker_team_status", WORKER_TEAM_STATUSES)
    async_job_status = _status_filter(query, "async_job_status", {"queued", "running", "completed", "failed", "abandoned"})
    with app.connect() as conn:
        queue = get_work_queue(
            conn,
            project_id=project_id,
            limit=limit,
            offset=offset,
            task_status=task_status,
            worker_run_status=worker_run_status,
            worker_team_status=worker_team_status,
            async_job_status=async_job_status,
        )
    return ApiResponse(200, queue)


def _status(app: AppContext, query: dict[str, list[str]]) -> ApiResponse:
    project_id = _query_one(query, "project_id")
    with app.connect() as conn:
        status = get_main_tick_status(conn, app.config, project_id=project_id).to_dict()
    return ApiResponse(200, {"status": status})


def _evidence(app: AppContext, query: dict[str, list[str]]) -> ApiResponse:
    project_id = _query_one(query, "project_id")
    limit = _limit(query)
    offset = _offset(query)
    with app.connect() as conn:
        return ApiResponse(
            200,
            get_evidence_views(
                conn,
                app.config,
                project_id=project_id,
                limit=limit,
                offset=offset,
            ),
        )


def _graph(app: AppContext, query: dict[str, list[str]]) -> ApiResponse:
    project_id = _query_one(query, "project_id")
    graph_name = _query_one(query, "graph") or "main"
    worker_team_id = _query_one(query, "worker_team_id")
    if graph_name not in GRAPH_BUILDERS:
        raise ValueError(f"unknown graph: {graph_name}")
    with app.connect() as conn:
        return ApiResponse(
            200,
            get_graph_view(
                conn,
                graph_name=graph_name,
                project_id=project_id,
                worker_team_id=worker_team_id,
            ),
        )


def _benchmarks(app: AppContext, query: dict[str, list[str]]) -> ApiResponse:
    project_id = _query_one(query, "project_id")
    with app.connect() as conn:
        return ApiResponse(200, get_project_benchmark_snapshot(conn, app.config, project_id=project_id))


def _projects(app: AppContext) -> ApiResponse:
    with app.connect() as conn:
        rows = list_projects(conn)
    return ApiResponse(200, {"projects": [_row_dict(row) for row in rows]})


def _create_project(app: AppContext, body: dict[str, Any]) -> ApiResponse:
    project = ProjectCreate(
        name=_required_body_string(body, "name"),
        description=_required_body_string(body, "description"),
        repo_path=_body_string(body, "repo_path") or ".",
        owner=_body_string(body, "owner") or "operator",
        project_kind=_body_string(body, "project_kind") or "implementation",
    )
    with app.connect() as conn, transaction(conn):
        project_id = create_project(conn, app.config, project, actor=_body_string(body, "actor") or "operator")
    return ApiResponse(201, {"project_id": project_id})


def _architecture_packages(app: AppContext, query: dict[str, list[str]]) -> ApiResponse:
    project_id = _query_one(query, "project_id")
    with app.connect() as conn:
        rows = list_architecture_packages(conn, project_id)
    return ApiResponse(200, {"packages": [_architecture_package_payload(row) for row in rows]})


def _latest_architecture_package(app: AppContext, query: dict[str, list[str]]) -> ApiResponse:
    project_id = _required_query_string(query, "project_id")
    with app.connect() as conn:
        row = get_latest_architecture_package(conn, project_id)
    if row is None:
        return _error(404, "architecture package not found")
    return ApiResponse(200, _architecture_package_payload(row))


def _architecture_package(app: AppContext, package_id: str) -> ApiResponse:
    with app.connect() as conn:
        return ApiResponse(200, _architecture_package_payload(get_architecture_package(conn, package_id)))


def _create_architecture_package(app: AppContext, body: dict[str, Any]) -> ApiResponse:
    package = ArchitecturePackageCreate(
        project_id=_required_body_string(body, "project_id"),
        summary=_required_body_string(body, "summary"),
        stack_direction=_required_body_string(body, "stack_direction"),
        data_model_direction=_required_body_string(body, "data_model_direction"),
        api_boundaries=_body_list(body, "api_boundaries"),
        testing_strategy=_required_body_string(body, "testing_strategy"),
        security_assumptions=_body_list(body, "security_assumptions"),
        requirements_history_id=_body_string(body, "requirements_history_id"),
        deployment_assumptions=_body_list(body, "deployment_assumptions"),
        observability_assumptions=_body_list(body, "observability_assumptions"),
        integration_list=_body_list(body, "integration_list"),
    )
    with app.connect() as conn, transaction(conn):
        package_id = create_architecture_package(conn, app.config, package, actor=_body_string(body, "actor") or "operator")
        return ApiResponse(201, {"package_id": package_id})


def _architecture_package_action(app: AppContext, package_id: str, action: str, body: dict[str, Any]) -> ApiResponse:
    actor = _body_string(body, "actor") or "operator"
    reason = _body_string(body, "reason")
    with app.connect() as conn, transaction(conn):
        if action == "approve":
            changed = approve_architecture_package(conn, app.config, package_id, actor=actor, reason=reason)
        else:
            changed = request_architecture_revision(conn, app.config, package_id, actor=actor, reason=reason)
        return ApiResponse(200, {"package_id": package_id, "changed": changed, "action": action})


def _architecture_package_payload(row: Any) -> dict[str, Any]:
    payload = {key: row[key] for key in row.keys()}
    for key in [
        "api_boundaries", "deployment_assumptions", "security_assumptions",
        "observability_assumptions", "integration_list",
    ]:
        payload[key] = json.loads(payload[key] or "[]")
    return payload


def _architecture_decisions(app: AppContext, query: dict[str, list[str]]) -> ApiResponse:
    with app.connect() as conn:
        rows = list_architecture_decisions(conn, _query_one(query, "project_id"))
    return ApiResponse(200, {"decisions": [_architecture_decision_payload(row) for row in rows]})


def _architecture_decision(app: AppContext, decision_id: str) -> ApiResponse:
    with app.connect() as conn:
        return ApiResponse(200, _architecture_decision_payload(get_architecture_decision(conn, decision_id)))


def _create_architecture_decision(app: AppContext, body: dict[str, Any]) -> ApiResponse:
    decision = ArchitectureDecisionCreate(
        project_id=_required_body_string(body, "project_id"),
        title=_required_body_string(body, "title"),
        context=_required_body_string(body, "context"),
        decision=_required_body_string(body, "decision"),
        consequences=_required_body_string(body, "consequences"),
        alternatives_considered=_body_list(body, "alternatives_considered"),
        owner=_body_string(body, "owner") or "architect",
        status=_body_string(body, "status") or "proposed",
        supersedes=_body_string(body, "supersedes"),
    )
    with app.connect() as conn, transaction(conn):
        decision_id = create_architecture_decision(conn, app.config, decision, actor=_body_string(body, "actor") or "operator")
    return ApiResponse(201, {"decision_id": decision_id})


def _update_architecture_decision_status(app: AppContext, decision_id: str, body: dict[str, Any]) -> ApiResponse:
    status = _required_body_string(body, "status")
    with app.connect() as conn, transaction(conn):
        changed = update_architecture_decision_status(
            conn,
            app.config,
            decision_id,
            status,
            actor=_body_string(body, "actor") or "operator",
        )
    return ApiResponse(200, {"decision_id": decision_id, "status": status, "changed": changed})


def _architecture_package_records(app: AppContext, package_id: str, record_type: str) -> ApiResponse:
    with app.connect() as conn:
        if record_type == "reviews":
            rows = list_architecture_reviews(conn, package_id)
            return ApiResponse(200, {"reviews": [_architecture_review_payload(row) for row in rows]})
        rows = list_team_boundaries(conn, package_id)
        return ApiResponse(200, {"boundaries": [_team_boundary_payload(row) for row in rows]})


def _create_architecture_package_record(app: AppContext, package_id: str, record_type: str, body: dict[str, Any]) -> ApiResponse:
    with app.connect() as conn, transaction(conn):
        if record_type == "reviews":
            record_id = create_architecture_review(
                conn,
                app.config,
                ArchitectureReviewCreate(
                    architecture_package_id=package_id,
                    reviewer_role=_required_body_string(body, "reviewer_role"),
                    verdict=_required_body_string(body, "verdict"),
                    findings=_body_list(body, "findings"),
                    required_changes=_body_list(body, "required_changes"),
                    risks=_body_list(body, "risks"),
                ),
                actor=_body_string(body, "actor") or "operator",
            )
            return ApiResponse(201, {"review_id": record_id})
        record_id = create_team_boundary(
            conn,
            app.config,
            TeamBoundaryCreate(
                architecture_package_id=package_id,
                name=_required_body_string(body, "name"),
                responsibilities=_body_list(body, "responsibilities"),
                owned_paths=_body_list(body, "owned_paths"),
                interfaces=_body_list(body, "interfaces"),
                dependencies=_body_list(body, "dependencies"),
                risks=_body_list(body, "risks"),
            ),
            actor=_body_string(body, "actor") or "operator",
        )
        return ApiResponse(201, {"boundary_id": record_id})


def _architecture_decision_payload(row: Any) -> dict[str, Any]:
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


def _architecture_revisions(app: AppContext, query: dict[str, list[str]]) -> ApiResponse:
    with app.connect() as conn:
        rows = list_architecture_package_revisions(
            conn,
            project_id=_query_one(query, "project_id"),
            architecture_package_id=_query_one(query, "package_id"),
        )
    return ApiResponse(200, {"revisions": [_row_dict(row) for row in rows]})


def _architecture_revision(app: AppContext, revision_id: str) -> ApiResponse:
    with app.connect() as conn:
        return ApiResponse(200, _row_dict(get_architecture_package_revision(conn, revision_id)))


def _create_architecture_revision(app: AppContext, body: dict[str, Any]) -> ApiResponse:
    revision = ArchitecturePackageRevisionCreate(
        architecture_package_id=_required_body_string(body, "architecture_package_id"),
        supersedes_package_id=_body_string(body, "supersedes_package_id"),
        requirements_history_id=_body_string(body, "requirements_history_id"),
        approval_id=_body_string(body, "approval_id"),
    )
    with app.connect() as conn, transaction(conn):
        revision_id = create_architecture_package_revision(
            conn,
            app.config,
            revision,
            actor=_body_string(body, "actor") or "operator",
        )
    return ApiResponse(201, {"revision_id": revision_id})


def _approve_architecture_for_sprint(app: AppContext, package_id: str, body: dict[str, Any]) -> ApiResponse:
    with app.connect() as conn, transaction(conn):
        result = approve_architecture_for_sprint_planning(
            conn,
            app.config,
            package_id,
            actor=_body_string(body, "actor") or "operator",
            reason=_body_string(body, "reason"),
        )
    return ApiResponse(200, result.to_dict())


def _requirements(app: AppContext, project_id: str) -> ApiResponse:
    with app.connect() as conn:
        return ApiResponse(200, _requirements_payload(get_requirements(conn, project_id)))


def _requirements_check(app: AppContext, project_id: str) -> ApiResponse:
    with app.connect() as conn:
        return ApiResponse(200, check_completeness(conn, project_id))


def _requirements_history(app: AppContext, project_id: str) -> ApiResponse:
    with app.connect() as conn:
        rows = list_requirements_history(conn, project_id)
    return ApiResponse(200, {"history": [_history_row_dict(row) for row in rows]})


def _update_requirements(app: AppContext, project_id: str, body: dict[str, Any]) -> ApiResponse:
    update = RequirementsUpdate(
        project_id=project_id,
        target_users=_body_list(body, "target_users"),
        core_workflows=_body_list(body, "core_workflows"),
        data_model_expectations=_body_list(body, "data_model_expectations"),
        integrations=_body_list(body, "integrations"),
        confirmed_requirements=_body_list(body, "confirmed_requirements"),
        assumptions=_body_list(body, "assumptions"),
        open_questions=_body_list(body, "open_questions"),
        acceptance_criteria=_body_list(body, "acceptance_criteria"),
        non_functional_requirements=_body_list(body, "non_functional_requirements"),
        out_of_scope=_body_list(body, "out_of_scope"),
    )
    with app.connect() as conn, transaction(conn):
        update_requirements(conn, app.config, update, actor=_body_string(body, "actor") or "operator")
        return ApiResponse(200, _requirements_payload(get_requirements(conn, project_id)))


def _decide_requirements(app: AppContext, project_id: str, decision: str, body: dict[str, Any]) -> ApiResponse:
    actor = _body_string(body, "actor") or "operator"
    with app.connect() as conn, transaction(conn):
        if decision == "approve":
            approve_requirements(conn, app.config, project_id, actor=actor)
        else:
            reject_requirements(conn, app.config, project_id, actor=actor)
        return ApiResponse(200, _requirements_payload(get_requirements(conn, project_id)))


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


def _artifact_inspection(app: AppContext, artifact_id: str, query: dict[str, list[str]]) -> ApiResponse:
    project_id = _query_one(query, "project_id")
    include_preview = _query_one(query, "include_preview") == "true"
    with app.connect() as conn:
        return ApiResponse(
            200,
            get_artifact_inspection(
                conn,
                app.config,
                artifact_id=artifact_id,
                project_id=project_id,
                include_preview=include_preview,
            ),
        )


def _trace_inspection(app: AppContext, event_id: str, query: dict[str, list[str]]) -> ApiResponse:
    project_id = _query_one(query, "project_id")
    with app.connect() as conn:
        return ApiResponse(200, get_trace_inspection(conn, event_id=event_id, project_id=project_id))


def _limit(query: dict[str, list[str]]) -> int:
    raw_limit = _query_one(query, "limit")
    try:
        limit = int(raw_limit or "50")
    except ValueError as exc:
        raise ValueError("limit must be an integer") from exc
    if not 1 <= limit <= 200:
        raise ValueError("limit must be between 1 and 200")
    return limit


def _offset(query: dict[str, list[str]]) -> int:
    raw_offset = _query_one(query, "offset")
    try:
        offset = int(raw_offset or "0")
    except ValueError as exc:
        raise ValueError("offset must be an integer") from exc
    if offset < 0:
        raise ValueError("offset must be non-negative")
    return offset


def _status_filter(query: dict[str, list[str]], key: str, allowed: set[str]) -> str | None:
    value = _query_one(query, key)
    if value is not None and value not in allowed:
        raise ValueError(f"{key} is invalid")
    return value


def _task_inspection(app: AppContext, task_id: str, query: dict[str, list[str]]) -> ApiResponse:
    project_id = _query_one(query, "project_id")
    with app.connect() as conn:
        return ApiResponse(200, get_task_inspection(conn, task_id=task_id, project_id=project_id))


def _worker_team_inspection(app: AppContext, worker_team_id: str, query: dict[str, list[str]]) -> ApiResponse:
    project_id = _query_one(query, "project_id")
    with app.connect() as conn:
        return ApiResponse(
            200,
            get_worker_team_inspection(conn, worker_team_id=worker_team_id, project_id=project_id),
        )


def _tick(app: AppContext, body: dict[str, Any]) -> ApiResponse:
    project_id = _body_string(body, "project_id")
    actor = _body_string(body, "actor") or "operator"
    result = tick(app, project_id=project_id, actor=actor)
    return ApiResponse(200, {"result": result.to_dict()})


def _async_job_unblock(
    app: AppContext,
    job_id: str,
    action: str,
    body: dict[str, Any],
) -> ApiResponse:
    actor = _body_string(body, "actor")
    with app.connect() as conn, transaction(conn):
        if action == "retry":
            return ApiResponse(200, retry_async_dispatch(conn, app.config, job_id=job_id, actor=actor or "operator"))
        if action == "abandon":
            reason = _required_body_string(body, "reason")
            return ApiResponse(
                200,
                abandon_async_dispatch(conn, app.config, job_id=job_id, reason=reason, actor=actor or "operator"),
            )
        if action == "recover":
            reason = _required_body_string(body, "reason")
            return ApiResponse(
                200,
                recover_async_dispatch(conn, app.config, job_id=job_id, reason=reason, actor=actor or "operator"),
            )
    return _error(404, "route not found")


def _worker_run_unblock(app: AppContext, worker_run_id: str, action: str, body: dict[str, Any]) -> ApiResponse:
    if action != "safe-decide":
        return _error(404, "route not found")
    actor = _body_string(body, "actor") or "autonomy"
    with app.connect() as conn, transaction(conn):
        return ApiResponse(200, apply_safe_worker_review(conn, app.config, worker_run_id=worker_run_id, actor=actor))


def _worker_team_unblock(app: AppContext, worker_team_id: str, action: str, body: dict[str, Any]) -> ApiResponse:
    if action != "apply-review":
        return _error(404, "route not found")
    actor = _body_string(body, "actor") or "operator"
    decision = _body_string(body, "decision")
    with app.connect() as conn, transaction(conn):
        return ApiResponse(
            200,
            apply_worker_team_review(
                conn,
                app.config,
                worker_team_id=worker_team_id,
                decision=decision,
                actor=actor,
            ),
        )


def _json_body(body: bytes) -> dict[str, Any]:
    if not body:
        return {}
    payload = json.loads(body.decode("utf-8"))
    if not isinstance(payload, dict):
        raise ValueError("request body must be a JSON object")
    return payload


def _query_one(query: dict[str, list[str]], key: str) -> str | None:
    values = query.get(key)
    if not values:
        return None
    return values[0]


def _required_query_string(query: dict[str, list[str]], key: str) -> str:
    value = _query_one(query, key)
    if not value:
        raise ValueError(f"{key} is required")
    return value


def _body_string(body: dict[str, Any], key: str) -> str | None:
    value = body.get(key)
    if value is None:
        return None
    if not isinstance(value, str):
        raise ValueError(f"{key} must be a string")
    return value


def _body_list(body: dict[str, Any], key: str) -> list[str]:
    value = body.get(key, [])
    if not isinstance(value, list) or any(not isinstance(item, str) for item in value):
        raise ValueError(f"{key} must be a list of strings")
    return value


def _required_body_string(body: dict[str, Any], key: str) -> str:
    value = _body_string(body, key)
    if not value:
        raise ValueError(f"{key} is required")
    return value


def _error(status: int, message: str, *, code: str | None = None) -> ApiResponse:
    code = code or ("not_found" if status == 404 else "invalid_request")
    return ApiResponse(status, {"error": {"code": code, "message": message}})
