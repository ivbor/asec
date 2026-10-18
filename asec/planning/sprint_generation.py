from __future__ import annotations

from asec.storage.types import DatabaseConnection

import json
import sqlite3
import uuid
from dataclasses import dataclass, field
from typing import Any

from asec.control.capabilities import list_capabilities
from asec.control.capability_reports import create_capability_check_report
from asec.control.models import CapabilityCheckReportCreate
from asec.model_clients.base import ModelClient, ModelRequest, ModelResponse
from asec.model_clients.errors import ModelErrorClassification, classify_model_response
from asec.model_clients.invocation_events import record_model_call_invocation
from asec.model_clients.runtime_ledger import complete_model_with_runtime_ledger
from asec.runtime.config import Config
from asec.tracing import TraceContext

from .architecture import get_architecture_package
from .architecture_versions import get_architecture_package_revision, list_architecture_package_revisions
from .models import SprintPlanCreate, SprintTaskCandidateCreate
from .parent_task_contract import validate_parent_task_contract
from .sprint_plans import create_sprint_plan, list_sprint_plans
from .sprint_tasks import create_sprint_task_candidate
from .team_boundaries import list_team_boundaries


@dataclass(frozen=True)
class SprintGenerationResult:
    status: str
    summary: str
    sprint_plan_id: str | None = None
    task_candidate_ids: list[str] = field(default_factory=list)
    capability_report_id: str | None = None
    model_invocation_ids: list[str] = field(default_factory=list)
    blockers: list[str] = field(default_factory=list)
    risks: list[str] = field(default_factory=list)


@dataclass(frozen=True)
class _Validation:
    passed: bool
    failures: list[str]


async def generate_sprint_plan_from_model(
    conn: DatabaseConnection,
    config: Config,
    *,
    project_id: str,
    client: ModelClient,
    actor: str = "sprint_planner",
) -> SprintGenerationResult:
    existing = list_sprint_plans(conn, project_id=project_id)
    if existing:
        latest = existing[-1]
        return SprintGenerationResult(
            status="skipped",
            summary="Sprint plan already exists; waiting for review, approval, or promotion.",
            sprint_plan_id=latest["id"],
        )

    revision = _latest_architecture_revision(conn, project_id)
    if revision is None:
        return SprintGenerationResult(
            status="blocked",
            summary="Sprint planning requires an approved architecture package revision.",
            blockers=["missing architecture package revision"],
        )
    package = get_architecture_package(conn, revision["architecture_package_id"])
    response, invocation_id, payload, model_error = await _call_sprint_planner(
        conn,
        config,
        project_id=project_id,
        package_id=package["id"],
        revision_id=revision["id"],
        client=client,
    )
    if model_error.error_class != "none":
        return SprintGenerationResult(
            status="blocked",
            summary="Sprint planner model output was not usable.",
            model_invocation_ids=[invocation_id],
            blockers=[model_error.reason, *payload.get("blockers", [])],
        )

    plan = payload["sprint_plan"]
    sprint_plan_id = create_sprint_plan(
        conn,
        config,
        SprintPlanCreate(
            project_id=project_id,
            architecture_package_id=package["id"],
            architecture_revision_id=revision["id"],
            number=plan["number"],
            goal=plan["goal"],
            capacity_budget=plan.get("capacity_budget"),
            token_budget=plan.get("token_budget"),
        ),
        actor=actor,
    )
    task_candidate_ids = [
        create_sprint_task_candidate(
            conn,
            config,
            _candidate_create(sprint_plan_id, project_id, candidate),
            actor=actor,
        )
        for candidate in payload["task_candidates"]
    ]
    capability_report_id = create_capability_check_report(
        conn,
        config,
        CapabilityCheckReportCreate(sprint_plan_id=sprint_plan_id),
        actor=actor,
    )
    return SprintGenerationResult(
        status="done",
        summary="Draft sprint plan, task candidates, and capability report were generated.",
        sprint_plan_id=sprint_plan_id,
        task_candidate_ids=task_candidate_ids,
        capability_report_id=capability_report_id,
        model_invocation_ids=[invocation_id],
        risks=payload.get("risks", []),
    )


async def _call_sprint_planner(
    conn: DatabaseConnection,
    config: Config,
    *,
    project_id: str,
    package_id: str,
    revision_id: str,
    client: ModelClient,
) -> tuple[ModelResponse, str, dict[str, Any], ModelErrorClassification]:
    system_prompt = (config.prompts_dir / "sprint_planner.md").read_text(encoding="utf-8")
    prompt = _sprint_prompt(conn, project_id=project_id, package_id=package_id, revision_id=revision_id)
    invocation_id = str(uuid.uuid4())
    trace_context = TraceContext(project_id=project_id).with_model_invocation(invocation_id)
    request = ModelRequest(
        system_prompt=system_prompt,
        prompt=prompt,
        working_directory=str(config.root),
        metadata={"role": "sprint_planner", "model_call": "sprint_planning_runtime"},
    )
    response = await complete_model_with_runtime_ledger(
        conn,
        config,
        client,
        request,
        context=trace_context,
        actor="sprint_planner",
        role="sprint_planner",
        operation="sprint_planning_runtime",
        source="model.sprint_planner",
        fallback_model="sprint-planner-client",
        metadata={"project_id": project_id, "package_id": package_id, "revision_id": revision_id},
    )
    payload, validation = _parse_sprint_response(response.content, project_id=project_id, package_id=package_id, revision_id=revision_id)
    model_error = classify_model_response(response, validation=validation)
    record_model_call_invocation(
        conn,
        config,
        test_name="sprint_planning_runtime",
        role="sprint_planner",
        run_name="main_tick",
        fixture={"id": "runtime_sprint_planner", "inputs": {"project_id": project_id}},
        system_prompt=system_prompt,
        fixture_prompt=prompt,
        response=response,
        model_error=model_error,
        model_invocation_id=invocation_id,
        trace_context=trace_context,
    )
    return response, invocation_id, payload, model_error


def _sprint_prompt(conn: DatabaseConnection, *, project_id: str, package_id: str, revision_id: str) -> str:
    package = get_architecture_package(conn, package_id)
    revision = get_architecture_package_revision(conn, revision_id)
    boundaries = list_team_boundaries(conn, package_id)
    return json.dumps(
        {
            "project_id": project_id,
            "architecture_package": {key: package[key] for key in package.keys()},
            "architecture_revision": {key: revision[key] for key in revision.keys()},
            "team_boundaries": [{key: row[key] for key in row.keys()} for row in boundaries],
            "known_capabilities": _known_capabilities(conn, project_id),
            "sprint_number": _next_sprint_number(conn, project_id),
            "expected_output": "Return only JSON following the sprint planner Output Contract.",
        },
        indent=2,
        sort_keys=True,
    )


def _known_capabilities(conn: DatabaseConnection, project_id: str) -> list[dict[str, Any]]:
    global_capabilities = [row for row in list_capabilities(conn) if row["project_id"] is None]
    capabilities = [*global_capabilities, *list_capabilities(conn, project_id)]
    return [
        {
            "name": row["name"],
            "kind": row["kind"],
            "status": row["status"],
            "scope": row["scope"],
            "risk_level": row["risk_level"],
            "approval_required": bool(row["approval_required"]),
        }
        for row in capabilities
    ]


def _parse_sprint_response(
    content: str,
    *,
    project_id: str,
    package_id: str,
    revision_id: str,
) -> tuple[dict[str, Any], _Validation]:
    data, failures = _parse_json_object(content)
    if failures:
        return {"blockers": failures}, _Validation(False, failures)
    if data.get("status") == "requires_further_parent_split":
        reason = data.get("reason")
        if not isinstance(reason, str) or not reason.strip():
            reason = "sprint planner reported that candidate parents are too broad for executable task contracts"
        return {"blockers": [f"requires_further_parent_split: {reason}"]}, _Validation(
            False,
            [f"requires_further_parent_split: {reason}"],
        )
    failures.extend(_require_object(data, "sprint_plan"))
    failures.extend(_require_list_field(data, "task_candidates"))
    failures.extend(_require_object(data, "capability_review"))
    failures.extend(_require_list_field(data, "risks"))
    if data.get("next_action") != "create_draft_sprint_plan":
        failures.append("next_action must be create_draft_sprint_plan")
    plan = data.get("sprint_plan", {})
    if isinstance(plan, dict):
        expected = {
            "project_id": project_id,
            "architecture_package_id": package_id,
            "architecture_revision_id": revision_id,
        }
        for key, value in expected.items():
            if plan.get(key) != value:
                failures.append(f"sprint_plan.{key} expected {value}, got {plan.get(key)}")
        for key in ["goal"]:
            if not isinstance(plan.get(key), str) or not plan[key].strip():
                failures.append(f"sprint_plan.{key} is required")
        if not isinstance(plan.get("number"), int) or plan["number"] < 1:
            failures.append("sprint_plan.number must be a positive integer")
        token_budget = plan.get("token_budget")
        if token_budget is not None and (not isinstance(token_budget, int) or token_budget < 1):
            failures.append("sprint_plan.token_budget must be a positive integer when provided")
    prior_titles: set[str] = set()
    for index, task in enumerate(data.get("task_candidates", []), start=1):
        if not isinstance(task, dict):
            failures.append(f"task_candidates[{index}] must be an object")
            continue
        for key in ["title", "goal", "owner_role"]:
            if not isinstance(task.get(key), str) or not task[key].strip():
                failures.append(f"task_candidates[{index}].{key} is required")
        for key in ["owned_paths", "dependencies", "required_capabilities", "acceptance_criteria", "test_expectations", "risk_notes"]:
            failures.extend(_require_list_field(task, key, prefix=f"task_candidates[{index}]."))
        if not any(failure.startswith(f"task_candidates[{index}].") for failure in failures):
            contract = validate_parent_task_contract(
                title=task["title"],
                goal=task["goal"],
                owned_paths=task["owned_paths"],
                acceptance_criteria=task["acceptance_criteria"],
                test_expectations=task["test_expectations"],
                dependencies=task["dependencies"],
                prior_dependency_titles=prior_titles,
                allow_external_dependencies=False,
            )
            failures.extend(f"task_candidates[{index}].{issue}" for issue in contract.issues)
            prior_titles.add(task["title"])
    return data, _Validation(not failures, failures)


def _candidate_create(sprint_plan_id: str, project_id: str, payload: dict[str, Any]) -> SprintTaskCandidateCreate:
    team_boundary_id = payload.get("team_boundary_id") or None
    return SprintTaskCandidateCreate(
        sprint_plan_id=sprint_plan_id,
        project_id=project_id,
        title=payload["title"],
        goal=payload["goal"],
        owner_role=payload["owner_role"],
        team_boundary_id=team_boundary_id,
        owned_paths=payload["owned_paths"],
        dependencies=payload.get("dependencies", []),
        required_capabilities=payload.get("required_capabilities", []),
        acceptance_criteria=payload["acceptance_criteria"],
        test_expectations=payload["test_expectations"],
        risk_notes=payload.get("risk_notes", []),
    )


def _latest_architecture_revision(conn: DatabaseConnection, project_id: str) -> sqlite3.Row | None:
    revisions = list_architecture_package_revisions(conn, project_id=project_id)
    if not revisions:
        return None
    return revisions[-1]


def _next_sprint_number(conn: DatabaseConnection, project_id: str) -> int:
    plans = list_sprint_plans(conn, project_id=project_id)
    if not plans:
        return 1
    return max(int(plan["number"]) for plan in plans) + 1


def _parse_json_object(content: str) -> tuple[dict[str, Any], list[str]]:
    try:
        data = json.loads(_strip_json_fence(content))
    except json.JSONDecodeError as exc:
        return {}, [f"invalid_json: {exc.msg}"]
    if not isinstance(data, dict):
        return {}, ["output must be a JSON object"]
    return data, []


def _strip_json_fence(content: str) -> str:
    text = content.strip()
    if text.startswith("```json") and text.endswith("```"):
        return text.removeprefix("```json").removesuffix("```").strip()
    if text.startswith("```") and text.endswith("```"):
        return text.removeprefix("```").removesuffix("```").strip()
    return text


def _require_object(data: dict[str, Any], key: str) -> list[str]:
    if not isinstance(data.get(key), dict):
        return [f"{key} must be an object"]
    return []


def _require_list_field(data: dict[str, Any], key: str, *, prefix: str = "") -> list[str]:
    if not isinstance(data.get(key), list):
        return [f"{prefix}{key} must be a list"]
    return []
