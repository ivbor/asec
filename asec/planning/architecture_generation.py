from __future__ import annotations

from asec.storage.types import DatabaseConnection

import json
import sqlite3
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from asec.model_clients.base import ModelClient, ModelRequest, ModelResponse
from asec.model_clients.errors import ModelErrorClassification, classify_model_response
from asec.model_clients.invocation_events import record_model_call_invocation
from asec.model_clients.runtime_ledger import complete_model_with_runtime_ledger
from asec.runtime.config import Config
from asec.control.storage.repositories.projects import get_project
from asec.tracing import TraceContext

from .architecture import create_architecture_decision, create_architecture_package, list_architecture_packages
from .architecture_reviews import create_architecture_review
from .models import ArchitectureDecisionCreate, ArchitecturePackageCreate, ArchitectureReviewCreate, TeamBoundaryCreate
from .requirements import get_requirements
from .requirements_history import list_requirements_history
from .team_boundaries import create_team_boundary
from .pm import list_interview_turns


@dataclass(frozen=True)
class ArchitectureGenerationResult:
    status: str
    summary: str
    package_id: str | None = None
    decision_ids: list[str] = field(default_factory=list)
    team_boundary_ids: list[str] = field(default_factory=list)
    review_id: str | None = None
    model_invocation_ids: list[str] = field(default_factory=list)
    blockers: list[str] = field(default_factory=list)
    questions_for_pm: list[str] = field(default_factory=list)


@dataclass(frozen=True)
class _Validation:
    passed: bool
    failures: list[str]


async def generate_architecture_from_model(
    conn: DatabaseConnection,
    config: Config,
    *,
    project_id: str,
    architect_client: ModelClient,
    engineering_lead_client: ModelClient,
    actor: str = "architecture_council",
    allow_existing_package: bool = False,
) -> ArchitectureGenerationResult:
    existing = list_architecture_packages(conn, project_id)
    if existing and not allow_existing_package:
        latest = existing[-1]
        return ArchitectureGenerationResult(
            status="skipped",
            summary="Architecture package already exists; waiting for review or human approval.",
            package_id=latest["id"],
        )

    architect_response, architect_invocation_id, architect_payload, architect_error = await _call_architect(
        conn,
        config,
        project_id=project_id,
        client=architect_client,
    )
    if architect_error.error_class != "none":
        return ArchitectureGenerationResult(
            status="blocked",
            summary="Architecture proposal model output was not usable.",
            model_invocation_ids=[architect_invocation_id],
            blockers=[architect_error.reason, *architect_payload.get("blockers", [])],
        )

    package_id = create_architecture_package(
        conn,
        config,
        _package_create(project_id, architect_payload["architecture_package"]),
        actor=actor,
    )
    decision_ids = [
        create_architecture_decision(conn, config, _decision_create(project_id, adr), actor=actor)
        for adr in architect_payload.get("adrs", [])
    ]
    team_boundary_ids = [
        create_team_boundary(conn, config, _team_boundary_create(package_id, boundary), actor=actor)
        for boundary in architect_payload.get("team_boundaries", [])
    ]

    lead_response, lead_invocation_id, lead_payload, lead_error = await _call_engineering_lead(
        conn,
        config,
        project_id=project_id,
        package_id=package_id,
        architect_payload=architect_payload,
        client=engineering_lead_client,
    )
    invocation_ids = [architect_invocation_id, lead_invocation_id]
    if lead_error.error_class != "none":
        return ArchitectureGenerationResult(
            status="blocked",
            summary="Engineering-lead architecture review model output was not usable.",
            package_id=package_id,
            decision_ids=decision_ids,
            team_boundary_ids=team_boundary_ids,
            model_invocation_ids=invocation_ids,
            blockers=[lead_error.reason, *lead_payload.get("blockers", [])],
        )

    review = lead_payload["review"]
    review_id = create_architecture_review(
        conn,
        config,
        ArchitectureReviewCreate(
            architecture_package_id=package_id,
            reviewer_role=review["reviewer_role"],
            verdict=review["verdict"],
            findings=review.get("findings", []),
            required_changes=review.get("required_changes", []),
            risks=review.get("risks", []),
        ),
        actor="engineering_lead",
    )
    return ArchitectureGenerationResult(
        status="done",
        summary="Architecture package, ADRs, team boundaries, and engineering-lead review were generated.",
        package_id=package_id,
        decision_ids=decision_ids,
        team_boundary_ids=team_boundary_ids,
        review_id=review_id,
        model_invocation_ids=invocation_ids,
        blockers=lead_payload.get("sprint_planning_readiness", {}).get("blockers", []),
        questions_for_pm=lead_payload.get("questions_for_pm", []),
    )


async def _call_architect(
    conn: DatabaseConnection,
    config: Config,
    *,
    project_id: str,
    client: ModelClient,
) -> tuple[ModelResponse, str, dict[str, Any], ModelErrorClassification]:
    system_prompt = (config.prompts_dir / "software_architect.md").read_text(encoding="utf-8")
    prompt = _architect_prompt(conn, project_id)
    invocation_id = str(uuid.uuid4())
    trace_context = TraceContext(project_id=project_id).with_model_invocation(invocation_id)
    request = ModelRequest(
        system_prompt=system_prompt,
        prompt=prompt,
        working_directory=str(_project_working_directory(conn, config, project_id)),
        metadata={"role": "software_architect", "model_call": "architecture_runtime"},
    )
    response = await complete_model_with_runtime_ledger(
        conn,
        config,
        client,
        request,
        context=trace_context,
        actor="architecture_council",
        role="software_architect",
        operation="architecture_runtime",
        source="model.software_architect",
        fallback_model="software-architect-client",
        metadata={"project_id": project_id},
    )
    payload, validation = _parse_architect_response(response.content)
    error = classify_model_response(response, validation=validation)
    _record_invocation(
        conn,
        config,
        role="software_architect",
        project_id=project_id,
        system_prompt=system_prompt,
        prompt=prompt,
        response=response,
        model_error=error,
        invocation_id=invocation_id,
        trace_context=trace_context,
    )
    return response, invocation_id, payload, error


async def _call_engineering_lead(
    conn: DatabaseConnection,
    config: Config,
    *,
    project_id: str,
    package_id: str,
    architect_payload: dict[str, Any],
    client: ModelClient,
) -> tuple[ModelResponse, str, dict[str, Any], ModelErrorClassification]:
    system_prompt = (config.prompts_dir / "engineering_lead.md").read_text(encoding="utf-8")
    prompt = _engineering_lead_prompt(package_id, architect_payload)
    invocation_id = str(uuid.uuid4())
    trace_context = TraceContext(project_id=project_id).with_model_invocation(invocation_id)
    request = ModelRequest(
        system_prompt=system_prompt,
        prompt=prompt,
        working_directory=str(_project_working_directory(conn, config, project_id)),
        metadata={"role": "engineering_lead", "model_call": "architecture_runtime"},
    )
    response = await complete_model_with_runtime_ledger(
        conn,
        config,
        client,
        request,
        context=trace_context,
        actor="engineering_lead",
        role="engineering_lead",
        operation="architecture_review_runtime",
        source="model.engineering_lead",
        fallback_model="engineering-lead-client",
        metadata={"project_id": project_id, "package_id": package_id},
    )
    payload, validation = _parse_engineering_lead_response(response.content)
    error = classify_model_response(response, validation=validation)
    _record_invocation(
        conn,
        config,
        role="engineering_lead",
        project_id=project_id,
        system_prompt=system_prompt,
        prompt=prompt,
        response=response,
        model_error=error,
        invocation_id=invocation_id,
        trace_context=trace_context,
    )
    return response, invocation_id, payload, error


def _architect_prompt(conn: DatabaseConnection, project_id: str) -> str:
    requirements = get_requirements(conn, project_id)
    history = list_requirements_history(conn, project_id)
    latest_history_id = history[-1]["id"] if history else None
    return json.dumps(
        {
            "project_id": project_id,
            "project_context": _project_context(conn, project_id),
            "architecture_pm_clarifications": [
                {
                    "question": turn["question"],
                    "answer": turn["answer"],
                }
                for turn in list_interview_turns(conn, project_id)
                if str(turn["source"]).startswith("architecture_council:") and turn["answer"] is not None
            ],
            "requirements_history_id": latest_history_id,
            "requirements": {
                "summary": requirements["summary"],
                "approval_status": requirements["approval_status"],
                "target_users": _json_list(requirements["target_users"]),
                "core_workflows": _json_list(requirements["core_workflows"]),
                "data_model_expectations": _json_list(requirements["data_model_expectations"]),
                "integrations": _json_list(requirements["integrations"]),
                "acceptance_criteria": _json_list(requirements["acceptance_criteria"]),
                "non_functional_requirements": _json_list(requirements["non_functional_requirements"]),
                "assumptions": _json_list(requirements["assumptions"]),
                "open_questions": _json_list(requirements["open_questions"]),
                "out_of_scope": _json_list(requirements["out_of_scope"]),
            },
            "expected_output": "Return only JSON following the software architect Output Contract.",
        },
        indent=2,
        sort_keys=True,
    )


def _project_working_directory(conn: DatabaseConnection, config: Config, project_id: str) -> Path:
    project = get_project(conn, project_id)
    if project is None:
        return config.root
    return Path(project["repo_path"]).resolve()


def _project_context(conn: DatabaseConnection, project_id: str) -> dict[str, Any]:
    project = get_project(conn, project_id)
    if project is None:
        return {"project_kind": "unknown", "repository_path": None, "target_documents": {}}
    repository_path = Path(project["repo_path"]).resolve()
    documents: dict[str, str] = {}
    for name in ["08_positioning_options.md", "README.md", "README.rst"]:
        path = repository_path / name
        if not path.is_file():
            continue
        documents[name] = path.read_text(encoding="utf-8")[:12000]
    return {
        "project_kind": project["project_kind"],
        "repository_path": str(repository_path),
        "working_directory": str(repository_path),
        "target_documents": documents,
        "instruction": (
            "For product-validation projects, reason about the target repository as the product under review. "
            "Do not substitute ASEC's own product requirements for the target repository's requirements."
        ),
    }


def _engineering_lead_prompt(package_id: str, architect_payload: dict[str, Any]) -> str:
    return json.dumps(
        {
            "architecture_package_id": package_id,
            "architecture_proposal": architect_payload,
            "expected_output": "Return only JSON following the engineering lead architecture review Output Contract.",
        },
        indent=2,
        sort_keys=True,
    )


def _parse_architect_response(content: str) -> tuple[dict[str, Any], _Validation]:
    data, failures = _parse_json_object(content)
    if failures:
        return {"blockers": failures}, _Validation(False, failures)
    failures.extend(_require_object(data, "architecture_package"))
    failures.extend(_require_list_field(data, "adrs"))
    failures.extend(_require_list_field(data, "team_boundaries"))
    failures.extend(_require_object(data, "approval_readiness"))
    if data.get("next_action") != "request_engineering_lead_review":
        failures.append("next_action must be request_engineering_lead_review")
    package = data.get("architecture_package", {})
    if isinstance(package, dict):
        for key in [
            "summary",
            "stack_direction",
            "data_model_direction",
            "testing_strategy",
        ]:
            if not isinstance(package.get(key), str) or not package[key].strip():
                failures.append(f"architecture_package.{key} is required")
        for key in [
            "api_boundaries",
            "security_assumptions",
            "deployment_assumptions",
            "observability_assumptions",
            "integration_list",
        ]:
            failures.extend(_require_list_field(package, key, prefix="architecture_package."))
    for index, adr in enumerate(data.get("adrs", []), start=1):
        if not isinstance(adr, dict):
            failures.append(f"adrs[{index}] must be an object")
            continue
        for key in ["title", "context", "decision", "consequences", "owner", "status"]:
            if not isinstance(adr.get(key), str) or not adr[key].strip():
                failures.append(f"adrs[{index}].{key} is required")
        failures.extend(_require_list_field(adr, "alternatives_considered", prefix=f"adrs[{index}]."))
    return data, _Validation(not failures, failures)


def _parse_engineering_lead_response(content: str) -> tuple[dict[str, Any], _Validation]:
    data, failures = _parse_json_object(content)
    if failures:
        return {"blockers": failures}, _Validation(False, failures)
    failures.extend(_require_object(data, "review"))
    failures.extend(_require_object(data, "sprint_planning_readiness"))
    if data.get("next_action") not in {"operator_decision", "operator_architecture_approval"}:
        failures.append("next_action must be operator_decision or operator_architecture_approval")
    review = data.get("review", {})
    if isinstance(review, dict):
        for key in ["reviewer_role", "verdict"]:
            if not isinstance(review.get(key), str) or not review[key].strip():
                failures.append(f"review.{key} is required")
        if review.get("reviewer_role") != "engineering_lead":
            failures.append("review.reviewer_role must be engineering_lead")
        for key in ["findings", "required_changes", "risks"]:
            failures.extend(_require_list_field(review, key, prefix="review."))
    for key in ["team_boundary_feedback", "questions_for_pm"]:
        failures.extend(_require_list_field(data, key))
    return data, _Validation(not failures, failures)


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


def _package_create(project_id: str, payload: dict[str, Any]) -> ArchitecturePackageCreate:
    return ArchitecturePackageCreate(
        project_id=project_id,
        summary=payload["summary"],
        stack_direction=payload["stack_direction"],
        data_model_direction=payload["data_model_direction"],
        api_boundaries=payload["api_boundaries"],
        testing_strategy=payload["testing_strategy"],
        deployment_assumptions=payload.get("deployment_assumptions", []),
        security_assumptions=payload["security_assumptions"],
        observability_assumptions=payload.get("observability_assumptions", []),
        integration_list=payload.get("integration_list", []),
    )


def _decision_create(project_id: str, payload: dict[str, Any]) -> ArchitectureDecisionCreate:
    return ArchitectureDecisionCreate(
        project_id=project_id,
        title=payload["title"],
        context=payload["context"],
        decision=payload["decision"],
        consequences=payload["consequences"],
        alternatives_considered=payload["alternatives_considered"],
        owner=payload.get("owner", "architect"),
        status=payload.get("status", "proposed"),
    )


def _team_boundary_create(package_id: str, payload: dict[str, Any]) -> TeamBoundaryCreate:
    return TeamBoundaryCreate(
        architecture_package_id=package_id,
        name=payload["name"],
        responsibilities=payload["responsibilities"],
        owned_paths=payload["owned_paths"],
        interfaces=payload["interfaces"],
        dependencies=payload.get("dependencies", []),
        risks=payload.get("risks", []),
    )


def _record_invocation(
    conn: DatabaseConnection,
    config: Config,
    *,
    role: str,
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
        test_name="architecture_runtime",
        role=role,
        run_name="main_tick",
        fixture={"id": f"runtime_{role}", "inputs": {"project_id": project_id}},
        system_prompt=system_prompt,
        fixture_prompt=prompt,
        response=response,
        model_error=model_error,
        model_invocation_id=invocation_id,
        trace_context=trace_context,
    )


def _json_list(value: Any) -> list[str]:
    if not isinstance(value, str):
        return []
    data = json.loads(value)
    if not isinstance(data, list):
        return []
    return [item for item in data if isinstance(item, str)]


def _require_object(data: dict[str, Any], key: str) -> list[str]:
    if not isinstance(data.get(key), dict):
        return [f"{key} must be an object"]
    return []


def _require_list_field(data: dict[str, Any], key: str, *, prefix: str = "") -> list[str]:
    if not isinstance(data.get(key), list):
        return [f"{prefix}{key} must be a list"]
    return []
