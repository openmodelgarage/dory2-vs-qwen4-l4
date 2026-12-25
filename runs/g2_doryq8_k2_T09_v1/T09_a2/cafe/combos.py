"""Combo meals (T08)."""
from fastapi import APIRouter, Body, Request

from .common import add_routes, db, fail, int_field, money_field, name_field, outlet_of
from .money import fmt, parse_money

router = APIRouter()


def combo_out(conn, combo_id: int) -> dict:
    c = conn.execute("SELECT * FROM combos WHERE id = ?", (combo_id,)).fetchone()
    parts = conn.execute("""SELECT ci.item_id, ci.qty, i.available FROM combo_items ci
                            JOIN items i ON i.id = ci.item_id WHERE ci.combo_id = ? ORDER BY ci.rowid""", (combo_id,)).fetchall()
    return {"id": c["id"], "outlet_id": c["outlet_id"], "name": c["name"],
            "items": [{"item_id": p["item_id"], "qty": p["qty"]} for p in parts],
            "price": fmt(parse_money(c["price"])), "available": all(p["available"] for p in parts)}


def create_combo(request: Request, payload: dict = Body(...)):
    outlet_id = outlet_of(request)
    name = name_field(payload.get("name"))
    price = money_field(payload.get("price"), "price")
    parts = payload.get("items")
    if not isinstance(parts, list) or not parts:
        fail(422, "a combo needs at least one item")
    with db(request).transaction() as conn:
        clean = []
        for p in parts:
            if not isinstance(p, dict):
                fail(422, "bad combo item")
            item_id = p.get("item_id")
            qty = int_field(p.get("qty"), "qty", 1)
            if isinstance(item_id, bool) or not isinstance(item_id, int):
                fail(422, "unknown item")
            row = conn.execute("SELECT * FROM items WHERE id = ? AND outlet_id = ?", (item_id, outlet_id)).fetchone()
            if row is None:
                fail(422, "unknown item")
            clean.append((item_id, qty))
        for r in conn.execute("SELECT name FROM combos WHERE outlet_id = ?", (outlet_id,)):
            if r["name"].strip().lower() == name.lower():
                fail(409, "a combo with this name already exists")
        cur = conn.execute("INSERT INTO combos (outlet_id, name, price) VALUES (?,?,?)", (outlet_id, name, str(price)))
        for item_id, qty in clean:
            conn.execute("INSERT INTO combo_items (combo_id, item_id, qty) VALUES (?,?,?)", (cur.lastrowid, item_id, qty))
        return combo_out(conn, cur.lastrowid)


def list_combos(request: Request):
    outlet_id = outlet_of(request)
    with db(request).transaction() as conn:
        ids = [r["id"] for r in conn.execute("SELECT id FROM combos WHERE outlet_id = ? ORDER BY id", (outlet_id,))]
        return [combo_out(conn, i) for i in ids]


def get_combo(request: Request, combo_id: int):
    outlet_id = outlet_of(request)
    with db(request).transaction() as conn:
        row = conn.execute("SELECT * FROM combos WHERE id = ? AND outlet_id = ?", (combo_id, outlet_id)).fetchone()
        if row is None:
            fail(404, "unknown combo")
        return combo_out(conn, combo_id)


add_routes(router, "/combos", create_combo, ["POST"], 201)
add_routes(router, "/combos", list_combos, ["GET"])
add_routes(router, "/combos/{combo_id}", get_combo, ["GET"])
