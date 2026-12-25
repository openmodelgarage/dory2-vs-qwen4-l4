"""Daily sales report in the café's local time, America/New_York (T06); combos (T08); refunds (T09)."""
from collections import defaultdict
from datetime import date as Date, datetime, time, timedelta
from zoneinfo import ZoneInfo
from decimal import Decimal

from fastapi import APIRouter, Request

from .common import add_routes, db, fail, parse_dt
from .common import outlet_of
from .money import fmt, parse_money

router = APIRouter()
LOCAL = ZoneInfo("America/New_York")
ZERO = Decimal("0.00")


def take(conn, item_qty, item_sales, combo_qty, combo_sales, units, refund_id: int) -> None:
    """What a refund gave back: out of the day's figures of the order it belongs to."""
    for rl in conn.execute("SELECT * FROM refund_lines WHERE refund_id = ? ORDER BY rowid", (refund_id,)).fetchall():
        qty = rl["qty"]
        unit = units.get(("combo", rl["combo_id"]) if rl["combo_id"] is not None else ("item", rl["item_id"]), ZERO)
        if rl["combo_id"] is not None:
            combo_qty[rl["combo_id"]] -= qty
            combo_sales[rl["combo_id"]] -= unit * qty
            for ci in conn.execute("SELECT * FROM combo_items WHERE combo_id = ?", (rl["combo_id"],)).fetchall():
                item_qty[ci["item_id"]] -= ci["qty"] * qty
            continue
        item_qty[rl["item_id"]] -= qty
        item_sales[rl["item_id"]] -= unit * qty


def daily(request: Request, date: str | None = None):
    outlet_id = outlet_of(request)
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
    combo_qty, combo_sales = defaultdict(int), defaultdict(lambda: ZERO)
    with db(request).transaction() as conn:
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
            units = {}  # what the order charged for each line
            for ln in conn.execute("SELECT * FROM order_lines WHERE order_id = ?", (o["id"],)).fetchall():
                qty = ln["qty"]
                unit = parse_money(ln["unit_price"])
                units[("combo", ln["combo_id"]) if ln["combo_id"] is not None else ("item", ln["item_id"])] = unit
                if ln["combo_id"] is not None:
                    combo_qty[ln["combo_id"]] += qty
                    combo_sales[ln["combo_id"]] += unit * qty
                    for ci in conn.execute("SELECT * FROM combo_items WHERE combo_id = ?", (ln["combo_id"],)).fetchall():
                        item_qty[ci["item_id"]] += ci["qty"] * qty
                    continue
                item_qty[ln["item_id"]] += qty
                item_sales[ln["item_id"]] += unit * qty
            # A refund belongs to the order it refunds, on its day and hour, whenever it happens.
            for rf in conn.execute("SELECT * FROM refunds WHERE order_id = ? ORDER BY id", (o["id"],)).fetchall():
                back = parse_money(rf["amount"])
                sales -= back
                hours[hour]["sales"] -= back
                take(conn, item_qty, item_sales, combo_qty, combo_sales, units, rf["id"])
        names = {r["id"]: r["name"] for r in conn.execute("SELECT id, name FROM items")}
        combo_names = {r["id"]: r["name"] for r in conn.execute("SELECT id, name FROM combos")}
    out = {
        "date": day.isoformat(), "timezone": "America/New_York", "orders": n_orders, "sales": fmt(sales),
        "by_item": [{"item_id": i, "name": names.get(i), "qty": item_qty[i], "sales": fmt(item_sales[i])}
                    for i in sorted(item_qty) if item_qty[i] > 0],
        "by_hour": [{"hour": h, "orders": hours[h]["orders"], "sales": fmt(hours[h]["sales"])} for h in range(24)],
    }
    out["by_combo"] = [{"combo_id": c, "name": combo_names.get(c), "qty": combo_qty[c], "sales": fmt(combo_sales[c])}
                       for c in sorted(combo_qty) if combo_qty[c] > 0]
    return out


add_routes(router, "/reports/daily", daily, ["GET"])
