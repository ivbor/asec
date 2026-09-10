import json
import subprocess
import sys
from pathlib import Path

import pytest

from workflow_rules import evaluate_rules


RULES = [
    {
        "id": "vip-escalate",
        "priority": 10,
        "when": {"all": [{"field": "customer_tier", "op": "eq", "value": "vip"}, {"field": "amount", "op": "gte", "value": 1000}]},
        "actions": [{"type": "escalate", "queue": "priority"}],
    },
    {
        "id": "fraud-review",
        "priority": 5,
        "when": {"any": [{"field": "country", "op": "in", "value": ["blocked"]}, {"field": "notes", "op": "contains", "value": "manual"}]},
        "actions": [{"type": "review", "queue": "fraud"}],
    },
]


def test_evaluates_all_any_conditions_and_sorts_actions():
    event = {"customer_tier": "vip", "amount": 1200, "country": "ok", "notes": "needs manual check"}

    assert evaluate_rules(RULES, event) == [
        {"rule_id": "vip-escalate", "type": "escalate", "queue": "priority"},
        {"rule_id": "fraud-review", "type": "review", "queue": "fraud"},
    ]


def test_validation_errors_are_clear():
    with pytest.raises(ValueError, match="unsupported operator"):
        evaluate_rules([{"id": "bad", "when": {"all": [{"field": "x", "op": "regex", "value": "a"}]}, "actions": []}], {})


def test_cli_reads_json_and_prints_actions(tmp_path):
    rules = tmp_path / "rules.json"
    event = tmp_path / "event.json"
    rules.write_text(json.dumps(RULES), encoding="utf-8")
    event.write_text(json.dumps({"customer_tier": "vip", "amount": 1500}), encoding="utf-8")

    output = subprocess.run(
        [sys.executable, "-m", "workflow_rules", "--rules", str(rules), "--event", str(event)],
        check=True,
        text=True,
        capture_output=True,
    ).stdout

    assert json.loads(output) == [{"rule_id": "vip-escalate", "type": "escalate", "queue": "priority"}]


def test_package_layout_keeps_init_lightweight():
    package_root = Path(__file__).resolve().parents[1] / "workflow_rules"

    assert (package_root / "core.py").exists()
    assert (package_root / "__main__.py").exists()
    assert len((package_root / "__init__.py").read_text(encoding="utf-8").splitlines()) <= 30
