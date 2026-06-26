from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any


PM_REQUIRED_PROMPT_MARKERS = [
    "PROJECT MANAGER PROMPT",
    "Role Boundary",
    "Completeness Checklist",
    "Output Contract",
    "Do Not",
    "Human Approval",
    "target_users",
    "core_workflows",
    "data_model_expectations",
    "integrations",
    "acceptance_criteria",
    "non_functional_requirements",
    "assumptions",
]

PM_REQUIRED_OUTPUT_KEYS = [
    "mode",
    "client_response",
    "requirements_update",
    "questions",
    "assumptions",
    "open_questions",
    "acceptance_criteria",
    "non_functional_requirements",
    "completeness",
    "risks",
    "next_action",
]

PM_REQUIRED_REQUIREMENTS_KEYS = [
    "target_users",
    "core_workflows",
    "data_model_expectations",
    "integrations",
    "confirmed_requirements",
    "out_of_scope",
]


@dataclass(frozen=True)
class PromptEvaluation:
    passed: bool
    missing: list[str]


def evaluate_pm_prompt_text(text: str) -> PromptEvaluation:
    missing = [marker for marker in PM_REQUIRED_PROMPT_MARKERS if marker not in text]
    return PromptEvaluation(passed=not missing, missing=missing)


def evaluate_pm_prompt_file(path: str | Path) -> PromptEvaluation:
    return evaluate_pm_prompt_text(Path(path).read_text(encoding="utf-8"))


def validate_pm_output(payload: str | dict[str, Any]) -> PromptEvaluation:
    data = json.loads(payload) if isinstance(payload, str) else payload
    missing = [key for key in PM_REQUIRED_OUTPUT_KEYS if key not in data]
    requirements = data.get("requirements_update", {})
    if not isinstance(requirements, dict):
        missing.append("requirements_update must be object")
        requirements = {}
    missing.extend(
        f"requirements_update.{key}" for key in PM_REQUIRED_REQUIREMENTS_KEYS if key not in requirements
    )
    completeness = data.get("completeness", {})
    if not isinstance(completeness, dict):
        missing.append("completeness must be object")
    else:
        for key in ["complete", "missing_fields", "reason"]:
            if key not in completeness:
                missing.append(f"completeness.{key}")
    return PromptEvaluation(passed=not missing, missing=missing)

