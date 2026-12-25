"""Orders and bills (T02), coupons (T03), stock (T04), outlets (T07), combos (T08), payments view (T09)."""
from collections import defaultdict
from decimal import Decimal

from fastapi import APIRouter, Body, Request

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
    payments = [{"id": p["id"], "method": p["method"], "amount": p["amount"]}
                for p in conn.execute("SELECT * FROM payments WHERE order_id = ? ORDER BY id", (order_id,))]
    refunds = []
    for r in conn.execute("SELECT * FROM refunds WHERE order_id = ? ORDER BY id", (order_id,)):
        rl = conn.execute("""SELECT ol.item_id, ol.combo_id, rl.qty FROM refund_lines rl
                             JOIN order_lines ol ON ol.id = rl.order_line_id WHERE rl.refund_id = ?""", (r["id"],))
        refunds.append({"id": r["id"], "method": r["method"], "amount": r["amount"],
                        "lines": [dict(x) for x in rl]})
    paid = sum((parse_money(p["amount"]) for p in payments), Decimal("0.00"))
    refunded = sum((parse_money(r["amount"]) for r in refunds), Decimal("0.00"))
    total = parse_money(o["total"])
    out.update({"paid": fmt(paid), "due": fmt(total - paid), "status": "paid" if paid >= total else "open",
                "payments": payments, "refunds": refunds, "refunded": fmt(refunded)})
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
            stock = conn.execute("SELECT stock FROM items WHERE id = ?", (item_id,)).fetchone()["stock"]
            if stock is None:      # unlimited
                continue
            cur = conn.execute("UPDATE items SET stock = stock - ? WHERE id = ? AND stock >= ?", (qty, item_id, qty))
            if cur.rowcount == 0:
                fail(409, "not enough stock")
        return order_out(conn, order_id)


def get_order(request: Request, order_id: int):
    outlet_id = outlet_of(request)
    with db(request).transaction() as conn:
        find_order(conn, order_id, outlet_id)
        return order_out(conn, order_id)


add_routes(router, "/orders", create_order, ["POST"], 201)
add_routes(router, "/orders/{order_id}", get_order, ["GET"])
