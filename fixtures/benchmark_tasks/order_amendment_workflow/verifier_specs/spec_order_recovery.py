from pathlib import Path

import pytest

from order_workflow import Inventory, OrderService


def test_repeated_requests_and_conflicts_are_safe():
    inventory = Inventory()
    service = OrderService(inventory)
    service.create_order("o1", [{"item": "lamp", "quantity": 2}])
    first = service.amend_order("o1", "r1", [{"item": "desk", "quantity": 1}])
    assert service.amend_order("o1", "r1", [{"item": "desk", "quantity": 1}]) == first
    assert [event["action"] for event in service.events].count("amended") == 1
    with pytest.raises(ValueError, match="request"):
        service.amend_order("o1", "r1", [{"item": "chair", "quantity": 1}])
    cancelled = service.cancel_order("o1", "r2")
    assert service.cancel_order("o1", "r2") == cancelled
    assert inventory.stock == {"lamp": 8, "desk": 4, "chair": 10}


def test_shipped_orders_cannot_change():
    service = OrderService(Inventory())
    service.create_order("o1", [{"item": "lamp", "quantity": 1}])
    service.fulfill_order("o1")
    with pytest.raises(ValueError, match="shipped"):
        service.amend_order("o1", "r1", [{"item": "desk", "quantity": 1}])
    with pytest.raises(ValueError, match="shipped"):
        service.cancel_order("o1", "r2")


def test_audit_and_runbook_document_recovery():
    readme = (Path(__file__).parents[1] / "README.md").read_text(encoding="utf-8").lower()
    for term in ("amend", "cancel", "request_id", "idempotent", "recovery"):
        assert term in readme
