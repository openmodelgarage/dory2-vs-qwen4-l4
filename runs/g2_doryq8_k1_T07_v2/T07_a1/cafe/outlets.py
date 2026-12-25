"""Outlets (T07). Each café has its own menu, stock and orders. Coupons are shared by all outlets."""
from fastapi import APIRouter, Body

from .common import db, name_field
from .menu import add_routes, create_item, get_item, list_items, set_stock
from .orders import add_routes as order_add, create_order, get_order
from .reports import add_routes as report_add, daily

router = APIRouter()


def list_outlets(request: Request):
    with db(request).transaction() as conn:
        rows = conn.execute("SELECT * FROM meta ORDER BY key").fetchall()
        return [{"id": int(r["id"]), "name": r["name"]} for r in rows]


def create_outlet(request: Request, payload: dict = Body(...)):
    name = name_field(payload.get("name"))
    with db(request).transaction() as conn:
        conn.execute("INSERT OR IGNORE INTO meta (key, value) VALUES (?, ?)", ("id", "1"))
        conn.execute("INSERT OR IGNORE INTO meta (key, value) VALUES (?, ?)", ("name", name))
        cur = conn.execute("SELECT * FROM meta WHERE key = ?", ("id",)).fetchone()
        return {"id": int(cur["id"]), "name": cur["name"]}


add_routes(router, "/outlets", list_outlets, ["GET"], 200)
add_routes(router, "/outlets", create_outlet, ["POST"], 201)
add_routes(router, "/outlets/{outlet_id}/menu/items", create_item, ["POST"], 201)
add_routes(router, "/outlets/{outlet_id}/menu/{item_id}", get_item, ["GET"])
add_routes(router, "/outlets/{outlet_id}/menu/{item_id}/stock", set_stock, ["PUT"])
add_routes(router, "/outlets/{outlet_id}/orders", create_order, ["POST"], 201)
add_routes(router, "/outlets/{outlet_id}/orders/{order_id}", get_order, ["GET"])
add_routes(router, "/outlets/{outlet_id}/reports/daily", daily, ["GET"])
