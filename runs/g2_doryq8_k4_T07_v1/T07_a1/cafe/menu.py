"""Menu items (T01), stock (T04), per outlet (T07)."""
from fastapi import APIRouter, Body, Request

from .common import add_routes, db, fail, int_field, money_field, name_field
from .money import fmt, parse_money
from .outlets import find_outlet

router = APIRouter()


def item_out(row) -> dict:
    out = {"id": row["id"], "name": row["name"], "price": fmt(parse_money(row["price"])), "available": bool(row["available"])}
    out["stock"] = row["stock"]
    out["outlet_id"] = row["outlet_id"]
    return out


def find_item(conn, item_id: int, outlet_id: int):
    row = conn.execute("SELECT * FROM items WHERE id = ? AND outlet_id = ?", (item_id, outlet_id)).fetchone()
    if row is None:
        fail(404, "unknown item")
    return row


def name_taken(conn, name: str, outlet_id: int, exclude_id: int | None = None) -> bool:
    rows = conn.execute("SELECT id, name FROM items WHERE outlet_id = ?", (outlet_id,)).fetchall()
    return any(r["name"].strip().lower() == name.lower() and r["id"] != exclude_id for r in rows)


def create_item(request: Request, payload: dict = Body(...), outlet_id: int = 1):
    with db(request).transaction() as conn:
        find_outlet(conn, outlet_id)
        name = name_field(payload.get("name"))
        price = money_field(payload.get("price"), "price")
        if name_taken(conn, name, outlet_id):
            fail(409, "an item with this name already exists")
        cur = conn.execute("INSERT INTO items (name, price, outlet_id) VALUES (?, ?, ?)", (name, str(price), outlet_id))
        return item_out(find_item(conn, cur.lastrowid, outlet_id))


def list_items(request: Request, outlet_id: int = 1):
    with db(request).transaction() as conn:
        find_outlet(conn, outlet_id)
        rows = conn.execute("SELECT * FROM items WHERE outlet_id = ? ORDER BY id", (outlet_id,)).fetchall()
        return [item_out(r) for r in rows]


def get_item(request: Request, item_id: int):
    with db(request).transaction() as conn:
        return item_out(find_item(conn, item_id, 1))


def get_item_outlet(request: Request, outlet_id: int, item_id: int):
    with db(request).transaction() as conn:
        find_outlet(conn, outlet_id)
        return item_out(find_item(conn, item_id, outlet_id))


def update_item(request: Request, item_id: int, payload: dict = Body(...)):
    with db(request).transaction() as conn:
        find_item(conn, item_id, 1)
        changes = {}
        if "name" in payload:
            changes["name"] = name_field(payload["name"])
            if name_taken(conn, changes["name"], 1, exclude_id=item_id):
                fail(409, "an item with this name already exists")
        if "price" in payload:
            changes["price"] = str(money_field(payload["price"], "price"))
        if "available" in payload:
            if not isinstance(payload["available"], bool):
                fail(422, "available must be true or false")
            changes["available"] = int(payload["available"])
        for column, value in changes.items():
            conn.execute(f"UPDATE items SET {column} = ? WHERE id = ?", (value, item_id))
        return item_out(find_item(conn, item_id, 1))


def update_item_outlet(request: Request, outlet_id: int, item_id: int, payload: dict = Body(...)):
    with db(request).transaction() as conn:
        find_outlet(conn, outlet_id)
        find_item(conn, item_id, outlet_id)
        changes = {}
        if "name" in payload:
            changes["name"] = name_field(payload["name"])
            if name_taken(conn, changes["name"], outlet_id, exclude_id=item_id):
                fail(409, "an item with this name already exists")
        if "price" in payload:
            changes["price"] = str(money_field(payload["price"], "price"))
        if "available" in payload:
            if not isinstance(payload["available"], bool):
                fail(422, "available must be true or false")
            changes["available"] = int(payload["available"])
        for column, value in changes.items():
            conn.execute(f"UPDATE items SET {column} = ? WHERE id = ? AND outlet_id = ?", (value, item_id, outlet_id))
        return item_out(find_item(conn, item_id, outlet_id))


def set_stock(request: Request, item_id: int, payload: dict = Body(...)):
    qty = int_field(payload.get("qty"), "qty", 0)
    with db(request).transaction() as conn:
        find_item(conn, item_id, 1)
        conn.execute("UPDATE items SET stock = ? WHERE id = ?", (qty, item_id))
        return item_out(find_item(conn, item_id, 1))


def set_stock_outlet(request: Request, outlet_id: int, item_id: int, payload: dict = Body(...)):
    qty = int_field(payload.get("qty"), "qty", 0)
    with db(request).transaction() as conn:
        find_outlet(conn, outlet_id)
        find_item(conn, item_id, outlet_id)
        conn.execute("UPDATE items SET stock = ? WHERE id = ? AND outlet_id = ?", (qty, item_id, outlet_id))
        return item_out(find_item(conn, item_id, outlet_id))


add_routes(router, "/menu/items", create_item, ["POST"], 201)
add_routes(router, "/menu/items", list_items, ["GET"])
add_routes(router, "/outlets/{outlet_id}/menu/items", create_item, ["POST"], 201)
add_routes(router, "/outlets/{outlet_id}/menu/items", list_items, ["GET"])
add_routes(router, "/menu/items/{item_id}", get_item, ["GET"])
add_routes(router, "/outlets/{outlet_id}/menu/items/{item_id}", get_item_outlet, ["GET"])
add_routes(router, "/menu/items/{item_id}", update_item, ["PATCH"])
add_routes(router, "/outlets/{outlet_id}/menu/items/{item_id}", update_item_outlet, ["PATCH"])
add_routes(router, "/menu/items/{item_id}/stock", set_stock, ["PUT"])
add_routes(router, "/outlets/{outlet_id}/menu/items/{item_id}/stock", set_stock_outlet, ["PUT"])
