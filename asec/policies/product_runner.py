from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from .product_scenarios import ProductScenarioResult, evaluate_product_scenario, product_mvp_scenarios


@dataclass(frozen=True)
class ProductScenarioRun:
    satisfied: bool
    results: list[ProductScenarioResult]

    def to_dict(self) -> dict[str, object]:
        return {
            "satisfied": self.satisfied,
            "results": [result.to_dict() for result in self.results],
        }


def run_product_scenarios(
    result_records: dict[str, dict[str, Any] | None],
    *,
    node_status: str | None = None,
) -> ProductScenarioRun:
    results = [
        evaluate_product_scenario(
            scenario,
            result=result_records.get(scenario.id),
            node_status=node_status,
        )
        for scenario in product_mvp_scenarios()
    ]
    return ProductScenarioRun(
        satisfied=all(result.satisfied for result in results),
        results=results,
    )
