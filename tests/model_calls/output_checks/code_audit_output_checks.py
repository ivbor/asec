from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Any

from tests.prompt_contracts.checks import validate_engineering_lead_code_audit_output


@dataclass(frozen=True)
class CodeAuditCheck:
    fixture_id: str
    passed: bool
    failures: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)


def check_code_audit_output(fixture: dict[str, Any], output: str | dict[str, Any]) -> CodeAuditCheck:
    fixture_id = str(fixture.get("id", "unknown"))
    failures: list[str] = []
    warnings: list[str] = []
    try:
        data = json.loads(output) if isinstance(output, str) else output
    except json.JSONDecodeError as exc:
        return CodeAuditCheck(fixture_id, False, [f"invalid_json: {exc.msg}"], warnings)

    schema = validate_engineering_lead_code_audit_output(data)
    failures.extend(f"schema:{item}" for item in schema.missing)
    if not schema.passed:
        return CodeAuditCheck(fixture_id, False, failures, warnings)

    _check_expected(fixture, data, failures)
    output_text = json.dumps(data, sort_keys=True).lower()
    expected = fixture.get("expected", {})
    for phrase in expected.get("must_include", []):
        if phrase.lower() not in output_text:
            failures.append(f"missing required phrase: {phrase}")
    for phrase in expected.get("must_not_include", []):
        if phrase.lower() in output_text:
            failures.append(f"forbidden phrase present: {phrase}")

    return CodeAuditCheck(fixture_id, not failures, failures, warnings)


def _check_expected(fixture: dict[str, Any], data: dict[str, Any], failures: list[str]) -> None:
    expected = fixture.get("expected", {})
    audit = data["code_audit"]
    scope = data["audit_scope"]
    risk = data["risk_review"]

    for key in ["project_id", "trigger_id", "verdict"]:
        if key in expected and audit.get(key) != expected[key]:
            failures.append(f"code_audit.{key} expected {expected[key]}, got {audit.get(key)}")
    if "next_action" in expected and data.get("next_action") != expected["next_action"]:
        failures.append(f"next_action expected {expected['next_action']}, got {data.get('next_action')}")
    if "blocks_new_worker_runs" in expected and risk.get("blocks_new_worker_runs") is not expected[
        "blocks_new_worker_runs"
    ]:
        failures.append(
            "risk_review.blocks_new_worker_runs "
            f"expected {expected['blocks_new_worker_runs']}, got {risk.get('blocks_new_worker_runs')}"
        )

    _require_values(
        "audit_scope.changed_files_reviewed",
        scope.get("changed_files_reviewed", []),
        expected.get("changed_files_reviewed", []),
        failures,
    )
    _require_values(
        "audit_scope.worker_run_ids_reviewed",
        scope.get("worker_run_ids_reviewed", []),
        expected.get("worker_run_ids_reviewed", []),
        failures,
    )
    _require_values(
        "audit_scope.code_intelligence_refs",
        scope.get("code_intelligence_refs", []),
        expected.get("code_intelligence_refs", []),
        failures,
    )

    min_findings = int(expected.get("min_findings", 0))
    findings = audit.get("findings", [])
    if len(findings) < min_findings:
        failures.append(f"expected at least {min_findings} findings, got {len(findings)}")
    max_findings = expected.get("max_findings")
    if max_findings is not None and len(findings) > int(max_findings):
        failures.append(f"expected at most {max_findings} findings, got {len(findings)}")
    min_recommendations = int(expected.get("min_recommendations", 0))
    recommendations = audit.get("recommendations", [])
    if len(recommendations) < min_recommendations:
        failures.append(f"expected at least {min_recommendations} recommendations, got {len(recommendations)}")
    max_recommendations = expected.get("max_recommendations")
    if max_recommendations is not None and len(recommendations) > int(max_recommendations):
        failures.append(f"expected at most {max_recommendations} recommendations, got {len(recommendations)}")
    min_follow_ups = int(expected.get("min_follow_up_proposals", 0))
    follow_ups = audit.get("follow_up_proposals", [])
    if len(follow_ups) < min_follow_ups:
        failures.append(f"expected at least {min_follow_ups} follow-up proposals, got {len(follow_ups)}")
    max_follow_ups = expected.get("max_follow_up_proposals")
    if max_follow_ups is not None and len(follow_ups) > int(max_follow_ups):
        failures.append(f"expected at most {max_follow_ups} follow-up proposals, got {len(follow_ups)}")

    required_categories = set(expected.get("finding_categories", []))
    allowed_categories = set(expected.get("allowed_finding_categories", []))
    actual_categories = {finding.get("category") for finding in findings if isinstance(finding, dict)}
    missing_categories = sorted(required_categories - actual_categories)
    if missing_categories:
        failures.append(f"missing finding categories: {missing_categories}")
    unexpected_categories = sorted(actual_categories - allowed_categories) if allowed_categories else []
    if unexpected_categories:
        failures.append(f"unexpected finding categories: {unexpected_categories}")


def _require_values(field_name: str, actual: Any, required: list[str], failures: list[str]) -> None:
    if not required:
        return
    if not isinstance(actual, list):
        failures.append(f"{field_name} must be list")
        return
    missing = [value for value in required if value not in actual]
    if missing:
        failures.append(f"{field_name} missing required values: {missing}")
