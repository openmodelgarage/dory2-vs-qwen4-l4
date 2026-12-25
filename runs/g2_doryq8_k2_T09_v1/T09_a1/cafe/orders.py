"""Orders and bills (T02), coupons (T03), stock (T04), outlets (T07), combos (T08), payments view (T09)."""
import json
from collections import defaultdict
from decimal import Decimal

from fastapi import APIRouter, Body, Request

from .billing import BillError, compute
from .common import add_routes, db, fail, int_field, iso, now, money_field, parse_dt
from .common import outlet_of
from .money import fmt, parse_money, round_cent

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
    payments = conn.execute("SELECT * FROM order_payments WHERE order_id = ? ORDER BY id", (order_id,)).fetchall()
    refunds = conn.execute("SELECT * FROM order_refunds WHERE order_id = ? ORDER BY id", (order_id,)).fetchall()
    paid = sum((parse_money(p["amount"]) for p in payments), Decimal("0.00"))
    refunded = sum((parse_money(r["amount"]) for r in refunds), Decimal("0.00"))
    due = parse_money(o["total"]) - paid
    status = "paid" if paid >= parse_money(o["total"]) else "open"
    out["paid"] = fmt(paid)
    out["due"] = fmt(due)
    out["status"] = status
    out["payments"] = [
        {"id": p["id"], "order_id": p["order_id"], "method": p["method"], "amount": p["amount"]}
        for p in payments
    ]
    out["refunds"] = [
        {"id": r["id"], "order_id": r["order_id"], "amount": r["amount"],
         "lines": json.loads(r["lines"]) if r["lines"] else [],
         "method": r["method"]} for r in refunds
    ]
    out["refunded"] = fmt(refunded)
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


add_routes(router, "/orders", create_order, ["POST"], 201)
add_routes(router, "/orders/{order_id}", get_order, ["GET"])


def add_payment(request: Request, order_id: int, payload: dict = Body(...)):
    outlet_id = outlet_of(request)
    with db(request).transaction() as conn:
        find_order(conn, order_id, outlet_id)
        total = parse_money(find_order(conn, order_id, outlet_id)["total"])
        paid = sum((parse_money(p["amount"]) for p in conn.execute("SELECT * FROM order_payments WHERE order_id = ?", (order_id,)).fetchall()), Decimal("0.00"))
        due = total - paid
        method = payload.get("method")
        if method not in ("card", "cash"):
            fail(422, "method must be card or cash")
        amount = money_field(payload.get("amount"), "amount")
        if amount > due:
            fail(409, "more than is still due")
        cur = conn.execute("INSERT INTO order_payments (order_id, method, amount) VALUES (?,?,?)", (order_id, method, fmt(amount)))
        new_paid = paid + amount
        out = {"id": cur.lastrowid, "order_id": order_id, "method": method, "amount": fmt(amount)}
        return out


def add_refund(request: Request, order_id: int, payload: dict = Body(...)):
    outlet_id = outlet_of(request)
    with db(request).transaction() as conn:
        order = find_order(conn, order_id, outlet_id)
        total = parse_money(order["total"])
        paid = sum((parse_money(p["amount"]) for p in conn.execute("SELECT * FROM order_payments WHERE order_id = ?", (order_id,)).fetchall()), Decimal("0.00"))
        if paid != total:
            fail(409, "only a fully paid order can be refunded")
        method = payload.get("method")
        if method not in ("card", "cash"):
            fail(422, "method must be card or cash")
        raw_lines = payload.get("lines")
        if not isinstance(raw_lines, list) or not raw_lines:
            fail(422, "a refund needs at least one line")
        lines_request = []
        for ln in raw_lines:
            if not isinstance(ln, dict):
                fail(422, "bad line")
            has_item = "item_id" in ln
            has_combo = "combo_id" in ln
            if has_item and has_combo:
                fail(422, "a line has either item_id or combo_id")
            if not (has_item or has_combo):
                fail(422, "a line needs item_id or combo_id")
            qty = int_field(ln.get("qty"), "qty", 1)
            ref = ln.get("item_id") if has_item else ln.get("combo_id")
            if isinstance(ref, bool) or not isinstance(ref, int):
                fail(422, "unknown line")
            lines_request.append((has_item, ref, qty))
        order_lines = conn.execute("SELECT * FROM order_lines WHERE order_id = ?", (order_id,)).fetchall()
        already = {}
        for r in conn.execute("SELECT * FROM order_refunds WHERE order_id = ?", (order_id,)).fetchall():
            r_lines = json.loads(r["lines"]) if r["lines"] else []
            for tl in r_lines:
                for o in order_lines:
                    if (("item_id" in tl and tl["item_id"] == o["item_id"]) or
                            ("combo_id" in tl and tl["combo_id"] == o["combo_id"])):
                        already[o["id"]] = already.get(o["id"], 0) + tl["qty"]
                        break
        returned = {o["id"]: 0 for o in order_lines}
        for has_item, ref, qty in lines_request:
            matching = [o for o in order_lines if (has_item and o["item_id"] == ref) or (not has_item and o["combo_id"] == ref)]
            if not matching:
                fail(422, "line not on the order")
            available = sum(o["qty"] - already.get(o["id"], 0) for o in matching)
            if qty > available:
                fail(409, "cannot return more than was bought")
            remaining_req = qty
            for o in matching:
                room = o["qty"] - already.get(o["id"], 0) - returned[o["id"]]
                if room <= 0:
                    continue
                take = min(room, remaining_req)
                returned[o["id"]] += take
                remaining_req -= take
                if remaining_req == 0:
                    break
        kept = []
        for o in order_lines:
            kept_qty = o["qty"] - already.get(o["id"], 0) - returned[o["id"]]
            if kept_qty > 0:
                kept.append((parse_money(o["unit_price"]), kept_qty))
        coupon = None
        if order["coupon"]:
            coupon = conn.execute("SELECT * FROM coupons WHERE lower(code) = lower(?)", (order["coupon"],)).fetchone()
        keep_total = compute(kept, coupon, parse_dt(order["created_at"]), strict=False)["total"]
        refunded_so_far = sum((parse_money(r["amount"]) for r in conn.execute("SELECT * FROM order_refunds WHERE order_id = ?", (order_id,)).fetchall()), Decimal("0.00"))
        refund_amount = total - refunded_so_far - keep_total
        if refund_amount < 0:
            refund_amount = Decimal("0.00")
        refund_amount = round_cent(refund_amount)
        for o in order_lines:
            if returned[o["id"]] > 0:
                if o["item_id"] is not None:
                    conn.execute("UPDATE items SET stock = stock + ? WHERE id = ?", (returned[o["id"]], o["item_id"]))
                else:
                    for ci in conn.execute("SELECT * FROM combo_items WHERE combo_id = ?", (o["combo_id"],)).fetchall():
                        conn.execute("UPDATE items SET stock = stock + ? WHERE id = ?", (returned[o["id"]] * ci["qty"], ci["item_id"]))
        lines_payload = [{"item_id": ref, "qty": qty} if has_item else {"combo_id": ref, "qty": qty} for has_item, ref, qty in lines_request]
        cur = conn.execute("INSERT INTO order_refunds (order_id, method, amount, lines) VALUES (?,?,?,?)", (order_id, method, fmt(refund_amount), json.dumps(lines_payload)))
        out = {"id": cur.lastrowid, "order_id": order_id, "amount": fmt(refund_amount), "lines": [{"item_id": ref, "qty": qty} if has_item else {"combo_id": ref, "qty": qty} for has_item, ref, qty in lines_request], "method": method}
        return out

add_routes(router, "/orders/{order_id}/payments", add_payment, ["POST"], 201)
add_routes(router, "/orders/{order_id}/refunds", add_refund, ["POST"], 201)
