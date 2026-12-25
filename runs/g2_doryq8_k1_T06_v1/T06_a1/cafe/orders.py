"""Orders and bills (T02), coupons (T03), stock (T04), outlets (T07), combos (T08), payments view (T09)."""
from collections import defaultdict
from datetime import date as _date
from decimal import Decimal

from typing import Optional

from fastapi import APIRouter, Body, Request

from .billing import BillError, compute
from .common import add_routes, db, fail, int_field, iso, now, parse_dt
from .money import fmt, parse_money
from zoneinfo import ZoneInfo

router = APIRouter()


def order_out(conn, order_id: int) -> dict:
    o = conn.execute("SELECT * FROM orders WHERE id = ?", (order_id,)).fetchone()
    lines = []
    for ln in conn.execute("SELECT * FROM order_lines WHERE order_id = ? ORDER BY id", (order_id,)):
        line = {"item_id": ln["item_id"], "name": ln["name"], "qty": ln["qty"],
                "unit_price": ln["unit_price"], "line_total": ln["line_total"]}
        lines.append(line)
    out = {"id": o["id"], "lines": lines, "subtotal": o["subtotal"]}
    out["coupon"] = o["coupon"]
    out["discount"] = o["discount"]
    out["taxable"] = o["taxable"]
    out.update({"tax": o["tax"], "total": o["total"], "created_at": o["created_at"]})
    return out


def find_order(conn, order_id: int, outlet_id: int = 1):
    row = conn.execute("SELECT * FROM orders WHERE id = ?", (order_id,)).fetchone()
    if row is None:
        fail(404, "unknown order")
    return row


def create_order(request: Request, payload: dict = Body(...)):
    outlet_id = 1
    raw_lines = payload.get("lines")
    if not isinstance(raw_lines, list) or not raw_lines:
        fail(422, "an order needs at least one line")
    wanted = []  # (kind, id, qty)
    for ln in raw_lines:
        if not isinstance(ln, dict):
            fail(422, "bad line")
        qty = int_field(ln.get("qty"), "qty", 1)
        wanted.append(("item", ln.get("item_id"), qty))
    code = payload.get("coupon")
    if code is not None and not isinstance(code, str):
        fail(422, "coupon must be a code")
    with db(request).transaction() as conn:
        at = now(request)
        priced = []   # (item_id, combo_id, name, unit_price, qty)
        need = defaultdict(int)   # item_id -> qty taken from stock
        for kind, ref, qty in wanted:
            if isinstance(ref, bool) or not isinstance(ref, int):
                fail(422, "unknown item")
            item = conn.execute("SELECT * FROM items WHERE id = ?", (ref,)).fetchone()
            if item is None:
                fail(422, "unknown item")
            if not item["available"]:
                fail(409, f"{item['name']} is not available")
            need[item["id"]] += qty
            priced.append((item["id"], None, item["name"], parse_money(item["price"]), qty))
        for item_id, qty in need.items():
            stock = conn.execute("SELECT stock FROM items WHERE id = ?", (item_id,)).fetchone()["stock"]
            if stock is not None and stock < qty:
                fail(409, "not enough stock")
        coupon = None
        if code is not None:
            coupon = conn.execute("SELECT * FROM coupons WHERE lower(code) = lower(?)", (code.strip(),)).fetchone()
            if coupon is None:
                fail(409, "unknown coupon")
        try:
            bill = compute([(unit, qty) for _, _, _, unit, qty in priced], coupon, at)
        except BillError as e:
            fail(e.status, e.detail)
        cur = conn.execute(
            "INSERT INTO orders (created_at, subtotal, tax, total, coupon, discount, taxable) VALUES (?,?,?,?,?,?,?)",
            (iso(at), fmt(bill["subtotal"]), fmt(bill["tax"]), fmt(bill["total"]), coupon["code"] if coupon else None,
             fmt(bill["discount"]), fmt(bill["taxable"])))
        order_id = cur.lastrowid
        for item_id, combo_id, name, unit, qty in priced:
            conn.execute("INSERT INTO order_lines (order_id, item_id, name, qty, unit_price, line_total) VALUES (?,?,?,?,?,?)",
                         (order_id, item_id, name, qty, fmt(unit), fmt(unit * qty)))
        for item_id, qty in need.items():
            conn.execute("UPDATE items SET stock = stock - ? WHERE id = ? AND stock IS NOT NULL", (qty, item_id))
        return order_out(conn, order_id)


def get_order(request: Request, order_id: int):
    outlet_id = 1
    with db(request).transaction() as conn:
        find_order(conn, order_id, outlet_id)
        return order_out(conn, order_id)


add_routes(router, "/orders", create_order, ["POST"], 201)
add_routes(router, "/orders/{order_id}", get_order, ["GET"])


def daily(request: Request, date: Optional[str] = None):
    if date is None:
        fail(422, "a date is required")
    try:
        day = _date.fromisoformat(date)
    except ValueError:
        fail(422, "a date must be YYYY-MM-DD")
    with db(request).transaction() as conn:
        ny = ZoneInfo("America/New_York")
        by_hour = [{"hour": h, "orders": 0, "sales": Decimal("0.00")} for h in range(24)]
        item_sales = defaultdict(Decimal)
        item_qty = defaultdict(int)
        item_names = {}
        sales = Decimal("0.00")
        orders_count = 0
        orders = conn.execute("SELECT * FROM orders").fetchall()
        for o in orders:
            created = parse_dt(o["created_at"])
            ny_dt = created.astimezone(ny)
            hour = ny_dt.hour
            orders_count += 1
            sales += Decimal(o["total"])
            by_hour[hour]["orders"] += 1
            by_hour[hour]["sales"] += Decimal(o["total"])
            lines = conn.execute("SELECT * FROM order_lines WHERE order_id = ?", (o["id"],)).fetchall()
            for ln in lines:
                item_sales[ln["item_id"]] += Decimal(ln["line_total"])
                item_qty[ln["item_id"]] += ln["qty"]
                item_names[ln["item_id"]] = ln["name"]
        by_item = []
        for iid in sorted(item_sales):
            by_item.append({
                "item_id": iid,
                "name": item_names[iid],
                "qty": item_qty[iid],
                "sales": fmt(item_sales[iid]),
            })
        return {
            "date": date,
            "timezone": "America/New_York",
            "orders": orders_count,
            "sales": fmt(sales),
            "by_item": by_item,
            "by_hour": [{"hour": h, "orders": by_hour[h]["orders"], "sales": fmt(by_hour[h]["sales"])} for h in range(24)],
        }


add_routes(router, "/reports/daily", daily, ["GET"], 200)
