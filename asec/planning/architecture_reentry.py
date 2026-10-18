from __future__ import annotations

from asec.storage.types import DatabaseConnection

import json
import sqlite3
import uuid
from dataclasses import dataclass
from typing import Any

from asec.model_clients.base import ModelClient, ModelRequest, ModelResponse
from asec.model_clients.errors import ModelErrorClassification, classify_model_response
from asec.model_clients.invocation_events import record_model_call_invocation
from asec.model_clients.runtime_ledger import complete_model_with_runtime_ledger
from asec.runtime.config import Config
from asec.tracing import TraceContext

from .architecture import get_latest_architecture_package
from .architecture import list_architecture_decisions
from .architecture import list_architecture_packages
from .architecture_reviews import list_architecture_reviews
from .architecture_versions import list_architecture_package_revisions
from .pm import list_interview_turns


@dataclass(frozen=True)
class ArchitectureReentryDecision:
    should_run: bool
    reason: str
    package_id: str | None = None
    model_invocation_id: str | None = None
    required_changes: list[str] | None = None

    def to_metadata(self) -> dict[str, object]:
        return {
            "should_run": self.should_run,
            "reason": self.reason,
            "package_id": self.package_id,
            "model_invocation_id": self.model_invocation_id,
            "required_changes": self.required_changes or [],
        }


@dataclass(frozen=True)
class _Validation:
    passed: bool
    failures: list[str]


async def decide_architecture_reentry(
    conn: DatabaseConnection,
    config: Config,
    project_id: str,
    *,
    review_client: ModelClient | None = None,
) -> ArchitectureReentryDecision:
    latest_package = get_latest_architecture_package(conn, project_id)
    if latest_package is None:
        return ArchitectureReentryDecision(should_run=True, reason="first_run")

    packages = list_architecture_packages(conn, project_id)
    approved_package = _latest_package_with_status(packages, "approved")
    if approved_package is not None:
        return ArchitectureReentryDecision(
            should_run=False,
            reason="already_approved",
            package_id=approved_package["id"],
        )
    if latest_package["status"] == "changes_requested":
        return ArchitectureReentryDecision(
            should_run=True,
            reason="operator_requested_revision",
            package_id=latest_package["id"],
        )
    if list_architecture_package_revisions(conn, project_id=project_id):
        return ArchitectureReentryDecision(
            should_run=False,
            reason="approved_revision_exists",
            package_id=latest_package["id"],
        )

    package = latest_package
    package_id = package["id"]
    if _has_pending_architecture_clarification(conn, project_id):
        return ArchitectureReentryDecision(should_run=False, reason="waiting_for_pm_answers", package_id=package_id)
    if _has_architecture_review_requiring_changes(conn, package_id):
        if not _has_answered_architecture_clarification(conn, project_id):
            return ArchitectureReentryDecision(
                should_run=False,
                reason="answered_pm_clarification_required",
                package_id=package_id,
            )
        if review_client is None:
            return ArchitectureReentryDecision(should_run=False, reason="model_review_required", package_id=package_id)
        return await _review_reentry_with_model(conn, config, project_id, package_id, review_client)
    return ArchitectureReentryDecision(should_run=False, reason="operator_approval_required", package_id=package_id)


def _latest_package_with_status(packages: list[sqlite3.Row], status: str) -> sqlite3.Row | None:
    return next((package for package in packages if package["status"] == status), None)


def _has_pending_architecture_clarification(conn: DatabaseConnection, project_id: str) -> bool:
    return any(
        turn["answer"] is None and str(turn["source"]).startswith("architecture_council:")
        for turn in list_interview_turns(conn, project_id)
    )


def _has_answered_architecture_clarification(conn: DatabaseConnection, project_id: str) -> bool:
    return any(
        turn["answer"] is not None and str(turn["source"]).startswith("architecture_council:")
        for turn in list_interview_turns(conn, project_id)
    )


def _has_architecture_review_requiring_changes(conn: DatabaseConnection, package_id: str) -> bool:
    return any(review["verdict"] in {"request_changes", "block"} for review in list_architecture_reviews(conn, package_id))


async def _review_reentry_with_model(
    conn: DatabaseConnection,
    config: Config,
    project_id: str,
    package_id: str,
    client: ModelClient,
) -> ArchitectureReentryDecision:
    system_prompt = (config.prompts_dir / "architecture_reentry_gate.md").read_text(encoding="utf-8")
    prompt = _reentry_prompt(conn, project_id, package_id)
    invocation_id = str(uuid.uuid4())
    trace_context = TraceContext(project_id=project_id).with_model_invocation(invocation_id)
    request = ModelRequest(
        system_prompt=system_prompt,
        prompt=prompt,
        working_directory=str(config.root),
        metadata={"role": "architecture_reentry_gate", "model_call": "architecture_reentry_gate"},
    )
    response = await complete_model_with_runtime_ledger(
        conn,
        config,
        client,
        request,
        context=trace_context,
        actor="architecture_reentry_gate",
        role="architecture_reentry_gate",
        operation="architecture_reentry_gate",
        source="model.architecture_reentry_gate",
        fallback_model="architecture-reentry-gate-client",
        metadata={"project_id": project_id, "package_id": package_id},
    )
    payload, validation = _parse_reentry_response(response.content)
    model_error = classify_model_response(response, validation=validation)
    _record_reentry_invocation(
        conn,
        config,
        project_id=project_id,
        system_prompt=system_prompt,
        prompt=prompt,
        response=response,
        model_error=model_error,
        invocation_id=invocation_id,
        trace_context=trace_context,
    )
    if model_error.error_class != "none":
        return ArchitectureReentryDecision(
            should_run=False,
            reason="model_review_failed",
            package_id=package_id,
            model_invocation_id=invocation_id,
            required_changes=[model_error.reason, *payload.get("blockers", [])],
        )
    if payload["decision"] == "rerun_architecture":
        return ArchitectureReentryDecision(
            should_run=True,
            reason="model_requested_revision",
            package_id=package_id,
            model_invocation_id=invocation_id,
            required_changes=payload.get("required_changes", []),
        )
    reason = "model_kept_operator_decision" if payload["decision"] == "operator_decision" else "model_no_rerun"
    return ArchitectureReentryDecision(
        should_run=False,
        reason=reason,
        package_id=package_id,
        model_invocation_id=invocation_id,
        required_changes=payload.get("required_changes", []),
    )


def _reentry_prompt(conn: DatabaseConnection, project_id: str, package_id: str) -> str:
    package = _row_dict(next(package for package in list_architecture_packages(conn, project_id) if package["id"] == package_id))
    clarifications = [
        _row_dict(turn)
        for turn in list_interview_turns(conn, project_id)
        if str(turn["source"]).startswith("architecture_council:")
    ]
    reviews = [_row_dict(review) for review in list_architecture_reviews(conn, package_id)]
    decisions = [_row_dict(decision) for decision in list_architecture_decisions(conn, project_id)]
    return json.dumps(
        {
            "project_id": project_id,
            "architecture_package": package,
            "architecture_decisions": decisions,
            "architecture_reviews": reviews,
            "pm_clarifications": clarifications,
            "gate": {
                "purpose": "Decide whether answered PM clarifications require another architecture-council run.",
                "allowed_decisions": ["rerun_architecture", "operator_decision", "no_rerun"],
                "rerun_architecture_when": [
                    "PM answers materially change architecture assumptions",
                    "PM answers satisfy required changes that need package or ADR updates",
                    "existing package is stale or inconsistent with answered clarifications",
                ],
                "operator_decision_when": [
                    "remaining concerns are operator approval tradeoffs rather than architecture edits",
                ],
                "no_rerun_when": [
                    "PM answers confirm the existing package is still acceptable",
                    "no package, ADR, or team-boundary edit is needed",
                ],
            },
            "expected_output": {
                "decision": "rerun_architecture | operator_decision | no_rerun",
                "reason": "",
                "required_changes": [],
            },
        },
        indent=2,
        sort_keys=True,
    )


def _parse_reentry_response(content: str) -> tuple[dict[str, Any], _Validation]:
    try:
        data = json.loads(_strip_json_fence(content))
    except json.JSONDecodeError as exc:
        failures = [f"invalid_json: {exc.msg}"]
        return {"blockers": failures}, _Validation(False, failures)
    if not isinstance(data, dict):
        return {"blockers": ["output must be a JSON object"]}, _Validation(False, ["output must be a JSON object"])
    failures: list[str] = []
    if data.get("decision") not in {"rerun_architecture", "operator_decision", "no_rerun"}:
        failures.append("decision must be rerun_architecture, operator_decision, or no_rerun")
    if not isinstance(data.get("reason"), str) or not data["reason"].strip():
        failures.append("reason is required")
    if not isinstance(data.get("required_changes"), list):
        failures.append("required_changes must be a list")
    return data, _Validation(not failures, failures)


def _record_reentry_invocation(
    conn: DatabaseConnection,
    config: Config,
    *,
    project_id: str,
    system_prompt: str,
    prompt: str,
    response: ModelResponse,
    model_error: ModelErrorClassification,
    invocation_id: str,
    trace_context: TraceContext,
) -> str:
    return record_model_call_invocation(
        conn,
        config,
        test_name="architecture_reentry_gate",
        role="architecture_reentry_gate",
        run_name="main_tick",
        fixture={"id": "runtime_architecture_reentry_gate", "inputs": {"project_id": project_id}},
        system_prompt=system_prompt,
        fixture_prompt=prompt,
        response=response,
        model_error=model_error,
        model_invocation_id=invocation_id,
        trace_context=trace_context,
    )


def _row_dict(row: sqlite3.Row) -> dict[str, Any]:
    return {key: row[key] for key in row.keys()}


def _strip_json_fence(content: str) -> str:
    text = content.strip()
    if text.startswith("```json") and text.endswith("```"):
        return text.removeprefix("```json").removesuffix("```").strip()
    if text.startswith("```") and text.endswith("```"):
        return text.removeprefix("```").removesuffix("```").strip()
    return text
