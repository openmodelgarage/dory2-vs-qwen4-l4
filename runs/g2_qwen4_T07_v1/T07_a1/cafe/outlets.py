"""Outlets (T07): each café has its own menu and stock. Outlet 1 ("Main") always exists."""
from fastapi import APIRouter, Body, Request

from .common import add_routes, db, name_field

router = APIRouter()


def outlet_out(row) -> dict:
    return {"id": row["id"], "name": row["name"]}


def create_outlet(request: Request, payload: dict = Body(...)):
    name = name_field(payload.get("name"))
    with db(request).transaction() as conn:
        cur = conn.execute("INSERT INTO outlets (name) VALUES (?)", (name,))
        return outlet_out(conn.execute("SELECT * FROM outlets WHERE id = ?", (cur.lastrowid,)).fetchone())


def list_outlets(request: Request):
    with db(request).transaction() as conn:
        rows = conn.execute("SELECT * FROM outlets ORDER BY id").fetchall()
        return [outlet_out(r) for r in rows]


add_routes(router, "/outlets", create_outlet, ["POST"], 201)
add_routes(router, "/outlets", list_outlets, ["GET"])