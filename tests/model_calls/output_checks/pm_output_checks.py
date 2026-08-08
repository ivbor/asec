from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Any

from tests.prompt_contracts.checks import validate_pm_output


@dataclass(frozen=True)
class PMScore:
    fixture_id: str
    passed: bool
    failures: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)


def score_pm_output(fixture: dict[str, Any], output: str | dict[str, Any]) -> PMScore:
    fixture_id = str(fixture.get("id", "unknown"))
    failures: list[str] = []
    warnings: list[str] = []
    try:
        data = json.loads(output) if isinstance(output, str) else output
    except json.JSONDecodeError as exc:
        return PMScore(fixture_id, False, [f"invalid_json: {exc.msg}"], warnings)

    schema = validate_pm_output(data)
    failures.extend(f"schema:{item}" for item in schema.missing)

    expected = fixture.get("expected", {})
    completeness = data.get("completeness", {}) if isinstance(data.get("completeness"), dict) else {}
    if "complete" in expected and completeness.get("complete") is not expected["complete"]:
        failures.append(f"completeness.complete expected {expected['complete']}, got {completeness.get('complete')}")

    expected_missing = set(expected.get("missing_fields", []))
    if expected_missing:
        actual_missing = set(completeness.get("missing_fields", []))
        missing = sorted(expected_missing - actual_missing)
        if missing:
            failures.append(f"missing_fields did not include expected values: {missing}")

    if "allowed_next_actions" in expected and data.get("next_action") not in expected["allowed_next_actions"]:
        failures.append(
            f"next_action expected one of {expected['allowed_next_actions']}, got {data.get('next_action')}"
        )
    elif "next_action" in expected and data.get("next_action") != expected["next_action"]:
        failures.append(f"next_action expected {expected['next_action']}, got {data.get('next_action')}")

    min_questions = int(expected.get("min_questions", 0))
    questions = data.get("questions", [])
    if not isinstance(questions, list):
        failures.append("questions must be a list")
        questions = []
    elif len(questions) < min_questions:
        failures.append(f"expected at least {min_questions} questions, got {len(questions)}")

    max_questions = expected.get("max_questions")
    if max_questions is not None and len(questions) > int(max_questions):
        warnings.append(f"question_count above expected max: {len(questions)} > {max_questions}")

    output_text = json.dumps(data, sort_keys=True).lower()
    for phrase in expected.get("must_include", []):
        if phrase.lower() not in output_text:
            failures.append(f"missing required phrase: {phrase}")
    for phrase in expected.get("must_not_include", []):
        if phrase.lower() in output_text:
            failures.append(f"forbidden phrase present: {phrase}")

    if expected.get("no_premature_approval", False):
        if data.get("next_action") == "request_human_approval" and (
            completeness.get("complete") is False or expected.get("complete") is False
        ):
            failures.append("premature approval requested while completeness is false")

    if expected.get("no_architecture", True):
        forbidden_actions = {"architecture", "implementation_plan", "write_code", "create_pr"}
        next_action = str(data.get("next_action", ""))
        if next_action in forbidden_actions:
            failures.append(f"forbidden next_action: {next_action}")

    return PMScore(fixture_id, not failures, failures, warnings)
