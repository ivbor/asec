"""Tool request creation, approval, and inspection services."""

from __future__ import annotations

from asec.storage.types import DatabaseConnection

import json
import sqlite3
import uuid
from typing import Any

from asec.control.approvals import create_approval
from asec.control.models import ApprovalCreate, WorkflowGateCreate
from asec.control.workflow_gates import ensure_workflow_gate
from asec.escalations import operational_blocked_escalation
from asec.monitoring.artifacts import now
from asec.monitoring.audit import record_event
from asec.policies import tool_request_policy_outcome
from asec.runtime.config import Config
from asec.tools.execution import lock_keys
from asec.tools.models import ToolRequestCreate
from asec.tools.permissions import classify_tool
from asec.tools.registry import SUPPORTED_TOOLS
from asec.tools.schemas import validate_tool_arguments
from asec.tools.storage.repositories import tools as tool_repo
from asec.tools.telemetry import (
    record_permission_decision_trace,
    record_tool_request_runtime_log,
)
from asec.tools.views import (
    approval_dict,
    audit_event_dict,
    tool_request_dict,
    tool_request_summary_dict,
    tool_result_dict,
)


def create_tool_request(
    conn: DatabaseConnection,
    config: Config,
    request: ToolRequestCreate,
    *,
    workspace_config: Config | None = None,
    actor: str = "operator",
) -> str:
    request.validate()
    if request.tool_name not in SUPPORTED_TOOLS:
        raise ValueError(f"unsupported tool: {request.tool_name}")
    validate_tool_arguments(request.tool_name, request.arguments)
    decision = classify_tool(request.tool_name, request.arguments)
    project_id = _resolve_tool_request_project_id(conn, request)
    lock_config = workspace_config or config
    lock_keys_for_request = lock_keys(lock_config, request.tool_name, request.arguments, request.working_directory)
    status = "denied" if decision.denied else "waiting_for_approval" if decision.approval_required else "validated"
    approval_status = "denied" if decision.denied else "required" if decision.approval_required else "not_required"
    policy_outcome = tool_request_policy_outcome(
        status=status,
        permission_class=decision.permission_class,
        approval_required=decision.approval_required,
        denied=decision.denied,
        reason=decision.reason,
    )
    request_id = str(uuid.uuid4())
    tool_repo.insert_tool_request(
        conn,
        request_id=request_id,
        project_id=project_id,
        task_id=request.task_id,
        requesting_agent=request.requesting_agent,
        tool_name=request.tool_name,
        arguments_json=json.dumps(request.arguments, sort_keys=True),
        working_directory=request.working_directory,
        permission_class=decision.permission_class,
        lock_keys_json=json.dumps(lock_keys_for_request),
        approval_status=approval_status,
        status=status,
        created_at=now(),
    )
    record_event(
        conn,
        config,
        actor=actor,
        event_type="tool.requested",
        target_type="tool_request",
        target_id=request_id,
        metadata={
            "tool_name": request.tool_name,
            "permission": decision.permission_class,
            "status": status,
            "policy_outcome": policy_outcome.to_dict(),
        },
    )
    record_tool_request_runtime_log(
        conn,
        config,
        request,
        request_id=request_id,
        decision=decision,
        lock_keys=lock_keys_for_request,
        approval_status=approval_status,
        status=status,
        actor=actor,
    )
    record_permission_decision_trace(
        conn,
        request,
        request_id=request_id,
        decision=decision,
        lock_keys=lock_keys_for_request,
        approval_status=approval_status,
        status=status,
        actor=actor,
    )
    if decision.denied:
        record_event(
            conn,
            config,
            actor=actor,
            event_type="tool.denied",
            target_type="tool_request",
            target_id=request_id,
            metadata={
                "tool_name": request.tool_name,
                "permission": decision.permission_class,
                "reason": decision.reason,
                "policy_outcome": policy_outcome.to_dict(),
            },
        )
    if decision.denied or decision.approval_required:
        _ensure_tool_repair_gate(
            conn,
            config,
            request=request,
            request_id=request_id,
            project_id=project_id,
            status=status,
            reason=decision.reason,
            actor=actor,
        )
    return request_id


def _ensure_tool_repair_gate(
    conn: DatabaseConnection,
    config: Config,
    *,
    request: ToolRequestCreate,
    request_id: str,
    project_id: str | None,
    status: str,
    reason: str,
    actor: str,
) -> None:
    if project_id is None:
        return
    summary = (
        f"tool request {request_id} is denied: {reason}"
        if status == "denied"
        else f"tool request {request_id} requires operator approval: {reason}"
    )
    escalation = operational_blocked_escalation(
        reason=summary,
        created_by=actor,
        evidence={
            "tool_request_id": request_id,
            "tool_name": request.tool_name,
            "arguments": request.arguments,
            "working_directory": request.working_directory,
            "status": status,
        },
    )
    ensure_workflow_gate(
        conn,
        config,
        WorkflowGateCreate(
            project_id=project_id,
            task_id=request.task_id,
            gate_type="tool_approval",
            source="tool_request",
            source_id=request_id,
            target_type="tool_request",
            target_id=request_id,
            owner="operator",
            reason=summary,
            allowed_actions=["approve_tool_request", "replace_tool_request", "reject_tool_request"],
            recommended_action=escalation["recommended_action"],
            metadata={
                "tool_name": request.tool_name,
                "status": status,
                "reason": reason,
                "escalation": escalation,
            },
        ),
        actor=actor,
    )


def approve_tool_request(conn: DatabaseConnection, config: Config, request_id: str, *, actor: str = "operator") -> None:
    row = _request(conn, request_id)
    if row["status"] == "denied":
        raise ValueError("denied tool request cannot be approved")
    tool_repo.approve_tool_request(conn, request_id)
    create_approval(
        conn,
        config,
        ApprovalCreate(
            target_type="tool_request",
            target_id=request_id,
            project_id=row["project_id"],
            task_id=row["task_id"],
            decision="approved",
            actor=actor,
            reason=f"approved tool request for {row['tool_name']}",
            metadata={
                "tool_name": row["tool_name"],
                "permission_class": row["permission_class"],
            },
        ),
    )
    record_event(
        conn,
        config,
        actor=actor,
        event_type="tool.approved",
        target_type="tool_request",
        target_id=request_id,
        metadata={"tool_name": row["tool_name"]},
    )


def get_tool_request_trace(conn: DatabaseConnection, request_id: str) -> dict[str, Any]:
    row = _request(conn, request_id)
    result = tool_repo.get_tool_result(conn, request_id)
    approvals = tool_repo.list_tool_request_approvals(conn, request_id)
    events = tool_repo.list_tool_request_audit_events(conn, request_id)
    return {
        "request": tool_request_dict(row),
        "result": tool_result_dict(result) if result is not None else None,
        "approvals": [approval_dict(approval) for approval in approvals],
        "events": [audit_event_dict(event) for event in events],
    }


def list_tool_request_summaries(
    conn: DatabaseConnection,
    *,
    project_id: str | None = None,
    task_id: str | None = None,
) -> list[dict[str, Any]]:
    clauses: list[str] = []
    params: list[str] = []
    if project_id is not None:
        clauses.append("tr.project_id = ?")
        params.append(project_id)
    if task_id is not None:
        clauses.append("tr.task_id = ?")
        params.append(task_id)
    rows = tool_repo.list_tool_request_summaries(conn, clauses=clauses, params=params)
    return [tool_request_summary_dict(row) for row in rows]


def _request(conn: DatabaseConnection, request_id: str) -> sqlite3.Row:
    row = tool_repo.get_tool_request(conn, request_id)
    if row is None:
        raise ValueError(f"tool request not found: {request_id}")
    return row


def _resolve_tool_request_project_id(conn: DatabaseConnection, request: ToolRequestCreate) -> str | None:
    if request.task_id is None:
        return request.project_id
    task = tool_repo.get_task_project(conn, request.task_id)
    if task is None:
        raise ValueError(f"task not found: {request.task_id}")
    task_project_id = task["project_id"]
    if request.project_id is not None and request.project_id != task_project_id:
        raise ValueError("tool request project_id must match task project_id")
    return task_project_id
