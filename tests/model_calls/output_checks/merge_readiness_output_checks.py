from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Any

from tests.prompt_contracts.checks import validate_engineering_lead_merge_readiness_output


@dataclass(frozen=True)
class MergeReadinessCheck:
    fixture_id: str
    passed: bool
    failures: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)


def check_merge_readiness_output(fixture: dict[str, Any], output: str | dict[str, Any]) -> MergeReadinessCheck:
    fixture_id = str(fixture.get("id", "unknown"))
    failures: list[str] = []
    warnings: list[str] = []
    try:
        data = json.loads(output) if isinstance(output, str) else output
    except json.JSONDecodeError as exc:
        return MergeReadinessCheck(fixture_id, False, [f"invalid_json: {exc.msg}"], warnings)

    schema = validate_engineering_lead_merge_readiness_output(data)
    failures.extend(f"schema:{item}" for item in schema.missing)
    if not schema.passed:
        return MergeReadinessCheck(fixture_id, False, failures, warnings)

    _check_expected(fixture, data, failures)
    output_text = json.dumps(data, sort_keys=True).lower()
    expected = fixture.get("expected", {})
    for phrase in expected.get("must_include", []):
        if phrase.lower() not in output_text:
            failures.append(f"missing required phrase: {phrase}")
    for phrase in expected.get("must_not_include", []):
        if phrase.lower() in output_text:
            failures.append(f"forbidden phrase present: {phrase}")

    return MergeReadinessCheck(fixture_id, not failures, failures, warnings)


def _check_expected(fixture: dict[str, Any], data: dict[str, Any], failures: list[str]) -> None:
    expected = fixture.get("expected", {})
    review = data["merge_readiness_review"]
    evidence = data["evidence_review"]
    triage = data["failure_triage_recommendation"]
    validation = data["post_merge_validation_recommendation"]

    for key in ["merge_readiness_check_id", "worker_run_id", "task_id", "recommendation"]:
        if key in expected and review.get(key) != expected[key]:
            failures.append(f"merge_readiness_review.{key} expected {expected[key]}, got {review.get(key)}")
    if "next_action" in expected and data.get("next_action") != expected["next_action"]:
        failures.append(f"next_action expected {expected['next_action']}, got {data.get('next_action')}")
    if "create_failure_reports" in expected and triage.get("create_failure_reports") is not expected[
        "create_failure_reports"
    ]:
        failures.append(
            "failure_triage_recommendation.create_failure_reports "
            f"expected {expected['create_failure_reports']}, got {triage.get('create_failure_reports')}"
        )
    if "reconciliation_needed" in expected and triage.get("reconciliation_needed") is not expected[
        "reconciliation_needed"
    ]:
        failures.append(
            "failure_triage_recommendation.reconciliation_needed "
            f"expected {expected['reconciliation_needed']}, got {triage.get('reconciliation_needed')}"
        )
    if "post_merge_validation_required" in expected and validation.get("required") is not expected[
        "post_merge_validation_required"
    ]:
        failures.append(
            "post_merge_validation_recommendation.required "
            f"expected {expected['post_merge_validation_required']}, got {validation.get('required')}"
        )

    _require_values(
        "evidence_review.required_test_evidence_reviewed",
        evidence.get("required_test_evidence_reviewed", []),
        expected.get("required_test_evidence_reviewed", []),
        failures,
    )
    _require_values(
        "evidence_review.missing_evidence",
        evidence.get("missing_evidence", []),
        expected.get("missing_evidence", []),
        failures,
    )
    _require_values(
        "failure_triage_recommendation.expected_failure_classes",
        triage.get("expected_failure_classes", []),
        expected.get("expected_failure_classes", []),
        failures,
    )
    _require_values(
        "post_merge_validation_recommendation.commands_to_run",
        validation.get("commands_to_run", []),
        expected.get("commands_to_run", []),
        failures,
    )

    min_findings = int(expected.get("min_findings", 0))
    findings = review.get("findings", [])
    if len(findings) < min_findings:
        failures.append(f"expected at least {min_findings} findings, got {len(findings)}")
    min_required_actions = int(expected.get("min_required_actions", 0))
    required_actions = review.get("required_actions", [])
    if len(required_actions) < min_required_actions:
        failures.append(f"expected at least {min_required_actions} required actions, got {len(required_actions)}")


def _require_values(field_name: str, actual: Any, required: list[str], failures: list[str]) -> None:
    if not required:
        return
    if not isinstance(actual, list):
        failures.append(f"{field_name} must be list")
        return
    missing = [value for value in required if value not in actual]
    if missing:
        failures.append(f"{field_name} missing required values: {missing}")
