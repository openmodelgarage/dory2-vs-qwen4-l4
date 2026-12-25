"""Orders and bills (T02), coupons (T03), stock (T04), outlets (T07), combos (T08), payments view (T09)."""
import json
from collections import defaultdict
from decimal import Decimal

from fastapi import APIRouter, Body, Request

from .billing import BillError, compute
from .common import add_routes, db, fail, int_field, iso, money_field, now, parse_dt, outlet_of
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
    out.update({"tax": o["tax"], "total": o["total"], "created_at": o["created_at"], "outlet_id": o["outlet_id"]})
    out.update({
        "paid": o["paid"],
        "due": o["due"],
        "status": o["status"],
        "refunded": o["refunded"],
        "payments": [{"id": p["id"], "order_id": o["id"], "method": p["method"], "amount": p["amount"]}
                     for p in conn.execute("SELECT * FROM payments WHERE order_id = ? ORDER BY id", (o["id"],))],
        "refunds": [{"id": r["id"], "order_id": o["id"], "amount": r["amount"], "lines": json.loads(r["lines"]), "method": r["method"]}
                    for r in conn.execute("SELECT * FROM refunds WHERE order_id = ? ORDER BY id", (o["id"],))],
    })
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
            "INSERT INTO orders (created_at, subtotal, tax, total, coupon, discount, taxable, outlet_id, paid, due, status, refunded) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
            (iso(at), fmt(bill["subtotal"]), fmt(bill["tax"]), fmt(bill["total"]), coupon["code"] if coupon else None,
             fmt(bill["discount"]), fmt(bill["taxable"]), outlet_id, "0.00", fmt(bill["total"]), "open", "0.00"))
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


def payment_order(request: Request, order_id: int, payload: dict = Body(...)):
    outlet_id = outlet_of(request)
    with db(request).transaction() as conn:
        order = find_order(conn, order_id, outlet_id)
        method = payload.get("method")
        if method not in ("card", "cash"):
            fail(422, "method must be card or cash")
        if order["status"] == "paid":
            fail(409, "the order is already paid")
        amount = money_field(payload.get("amount"), "amount")
        if amount > parse_money(order["due"]):
            fail(409, "amount is more than what is still due")
        cur = conn.execute("INSERT INTO payments (order_id, method, amount) VALUES (?,?,?)",
                           (order["id"], method, fmt(amount)))
        new_paid = parse_money(order["paid"]) + amount
        conn.execute("UPDATE orders SET paid = ? WHERE id = ?", (fmt(new_paid), order["id"]))
        conn.execute("UPDATE orders SET due = ? WHERE id = ?", (fmt(parse_money(order["total"]) - new_paid), order["id"]))
        if new_paid >= parse_money(order["total"]):
            conn.execute("UPDATE orders SET status = 'paid' WHERE id = ?", (order["id"],))
        return {"id": cur.lastrowid, "order_id": order["id"], "method": method, "amount": fmt(amount)}


def refund_order(request: Request, order_id: int, payload: dict = Body(...)):
    outlet_id = outlet_of(request)
    with db(request).transaction() as conn:
        order = find_order(conn, order_id, outlet_id)
        method = payload.get("method")
        if method not in ("card", "cash"):
            fail(422, "method must be card or cash")
        if order["status"] != "paid":
            fail(409, "the order must be fully paid")
        raw_lines = payload.get("lines")
        if not isinstance(raw_lines, list) or not raw_lines:
            fail(422, "a refund needs at least one line")
        plan = []
        new_returned = defaultdict(int)
        for ln in raw_lines:
            if not isinstance(ln, dict):
                fail(422, "bad line")
            qty = int_field(ln.get("qty"), "qty", 1)
            if ("item_id" in ln) == ("combo_id" in ln):
                fail(422, "a refund line has either item_id or combo_id")
            if "item_id" in ln:
                ref = ln.get("item_id")
                if isinstance(ref, bool) or not isinstance(ref, int):
                    fail(422, "unknown item")
                rows = conn.execute("SELECT * FROM order_lines WHERE order_id = ? AND item_id = ? AND combo_id IS NULL", (order["id"], ref)).fetchall()
                if not rows:
                    fail(422, "unknown item")
                ref_name = "item_id"
            else:
                ref = ln.get("combo_id")
                if isinstance(ref, bool) or not isinstance(ref, int):
                    fail(422, "unknown combo")
                rows = conn.execute("SELECT * FROM order_lines WHERE order_id = ? AND combo_id = ?", (order["id"], ref)).fetchall()
                if not rows:
                    fail(422, "unknown combo")
                ref_name = "combo_id"
            remaining = qty
            for row in rows:
                already = conn.execute("SELECT COALESCE(SUM(qty), 0) FROM refund_lines WHERE order_line_id = ?", (row["id"],)).fetchone()[0]
                avail = row["qty"] - already
                take = min(remaining, avail)
                if take > 0:
                    plan.append((row["id"], ref, take, ref_name))
                    new_returned[row["id"]] += take
                    remaining -= take
            if remaining > 0:
                fail(409, "cannot return more than was bought (minus earlier returns)")
        coupon = None
        if order["coupon"]:
            coupon = conn.execute("SELECT * FROM coupons WHERE lower(code) = lower(?)", (order["coupon"].strip(),)).fetchone()
        kept = []
        for ln in conn.execute("SELECT * FROM order_lines WHERE order_id = ?", (order["id"],)).fetchall():
            total_returned = conn.execute("SELECT COALESCE(SUM(qty), 0) FROM refund_lines WHERE order_line_id = ?", (ln["id"],)).fetchone()[0] + new_returned.get(ln["id"], 0)
            kept_qty = ln["qty"] - total_returned
            if kept_qty > 0:
                kept.append((parse_money(ln["unit_price"]), kept_qty))
        kept_total = compute(kept, coupon, parse_dt(order["created_at"]), strict=False)["total"]
        total = parse_money(order["total"])
        already_refunded = parse_money(order["refunded"])
        amt = round_cent(total - already_refunded - kept_total)
        if amt < 0:
            amt = Decimal("0.00")
        out_lines = [{"qty": qty, ref_name: ref} for order_line_id, ref, qty, ref_name in plan]
        cur = conn.execute("INSERT INTO refunds (order_id, method, amount, lines) VALUES (?,?,?,?)",
                           (order["id"], method, fmt(amt), json.dumps(out_lines)))
        refund_id = cur.lastrowid
        for order_line_id, ref, qty, ref_name in plan:
            conn.execute("INSERT INTO refund_lines (order_id, order_line_id, qty) VALUES (?,?,?)", (order["id"], order_line_id, qty))
        conn.execute("UPDATE orders SET refunded = ? WHERE id = ?", (fmt(already_refunded + amt), order["id"]))
        for order_line_id, ref, qty, ref_name in plan:
            ln = conn.execute("SELECT * FROM order_lines WHERE id = ?", (order_line_id,)).fetchone()
            if ln["combo_id"] is not None:
                for ci in conn.execute("SELECT * FROM combo_items WHERE combo_id = ?", (ln["combo_id"],)).fetchall():
                    conn.execute("UPDATE items SET stock = stock + ? WHERE id = ? AND stock IS NOT NULL", (ci["qty"] * qty, ci["item_id"]))
            else:
                conn.execute("UPDATE items SET stock = stock + ? WHERE id = ? AND stock IS NOT NULL", (qty, ln["item_id"]))
        return {"id": refund_id, "order_id": order["id"], "amount": fmt(amt), "lines": out_lines, "method": method}


add_routes(router, "/orders", create_order, ["POST"], 201)
add_routes(router, "/orders/{order_id}", get_order, ["GET"])
add_routes(router, "/orders/{order_id}/payments", payment_order, ["POST"], 201)
add_routes(router, "/orders/{order_id}/refunds", refund_order, ["POST"], 201)
