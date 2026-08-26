from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from asec.worker.task_intent import task_intent_metadata

from .product_acceptance import ProductAcceptance, evaluate_product_acceptance


@dataclass(frozen=True)
class ProductScenario:
    id: str
    title: str
    objective: str
    task_kind: str
    deliverable_types: list[str]
    expected_observables: list[str]
    requires_changed_files: bool
    requires_tests: bool
    allows_no_change: bool = False
    estimated_writes: int = 1
    metadata: dict[str, str] = field(default_factory=dict)


@dataclass(frozen=True)
class ProductScenarioResult:
    scenario_id: str
    satisfied: bool
    acceptance: ProductAcceptance
    missing_observables: list[str]
    observed_changed_files: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, object]:
        return {
            "scenario_id": self.scenario_id,
            "satisfied": self.satisfied,
            "acceptance": self.acceptance.to_dict(),
            "missing_observables": self.missing_observables,
            "observed_changed_files": self.observed_changed_files,
        }


def product_mvp_scenarios() -> list[ProductScenario]:
    return [
        ProductScenario(
            id="refactor_large_module",
            title="Refactor one large module",
            objective="Split a bounded large file or mixed-responsibility module without changing behavior.",
            task_kind="refactor",
            deliverable_types=["code_change", "test_change"],
            expected_observables=["changed_files", "tests_run", "acceptance_criteria_coverage"],
            requires_changed_files=True,
            requires_tests=True,
        ),
        ProductScenario(
            id="add_regression_coverage",
            title="Add regression coverage",
            objective="Add or repair tests for an existing behavior without broad production changes.",
            task_kind="test_change",
            deliverable_types=["test_change"],
            expected_observables=["changed_files", "tests_run"],
            requires_changed_files=True,
            requires_tests=True,
        ),
        ProductScenario(
            id="fix_failing_test",
            title="Fix a concrete failing test",
            objective="Diagnose a known failing test and change the smallest relevant code or test path.",
            task_kind="bugfix",
            deliverable_types=["code_change", "test_change"],
            expected_observables=["changed_files", "tests_run", "acceptance_criteria_coverage"],
            requires_changed_files=True,
            requires_tests=True,
        ),
        ProductScenario(
            id="small_feature_slice",
            title="Implement a small feature slice",
            objective="Implement one small CLI, API, or service behavior with focused verification.",
            task_kind="implementation",
            deliverable_types=["code_change", "test_change"],
            expected_observables=["changed_files", "tests_run", "acceptance_criteria_coverage"],
            requires_changed_files=True,
            requires_tests=True,
        ),
        ProductScenario(
            id="bounded_error_handling",
            title="Improve bounded error handling",
            objective="Improve error handling in one bounded area and verify the observable behavior.",
            task_kind="bugfix",
            deliverable_types=["code_change", "test_change"],
            expected_observables=["changed_files", "tests_run", "acceptance_criteria_coverage"],
            requires_changed_files=True,
            requires_tests=True,
        ),
    ]


def scenario_task(scenario: ProductScenario) -> dict[str, Any]:
    return {
        "title": scenario.title,
        "goal": scenario.objective,
        "metadata": {
            "task_intent": task_intent_metadata(
                task_kind=scenario.task_kind,
                deliverable_types=scenario.deliverable_types,
                estimated_writes=scenario.estimated_writes,
                requires_code_change=scenario.requires_changed_files,
                allows_no_change=scenario.allows_no_change,
                requires_discovery=True,
                scope_kind="implementation_slice" if scenario.requires_changed_files else "analysis_slice",
            ),
            "product_scenario_id": scenario.id,
        },
    }


def evaluate_product_scenario(
    scenario: ProductScenario,
    *,
    result: dict[str, Any] | None,
    node_status: str | None = None,
    observed_changed_files: list[str] | None = None,
) -> ProductScenarioResult:
    acceptance = evaluate_product_acceptance(
        task=scenario_task(scenario),
        result=result,
        node_status=node_status,
    )
    observed = [str(path) for path in (observed_changed_files or []) if str(path)]
    missing = _missing_observables(scenario, result)
    if observed_changed_files is not None and scenario.requires_changed_files and not observed:
        missing.append("observed_changed_files")
    return ProductScenarioResult(
        scenario_id=scenario.id,
        satisfied=acceptance.status == "completed" and not missing,
        acceptance=acceptance,
        missing_observables=missing,
        observed_changed_files=observed,
    )


def _missing_observables(scenario: ProductScenario, result: dict[str, Any] | None) -> list[str]:
    if result is None:
        return list(scenario.expected_observables)
    missing = []
    if scenario.requires_changed_files and not _string_list(result.get("changed_files")):
        missing.append("changed_files")
    if scenario.requires_tests and not _string_list(result.get("tests_run")):
        missing.append("tests_run")
    if "acceptance_criteria_coverage" in scenario.expected_observables and not _string_list(
        result.get("acceptance_criteria_coverage")
    ):
        missing.append("acceptance_criteria_coverage")
    return missing


def _string_list(value: object) -> list[str]:
    if not isinstance(value, list):
        return []
    return [str(item) for item in value if str(item)]
