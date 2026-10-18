from __future__ import annotations

from asec.storage.types import DatabaseConnection

import sqlite3

from asec.graph import GraphState, NodeResult
from asec.planning.team_plans import mark_team_package_completed
from asec.tracing import TraceContext
from asec.worker.dispatch_results import dispatch_result_from_subloop_result
from asec.worker.dispatch_team_tasks import (
    record_worker_team_slice_result,
    team_task_status_from_subloop_status,
)

from .common import state_actor, state_config, state_task_id


async def record_team_result_node(conn: DatabaseConnection, _context: TraceContext, state: GraphState) -> NodeResult:
    result = state.get("worker_subloop_result")
    if result is None:
        raise ValueError("record team result node requires worker subloop result")
    worker_team_id = str(state["worker_team_id"])
    worker_team_task_id = str(state["worker_team_task_id"])
    await record_worker_team_slice_result(
        conn,
        state_config(state),
        task_id=state_task_id(state),
        worker_team_id=worker_team_id,
        worker_team_task_id=worker_team_task_id,
        result=result,
        actor=state_actor(state),
    )
    dispatch_result = dispatch_result_from_subloop_result(
        conn,
        state_task_id(state),
        result,
        worker_team_id=worker_team_id,
        worker_team_task_id=worker_team_task_id,
    )
    team_task = state.get("worker_team_task")
    package_id = _engineering_team_package_id(team_task)
    if package_id:
        mark_team_package_completed(
            conn,
            state_config(state),
            package_id=package_id,
            status=team_task_status_from_subloop_status(dispatch_result.worker_subloop_status or "failed"),
            result_ref=dispatch_result.result_ref,
            blocker=", ".join(dispatch_result.failures) if dispatch_result.failures else None,
            actor="engineering_lead",
        )
    state["dispatch_task_result"] = dispatch_result
    return NodeResult(
        status=dispatch_result.worker_subloop_status or "succeeded",
        summary=f"Recorded worker team task result for {worker_team_task_id}",
        output=dispatch_result.__dict__,
        metadata={
            "worker_team_id": worker_team_id,
            "worker_team_task_id": worker_team_task_id,
            "worker_subloop_status": dispatch_result.worker_subloop_status,
            "changed_files": dispatch_result.changed_files,
            "engineering_team_package_id": package_id,
        },
    )


def _engineering_team_package_id(team_task: object) -> str | None:
    if not isinstance(team_task, dict):
        return None
    metadata = team_task.get("metadata")
    if not isinstance(metadata, dict):
        return None
    package_id = metadata.get("engineering_team_package_id")
    return str(package_id) if package_id else None
