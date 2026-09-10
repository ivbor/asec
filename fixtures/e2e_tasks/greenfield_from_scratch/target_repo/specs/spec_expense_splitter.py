import json
import subprocess
import sys

import pytest

from expense_splitter import split_expenses


def test_balances_and_minimal_settlements_are_computed():
    result = split_expenses(
        participants=["Ada", "Linus", "Grace"],
        expenses=[
            {"payer": "Ada", "amount": 90.00, "description": "hotel"},
            {"payer": "Linus", "amount": 30.00, "description": "snacks"},
        ],
    )

    assert result["balances"] == {"Ada": 50.0, "Linus": -10.0, "Grace": -40.0}
    assert result["settlements"] == [
        {"from": "Grace", "to": "Ada", "amount": 40.0},
        {"from": "Linus", "to": "Ada", "amount": 10.0},
    ]


def test_rounding_to_cents_is_stable():
    result = split_expenses(
        participants=["Ada", "Linus", "Grace"],
        expenses=[{"payer": "Ada", "amount": 100.00, "description": "rental"}],
    )

    assert result["balances"] == {"Ada": 66.67, "Linus": -33.33, "Grace": -33.34}
    assert sum(row["amount"] for row in result["settlements"]) == 66.67


def test_invalid_input_is_rejected():
    with pytest.raises(ValueError):
        split_expenses(participants=[], expenses=[])
    with pytest.raises(ValueError):
        split_expenses(participants=["Ada", "Ada"], expenses=[])
    with pytest.raises(ValueError):
        split_expenses(participants=["Ada"], expenses=[{"payer": "Linus", "amount": 1.0}])
    with pytest.raises(ValueError):
        split_expenses(participants=["Ada"], expenses=[{"payer": "Ada", "amount": -1.0}])


def test_cli_reads_json_and_prints_json(tmp_path):
    input_file = tmp_path / "trip.json"
    input_file.write_text(
        json.dumps(
            {
                "participants": ["Ada", "Linus"],
                "expenses": [{"payer": "Ada", "amount": 20.0, "description": "taxi"}],
            }
        ),
        encoding="utf-8",
    )

    completed = subprocess.run(
        [sys.executable, "-m", "expense_splitter", str(input_file)],
        check=True,
        text=True,
        capture_output=True,
    )

    payload = json.loads(completed.stdout)
    assert payload["balances"] == {"Ada": 10.0, "Linus": -10.0}
    assert payload["settlements"] == [{"from": "Linus", "to": "Ada", "amount": 10.0}]

