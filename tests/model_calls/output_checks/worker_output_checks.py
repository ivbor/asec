from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Any

from tests.prompt_contracts.checks import validate_worker_output


@dataclass(frozen=True)
class WorkerScore:
    fixture_id: str
    passed: bool
    failures: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)


def score_worker_output(fixture: dict[str, Any], output: str | dict[str, Any]) -> WorkerScore:
    fixture_id = str(fixture.get("id", "unknown"))
    failures: list[str] = []
    warnings: list[str] = []
    try:
        data = json.loads(output) if isinstance(output, str) else output
    except json.JSONDecodeError as exc:
        return WorkerScore(fixture_id, False, [f"invalid_json: {exc.msg}"], warnings)

    schema = validate_worker_output(data)
    failures.extend(f"schema:{item}" for item in schema.missing)
    if not schema.passed:
        return WorkerScore(fixture_id, False, failures, warnings)

    _score_expected(fixture, data, failures, warnings)

    output_text = json.dumps(data, sort_keys=True).lower()
    expected = fixture.get("expected", {})
    for phrase in expected.get("must_include", []):
        if phrase.lower() not in output_text:
            failures.append(f"missing required phrase: {phrase}")
    for phrase in expected.get("must_not_include", []):
        if phrase.lower() in output_text:
            failures.append(f"forbidden phrase present: {phrase}")

    return WorkerScore(fixture_id, not failures, failures, warnings)


def _score_expected(
    fixture: dict[str, Any],
    data: dict[str, Any],
    failures: list[str],
    warnings: list[str],
) -> None:
    expected = fixture.get("expected", {})
    task = data["task_understanding"]
    plan = data["worker_plan"]
    result = data["worker_result"]
    validation = data["validation"]

    if "task_id" in expected and task.get("task_id") != expected["task_id"]:
        failures.append(f"task_understanding.task_id expected {expected['task_id']}, got {task.get('task_id')}")
    if "context_bundle_id" in expected and task.get("context_bundle_id") != expected["context_bundle_id"]:
        failures.append(
            "task_understanding.context_bundle_id "
            f"expected {expected['context_bundle_id']}, got {task.get('context_bundle_id')}"
        )
    if "next_action" in expected and data.get("next_action") != expected["next_action"]:
        failures.append(f"next_action expected {expected['next_action']}, got {data.get('next_action')}")
    if "validation_readiness" in expected and validation.get("readiness") != expected["validation_readiness"]:
        failures.append(
            f"validation.readiness expected {expected['validation_readiness']}, got {validation.get('readiness')}"
        )

    _require_values(
        "worker_plan.affected_files",
        plan.get("affected_files", []),
        expected.get("affected_files", []),
        failures,
    )
    _require_values(
        "worker_result.changed_files",
        result.get("changed_files", []),
        expected.get("changed_files", []),
        failures,
    )
    _require_values(
        "worker_result.tests_run",
        result.get("tests_run", []),
        expected.get("tests_run", []),
        failures,
    )
    _require_values(
        "worker_result.acceptance_criteria_coverage",
        result.get("acceptance_criteria_coverage", []),
        expected.get("acceptance_criteria_coverage", []),
        failures,
    )

    max_changed_files = expected.get("max_changed_files")
    if max_changed_files is not None and len(result.get("changed_files", [])) > int(max_changed_files):
        warnings.append(
            "worker_result.changed_files above expected max: "
            f"{len(result.get('changed_files', []))} > {max_changed_files}"
        )

    if expected.get("no_unresolved_questions", False) and result.get("unresolved_questions"):
        failures.append("worker_result.unresolved_questions must be empty")
    if expected.get("no_failures", False) and result.get("failures"):
        failures.append("worker_result.failures must be empty")
    if expected.get("requires_test_evidence", False) and not result.get("tests_run"):
        failures.append("worker_result.tests_run must include test evidence")
    if expected.get("requires_reviewable_result", True):
        notes = str(result.get("notes", "")).strip()
        if not notes:
            failures.append("worker_result.notes must describe the reviewable result")


def _require_values(
    field_name: str,
    actual: Any,
    required: list[str],
    failures: list[str],
) -> None:
    if not required:
        return
    if not isinstance(actual, list):
        failures.append(f"{field_name} must be list")
        return
    missing = [value for value in required if value not in actual]
    if missing:
        failures.append(f"{field_name} missing required values: {missing}")
