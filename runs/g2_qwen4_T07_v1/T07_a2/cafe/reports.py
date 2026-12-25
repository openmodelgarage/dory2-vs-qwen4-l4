"""Daily sales report in the café's local time, America/New_York (T06); combos (T08); refunds (T09)."""
from collections import defaultdict
from datetime import date as Date, datetime, time, timedelta
from zoneinfo import ZoneInfo
from decimal import Decimal

from fastapi import APIRouter, Request

from .common import add_routes, db, fail, parse_dt, require_outlet
from .money import fmt, parse_money

router = APIRouter()
LOCAL = ZoneInfo("America/New_York")
ZERO = Decimal("0.00")


def _daily(request: Request, outlet_id: int, date: str | None = None):
    with db(request).transaction() as conn:
        require_outlet(conn, outlet_id)
        try:
            day = Date.fromisoformat(date or "")
        except ValueError:
            fail(422, "date must be YYYY-MM-DD")
        start = datetime.combine(day, time(0), LOCAL)
        end = start + timedelta(days=1)
        n_orders = 0
        sales = ZERO
        hours = [{"orders": 0, "sales": ZERO} for _ in range(24)]
        item_qty, item_sales = defaultdict(int), defaultdict(lambda: ZERO)
        orders = conn.execute("SELECT * FROM orders WHERE outlet_id = ? ORDER BY id", (outlet_id,)).fetchall()
        for o in orders:
            at = parse_dt(o["created_at"])
            if not (start <= at < end):
                continue
            hour = at.astimezone(LOCAL).hour
            total = parse_money(o["total"])
            n_orders += 1
            sales += total
            hours[hour]["orders"] += 1
            hours[hour]["sales"] += total
            for ln in conn.execute("SELECT * FROM order_lines WHERE order_id = ?", (o["id"],)).fetchall():
                qty = ln["qty"]
                unit = parse_money(ln["unit_price"])
                item_qty[ln["item_id"]] += qty
                item_sales[ln["item_id"]] += unit * qty
        names = {r["id"]: r["name"] for r in conn.execute("SELECT id, name FROM items")}
    out = {
        "date": day.isoformat(), "timezone": "America/New_York", "orders": n_orders, "sales": fmt(sales),
        "by_item": [{"item_id": i, "name": names.get(i), "qty": item_qty[i], "sales": fmt(item_sales[i])}
                    for i in sorted(item_qty)],
        "by_hour": [{"hour": h, "orders": hours[h]["orders"], "sales": fmt(hours[h]["sales"])} for h in range(24)],
    }
    return out


def daily(request: Request, date: str | None = None):
    return _daily(request, 1, date)


def daily_outlet(request: Request, outlet_id: int, date: str | None = None):
    return _daily(request, outlet_id, date)


add_routes(router, "/reports/daily", daily, ["GET"])
add_routes(router, "/outlets/{outlet_id}/reports/daily", daily_outlet, ["GET"])
