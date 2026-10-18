"""Local subloop review handling for pending path expansion requests."""

from __future__ import annotations

from asec.storage.types import DatabaseConnection

import sqlite3

from asec.model_clients.base import ModelClient
from asec.runtime.config import Config
from asec.worker.models import WorkerReviewCreate
from asec.worker.path_expansions import review_path_expansion_request
from asec.worker.storage.repositories.path_expansions import list_pending_path_expansion_ids_for_worker_run


async def review_pending_path_expansions(
    conn: DatabaseConnection,
    config: Config,
    *,
    worker_run_id: str,
    actor: str,
    team_lead_client: ModelClient | None = None,
) -> WorkerReviewCreate | None:
    rows = list_pending_path_expansion_ids_for_worker_run(conn, worker_run_id)
    if not rows:
        return None
    reviewed = [
        await review_path_expansion_request(conn, config, row["id"], actor=actor, team_lead_client=team_lead_client)
        for row in rows
    ]
    operator_required = [request for request in reviewed if request["status"] == "operator_required"]
    denied = [request for request in reviewed if request["status"] == "denied"]
    approved = [request for request in reviewed if request["status"] == "approved"]
    findings = [
        f"{request['status']}: {', '.join(request['requested_paths'])} - {request['review_reason']}"
        for request in reviewed
    ]
    if operator_required:
        return WorkerReviewCreate(
            worker_run_id=worker_run_id,
            verdict="block",
            findings=findings,
            required_changes=[
                "Operator review is required before retrying path expansion: "
                + "; ".join(request["review_reason"] for request in operator_required)
            ],
            tests_reviewed=[],
            architecture_alignment="Path expansion requires operator-level scope or conflict resolution",
            reviewer_role=actor,
        )
    if denied:
        return WorkerReviewCreate(
            worker_run_id=worker_run_id,
            verdict="request_changes",
            findings=findings,
            required_changes=[
                "Revise the path expansion request with narrower paths or stronger deliverable-specific evidence: "
                + "; ".join(request["review_reason"] for request in denied)
            ],
            tests_reviewed=[],
            architecture_alignment="Path expansion request needs actionable repair before retry",
            reviewer_role=actor,
        )
    return WorkerReviewCreate(
        worker_run_id=worker_run_id,
        verdict="request_changes",
        findings=findings or ["Path expansion request reviewed"],
        required_changes=[
            "Path expansion approved locally; retry the implementation using the expanded effective owned paths: "
            + ", ".join(path for request in approved for path in request["requested_paths"])
        ],
        tests_reviewed=[],
        architecture_alignment="Path expansion approved by team lead for local retry",
        reviewer_role=actor,
    )
