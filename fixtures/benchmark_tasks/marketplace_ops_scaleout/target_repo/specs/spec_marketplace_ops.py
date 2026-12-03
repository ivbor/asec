import json
import subprocess
import sys
from pathlib import Path

import pytest

from marketplace_ops import MarketplaceOps, ValidationError


def sample_payload():
    return {
        "sellers": [
            {"id": "s1", "region": "EU", "fee_rate": 0.12},
            {"id": "s2", "region": "US", "fee_rate": 0.08},
        ],
        "products": [
            {"id": "p1", "seller_id": "s1", "sku": "lamp", "price": 100.0, "tax_rate": 0.2, "returnable": True},
            {"id": "p2", "seller_id": "s1", "sku": "desk", "price": 250.0, "tax_rate": 0.2, "returnable": False},
            {"id": "p3", "seller_id": "s2", "sku": "chair", "price": 80.0, "tax_rate": 0.1, "returnable": True},
        ],
        "warehouses": [
            {"id": "w2", "priority": 2, "region": "EU"},
            {"id": "w1", "priority": 1, "region": "EU"},
            {"id": "w3", "priority": 1, "region": "US"},
        ],
        "inventory": [
            {"warehouse_id": "w1", "product_id": "p1", "quantity": 3},
            {"warehouse_id": "w2", "product_id": "p1", "quantity": 10},
            {"warehouse_id": "w2", "product_id": "p2", "quantity": 2},
            {"warehouse_id": "w3", "product_id": "p3", "quantity": 5},
        ],
        "promotions": [
            {"id": "promo-s1", "seller_id": "s1", "kind": "percent", "value": 10, "min_subtotal": 100},
            {"id": "promo-s2", "seller_id": "s2", "kind": "amount", "value": 5, "min_subtotal": 50},
        ],
        "settlement_rules": [
            {"seller_id": "s1", "payout_delay_days": 7},
            {"seller_id": "s2", "payout_delay_days": 2},
        ],
        "fraud_events": [
            {"id": "f1", "seller_id": "s1", "date": "2026-03-03", "hold_until": "2026-03-20", "reason": "manual_review"}
        ],
        "shipments": [],
        "returns": [],
    }


def test_validation_and_deterministic_reservations():
    payload = sample_payload()
    payload["products"].append({"id": "p1", "seller_id": "s1", "sku": "duplicate", "price": 1, "tax_rate": 0, "returnable": True})
    with pytest.raises(ValidationError, match="duplicate product"):
        MarketplaceOps.from_payload(payload)

    payload = sample_payload()
    payload["inventory"][0]["warehouse_id"] = "missing"
    with pytest.raises(ValidationError, match="unknown warehouse"):
        MarketplaceOps.from_payload(payload)

    ops = MarketplaceOps.from_payload(sample_payload())
    reservation = ops.reserve_inventory([{"product_id": "p1", "quantity": 4}, {"product_id": "p3", "quantity": 2}])
    assert reservation == [
        {"product_id": "p1", "warehouse_id": "w2", "quantity": 4},
        {"product_id": "p3", "warehouse_id": "w3", "quantity": 2},
    ]


def test_quote_order_fulfillment_and_report():
    ops = MarketplaceOps.from_payload(sample_payload())
    quote = ops.quote_cart(
        [
            {"product_id": "p1", "quantity": 2},
            {"product_id": "p2", "quantity": 1},
            {"product_id": "p3", "quantity": 2},
        ],
        order_date="2026-03-05",
    )
    assert quote == {
        "subtotal": 610.0,
        "discounts": 50.0,
        "tax": 96.5,
        "marketplace_fees": 61.0,
        "total": 656.5,
        "seller_totals": {
            "s1": {"subtotal": 450.0, "discounts": 45.0, "tax": 81.0, "fees": 48.6},
            "s2": {"subtotal": 160.0, "discounts": 5.0, "tax": 15.5, "fees": 12.4},
        },
    }

    order = ops.create_order(
        "o1",
        [
            {"product_id": "p1", "quantity": 2},
            {"product_id": "p2", "quantity": 1},
            {"product_id": "p3", "quantity": 2},
        ],
        order_date="2026-03-05",
    )
    assert order["status"] == "reserved"
    assert order["total"] == 656.5
    assert order["reservations"] == [
        {"product_id": "p1", "warehouse_id": "w2", "quantity": 2},
        {"product_id": "p2", "warehouse_id": "w2", "quantity": 1},
        {"product_id": "p3", "warehouse_id": "w3", "quantity": 2},
    ]

    fulfillment = ops.fulfill_order("o1", ship_date="2026-03-06")
    assert fulfillment == {
        "order_id": "o1",
        "shipments": [
            {"shipment_id": "ship-o1-w2", "warehouse_id": "w2", "product_ids": ["p1", "p2"], "status": "open"},
            {"shipment_id": "ship-o1-w3", "warehouse_id": "w3", "product_ids": ["p3"], "status": "open"},
        ],
    }

    assert ops.daily_report("2026-03-05") == {
        "date": "2026-03-05",
        "orders": 1,
        "gross_sales": 610.0,
        "discounts": 50.0,
        "tax": 96.5,
        "marketplace_fees": 61.0,
        "refunds": 0.0,
        "held_payouts": 499.0,
        "released_payouts": 0.0,
        "open_shipments": 2,
    }


def test_orders_are_idempotent_and_reject_insufficient_stock():
    ops = MarketplaceOps.from_payload(sample_payload())
    items = [{"product_id": "p1", "quantity": 2}]
    first = ops.create_order("o1", items, order_date="2026-03-05")
    assert ops.create_order("o1", items, order_date="2026-03-05") == first
    with pytest.raises(ValidationError, match="insufficient"):
        ops.create_order("o2", [{"product_id": "p1", "quantity": 20}], order_date="2026-03-05")


def test_returns_and_payouts_handle_holds_and_releases():
    ops = MarketplaceOps.from_payload(sample_payload())
    ops.create_order("o1", [{"product_id": "p1", "quantity": 1}, {"product_id": "p2", "quantity": 1}], order_date="2026-03-05")
    ops.fulfill_order("o1", ship_date="2026-03-06")

    result = ops.process_return(
        "r1",
        "o1",
        [{"product_id": "p1", "quantity": 1}, {"product_id": "p2", "quantity": 1}],
        return_date="2026-03-10",
    )
    assert result == {
        "return_id": "r1",
        "refund_total": 108.0,
        "restocked": [{"product_id": "p1", "quantity": 1}],
        "not_restocked": [{"product_id": "p2", "quantity": 1, "reason": "not_returnable"}],
    }

    held = ops.payout_statement("s1", as_of="2026-03-12")
    assert held == {
        "seller_id": "s1",
        "sales": 315.0,
        "refunds": 90.0,
        "fees": 37.8,
        "held": 187.2,
        "released": 0.0,
        "net_payable": 0.0,
        "next_release_date": "2026-03-20",
    }

    released = ops.payout_statement("s1", as_of="2026-03-21")
    assert released["held"] == 0.0
    assert released["released"] == 187.2
    assert released["net_payable"] == 187.2


def test_cli_end_to_end(tmp_path):
    payload = tmp_path / "payload.json"
    state = tmp_path / "state.json"
    payload.write_text(json.dumps(sample_payload()), encoding="utf-8")

    subprocess.run([sys.executable, "-m", "marketplace_ops", "--state", str(state), "ingest", str(payload)], check=True)
    quote = subprocess.run(
        [sys.executable, "-m", "marketplace_ops", "--state", str(state), "quote", "2026-03-05", "p1:2", "p3:1"],
        check=True,
        text=True,
        capture_output=True,
    ).stdout
    order = subprocess.run(
        [sys.executable, "-m", "marketplace_ops", "--state", str(state), "order", "o-cli", "2026-03-05", "p1:2", "p3:1"],
        check=True,
        text=True,
        capture_output=True,
    ).stdout
    subprocess.run([sys.executable, "-m", "marketplace_ops", "--state", str(state), "fulfill", "o-cli", "2026-03-06"], check=True)
    report = subprocess.run(
        [sys.executable, "-m", "marketplace_ops", "--state", str(state), "report", "2026-03-05"],
        check=True,
        text=True,
        capture_output=True,
    ).stdout

    assert json.loads(quote)["total"] == 298.5
    assert json.loads(order)["reservations"][0]["warehouse_id"] == "w2"
    assert json.loads(report)["orders"] == 1

    returned = subprocess.run(
        [sys.executable, "-m", "marketplace_ops", "--state", str(state), "return", "r-cli", "o-cli", "2026-03-07", "p1:1"],
        check=True, text=True, capture_output=True,
    ).stdout
    payout = subprocess.run(
        [sys.executable, "-m", "marketplace_ops", "--state", str(state), "payout", "s1", "2026-03-21"],
        check=True, text=True, capture_output=True,
    ).stdout
    assert json.loads(returned)["return_id"] == "r-cli"
    assert json.loads(payout)["seller_id"] == "s1"


def test_state_is_deterministic_and_readme_is_operational(tmp_path):
    ops = MarketplaceOps.from_payload(sample_payload())
    ops.create_order("o1", [{"product_id": "p1", "quantity": 1}], order_date="2026-03-05")
    state = tmp_path / "state.json"
    ops.save(state)
    first_serialization = state.read_text(encoding="utf-8")
    ops.save(state)
    assert state.read_text(encoding="utf-8") == first_serialization
    loaded = MarketplaceOps.load(state)
    assert loaded.daily_report("2026-03-05") == ops.daily_report("2026-03-05")
    readme = (Path(__file__).parents[1] / "README.md").read_text(encoding="utf-8").lower()
    for term in ("architecture", "data model", "assumption", "ingest", "quote", "order", "fulfill", "return", "payout", "report"):
        assert term in readme
