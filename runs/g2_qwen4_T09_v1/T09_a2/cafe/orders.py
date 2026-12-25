"""Orders and bills (T02), coupons (T03), stock (T04), outlets (T07), combos (T08), payments and refunds (T09)."""
from collections import defaultdict
from decimal import Decimal

from fastapi import APIRouter, Body, Request

from .billing import BillError, compute
from .common import add_routes, db, fail, int_field, iso, money_field, now, parse_dt
from .common import outlet_of
from .money import fmt, parse_money

router = APIRouter()
ZERO = Decimal("0.00")
METHODS = ("card", "cash")


def line_key(item_id, combo_id):
    """What a line refers to: a combo as a whole, or one of the order's plain item lines."""
    return ("combo", combo_id) if combo_id is not None else ("item", item_id)


def payment_out(row) -> dict:
    return {"id": row["id"], "order_id": row["order_id"], "method": row["method"],
            "amount": fmt(parse_money(row["amount"]))}


def refund_out(conn, refund_id: int) -> dict:
    r = conn.execute("SELECT * FROM refunds WHERE id = ?", (refund_id,)).fetchone()
    lines = [{"item_id": rl["item_id"], "combo_id": rl["combo_id"], "qty": rl["qty"]}
             for rl in conn.execute("SELECT * FROM refund_lines WHERE refund_id = ? ORDER BY rowid", (refund_id,))]
    return {"id": r["id"], "order_id": r["order_id"], "amount": fmt(parse_money(r["amount"])),
            "lines": lines, "method": r["method"]}


def paid_of(conn, order_id: int) -> Decimal:
    rows = conn.execute("SELECT amount FROM payments WHERE order_id = ?", (order_id,)).fetchall()
    return sum((parse_money(r["amount"]) for r in rows), ZERO)


def refunded_of(conn, order_id: int) -> Decimal:
    rows = conn.execute("SELECT amount FROM refunds WHERE order_id = ?", (order_id,)).fetchall()
    return sum((parse_money(r["amount"]) for r in rows), ZERO)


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
    total = parse_money(o["total"])
    paid = paid_of(conn, order_id)
    out["paid"] = fmt(paid)
    out["due"] = fmt(total - paid)
    out["status"] = "paid" if paid >= total else "open"
    out["payments"] = [payment_out(p) for p in
                       conn.execute("SELECT * FROM payments WHERE order_id = ? ORDER BY id", (order_id,))]
    out["refunds"] = [refund_out(conn, r["id"]) for r in
                      conn.execute("SELECT * FROM refunds WHERE order_id = ? ORDER BY id", (order_id,))]
    out["refunded"] = fmt(refunded_of(conn, order_id))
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


def get_order(request: Request, order_id: int):
    outlet_id = outlet_of(request)
    with db(request).transaction() as conn:
        find_order(conn, order_id, outlet_id)
        return order_out(conn, order_id)


def add_payment(request: Request, order_id: int, payload: dict = Body(...)):
    outlet_id = outlet_of(request)
    method = payload.get("method")
    if method not in METHODS:
        fail(422, "method must be card or cash")
    amount = money_field(payload.get("amount"), "amount")
    with db(request).transaction() as conn:
        order = find_order(conn, order_id, outlet_id)
        total = parse_money(order["total"])
        paid = paid_of(conn, order_id)
        if paid >= total:
            fail(409, "this order is already paid")
        if paid + amount > total:
            fail(409, "the amount is more than what is still due")
        cur = conn.execute("INSERT INTO payments (order_id, method, amount, created_at) VALUES (?,?,?,?)",
                           (order_id, method, fmt(amount), iso(now(request))))
        return payment_out(conn.execute("SELECT * FROM payments WHERE id = ?", (cur.lastrowid,)).fetchone())


def refund_order(request: Request, order_id: int, payload: dict = Body(...)):
    outlet_id = outlet_of(request)
    method = payload.get("method")
    if method not in METHODS:
        fail(422, "method must be card or cash")
    raw_lines = payload.get("lines")
    if not isinstance(raw_lines, list) or not raw_lines:
        fail(422, "a refund needs at least one line")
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
    with db(request).transaction() as conn:
        order = find_order(conn, order_id, outlet_id)
        if paid_of(conn, order_id) < parse_money(order["total"]):
            fail(409, "only a fully paid order can be refunded")
        bought, unit_of = defaultdict(int), {}
        for ln in conn.execute("SELECT * FROM order_lines WHERE order_id = ? ORDER BY id", (order_id,)).fetchall():
            bought[line_key(ln["item_id"], ln["combo_id"])] += ln["qty"]
            unit_of[line_key(ln["item_id"], ln["combo_id"])] = parse_money(ln["unit_price"])
        returned = defaultdict(int)  # what earlier refunds already gave back
        for rl in conn.execute("""SELECT rl.item_id, rl.combo_id, rl.qty FROM refund_lines rl
                                  JOIN refunds rf ON rf.id = rl.refund_id WHERE rf.order_id = ?""",
                                (order_id,)).fetchall():
            returned[line_key(rl["item_id"], rl["combo_id"])] += rl["qty"]
        ask = defaultdict(int)
        back = defaultdict(int)  # item_id -> qty that goes back into stock
        for kind, ref, qty in wanted:
            if isinstance(ref, bool) or not isinstance(ref, int):
                fail(422, "unknown item")
            if (kind, ref) not in bought:
                fail(422, "that line is not on the order")
            if returned[(kind, ref)] + ask[(kind, ref)] + qty > bought[(kind, ref)]:
                fail(409, "this line cannot be returned in full again")
            ask[(kind, ref)] += qty
            if kind == "combo":
                for ci in conn.execute("SELECT * FROM combo_items WHERE combo_id = ?", (ref,)).fetchall():
                    back[ci["item_id"]] += ci["qty"] * qty
            else:
                back[ref] += qty
        kept = [(unit_of[key], qty - returned[key] - ask[key]) for key, qty in bought.items()
                if qty - returned[key] - ask[key] > 0]
        coupon = None
        if order["coupon"] is not None:
            coupon = conn.execute("SELECT * FROM coupons WHERE lower(code) = lower(?)", (order["coupon"],)).fetchone()
        # What the customer keeps is priced as a new order: same coupon, same prices, same time; without the
        # coupon when the kept lines no longer qualify for it.
        kept_bill = compute(kept, coupon, parse_dt(order["created_at"]), strict=False)
        amount = max(ZERO, parse_money(order["total"]) - refunded_of(conn, order_id) - kept_bill["total"])
        cur = conn.execute("INSERT INTO refunds (order_id, method, amount, created_at) VALUES (?,?,?,?)",
                           (order_id, method, fmt(amount), iso(now(request))))
        refund_id = cur.lastrowid
        for kind, ref, qty in wanted:
            conn.execute("INSERT INTO refund_lines (refund_id, order_id, item_id, combo_id, qty) VALUES (?,?,?,?,?)",
                         (refund_id, order_id, ref if kind == "item" else None,
                          ref if kind == "combo" else None, qty))
        for item_id, qty in back.items():
            conn.execute("UPDATE items SET stock = stock + ? WHERE id = ? AND stock IS NOT NULL", (qty, item_id))
        return refund_out(conn, refund_id)


add_routes(router, "/orders", create_order, ["POST"], 201)
add_routes(router, "/orders/{order_id}", get_order, ["GET"])
add_routes(router, "/orders/{order_id}/payments", add_payment, ["POST"], 201)
add_routes(router, "/orders/{order_id}/refunds", refund_order, ["POST"], 201)
