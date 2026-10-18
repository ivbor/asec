from __future__ import annotations

from asec.storage.types import DatabaseConnection

import hashlib
import json
import sqlite3
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING, Any

from asec.control.models import ProjectCreate, TaskCreate
from asec.control.projects import create_project
from asec.control.tasks import create_task
from asec.control.storage.repositories.tasks import find_task_by_project_title_goal
from asec.planning.pm import answer_interview_turn, list_interview_turns
from asec.planning.requirements import approve_requirements, check_completeness
from asec.monitoring.artifacts import read_artifact, write_artifact
from asec.monitoring.storage.repositories.artifacts import get_artifact
from asec.policies import ProductScenarioRun, evaluate_product_scenario, product_mvp_scenarios, scenario_task
from asec.runtime.config import Config
from asec.tools.allowlist import list_test_command_allowlist_requests
from asec.worker.storage.repositories import workers as worker_repo

if TYPE_CHECKING:
    from asec.graph.main import MainTickResult


@dataclass(frozen=True)
class ProductAcceptanceSuiteOptions:
    repo_path: str
    project_id: str | None = None
    project_name: str = "ASEC product validation"
    project_description: str = "Product acceptance run against a real repository."
    owned_paths: list[str] = field(default_factory=lambda: ["pkg", "tests"])
    actor: str = "product_validator"
    max_tool_rounds: int = 3
    enforce_tool_loop: bool = True
    isolate_worktrees: bool = False
    architecture_client_factory: Any | None = None
    engineering_lead_client_factory: Any | None = None
    sprint_planner_client_factory: Any | None = None
    pm_answers: dict[str, str] | None = None
    approve_requirements: bool = False

    def validate(self) -> "ProductAcceptanceSuiteOptions":
        repo_path = Path(self.repo_path).expanduser()
        if not repo_path.exists() or not repo_path.is_dir():
            raise ValueError(f"product acceptance repository must be an existing directory: {self.repo_path}")
        if not self.owned_paths:
            raise ValueError("product acceptance requires at least one owned path")
        for owned_path in self.owned_paths:
            path = Path(owned_path)
            if path.is_absolute() or ".." in path.parts:
                raise ValueError(f"owned path must be relative to the repository: {owned_path}")
        if self.max_tool_rounds < 1:
            raise ValueError("max_tool_rounds must be at least 1")
        if self.pm_answers is not None:
            if not isinstance(self.pm_answers, dict) or any(
                not isinstance(question, str) or not isinstance(answer, str) or not answer.strip()
                for question, answer in self.pm_answers.items()
            ):
                raise ValueError("pm_answers must map non-empty questions to non-empty answers")
        return self


@dataclass(frozen=True)
class ProductAcceptanceSuiteResult:
    project_id: str
    task_ids: list[str]
    tick_results: list["MainTickResult"]
    validation: ProductScenarioRun
    repository_evidence: dict[str, list[str]] = field(default_factory=dict)
    pending_allowlist_requests: list[dict[str, Any]] = field(default_factory=list)
    artifact_ref: str | None = None

    def to_dict(self) -> dict[str, object]:
        return {
            "project_id": self.project_id,
            "task_ids": self.task_ids,
            "tick_results": [result.to_dict() for result in self.tick_results],
            "validation": self.validation.to_dict(),
            "repository_evidence": self.repository_evidence,
            "pending_allowlist_requests": self.pending_allowlist_requests,
            "artifact_ref": self.artifact_ref,
        }


def collect_product_scenario_run(
    conn: DatabaseConnection,
    config: Config,
    *,
    project_id: str | None = None,
) -> ProductScenarioRun:
    records = _latest_scenario_records(conn, config, project_id=project_id)
    results = [
        evaluate_product_scenario(
            scenario,
            result=records.get(scenario.id, {}).get("result"),
            node_status=records.get(scenario.id, {}).get("node_status"),
        )
        for scenario in product_mvp_scenarios()
    ]
    return ProductScenarioRun(
        satisfied=all(result.satisfied for result in results),
        results=results,
    )


async def run_product_acceptance_suite_async(
    conn: DatabaseConnection,
    config: Config,
    *,
    options: ProductAcceptanceSuiteOptions,
    client_factory: Any,
    team_lead_client_factory: Any,
) -> ProductAcceptanceSuiteResult:
    from asec.graph.main import run_main_tick_async

    options.validate()
    project_id = options.project_id or create_project(
        conn,
        config,
        ProjectCreate(
            name=options.project_name,
            description=options.project_description,
            repo_path=str(Path(options.repo_path).resolve()),
            owner=options.actor,
            project_kind="product_validation",
        ),
        actor=options.actor,
    )
    conn.commit()
    task_ids: list[str] = []
    tick_results: list[MainTickResult] = []
    repository_evidence: dict[str, list[str]] = {}
    planning_factories = (
        options.architecture_client_factory,
        options.engineering_lead_client_factory,
        options.sprint_planner_client_factory,
    )
    tick_results.append(
        await run_main_tick_async(
            conn,
            config,
            project_id=project_id,
            actor=options.actor,
            architecture_client_factory=options.architecture_client_factory,
            engineering_lead_client_factory=options.engineering_lead_client_factory,
            sprint_planner_client_factory=options.sprint_planner_client_factory,
        )
    )
    conn.commit()
    if options.pm_answers:
        for _ in range(10):
            applied_count = _apply_pm_answers(conn, config, project_id, options.pm_answers, actor=options.actor)
            if check_completeness(conn, project_id)["complete"] or applied_count == 0:
                break
            tick_results.append(
                await run_main_tick_async(
                    conn,
                    config,
                    project_id=project_id,
                    actor=options.actor,
                    architecture_client_factory=options.architecture_client_factory,
                    engineering_lead_client_factory=options.engineering_lead_client_factory,
                    sprint_planner_client_factory=options.sprint_planner_client_factory,
                )
            )
            conn.commit()
        if options.approve_requirements:
            if not check_completeness(conn, project_id)["complete"]:
                raise ValueError("cannot approve requirements while PM answers are incomplete")
            approve_requirements(conn, config, project_id, actor=options.actor)
        conn.commit()
    planning_tick_count = 2 if any(factory is not None for factory in planning_factories) or options.pm_answers else 1
    for _ in range(planning_tick_count - 1):
        tick_results.append(
            await run_main_tick_async(
                conn,
                config,
                project_id=project_id,
                actor=options.actor,
                architecture_client_factory=options.architecture_client_factory,
                engineering_lead_client_factory=options.engineering_lead_client_factory,
                sprint_planner_client_factory=options.sprint_planner_client_factory,
            )
        )
        conn.commit()
    for scenario in product_mvp_scenarios():
        before_snapshot = _repository_snapshot(Path(options.repo_path))
        task_payload = scenario_task(scenario)
        existing_task = find_task_by_project_title_goal(
            conn,
            project_id=project_id,
            title=task_payload["title"],
            goal=task_payload["goal"],
        )
        if existing_task is None:
            task_id = create_task(
                conn,
                config,
                TaskCreate(
                    project_id=project_id,
                    title=task_payload["title"],
                    goal=task_payload["goal"],
                    owner_role="worker",
                    owned_paths=list(options.owned_paths),
                    acceptance_criteria=[
                        f"Product scenario {scenario.id} produces observable useful work.",
                        *scenario.expected_observables,
                    ],
                    test_expectations=["product acceptance verification recorded"],
                ),
                actor=options.actor,
            )
        else:
            task_id = str(existing_task["id"])
        dispatch_task = existing_task is None or str(existing_task["status"]) in {
            "planned",
            "ready",
            "changes_requested",
        }
        conn.commit()
        task_ids.append(task_id)
        tick_results.append(
            await run_main_tick_async(
                conn,
                config,
                project_id=project_id,
                actor=options.actor,
            )
        )
        conn.commit()
        if dispatch_task:
            tick_results.append(
                await run_main_tick_async(
                    conn,
                    config,
                    project_id=project_id,
                    actor=options.actor,
                    dispatch_workers=True,
                    client_factory=client_factory,
                    team_lead_client_factory=team_lead_client_factory,
                    max_workers=1,
                    max_tool_rounds=options.max_tool_rounds,
                    enforce_tool_loop=options.enforce_tool_loop,
                    isolate_worktrees=options.isolate_worktrees,
                    execute_metadata=task_payload["metadata"],
                )
            )
        else:
            tick_results.append(await run_main_tick_async(conn, config, project_id=project_id, actor=options.actor))
        conn.commit()
        after_snapshot = _repository_snapshot(Path(options.repo_path))
        repository_evidence[scenario.id] = _changed_snapshot_paths(before_snapshot, after_snapshot)
    records = _latest_scenario_records(conn, config, project_id=project_id)
    for scenario in product_mvp_scenarios():
        if repository_evidence.get(scenario.id):
            continue
        repository_evidence[scenario.id] = _existing_claimed_paths(
            Path(options.repo_path),
            records.get(scenario.id, {}).get("result"),
        )
    results = [
        evaluate_product_scenario(
            scenario,
            result=records.get(scenario.id, {}).get("result"),
            node_status=records.get(scenario.id, {}).get("node_status"),
            observed_changed_files=repository_evidence.get(scenario.id, []),
        )
        for scenario in product_mvp_scenarios()
    ]
    result = ProductAcceptanceSuiteResult(
        project_id=project_id,
        task_ids=task_ids,
        tick_results=tick_results,
        validation=ProductScenarioRun(satisfied=all(result.satisfied for result in results), results=results),
        repository_evidence=repository_evidence,
        pending_allowlist_requests=list_test_command_allowlist_requests(
            conn,
            project_id=project_id,
            status="requested",
        ),
    )
    artifact_ref = write_artifact(
        conn,
        config,
        "product_validation_report",
        result.to_dict(),
        created_by=options.actor,
        project_id=project_id,
    )
    conn.commit()
    return ProductAcceptanceSuiteResult(
        project_id=result.project_id,
        task_ids=result.task_ids,
        tick_results=result.tick_results,
        validation=result.validation,
        repository_evidence=result.repository_evidence,
        pending_allowlist_requests=result.pending_allowlist_requests,
        artifact_ref=artifact_ref,
    )


def _repository_snapshot(repo_path: Path) -> dict[str, str]:
    snapshot: dict[str, str] = {}
    if not repo_path.exists():
        return snapshot
    for path in repo_path.rglob("*"):
        relative = path.relative_to(repo_path)
        if (
            not path.is_file()
            or any(part in {".git", ".asec", "__pycache__"} for part in relative.parts)
        ):
            continue
        snapshot[str(relative)] = hashlib.sha256(path.read_bytes()).hexdigest()
    return snapshot


def _apply_pm_answers(
    conn: DatabaseConnection,
    config: Config,
    project_id: str,
    answers: dict[str, str],
    *,
    actor: str,
) -> int:
    applied_count = 0
    for turn in list_interview_turns(conn, project_id):
        question = str(turn["question"])
        answer = answers.get(question)
        if answer is not None and not str(turn["answer"] or "").strip():
            answer_interview_turn(conn, config, str(turn["id"]), answer, actor=actor)
            applied_count += 1
    return applied_count


def _changed_snapshot_paths(before: dict[str, str], after: dict[str, str]) -> list[str]:
    return sorted(path for path in set(before) | set(after) if before.get(path) != after.get(path))


def _existing_claimed_paths(repo_path: Path, result: dict[str, Any] | None) -> list[str]:
    if not isinstance(result, dict):
        return []
    observed: list[str] = []
    for raw_path in result.get("changed_files", []):
        path = Path(str(raw_path))
        if path.is_absolute() or ".." in path.parts:
            continue
        if (repo_path / path).is_file():
            observed.append(str(path))
    return sorted(observed)


def _latest_scenario_records(
    conn: DatabaseConnection,
    config: Config,
    *,
    project_id: str | None,
) -> dict[str, dict[str, Any]]:
    clauses: list[str] = []
    params: list[str] = []
    if project_id is not None:
        clauses.append("project_id = ?")
        params.append(project_id)
    records: dict[str, dict[str, Any]] = {}
    for row in worker_repo.list_worker_runs(conn, clauses=clauses, params=params):
        metadata = _json_object(row["metadata"])
        scenario_id = metadata.get("product_scenario_id")
        if not isinstance(scenario_id, str) or not scenario_id:
            continue
        records[scenario_id] = {
            "result": _worker_result_payload(conn, config, row["result_ref"]),
            "node_status": _node_status(row["status"]),
            "worker_run_id": row["id"],
        }
    return records


def _worker_result_payload(conn: DatabaseConnection, config: Config, result_ref: str | None) -> dict[str, Any] | None:
    if result_ref is None:
        return None
    artifact = get_artifact(conn, result_ref)
    if artifact is None:
        return None
    try:
        payload = json.loads(read_artifact(config, artifact["content_ref"]))
    except (OSError, json.JSONDecodeError):
        return None
    return payload if isinstance(payload, dict) else None


def _node_status(status: str) -> str | None:
    if status in {"accepted", "merged"}:
        return "accepted"
    if status in {"reviewed", "submitted_for_review"}:
        return "completed"
    return status or None


def _json_object(value: object) -> dict[str, Any]:
    if isinstance(value, dict):
        return value
    if not isinstance(value, str):
        return {}
    try:
        parsed = json.loads(value)
    except json.JSONDecodeError:
        return {}
    return parsed if isinstance(parsed, dict) else {}
