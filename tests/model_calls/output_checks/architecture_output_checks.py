from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Any

from tests.prompt_contracts.checks import validate_architect_output, validate_engineering_lead_output


@dataclass(frozen=True)
class ArchitectureScore:
    fixture_id: str
    passed: bool
    failures: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)


def score_architecture_output(fixture: dict[str, Any], output: str | dict[str, Any]) -> ArchitectureScore:
    fixture_id = str(fixture.get("id", "unknown"))
    failures: list[str] = []
    warnings: list[str] = []
    try:
        data = json.loads(output) if isinstance(output, str) else output
    except json.JSONDecodeError as exc:
        return ArchitectureScore(fixture_id, False, [f"invalid_json: {exc.msg}"], warnings)

    role = fixture.get("role")
    if role == "software_architect":
        schema = validate_architect_output(data)
        failures.extend(f"schema:{item}" for item in schema.missing)
        _score_architect_expected(fixture, data, failures)
    elif role == "engineering_lead":
        schema = validate_engineering_lead_output(data)
        failures.extend(f"schema:{item}" for item in schema.missing)
        _score_engineering_lead_expected(fixture, data, failures)
    else:
        failures.append(f"unknown role: {role}")

    output_text = json.dumps(data, sort_keys=True).lower()
    expected = fixture.get("expected", {})
    for phrase in expected.get("must_include", []):
        if phrase.lower() not in output_text:
            failures.append(f"missing required phrase: {phrase}")
    for phrase in expected.get("must_not_include", []):
        if phrase.lower() in output_text:
            failures.append(f"forbidden phrase present: {phrase}")

    return ArchitectureScore(fixture_id, not failures, failures, warnings)


def _score_architect_expected(fixture: dict[str, Any], data: dict[str, Any], failures: list[str]) -> None:
    expected = fixture.get("expected", {})
    if "next_action" in expected and data.get("next_action") != expected["next_action"]:
        failures.append(f"next_action expected {expected['next_action']}, got {data.get('next_action')}")
    min_adrs = int(expected.get("min_adrs", 0))
    adrs = data.get("adrs", [])
    if not isinstance(adrs, list):
        failures.append("adrs must be a list")
        adrs = []
    if len(adrs) < min_adrs:
        failures.append(f"expected at least {min_adrs} ADRs, got {len(adrs)}")
    min_boundaries = int(expected.get("min_team_boundaries", 0))
    boundaries = data.get("team_boundaries", [])
    if not isinstance(boundaries, list):
        failures.append("team_boundaries must be a list")
        boundaries = []
    if len(boundaries) < min_boundaries:
        failures.append(f"expected at least {min_boundaries} team boundaries, got {len(boundaries)}")
    readiness = data.get("approval_readiness", {})
    if "ready" in expected and isinstance(readiness, dict) and readiness.get("ready") is not expected["ready"]:
        failures.append(f"approval_readiness.ready expected {expected['ready']}, got {readiness.get('ready')}")


def _score_engineering_lead_expected(fixture: dict[str, Any], data: dict[str, Any], failures: list[str]) -> None:
    expected = fixture.get("expected", {})
    review = data.get("review", {}) if isinstance(data.get("review"), dict) else {}
    if "verdict" in expected and review.get("verdict") != expected["verdict"]:
        failures.append(f"review.verdict expected {expected['verdict']}, got {review.get('verdict')}")
    min_findings = int(expected.get("min_findings", 0))
    findings = review.get("findings", [])
    if not isinstance(findings, list):
        failures.append("review.findings must be a list")
        findings = []
    if len(findings) < min_findings:
        failures.append(f"expected at least {min_findings} findings, got {len(findings)}")
    readiness = data.get("sprint_planning_readiness", {})
    if "ready" in expected and isinstance(readiness, dict) and readiness.get("ready") is not expected["ready"]:
        failures.append(f"sprint_planning_readiness.ready expected {expected['ready']}, got {readiness.get('ready')}")
