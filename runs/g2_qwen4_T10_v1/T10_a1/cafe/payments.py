"""Split payments and refunds (T09); idempotent payments (T10)."""
import hashlib
import json
import sqlite3
from decimal import Decimal

from fastapi import APIRouter, Body, HTTPException, Request
from fastapi.responses import JSONResponse

from .billing import compute
from .common import add_routes, db, fail, int_field, iso, key_lock, money_field, now, outlet_of, parse_dt
from .money import fmt, parse_money
from .orders import find_order

router = APIRouter()
METHODS = ("card", "cash")


def paid_so_far(conn, order_id: int) -> Decimal:
    return sum((parse_money(r["amount"]) for r in conn.execute("SELECT amount FROM payments WHERE order_id = ?", (order_id,))),
               Decimal("0.00"))


def _pay(conn, order_id: int, payload: dict, at) -> dict:
    order = conn.execute("SELECT * FROM orders WHERE id = ?", (order_id,)).fetchone()
    method = payload.get("method")
    if method not in METHODS:
        fail(422, "method must be card or cash")
    amount = money_field(payload.get("amount"), "amount")
    due = parse_money(order["total"]) - paid_so_far(conn, order_id)
    if due <= 0:
        fail(409, "order is already paid")
    if amount > due:
        fail(409, "amount is more than what is due")
    cur = conn.execute("INSERT INTO payments (order_id, method, amount, created_at) VALUES (?,?,?,?)",
                       (order_id, method, fmt(amount), iso(at)))
    return {"id": cur.lastrowid, "order_id": order_id, "method": method, "amount": fmt(amount)}


def _new_payment(request: Request, order_id: int, payload: dict) -> dict:
    outlet_id = outlet_of(request)
    with db(request).transaction() as conn:
        find_order(conn, order_id, outlet_id)
        return _pay(conn, order_id, payload, now(request))


def _fingerprint(outlet_id: int, order_id: int, payload) -> str:
    body = json.dumps(payload, sort_keys=True, separators=(",", ":"), default=str)
    return hashlib.sha256(f"POST {outlet_id} {order_id} {body}".encode("utf-8")).hexdigest()


def _replay(row, fingerprint: str):
    if row["fingerprint"] != fingerprint:
        fail(409, "this idempotency key was used for a different request")
    if row["status"] is None:
        fail(409, "a request with this idempotency key is still being processed")
    return JSONResponse(status_code=row["status"], content=json.loads(row["body"]))


def create_payment(request: Request, order_id: int, payload: dict = Body(...)):
    key = request.headers.get("Idempotency-Key")
    if not key:
        return _new_payment(request, order_id, payload)
    outlet_id = outlet_of(request)
    fingerprint = _fingerprint(outlet_id, order_id, payload)
    database = db(request)
    with key_lock(request, key):
        with database.transaction() as conn:
            row = conn.execute("SELECT * FROM idempotency_keys WHERE key = ?", (key,)).fetchone()
            if row is None:
                try:
                    conn.execute("INSERT INTO idempotency_keys (key, fingerprint, status, body, created_at) "
                                 "VALUES (?,?,NULL,NULL,?)", (key, fingerprint, iso(now(request))))
                except sqlite3.IntegrityError:      # another worker claimed the key first
                    row = conn.execute("SELECT * FROM idempotency_keys WHERE key = ?", (key,)).fetchone()
            if row is not None:
                return _replay(row, fingerprint)
        try:
            result = _new_payment(request, order_id, payload)
            status = 201
        except HTTPException as exc:
            result, status = {"detail": exc.detail}, exc.status_code
        with database.transaction() as conn:
            conn.execute("UPDATE idempotency_keys SET status = ?, body = ? WHERE key = ?",
                         (status, json.dumps(result), key))
    if status != 201:
        return JSONResponse(status_code=status, content=result)
    return result


def create_refund(request: Request, order_id: int, payload: dict = Body(...)):
    outlet_id = outlet_of(request)
    method = payload.get("method")
    if method not in METHODS:
        fail(422, "method must be card or cash")
    raw = payload.get("lines")
    if not isinstance(raw, list) or not raw:
        fail(422, "a refund needs at least one line")
    with db(request).transaction() as conn:
        order = find_order(conn, order_id, outlet_id)
        total = parse_money(order["total"])
        if paid_so_far(conn, order_id) < total:
            fail(409, "only a fully paid order can be refunded")
        lines = conn.execute("SELECT * FROM order_lines WHERE order_id = ? ORDER BY id", (order_id,)).fetchall()
        returned = {ln["id"]: 0 for ln in lines}
        for r in conn.execute("""SELECT rl.order_line_id, rl.qty FROM refund_lines rl JOIN refunds r ON r.id = rl.refund_id
                                 WHERE r.order_id = ?""", (order_id,)):
            returned[r["order_line_id"]] += r["qty"]
        now_back = {ln["id"]: 0 for ln in lines}
        echo = []
        for req in raw:
            if not isinstance(req, dict) or (("item_id" in req) == ("combo_id" in req)):
                fail(422, "a line has either item_id or combo_id")
            key = "combo_id" if "combo_id" in req else "item_id"
            qty = int_field(req.get("qty"), "qty", 1)
            matches = [ln for ln in lines if ln[key] == req[key] and (key == "combo_id" or ln["combo_id"] is None)]
            if not matches:
                fail(422, "that is not on this order")
            echo.append({key: req[key], "qty": qty})
            for ln in matches:                      # spread over lines of the same item, in order
                free = ln["qty"] - returned[ln["id"]] - now_back[ln["id"]]
                take = min(free, qty)
                now_back[ln["id"]] += take
                qty -= take
            if qty > 0:
                fail(409, "cannot return more than was bought")
        coupon = None
        if order["coupon"]:
            coupon = conn.execute("SELECT * FROM coupons WHERE lower(code) = lower(?)", (order["coupon"],)).fetchone()
        kept = [(parse_money(ln["unit_price"]), ln["qty"] - returned[ln["id"]] - now_back[ln["id"]]) for ln in lines]
        kept = [(u, q) for u, q in kept if q > 0]
        kept_total = compute(kept, coupon, parse_dt(order["created_at"]), strict=False)["total"] if kept else Decimal("0.00")
        refunded_before = sum((parse_money(r["amount"]) for r in conn.execute(
            "SELECT amount FROM refunds WHERE order_id = ?", (order_id,))), Decimal("0.00"))
        amount = max(total - refunded_before - kept_total, Decimal("0.00"))
        cur = conn.execute("INSERT INTO refunds (order_id, method, amount, created_at) VALUES (?,?,?,?)",
                           (order_id, method, fmt(amount), iso(now(request))))
        for ln in lines:
            back = now_back[ln["id"]]
            if not back:
                continue
            conn.execute("INSERT INTO refund_lines (refund_id, order_line_id, qty) VALUES (?,?,?)", (cur.lastrowid, ln["id"], back))
            if ln["combo_id"] is not None:
                for ci in conn.execute("SELECT * FROM combo_items WHERE combo_id = ?", (ln["combo_id"],)).fetchall():
                    conn.execute("UPDATE items SET stock = stock + ? WHERE id = ? AND stock IS NOT NULL", (ci["qty"] * back, ci["item_id"]))
            else:
                conn.execute("UPDATE items SET stock = stock + ? WHERE id = ? AND stock IS NOT NULL", (back, ln["item_id"]))
        return {"id": cur.lastrowid, "order_id": order_id, "amount": fmt(amount), "lines": echo, "method": method}


add_routes(router, "/orders/{order_id}/payments", create_payment, ["POST"], 201)
add_routes(router, "/orders/{order_id}/refunds", create_refund, ["POST"], 201)
