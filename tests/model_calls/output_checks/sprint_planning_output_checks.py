from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Any

from asec.planning.models import SprintPlanCreate, SprintTaskCandidateCreate
from tests.prompt_contracts.checks import validate_sprint_planner_output


@dataclass(frozen=True)
class SprintPlanningScore:
    fixture_id: str
    passed: bool
    failures: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)


def score_sprint_planning_output(fixture: dict[str, Any], output: str | dict[str, Any]) -> SprintPlanningScore:
    fixture_id = str(fixture.get("id", "unknown"))
    failures: list[str] = []
    warnings: list[str] = []
    try:
        data = json.loads(output) if isinstance(output, str) else output
    except json.JSONDecodeError as exc:
        return SprintPlanningScore(fixture_id, False, [f"invalid_json: {exc.msg}"], warnings)

    schema = validate_sprint_planner_output(data)
    failures.extend(f"schema:{item}" for item in schema.missing)
    if not schema.passed:
        return SprintPlanningScore(fixture_id, False, failures, warnings)

    _validate_model_payload(data, failures)
    _score_expected(fixture, data, failures)

    output_text = json.dumps(data, sort_keys=True).lower()
    expected = fixture.get("expected", {})
    for phrase in expected.get("must_include", []):
        if phrase.lower() not in output_text:
            failures.append(f"missing required phrase: {phrase}")
    for phrase in expected.get("must_not_include", []):
        if phrase.lower() in output_text:
            failures.append(f"forbidden phrase present: {phrase}")

    return SprintPlanningScore(fixture_id, not failures, failures, warnings)


def _validate_model_payload(data: dict[str, Any], failures: list[str]) -> None:
    plan = data["sprint_plan"]
    try:
        SprintPlanCreate(
            project_id=plan["project_id"],
            architecture_package_id=plan["architecture_package_id"],
            architecture_revision_id=plan["architecture_revision_id"],
            number=plan["number"],
            goal=plan["goal"],
            capacity_budget=plan.get("capacity_budget"),
            token_budget=plan.get("token_budget"),
        ).validate()
    except (TypeError, ValueError) as exc:
        failures.append(f"sprint_plan invalid: {exc}")

    for index, task in enumerate(data["task_candidates"]):
        try:
            SprintTaskCandidateCreate(
                sprint_plan_id="draft-sprint-plan",
                project_id=plan["project_id"],
                title=task["title"],
                goal=task["goal"],
                owner_role=task["owner_role"],
                owned_paths=task["owned_paths"],
                acceptance_criteria=task["acceptance_criteria"],
                test_expectations=task["test_expectations"],
                team_boundary_id=task.get("team_boundary_id") or None,
                dependencies=task.get("dependencies", []),
                required_capabilities=task.get("required_capabilities", []),
                risk_notes=task.get("risk_notes", []),
            ).validate()
        except (TypeError, ValueError) as exc:
            failures.append(f"task_candidates[{index}] invalid: {exc}")


def _score_expected(fixture: dict[str, Any], data: dict[str, Any], failures: list[str]) -> None:
    expected = fixture.get("expected", {})
    plan = data["sprint_plan"]
    for key in ["project_id", "architecture_package_id", "architecture_revision_id", "number"]:
        if key in expected and plan.get(key) != expected[key]:
            failures.append(f"sprint_plan.{key} expected {expected[key]}, got {plan.get(key)}")
    if "next_action" in expected and data.get("next_action") != expected["next_action"]:
        failures.append(f"next_action expected {expected['next_action']}, got {data.get('next_action')}")
    min_tasks = int(expected.get("min_tasks", 0))
    max_tasks = expected.get("max_tasks")
    task_count = len(data["task_candidates"])
    if task_count < min_tasks:
        failures.append(f"expected at least {min_tasks} task candidates, got {task_count}")
    if max_tasks is not None and task_count > int(max_tasks):
        failures.append(f"expected at most {max_tasks} task candidates, got {task_count}")
    if "exact_tasks" in expected and task_count != int(expected["exact_tasks"]):
        failures.append(f"expected exactly {expected['exact_tasks']} task candidates, got {task_count}")
    required_capabilities = set(expected.get("required_capabilities", []))
    output_capabilities = {
        capability
        for task in data["task_candidates"]
        for capability in task.get("required_capabilities", [])
    }
    missing = sorted(required_capabilities - output_capabilities)
    if missing:
        failures.append(f"missing required capabilities: {', '.join(missing)}")
    required_paths = set(expected.get("owned_paths", []))
    output_paths = [path for task in data["task_candidates"] for path in task.get("owned_paths", [])]
    missing_paths = [
        required_path
        for required_path in sorted(required_paths)
        if not any(path == required_path or path.startswith(f"{required_path}/") for path in output_paths)
    ]
    if missing_paths:
        failures.append(f"missing owned paths: {', '.join(missing_paths)}")
    for group in expected.get("grouped_owned_paths", []):
        if not _paths_in_same_task(data["task_candidates"], group):
            failures.append(f"expected owned paths grouped in one task: {', '.join(group)}")
    for group in expected.get("separate_owned_paths", []):
        if not _paths_in_separate_tasks(data["task_candidates"], group):
            failures.append(f"expected owned paths in separate tasks: {', '.join(group)}")


def _paths_in_same_task(tasks: list[dict[str, Any]], expected_paths: list[str]) -> bool:
    return any(all(_task_has_path(task, path) for path in expected_paths) for task in tasks)


def _paths_in_separate_tasks(tasks: list[dict[str, Any]], expected_paths: list[str]) -> bool:
    task_indexes = []
    for path in expected_paths:
        matches = [index for index, task in enumerate(tasks) if _task_has_path(task, path)]
        if not matches:
            return False
        task_indexes.append(matches[0])
    return len(set(task_indexes)) == len(expected_paths)


def _task_has_path(task: dict[str, Any], expected_path: str) -> bool:
    return any(
        path == expected_path or path.startswith(f"{expected_path}/") or expected_path.startswith(f"{path}/")
        for path in task.get("owned_paths", [])
    )
