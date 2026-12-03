from .catalogue import price


def total(lines):
    return round(sum(price(line["item"]) * line["quantity"] for line in lines), 2)
