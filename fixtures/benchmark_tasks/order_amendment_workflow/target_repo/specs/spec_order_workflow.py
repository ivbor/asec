import json
import subprocess
import sys

from order_workflow import Inventory, OrderService


def test_amendment_reprices_and_adjusts_reservations():
    inventory = Inventory({"lamp": 8, "desk": 4, "chair": 10})
    service = OrderService(inventory)
    service.create_order("o1", [{"item": "lamp", "quantity": 2}, {"item": "chair", "quantity": 1}])
    amended = service.amend_order("o1", "change-1", [{"item": "desk", "quantity": 1}, {"item": "chair", "quantity": 2}])
    assert amended["total"] == 410.0
    assert inventory.stock == {"lamp": 8, "desk": 3, "chair": 8}
    assert service.events[-1]["action"] == "amended"


def test_cli_persists_amendment_and_cancellation(tmp_path):
    state = tmp_path / "orders.json"
    subprocess.run([sys.executable, "-m", "order_workflow", "--state", str(state), "create", "o1", "lamp:2"], check=True)
    subprocess.run([sys.executable, "-m", "order_workflow", "--state", str(state), "amend", "o1", "r1", "desk:1"], check=True)
    output = subprocess.run([sys.executable, "-m", "order_workflow", "--state", str(state), "cancel", "o1", "r2"], check=True, text=True, capture_output=True).stdout
    assert json.loads(output)["status"] == "cancelled"
