import pytest

from invoice_math import apply_discount, invoice_total


def test_percent_discount_uses_percent_of_subtotal():
    assert apply_discount(200.0, 10.0, "percent") == 180.0
    assert invoice_total([50.0, 50.0], discount=25.0, kind="percent") == 75.0


def test_fixed_discount_still_subtracts_amount():
    assert apply_discount(200.0, 10.0, "fixed") == 190.0
    assert invoice_total([10.0, 5.0], discount=20.0, kind="fixed") == 0.0


def test_invalid_values_are_rejected():
    with pytest.raises(ValueError):
        apply_discount(-1.0, 10.0)
    with pytest.raises(ValueError):
        apply_discount(10.0, -1.0)
    with pytest.raises(ValueError):
        apply_discount(10.0, 1.0, "coupon")

