class Inventory:
    def __init__(self, stock=None):
        self.stock = stock or {"lamp": 8, "desk": 4, "chair": 10}
        self.reserved = {}

    def reserve(self, order_id, lines):
        for line in lines:
            item, quantity = line["item"], line["quantity"]
            if self.stock.get(item, 0) < quantity:
                raise ValueError("insufficient stock")
        for line in lines:
            item, quantity = line["item"], line["quantity"]
            self.stock[item] -= quantity
            self.reserved[(order_id, item)] = self.reserved.get((order_id, item), 0) + quantity

    def release(self, order_id, lines):
        for line in lines:
            item, quantity = line["item"], line["quantity"]
            self.stock[item] += quantity
            self.reserved[(order_id, item)] = self.reserved.get((order_id, item), 0) - quantity
