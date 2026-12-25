"""Daily sales report in the café's local time, America/New_York (T06); combos (T08); refunds (T09)."""
import json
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
            refunds = conn.execute("SELECT * FROM order_refunds WHERE order_id = ?", (o["id"],)).fetchall()
            refunded = sum((parse_money(r["amount"]) for r in refunds), Decimal("0.00"))
            kept = total - refunded
            n_orders += 1
            sales += kept
            hours[hour]["orders"] += 1
            hours[hour]["sales"] += kept
            already = {}
            for r in refunds:
                r_lines = json.loads(r["lines"]) if r["lines"] else []
                for tl in r_lines:
                    for ln in conn.execute("SELECT * FROM order_lines WHERE order_id = ?", (o["id"],)).fetchall():
                        if (("item_id" in tl and tl["item_id"] == ln["item_id"]) or
                                ("combo_id" in tl and tl["combo_id"] == ln["combo_id"])):
                            already[ln["id"]] = already.get(ln["id"], 0) + tl["qty"]
                            break
            for ln in conn.execute("SELECT * FROM order_lines WHERE order_id = ?", (o["id"],)).fetchall():
                kept_qty = ln["qty"] - already.get(ln["id"], 0)
                if kept_qty <= 0:
                    continue
                qty = kept_qty
                unit = parse_money(ln["unit_price"])
                if ln["combo_id"] is not None:
                    combo_qty[ln["combo_id"]] += qty
                    combo_sales[ln["combo_id"]] += unit * qty
                    for ci in conn.execute("SELECT * FROM combo_items WHERE combo_id = ?", (ln["combo_id"],)):
                        item_qty[ci["item_id"]] += ci["qty"] * qty
                    continue
                item_qty[ln["item_id"]] += qty
                item_sales[ln["item_id"]] += unit * qty
        names = {r["id"]: r["name"] for r in conn.execute("SELECT id, name FROM items")}
        combo_names = {r["id"]: r["name"] for r in conn.execute("SELECT id, name FROM combos")}
    out = {
        "date": day.isoformat(), "timezone": "America/New_York", "orders": n_orders, "sales": fmt(sales),
        "by_item": [{"item_id": i, "name": names.get(i), "qty": item_qty[i], "sales": fmt(item_sales[i])}
                    for i in sorted(item_qty)],
        "by_hour": [{"hour": h, "orders": hours[h]["orders"], "sales": fmt(hours[h]["sales"])} for h in range(24)],
    }
    out["by_combo"] = [{"combo_id": c, "name": combo_names.get(c), "qty": combo_qty[c], "sales": fmt(combo_sales[c])}
                       for c in sorted(combo_qty)]
    return out


add_routes(router, "/reports/daily", daily, ["GET"])
