"""Coupons (T03). Shared by all outlets."""
from decimal import Decimal, InvalidOperation

from fastapi import APIRouter, Body, Request

from .common import db, fail, iso, money_field, parse_dt
from .money import fmt

router = APIRouter()


def coupon_out(row) -> dict:
    return {"id": row["id"], "code": row["code"], "kind": row["kind"], "value": row["value"],
            "min_order": row["min_order"], "expires_at": row["expires_at"]}


@router.post("/coupons", status_code=201)
def create_coupon(request: Request, payload: dict = Body(...)):
    code = payload.get("code")
    if not isinstance(code, str) or not code.strip():
        fail(422, "code must not be empty")
    code = code.strip()
    kind = payload.get("kind")
    if kind == "flat":
        value = fmt(money_field(payload.get("value"), "value"))
    elif kind == "percent":
        raw = payload.get("value")
        try:
            if isinstance(raw, bool):
                raise InvalidOperation
            pct = Decimal(str(raw))
        except InvalidOperation:
            fail(422, "value must be a percentage")
        if not pct.is_finite() or pct < 1 or pct > 100:
            fail(422, "a percentage must be between 1 and 100")
        value = str(pct)
    else:
        fail(422, "kind must be flat or percent")
    min_order = None
    if payload.get("min_order") is not None:
        min_order = fmt(money_field(payload["min_order"], "min_order", allow_zero=True))
    expires_at = None
    if payload.get("expires_at") is not None:
        try:
            expires_at = iso(parse_dt(str(payload["expires_at"])))
        except ValueError:
            fail(422, "expires_at must be an ISO 8601 date-time")
    with db(request).transaction() as conn:
        if conn.execute("SELECT 1 FROM coupons WHERE lower(code) = lower(?)", (code,)).fetchone():
            fail(409, "a coupon with this code already exists")
        cur = conn.execute("INSERT INTO coupons (code, kind, value, min_order, expires_at) VALUES (?,?,?,?,?)",
                           (code, kind, value, min_order, expires_at))
        return coupon_out(conn.execute("SELECT * FROM coupons WHERE id = ?", (cur.lastrowid,)).fetchone())
