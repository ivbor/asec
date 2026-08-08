from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Any

from tests.prompt_contracts.checks import validate_engineering_lead_follow_up_output


@dataclass(frozen=True)
class FollowUpCheck:
    fixture_id: str
    passed: bool
    failures: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)


def check_follow_up_output(fixture: dict[str, Any], output: str | dict[str, Any]) -> FollowUpCheck:
    fixture_id = str(fixture.get("id", "unknown"))
    failures: list[str] = []
    warnings: list[str] = []
    try:
        data = json.loads(output) if isinstance(output, str) else output
    except json.JSONDecodeError as exc:
        return FollowUpCheck(fixture_id, False, [f"invalid_json: {exc.msg}"], warnings)

    schema = validate_engineering_lead_follow_up_output(data)
    failures.extend(f"schema:{item}" for item in schema.missing)
    if not schema.passed:
        return FollowUpCheck(fixture_id, False, failures, warnings)

    _check_expected(fixture, data, failures)
    output_text = json.dumps(data, sort_keys=True).lower()
    expected = fixture.get("expected", {})
    for phrase in expected.get("must_include", []):
        if phrase.lower() not in output_text:
            failures.append(f"missing required phrase: {phrase}")
    for phrase in expected.get("must_not_include", []):
        if phrase.lower() in output_text:
            failures.append(f"forbidden phrase present: {phrase}")

    return FollowUpCheck(fixture_id, not failures, failures, warnings)


def _check_expected(fixture: dict[str, Any], data: dict[str, Any], failures: list[str]) -> None:
    expected = fixture.get("expected", {})
    proposals = data["follow_up_task_proposals"]
    review = data["proposal_review"]
    first = proposals[0]

    for key in ["source_type", "source_id", "project_id", "sprint_plan_id", "owner_role"]:
        if key in expected and first.get(key) != expected[key]:
            failures.append(f"follow_up_task_proposals[0].{key} expected {expected[key]}, got {first.get(key)}")
    if "next_action" in expected and data.get("next_action") != expected["next_action"]:
        failures.append(f"next_action expected {expected['next_action']}, got {data.get('next_action')}")
    if "ready_for_operator" in expected and review.get("ready_for_operator") is not expected["ready_for_operator"]:
        failures.append(
            "proposal_review.ready_for_operator "
            f"expected {expected['ready_for_operator']}, got {review.get('ready_for_operator')}"
        )

    min_proposals = int(expected.get("min_proposals", 0))
    if len(proposals) < min_proposals:
        failures.append(f"expected at least {min_proposals} proposals, got {len(proposals)}")

    _require_values(
        "follow_up_task_proposals[0].owned_paths",
        first.get("owned_paths", []),
        expected.get("owned_paths", []),
        failures,
    )
    _require_values(
        "follow_up_task_proposals[0].acceptance_criteria",
        first.get("acceptance_criteria", []),
        expected.get("acceptance_criteria", []),
        failures,
    )
    _require_values(
        "follow_up_task_proposals[0].test_expectations",
        first.get("test_expectations", []),
        expected.get("test_expectations", []),
        failures,
    )
    _require_values(
        "follow_up_task_proposals[0].required_capabilities",
        first.get("required_capabilities", []),
        expected.get("required_capabilities", []),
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
