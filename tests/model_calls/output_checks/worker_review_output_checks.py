from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Any

from tests.prompt_contracts.checks import validate_engineering_lead_worker_review_output


@dataclass(frozen=True)
class WorkerReviewCheck:
    fixture_id: str
    passed: bool
    failures: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)


def check_worker_review_output(fixture: dict[str, Any], output: str | dict[str, Any]) -> WorkerReviewCheck:
    fixture_id = str(fixture.get("id", "unknown"))
    failures: list[str] = []
    warnings: list[str] = []
    try:
        data = json.loads(output) if isinstance(output, str) else output
    except json.JSONDecodeError as exc:
        return WorkerReviewCheck(fixture_id, False, [f"invalid_json: {exc.msg}"], warnings)

    schema = validate_engineering_lead_worker_review_output(data)
    failures.extend(f"schema:{item}" for item in schema.missing)
    if not schema.passed:
        return WorkerReviewCheck(fixture_id, False, failures, warnings)

    _check_expected(fixture, data, failures)
    output_text = json.dumps(data, sort_keys=True).lower()
    expected = fixture.get("expected", {})
    for phrase in expected.get("must_include", []):
        if phrase.lower() not in output_text:
            failures.append(f"missing required phrase: {phrase}")
    for phrase in expected.get("must_not_include", []):
        if phrase.lower() in output_text:
            failures.append(f"forbidden phrase present: {phrase}")

    return WorkerReviewCheck(fixture_id, not failures, failures, warnings)


def _check_expected(fixture: dict[str, Any], data: dict[str, Any], failures: list[str]) -> None:
    expected = fixture.get("expected", {})
    review = data["worker_review"]
    evidence = data["implementation_evidence"]
    acceptance = data["acceptance_criteria_review"]
    boundary = data["boundary_review"]
    recommendation = data["operator_recommendation"]

    for key in ["worker_run_id", "task_id", "verdict"]:
        if key in expected and review.get(key) != expected[key]:
            failures.append(f"worker_review.{key} expected {expected[key]}, got {review.get(key)}")
    if "next_action" in expected and data.get("next_action") != expected["next_action"]:
        failures.append(f"next_action expected {expected['next_action']}, got {data.get('next_action')}")
    if "operator_decision" in expected and recommendation.get("decision") != expected["operator_decision"]:
        failures.append(
            f"operator_recommendation.decision expected {expected['operator_decision']}, "
            f"got {recommendation.get('decision')}"
        )
    if "owned_paths_respected" in expected and boundary.get("owned_paths_respected") is not expected[
        "owned_paths_respected"
    ]:
        failures.append(
            "boundary_review.owned_paths_respected "
            f"expected {expected['owned_paths_respected']}, got {boundary.get('owned_paths_respected')}"
        )

    _require_values(
        "implementation_evidence.changed_files_reviewed",
        evidence.get("changed_files_reviewed", []),
        expected.get("changed_files_reviewed", []),
        failures,
    )
    _require_values(
        "implementation_evidence.tool_request_ids_reviewed",
        evidence.get("tool_request_ids_reviewed", []),
        expected.get("tool_request_ids_reviewed", []),
        failures,
    )
    _require_text_values(
        "implementation_evidence.tests_reviewed",
        evidence.get("tests_reviewed", []),
        expected.get("tests_reviewed", []),
        failures,
    )
    _require_text_values(
        "implementation_evidence.missing_evidence",
        evidence.get("missing_evidence", []),
        expected.get("missing_evidence", []),
        failures,
    )
    _require_values(
        "acceptance_criteria_review.covered",
        acceptance.get("covered", []),
        expected.get("covered_acceptance_criteria", []),
        failures,
    )
    _require_values(
        "acceptance_criteria_review.not_covered",
        acceptance.get("not_covered", []),
        expected.get("not_covered_acceptance_criteria", []),
        failures,
    )

    min_findings = int(expected.get("min_findings", 0))
    findings = review.get("findings", [])
    if len(findings) < min_findings:
        failures.append(f"expected at least {min_findings} findings, got {len(findings)}")
    min_required_changes = int(expected.get("min_required_changes", 0))
    required_changes = review.get("required_changes", [])
    if len(required_changes) < min_required_changes:
        failures.append(f"expected at least {min_required_changes} required changes, got {len(required_changes)}")


def _require_values(field_name: str, actual: Any, required: list[str], failures: list[str]) -> None:
    if not required:
        return
    if not isinstance(actual, list):
        failures.append(f"{field_name} must be list")
        return
    missing = [value for value in required if value not in actual]
    if missing:
        failures.append(f"{field_name} missing required values: {missing}")


def _require_text_values(field_name: str, actual: Any, required: list[str], failures: list[str]) -> None:
    if not required:
        return
    if not isinstance(actual, list):
        failures.append(f"{field_name} must be list")
        return
    actual_text = [str(value).lower() for value in actual]
    missing = []
    for value in required:
        expected = value.lower()
        if not any(expected in item for item in actual_text):
            missing.append(value)
    if missing:
        failures.append(f"{field_name} missing required values: {missing}")
