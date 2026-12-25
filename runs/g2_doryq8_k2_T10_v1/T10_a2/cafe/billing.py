"""The bill: subtotal, discount (T03), sales tax and total, from priced lines."""
from datetime import datetime
from decimal import Decimal

from .money import tax_on, parse_money, round_cent
from .common import parse_dt


class BillError(Exception):
    def __init__(self, status: int, detail: str):
        super().__init__(detail)
        self.status = status
        self.detail = detail


def coupon_applies(coupon, subtotal: Decimal, at: datetime) -> bool:
    if coupon["expires_at"] and at >= parse_dt(coupon["expires_at"]):
        return False
    if coupon["min_order"] is not None and subtotal < parse_money(coupon["min_order"]):
        return False
    return True


def discount_for(coupon, subtotal: Decimal) -> Decimal:
    value = Decimal(coupon["value"])
    if coupon["kind"] == "flat":
        return min(value, subtotal)
    return min(round_cent(subtotal * value / 100), subtotal)


def compute(lines: list[tuple[Decimal, int]], coupon=None, at: datetime | None = None, strict: bool = True) -> dict:
    """lines = [(unit_price, qty)]. strict: an ineligible coupon is an error (new order); otherwise it is
    simply not applied (re-pricing what a customer keeps after a refund)."""
    subtotal = sum((unit * qty for unit, qty in lines), Decimal("0.00"))
    discount = Decimal("0.00")
    if coupon is not None:
        if coupon_applies(coupon, subtotal, at):
            discount = discount_for(coupon, subtotal)
        elif strict:
            raise BillError(409, "coupon is expired or the order is below its minimum")
    taxable = subtotal - discount
    tax = tax_on(taxable)
    return {"subtotal": subtotal, "discount": discount, "taxable": taxable, "tax": tax, "total": taxable + tax}
