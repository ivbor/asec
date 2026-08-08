from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Any

from tests.prompt_contracts.checks import validate_worker_result_summary_output


@dataclass(frozen=True)
class WorkerResultSummaryCheck:
    fixture_id: str
    passed: bool
    failures: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)


def check_worker_result_summary_output(
    fixture: dict[str, Any],
    output: str | dict[str, Any],
) -> WorkerResultSummaryCheck:
    fixture_id = str(fixture.get("id", "unknown"))
    failures: list[str] = []
    warnings: list[str] = []
    try:
        data = json.loads(output) if isinstance(output, str) else output
    except json.JSONDecodeError as exc:
        return WorkerResultSummaryCheck(fixture_id, False, [f"invalid_json: {exc.msg}"], warnings)

    schema = validate_worker_result_summary_output(data)
    failures.extend(f"schema:{item}" for item in schema.missing)
    if not schema.passed:
        return WorkerResultSummaryCheck(fixture_id, False, failures, warnings)

    _check_expected(fixture, data, failures)
    output_text = json.dumps(data, sort_keys=True).lower()
    expected = fixture.get("expected", {})
    for phrase in expected.get("must_include", []):
        if phrase.lower() not in output_text:
            failures.append(f"missing required phrase: {phrase}")
    for phrase in expected.get("must_not_include", []):
        if phrase.lower() in output_text:
            failures.append(f"forbidden phrase present: {phrase}")

    return WorkerResultSummaryCheck(fixture_id, not failures, failures, warnings)


def _check_expected(fixture: dict[str, Any], data: dict[str, Any], failures: list[str]) -> None:
    expected = fixture.get("expected", {})
    summary = data["result_summary"]
    evidence = data["evidence_summary"]
    readiness = data["review_readiness"]

    for key in ["worker_run_id", "task_id", "test_status"]:
        if key in expected and summary.get(key) != expected[key]:
            failures.append(f"result_summary.{key} expected {expected[key]}, got {summary.get(key)}")
    if "next_action" in expected and data.get("next_action") != expected["next_action"]:
        failures.append(f"next_action expected {expected['next_action']}, got {data.get('next_action')}")
    if "ready_for_engineering_lead_review" in expected and readiness.get(
        "ready_for_engineering_lead_review"
    ) is not expected["ready_for_engineering_lead_review"]:
        failures.append(
            "review_readiness.ready_for_engineering_lead_review "
            f"expected {expected['ready_for_engineering_lead_review']}, "
            f"got {readiness.get('ready_for_engineering_lead_review')}"
        )

    _require_values(
        "result_summary.changed_files",
        summary.get("changed_files", []),
        expected.get("changed_files", []),
        failures,
    )
    _require_values(
        "result_summary.tests_run",
        summary.get("tests_run", []),
        expected.get("tests_run", []),
        failures,
    )
    _require_values(
        "result_summary.acceptance_criteria_coverage",
        summary.get("acceptance_criteria_coverage", []),
        expected.get("acceptance_criteria_coverage", []),
        failures,
    )
    _require_values(
        "result_summary.failures",
        summary.get("failures", []),
        expected.get("failures", []),
        failures,
    )
    _require_values(
        "result_summary.unresolved_questions",
        summary.get("unresolved_questions", []),
        expected.get("unresolved_questions", []),
        failures,
    )
    _require_values(
        "evidence_summary.tool_request_ids",
        evidence.get("tool_request_ids", []),
        expected.get("tool_request_ids", []),
        failures,
    )
    _require_values(
        "evidence_summary.missing_evidence",
        evidence.get("missing_evidence", []),
        expected.get("missing_evidence", []),
        failures,
    )


def _require_values(field_name: str, actual: Any, required: list[str], failures: list[str]) -> None:
    if not required:
        return
    if not isinstance(actual, list):
        failures.append(f"{field_name} must be list")
        return
    missing = [value for value in required if value not in actual]
    if missing:
        failures.append(f"{field_name} missing required values: {missing}")
