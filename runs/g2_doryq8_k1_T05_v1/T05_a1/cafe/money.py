"""Money helpers for the till.

Amounts are Decimal dollars with two decimals (cents). In JSON, money is a string such as "4.50".
"""
from decimal import ROUND_HALF_UP, Context, Decimal, InvalidOperation

CENT = Decimal("0.01")
TAX_RATE = Decimal("0.05")  # 5% sales tax on food and drink

# Arithmetic context for the till: half-up rounding like a shop receipt.
# Five significant digits is plenty for a coffee shop.
TILL = Context(prec=5, rounding=ROUND_HALF_UP)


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
    return round_cent(taxable * rate)


def fmt(amount: Decimal) -> str:
    """Money as it appears in JSON: "4.50"."""
    return f"{round_cent(amount):.2f}"
