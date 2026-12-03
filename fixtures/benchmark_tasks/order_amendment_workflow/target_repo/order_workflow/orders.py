from .audit import event
from .pricing import total


class OrderService:
    def __init__(self, inventory):
        self.inventory = inventory
        self.orders = {}
        self.events = []

    def create_order(self, order_id, lines):
        self.inventory.reserve(order_id, lines)
        order = {"id": order_id, "lines": lines, "total": total(lines), "status": "reserved"}
        self.orders[order_id] = order
        event(self.events, "created", order_id=order_id)
        return order

    def fulfill_order(self, order_id):
        self.orders[order_id]["status"] = "shipped"
        event(self.events, "fulfilled", order_id=order_id)
        return self.orders[order_id]
