"""Money helpers for the till.

Amounts are Decimal dollars with two decimals (cents). In JSON, money is a string such as "4.50".
"""
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation

CENT = Decimal("0.01")
TAX_RATE = Decimal("0.05")  # 5% sales tax on food and drink



def parse_money(value) -> Decimal:
    """Parse a price from JSON ("4.50", "4.5", 4.5, 4). Raises ValueError if it is not a valid amount
    with at most two decimals."""
    if isinstance(value, bool) or value is None:
        raise ValueError("not an amount")
    try:
        amount = Decimal(str(value))
    except InvalidOperation as exc:
        raise ValueError("not an amount") from exc
    if not amount.is_finite():
        raise ValueError("not an amount")
    if amount != amount.quantize(CENT):
        raise ValueError("more than two decimals")
    return amount.quantize(CENT)


def round_cent(amount: Decimal) -> Decimal:
    return amount.quantize(CENT, rounding=ROUND_HALF_UP)


def tax_on(taxable: Decimal, rate: Decimal = TAX_RATE) -> Decimal:
    """Sales tax on an amount, rounded to the cent."""
    # Exact product first, then a single half-up rounding to the cent. (A limited-precision context
    # rounded the product twice and overcharged a cent on some bills of $200 and more.)
    return round_cent(taxable * rate)


def fmt(amount: Decimal) -> str:
    """Money as it appears in JSON: "4.50"."""
    return f"{round_cent(amount):.2f}"
