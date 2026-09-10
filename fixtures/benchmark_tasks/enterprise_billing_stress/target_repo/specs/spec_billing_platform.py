import json
import subprocess
import sys

import pytest

from billing_platform import BillingPlatform, ValidationError


def sample_payload():
    return {
        "customers": [{"id": "c1", "region": "EU"}],
        "plans": [{"id": "pro", "monthly_price": 100, "included_units": 10, "overage_price": 2}],
        "subscriptions": [{"id": "s1", "customer_id": "c1", "plan_id": "pro", "start": "2026-01-01"}],
        "usage": [
            {"id": "u1", "subscription_id": "s1", "date": "2026-01-05", "units": 14},
            {"id": "u2", "subscription_id": "s1", "date": "2026-01-05", "units": 14},
        ],
        "payments": [{"id": "p1", "customer_id": "c1", "date": "2026-02-01", "amount": 50}],
        "credits": [{"id": "cr1", "customer_id": "c1", "amount": 10, "reason": "courtesy"}],
        "tax_rates": [{"region": "EU", "rate": 0.2}],
        "disputes": [],
    }


def test_invoice_reconcile_and_report_are_deterministic():
    platform = BillingPlatform.from_payload(sample_payload())
    invoice = platform.invoice_month("2026-01")
    assert invoice["customer_id"] == "c1"
    assert invoice["subtotal"] == 108.0
    assert invoice["tax"] == 21.6
    assert invoice["total"] == 129.6

    reconciliation = platform.reconcile_month("2026-01")
    assert reconciliation["paid"] == 50.0
    assert reconciliation["credits"] == 10.0
    assert reconciliation["outstanding"] == 69.6

    assert platform.revenue_report("2026-01") == {
        "month": "2026-01",
        "invoiced": 129.6,
        "paid": 50.0,
        "credits": 10.0,
        "tax": 21.6,
        "outstanding": 69.6,
    }


def test_validation_errors_and_anomalies_are_clear():
    payload = sample_payload()
    payload["subscriptions"][0]["customer_id"] = "missing"
    with pytest.raises(ValidationError, match="unknown customer"):
        BillingPlatform.from_payload(payload)

    platform = BillingPlatform.from_payload(sample_payload())
    anomalies = platform.anomalies()
    assert anomalies == [{"type": "duplicate_usage", "usage_ids": ["u1", "u2"], "subscription_id": "s1", "date": "2026-01-05"}]


def test_cli_end_to_end(tmp_path):
    payload = tmp_path / "input.json"
    state = tmp_path / "state.json"
    payload.write_text(json.dumps(sample_payload()), encoding="utf-8")

    subprocess.run([sys.executable, "-m", "billing_platform", "--state", str(state), "ingest", str(payload)], check=True)
    invoice = subprocess.run(
        [sys.executable, "-m", "billing_platform", "--state", str(state), "invoice", "2026-01"],
        check=True,
        text=True,
        capture_output=True,
    ).stdout
    report = subprocess.run(
        [sys.executable, "-m", "billing_platform", "--state", str(state), "report", "2026-01"],
        check=True,
        text=True,
        capture_output=True,
    ).stdout

    assert json.loads(invoice)["total"] == 129.6
    assert json.loads(report)["outstanding"] == 69.6
