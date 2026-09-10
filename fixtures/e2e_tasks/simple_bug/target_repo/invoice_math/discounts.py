from __future__ import annotations


def apply_discount(subtotal: float, discount: float, kind: str = "percent") -> float:
    if subtotal < 0:
        raise ValueError("subtotal must be non-negative")
    if discount < 0:
        raise ValueError("discount must be non-negative")
    if kind == "fixed":
        return max(0.0, subtotal - discount)
    if kind == "percent":
        return max(0.0, subtotal - discount)
    raise ValueError(f"unknown discount kind: {kind}")


def invoice_total(line_items: list[float], discount: float = 0.0, kind: str = "percent") -> float:
    subtotal = sum(line_items)
    return round(apply_discount(subtotal, discount, kind), 2)

