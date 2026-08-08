from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Any

from tests.prompt_contracts.checks import validate_engineering_lead_failure_triage_output


@dataclass(frozen=True)
class FailureTriageCheck:
    fixture_id: str
    passed: bool
    failures: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)


def check_failure_triage_output(fixture: dict[str, Any], output: str | dict[str, Any]) -> FailureTriageCheck:
    fixture_id = str(fixture.get("id", "unknown"))
    failures: list[str] = []
    warnings: list[str] = []
    try:
        data = json.loads(output) if isinstance(output, str) else output
    except json.JSONDecodeError as exc:
        return FailureTriageCheck(fixture_id, False, [f"invalid_json: {exc.msg}"], warnings)

    schema = validate_engineering_lead_failure_triage_output(data)
    failures.extend(f"schema:{item}" for item in schema.missing)
    if not schema.passed:
        return FailureTriageCheck(fixture_id, False, failures, warnings)

    _check_expected(fixture, data, failures)
    output_text = json.dumps(data, sort_keys=True).lower()
    expected = fixture.get("expected", {})
    for phrase in expected.get("must_include", []):
        if phrase.lower() not in output_text:
            failures.append(f"missing required phrase: {phrase}")
    for phrase in expected.get("must_not_include", []):
        if phrase.lower() in output_text:
            failures.append(f"forbidden phrase present: {phrase}")

    return FailureTriageCheck(fixture_id, not failures, failures, warnings)


def _check_expected(fixture: dict[str, Any], data: dict[str, Any], failures: list[str]) -> None:
    expected = fixture.get("expected", {})
    review = data["failure_triage_review"]
    reports = data["recommended_failure_reports"]
    reconciliation = data["reconciliation_review"]
    operator = data["operator_review"]

    for key in ["merge_readiness_check_id", "project_id", "task_id", "worker_run_id", "verdict"]:
        if key in expected and review.get(key) != expected[key]:
            failures.append(f"failure_triage_review.{key} expected {expected[key]}, got {review.get(key)}")
    if "next_action" in expected and data.get("next_action") != expected["next_action"]:
        failures.append(f"next_action expected {expected['next_action']}, got {data.get('next_action')}")
    if "reconciliation_needed" in expected and reconciliation.get("needed") is not expected["reconciliation_needed"]:
        failures.append(
            f"reconciliation_review.needed expected {expected['reconciliation_needed']}, "
            f"got {reconciliation.get('needed')}"
        )
    if "safe_to_continue" in expected and operator.get("safe_to_continue") is not expected["safe_to_continue"]:
        failures.append(
            f"operator_review.safe_to_continue expected {expected['safe_to_continue']}, "
            f"got {operator.get('safe_to_continue')}"
        )
    if "report_count" in expected and len(reports) != int(expected["report_count"]):
        failures.append(f"recommended_failure_reports count expected {expected['report_count']}, got {len(reports)}")

    _require_values(
        "recommended_failure_reports.failure_class",
        [report.get("failure_class") for report in reports],
        expected.get("failure_classes", []),
        failures,
    )
    _require_values(
        "recommended_failure_reports.recommended_action",
        [report.get("recommended_action") for report in reports],
        expected.get("recommended_actions", []),
        failures,
    )
    _require_values(
        "reconciliation_review.conflict_paths",
        reconciliation.get("conflict_paths", []),
        expected.get("conflict_paths", []),
        failures,
    )
    _require_values(
        "operator_review.attention_required",
        operator.get("attention_required", []),
        expected.get("operator_attention_required", []),
        failures,
    )

    min_findings = int(expected.get("min_findings", 0))
    findings = review.get("findings", [])
    if len(findings) < min_findings:
        failures.append(f"expected at least {min_findings} findings, got {len(findings)}")


def _require_values(field_name: str, actual: Any, required: list[str], failures: list[str]) -> None:
    if not required:
        return
    if not isinstance(actual, list):
        failures.append(f"{field_name} must be list")
        return
    missing = [value for value in required if value not in actual]
    if missing:
        failures.append(f"{field_name} missing required values: {missing}")
