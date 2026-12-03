from __future__ import annotations

import json
from pathlib import Path


def test_legacy_product_fixture_baseline_is_complete():
    root = Path(__file__).resolve().parents[2]
    baseline = json.loads((root / "docs/refactor/baselines/legacy-product-fixtures.json").read_text(encoding="utf-8"))

    assert baseline["artifact_version"] == 1
    records = {record["fixture_id"]: record for record in baseline["records"]}
    assert records.keys() == {
        "simple_bug_discount_math",
        "substantial_upgrade_todo_cli",
        "greenfield_expense_splitter",
    }
    for record in records.values():
        assert record["completion_outcome"] == "needs_review"
        assert record["wall_clock_duration_ms"] > 0
        assert record["model_calls"] > 0
        assert record["tool_calls"] > 0
        assert record["retries"] == 0
        assert record["continuation_count"] == 0
        assert record["operator_interventions"] == 0
