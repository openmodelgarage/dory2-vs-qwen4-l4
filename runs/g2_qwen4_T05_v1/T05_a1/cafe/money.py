"""Money helpers for the till.

Amounts are Decimal dollars with two decimals (cents). In JSON, money is a string such as "4.50".
"""
from decimal import ROUND_HALF_UP, Context, Decimal, InvalidOperation, localcontext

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


def exact_product(a: Decimal, b: Decimal) -> Decimal:
    """a * b with no rounding at all: the context carries every digit the exact product needs.

    The coefficient of a product has at most as many digits as the two coefficients together, so this
    precision is always enough and the product comes out exact.
    """
    digits = len(a.as_tuple().digits) + len(b.as_tuple().digits)
    with localcontext(Context(prec=digits, rounding=ROUND_HALF_UP)):
        return a * b


def tax_on(taxable: Decimal, rate: Decimal = TAX_RATE) -> Decimal:
    """Sales tax on an amount, rounded to the cent."""
    # Exact product first, then a single half-up rounding to the cent. Rounding the product to a few
    # digits before rounding to the cent rounds twice, and the second rounding can tip a value that is
    # below a half-cent up to the next cent: 200.09 at 5% is 10.0045, so the tax is 10.00, not 10.01.
    return round_cent(exact_product(taxable, rate))


def fmt(amount: Decimal) -> str:
    """Money as it appears in JSON: "4.50"."""
    return f"{round_cent(amount):.2f}"
