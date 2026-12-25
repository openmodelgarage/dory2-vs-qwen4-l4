from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation

import httpx
import pytest
from fastapi.testclient import TestClient

from cafe.clock import FixedClock
from cafe.main import create_app

# Money in a response may be a string ("4.50") or a JSON number (4.5): the tests read it to the cent.
# Every response's JSON passes through normalize_money(), which turns a money field that is exact to the cent
# into the "4.50" string the tests compare with. Anything else is left as it is (and the comparison fails).
MONEY_KEYS = {"price", "subtotal", "discount", "taxable", "tax", "total", "unit_price", "line_total", "min_order",
              "amount", "paid", "due", "refunded", "sales"}
_CENT = Decimal("0.01")


def _canon(value):
    if isinstance(value, bool) or not isinstance(value, (str, int, float)):
        return value
    try:
        d = Decimal(str(value))
    except InvalidOperation:
        return value
    if not d.is_finite() or d != d.quantize(_CENT):
        return value
    return f"{abs(d) if d == 0 else d:.2f}"


def normalize_money(obj):
    if isinstance(obj, list):
        return [normalize_money(x) for x in obj]
    if isinstance(obj, dict):
        return {k: (_canon(v) if k in MONEY_KEYS or (k == "value" and obj.get("kind") == "flat") else normalize_money(v))
                for k, v in obj.items()}
    return obj


_orig_json = httpx.Response.json
httpx.Response.json = lambda self, **kwargs: normalize_money(_orig_json(self, **kwargs))


@pytest.fixture
def clock():
    return FixedClock(datetime(2026, 12, 1, 15, 0, tzinfo=timezone.utc))  # 10:00 in New York


@pytest.fixture
def client(tmp_path, clock):
    app = create_app(db_path=str(tmp_path / "cafe.db"), clock=clock)
    with TestClient(app) as c:
        yield c
