"""Orders and bills (T02), coupons (T03), stock (T04), outlets (T07), combos (T08), payments view (T09)."""
from collections import defaultdict
from decimal import Decimal

from fastapi import APIRouter, Body, Request

import json

from .billing import BillError, compute
from .common import add_routes, db, fail, int_field, iso, now
from .common import outlet_of
from .money import fmt, parse_money

router = APIRouter()


def order_out(conn, order_id: int) -> dict:
    o = conn.execute("SELECT * FROM orders WHERE id = ?", (order_id,)).fetchone()
    lines = []
    for ln in conn.execute("SELECT * FROM order_lines WHERE order_id = ? ORDER BY id", (order_id,)):
        line = {"item_id": ln["item_id"], "name": ln["name"], "qty": ln["qty"],
                "unit_price": ln["unit_price"], "line_total": ln["line_total"]}
        line["combo_id"] = ln["combo_id"]
        lines.append(line)
    out = {"id": o["id"], "lines": lines, "subtotal": o["subtotal"]}
    out["coupon"] = o["coupon"]
    out["discount"] = o["discount"]
    out["taxable"] = o["taxable"]
    out.update({"tax": o["tax"], "total": o["total"], "created_at": o["created_at"]})
    out["outlet_id"] = o["outlet_id"]
    out["payments"] = _parse_payments(o["payments"])
    out["refunds"] = _parse_refunds(o["refunds"])
    out["refunded"] = _parse_refunded(o["refunded"])
    paid = _parse_paid(o["payments"])
    refunded = _parse_refunded(o["refunded"])
    due = parse_money(o["total"]) - paid
    out["paid"] = paid
    out["due"] = due
    out["status"] = "paid" if paid >= parse_money(o["total"]) else "open"
    return out


def find_order(conn, order_id: int, outlet_id: int = 1):
    row = conn.execute("SELECT * FROM orders WHERE id = ?", (order_id,)).fetchone()
    if row is None or row["outlet_id"] != outlet_id:
        fail(404, "unknown order")
    return row


def create_order(request: Request, payload: dict = Body(...)):
    outlet_id = outlet_of(request)
    raw_lines = payload.get("lines")
    if not isinstance(raw_lines, list) or not raw_lines:
        fail(422, "an order needs at least one line")
    wanted = []  # (kind, id, qty)
    for ln in raw_lines:
        if not isinstance(ln, dict):
            fail(422, "bad line")
        qty = int_field(ln.get("qty"), "qty", 1)
        if ("item_id" in ln) == ("combo_id" in ln):
            fail(422, "a line has either item_id or combo_id")
        if "combo_id" in ln:
            wanted.append(("combo", ln["combo_id"], qty))
            continue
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
            if kind == "combo":
                combo = conn.execute("SELECT * FROM combos WHERE id = ? AND outlet_id = ?", (ref, outlet_id)).fetchone()
                if combo is None:
                    fail(422, "unknown combo")
                for ci in conn.execute("SELECT * FROM combo_items WHERE combo_id = ?", (ref,)).fetchall():
                    part = conn.execute("SELECT * FROM items WHERE id = ?", (ci["item_id"],)).fetchone()
                    if not part["available"]:
                        fail(409, f"{part['name']} is not available")
                    need[part["id"]] += ci["qty"] * qty
                priced.append((None, ref, combo["name"], parse_money(combo["price"]), qty))
                continue
            item = conn.execute("SELECT * FROM items WHERE id = ?", (ref,)).fetchone()
            if item is None or item["outlet_id"] != outlet_id:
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
            "INSERT INTO orders (created_at, subtotal, tax, total, coupon, discount, taxable, outlet_id) VALUES (?,?,?,?,?,?,?,?)",
            (iso(at), fmt(bill["subtotal"]), fmt(bill["tax"]), fmt(bill["total"]), coupon["code"] if coupon else None,
             fmt(bill["discount"]), fmt(bill["taxable"]), outlet_id))
        order_id = cur.lastrowid
        for item_id, combo_id, name, unit, qty in priced:
            conn.execute("INSERT INTO order_lines (order_id, item_id, combo_id, name, qty, unit_price, line_total) VALUES (?,?,?,?,?,?,?)",
                         (order_id, item_id, combo_id, name, qty, fmt(unit), fmt(unit * qty)))
        for item_id, qty in need.items():
            conn.execute("UPDATE items SET stock = stock - ? WHERE id = ? AND stock IS NOT NULL", (qty, item_id))
        return order_out(conn, order_id)


def create_payment(request: Request, payload: dict = Body(...)):
    outlet_id = outlet_of(request)
    method = payload.get("method")
    if method not in ("card", "cash"):
        fail(422, "method must be card or cash")
    amount = money_field(payload.get("amount"), "amount")
    with db(request).transaction() as conn:
        find_order(conn, payload["order_id"], outlet_id)
        order = conn.execute("SELECT * FROM orders WHERE id = ?", (payload["order_id"],)).fetchone()
        paid = _parse_paid(order["payments"])
        refunded = _parse_refunded(order["refunded"])
        due = parse_money(order["total"]) - paid
        if paid >= parse_money(order["total"]):
            fail(409, "the order is already fully paid")
        if amount > due:
            fail(409, "the amount is more than what is still due")
        conn.execute(
            "INSERT INTO payments (order_id, method, amount) VALUES (?,?,?)",
            (payload["order_id"], method, str(amount)))
        conn.execute(
            "UPDATE orders SET paid = ? WHERE id = ?",
            (fmt(paid + amount), payload["order_id"]))
        return {"id": payload["order_id"], "order_id": payload["order_id"], "method": method, "amount": fmt(amount)}


def create_refund(request: Request, payload: dict = Body(...)):
    outlet_id = outlet_of(request)
    with db(request).transaction() as conn:
        find_order(conn, payload["order_id"], outlet_id)
        order = conn.execute("SELECT * FROM orders WHERE id = ?", (payload["order_id"],)).fetchone()
        if order["status"] != "paid":
            fail(409, "the order is not fully paid")
        lines = payload["lines"]
        refunds = []
        for ln in lines:
            qty = int_field(ln.get("qty"), "qty", 1)
            ref = ln.get("item_id") or ln.get("combo_id")
            if ref is not None:
                ols = conn.execute("SELECT * FROM order_lines WHERE order_id = ? AND combo_id IS NULL AND item_id = ?", (payload["order_id"], ref)).fetchall()
                if not ols:
                    fail(422, "not on the order")
                # used to track the total already refunded for this line
                refunded_so_far = _refunded_so_far(order["refunds"], ref, None)
            else:
                ols = conn.execute("SELECT * FROM order_lines WHERE order_id = ? AND combo_id = ?", (payload["order_id"], ref)).fetchall()
                if not ols:
                    fail(422, "not on the order")
                refunded_so_far = _refunded_so_far(order["refunds"], None, ref)
            if qty > (ols[0]["qty"] - refunded_so_far):
                fail(409, "a line cannot return more than was bought minus what was already returned")
        for ln in lines:
            if ln["item_id"] is not None:
                con = conn.execute("SELECT * FROM items WHERE id = ?", (ln["item_id"],)).fetchone()
                if con is None:
                    fail(422, "not on the order")
                for ol in ols:
                    stock = conn.execute("SELECT stock FROM items WHERE id = ?", (ol["item_id"],)).fetchone()["stock"]
                    if stock is not None and stock < ln["qty"]:
                        fail(409, "not enough stock")
                    conn.execute("UPDATE items SET stock = stock + ? WHERE id = ?", (ln["qty"], ln["item_id"]))
            else:
                combo = conn.execute("SELECT * FROM combos WHERE id = ?", (ref,)).fetchone()
                if combo is None:
                    fail(422, "not on the order")
                for ci in conn.execute("SELECT * FROM combo_items WHERE combo_id = ?", (ref,)).fetchall():
                    part = conn.execute("SELECT * FROM items WHERE id = ?", (ci["item_id"],)).fetchone()
                    if not part["available"]:
                        fail(409, f"{part['name']} is not available")
                    stock = conn.execute("SELECT stock FROM items WHERE id = ?", (ci["item_id"],)).fetchone()["stock"]
                    if stock is not None and stock < ln["qty"]:
                        fail(409, "not enough stock")
                    conn.execute("UPDATE items SET stock = stock + ? WHERE id = ?", (ln["qty"], ci["item_id"]))
        keep = _kept_cost(lines, order["refunds"])
        kept_subtotal = _kept_subtotal(lines, order["refunds"])
        at = now(request)
        refund_amount = parse_money(order["total"]) - _refunded_total(order["refunds"]) - keep
        if refund_amount < 0:
            refund_amount = Decimal("0.00")
        conn.execute(
            "INSERT INTO refunds (order_id, amount, lines, method) VALUES (?,?,?,?)",
            (payload["order_id"], str(refund_amount), json.dumps(lines), payload["method"]))
        conn.execute("UPDATE orders SET refunded = ? WHERE id = ?", (fmt(refund_amount), payload["order_id"]))
        return {"id": payload["order_id"], "order_id": payload["order_id"], "amount": fmt(refund_amount), "lines": json.dumps(lines), "method": payload["method"]}


def _refunded_so_far(order_refunds, item_id, combo_id):
    qty = 0
    for r in order_refunds:
        for ln in r:
            if ln["combo_id"] == combo_id:
                qty += ln["qty"]
            elif ln["item_id"] == item_id and ln["combo_id"] is None:
                qty += ln["qty"]
    return qty


def _kept_subtotal(lines, order_refunds):
    subtotal = Decimal("0.00")
    for ln in lines:
        if ln["item_id"] is not None:
            unit = None
            ols = order_lines_for_order(lines, order_refunds, ln["item_id"])
        ...
    return subtotal


def _kept_cost(lines, order_refunds):
    at = now(None)
    subtotal = Decimal("0.00")
    for ln in lines:
        if ln["item_id"] is not None:
            ols = [o["line_total"] for o in ...]
    return subtotal - ...


def _kept_lines_for_order(lines, order_refunds):
    """Return the order_lines matching each request line, at their unit prices."""
    out = []
    for ln in lines:
        if ln["item_id"] is not None:
            ols = [o for o in order_lines_for_order(order_refunds, ln["item_id"])]
            # o["line_total"] is stored... actually unit_price from the line
    return out


def order_lines_for_order(order_refunds, item_id=None, combo_id=None):
    if item_id is not None:
        return [o for o in order_lines if (o["item_id"] == item_id and o["combo_id"] is None)]
    if combo_id is not None:
        return [o for o in order_lines if (o["item_id"] is None and o["combo_id"] == combo_id)]
    return []


def get_order(request: Request, order_id: int):
    outlet_id = outlet_of(request)
    with db(request).transaction() as conn:
        find_order(conn, order_id, outlet_id)
        return order_out(conn, order_id)


add_routes(router, "/orders", create_order, ["POST"], 201)
add_routes(router, "/orders/{order_id}", get_order, ["GET"])
add_routes(router, "/orders/{order_id}/payments", create_payment, ["POST"], 201)
add_routes(router, "/orders/{order_id}/refunds", create_refund, ["POST"], 201)
