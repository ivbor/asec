import argparse
import json

from . import Inventory, OrderService
from .persistence import load, save


def lines(values):
    return [{"item": value.split(":", 1)[0], "quantity": int(value.split(":", 1)[1])} for value in values]


parser = argparse.ArgumentParser()
parser.add_argument("--state", required=True)
parser.add_argument("command", choices=["create", "fulfill"])
parser.add_argument("order_id")
parser.add_argument("items", nargs="*")
args = parser.parse_args()
state = load(args.state)
inventory = Inventory(state["stock"])
service = OrderService(inventory)
service.orders, service.events = state["orders"], state["events"]
result = service.create_order(args.order_id, lines(args.items)) if args.command == "create" else service.fulfill_order(args.order_id)
save(args.state, {"orders": service.orders, "stock": inventory.stock, "events": service.events})
print(json.dumps(result, sort_keys=True))
