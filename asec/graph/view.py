"""Serializable graph topology and current work markers for interfaces.

The graph view reads executable graph definitions rather than maintaining a
second hand-written diagram. Database-backed request markers are deliberately
small summaries; detailed evidence remains available through control-plane
inspection endpoints.
"""

from __future__ import annotations

import json
from typing import Any

from asec.graph.main.graph import build_main_tick_graph
from asec.graph.runner import GraphDefinition
from asec.graph.subgraphs.architecture_council.graph import build_architecture_council_graph
from asec.graph.subgraphs.pm_interview.graph import build_pm_interview_graph
from asec.graph.subgraphs.sprint_planning.graph import build_sprint_planning_graph
from asec.graph.subgraphs.worker_team.graph import build_worker_team_task_graph
from asec.storage.types import DatabaseConnection
from asec.worker.storage.repositories.workers import count_worker_runs_by_status
from asec.worker.async_dispatch_jobs import count_async_dispatch_jobs
from asec.control.storage.repositories.tasks import count_tasks_for_main_tick
from asec.planning.storage.repositories.architecture import get_latest_architecture_package_for_project
from asec.planning.storage.repositories.requirements import get_requirements_for_project
from asec.planning.storage.repositories.sprint_work import list_sprint_plans
from asec.worker.storage.repositories.worker_teams import get_worker_team, list_all_worker_team_tasks


GRAPH_BUILDERS = {
    "main": build_main_tick_graph,
    "pm_interview": build_pm_interview_graph,
    "architecture_council": build_architecture_council_graph,
    "sprint_planning": build_sprint_planning_graph,
    "worker_team_task": build_worker_team_task_graph,
}


def get_graph_view(
    conn: DatabaseConnection,
    *,
    graph_name: str = "main",
    project_id: str | None = None,
    worker_team_id: str | None = None,
) -> dict[str, Any]:
    try:
        graph = GRAPH_BUILDERS[graph_name]()
    except KeyError as exc:
        raise ValueError(f"unknown graph: {graph_name}") from exc
    requests = _requests(
        conn,
        graph_name=graph_name,
        project_id=project_id,
        worker_team_id=worker_team_id,
    )
    return {
        "graph": _topology(graph, requests),
        "requests": requests,
    }


def _topology(graph: GraphDefinition, requests: list[dict[str, Any]]) -> dict[str, Any]:
    subgraphs = {
        "pm_interview": ["pm_interview"],
        "planning_subgraphs": ["architecture_council", "sprint_planning"],
        "dispatch_workers": ["worker_team_task"],
    }
    requests_by_node: dict[str, list[dict[str, Any]]] = {}
    for request in requests:
        requests_by_node.setdefault(request["node"], []).append(request)
    return {
        "name": graph.name,
        "start_node": graph.start_node,
        "nodes": [
            {
                "id": node_id,
                "label": node_id.replace("_", " ").title(),
                "kind": "subgraph" if node_id in subgraphs else "node",
                "child_graphs": subgraphs.get(node_id, []),
                "request_count": sum(item["count"] for item in requests_by_node.get(node_id, [])),
                "request_summaries": [item["summary"] for item in requests_by_node.get(node_id, [])],
            }
            for node_id in graph.nodes
        ],
        "edges": [
            {
                "id": edge.name,
                "source": edge.source,
                "target": edge.target,
                "request_count": sum(
                    item["count"] for item in requests if item.get("edge") == edge.name
                ),
            }
            for edge in graph.edges
        ],
    }


def _requests(
    conn: DatabaseConnection,
    *,
    graph_name: str,
    project_id: str | None,
    worker_team_id: str | None,
) -> list[dict[str, Any]]:
    if project_id is None:
        return []
    if graph_name == "pm_interview":
        return _pm_requests(conn, project_id)
    if graph_name == "architecture_council":
        return _architecture_requests(conn, project_id)
    if graph_name == "sprint_planning":
        return _sprint_requests(conn, project_id)
    if graph_name == "worker_team_task":
        return _worker_team_requests(conn, worker_team_id)
    if graph_name != "main":
        return []
    markers: list[dict[str, Any]] = []
    planned = count_tasks_for_main_tick(conn, project_id=project_id, status="planned")
    ready = count_tasks_for_main_tick(conn, project_id=project_id, status="ready")
    reviews = count_worker_runs_by_status(conn, project_id=project_id, status="submitted_for_review")
    queued = count_async_dispatch_jobs(conn, project_id=project_id, status="queued")
    if planned:
        markers.append(_request("assemble_task_contexts", "planned tasks need context", planned, "scan_to_context"))
    if ready:
        markers.append(_request("dispatch_workers", "ready tasks awaiting dispatch", ready, "code_audit_gate_to_dispatch"))
    if reviews:
        markers.append(_request("review_worker_results", "worker results need review", reviews, "ready_to_review"))
    if queued:
        markers.append(_request("dispatch_workers", "dispatch jobs queued", queued, "code_audit_gate_to_dispatch"))
    return markers


def _pm_requests(conn: DatabaseConnection, project_id: str) -> list[dict[str, Any]]:
    requirements = get_requirements_for_project(conn, project_id)
    if requirements is None:
        return [_request("requirements_completeness_check", "requirements have not been initialized", 1, "check_to_ask_client_questions")]
    try:
        open_questions = json.loads(requirements["open_questions"] or "[]")
    except (TypeError, ValueError):
        open_questions = []
    if open_questions:
        return [_request("ask_client_questions", "client questions need answers", len(open_questions), "check_to_ask_client_questions")]
    if requirements["approval_status"] != "approved":
        node = "wait_for_requirements_approval" if requirements["summary"] else "ask_client_questions"
        edge = "check_to_wait_for_requirements_approval" if node == "wait_for_requirements_approval" else "check_to_ask_client_questions"
        summary = "requirements await approval" if node == "wait_for_requirements_approval" else "requirements are incomplete"
        return [_request(node, summary, 1, edge)]
    return []


def _architecture_requests(conn: DatabaseConnection, project_id: str) -> list[dict[str, Any]]:
    package = get_latest_architecture_package_for_project(conn, project_id)
    if package is None:
        return [_request("software_architect_proposal", "architecture package has not been generated", 1, "engineering_lead_to_architect")]
    if package["status"] != "approved":
        return [_request("architecture_approval_gate", f"architecture package is {package['status']}", 1, "decision_record_to_approval_gate")]
    return []


def _sprint_requests(conn: DatabaseConnection, project_id: str) -> list[dict[str, Any]]:
    architecture = get_latest_architecture_package_for_project(conn, project_id)
    if architecture is None or architecture["status"] != "approved":
        return []
    plans = list_sprint_plans(conn, project_id=project_id)
    if not plans:
        return [_request(
            "engineering_lead_generates_candidate_tasks",
            "no sprint plan has been created",
            1,
            "previous_sprint_to_candidate_tasks",
        )]
    latest = plans[-1]
    if latest["status"] != "approved":
        return [_request(
            "sprint_plan_approval",
            f"sprint plan is {latest['status']}",
            1,
            "capabilities_to_approval",
        )]
    return []


def _worker_team_requests(conn: DatabaseConnection, worker_team_id: str | None) -> list[dict[str, Any]]:
    if worker_team_id is None:
        return []
    team = get_worker_team(conn, worker_team_id)
    if team is None:
        return []
    tasks = list_all_worker_team_tasks(conn, worker_team_id)
    blocked = [task for task in tasks if task["status"] == "blocked" or task["blocker"]]
    if blocked:
        return [_request(
            "record_team_result",
            "worker-team tasks are blocked and need team-lead action",
            len(blocked),
            "execute_to_record",
        )]
    active = [task for task in tasks if task["status"] in {"pending", "running", "failed"}]
    if active and team["status"] not in {"succeeded", "failed"}:
        return [_request(
            "execute_worker_subloop",
            "worker-team tasks await execution",
            len(active),
            "prepare_to_execute",
        )]
    return []


def _request(node: str, summary: str, count: int, edge: str) -> dict[str, Any]:
    return {"node": node, "summary": summary, "count": count, "edge": edge}
