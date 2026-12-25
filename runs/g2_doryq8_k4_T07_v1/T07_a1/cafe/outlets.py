"""Outlet management (T07)."""
from fastapi import APIRouter, Body, Request

from .common import add_routes, db, fail, name_field

router = APIRouter()


def outlet_out(row) -> dict:
    return {"id": row["id"], "name": row["name"]}


def find_outlet(conn, outlet_id: int):
    row = conn.execute("SELECT * FROM outlets WHERE id = ?", (outlet_id,)).fetchone()
    if row is None:
        fail(404, "unknown outlet")
    return row


def create_outlet(request: Request, payload: dict = Body(...)):
    name = name_field(payload.get("name"))
    with db(request).transaction() as conn:
        if conn.execute("SELECT 1 FROM outlets WHERE name = ?", (name,)).fetchone():
            fail(409, "an outlet with this name already exists")
        cur = conn.execute("INSERT INTO outlets (name) VALUES (?)", (name,))
        return outlet_out(conn.execute("SELECT * FROM outlets WHERE id = ?", (cur.lastrowid,)).fetchone())


def list_outlets(request: Request):
    with db(request).transaction() as conn:
        rows = conn.execute("SELECT * FROM outlets ORDER BY id").fetchall()
        return [outlet_out(r) for r in rows]


add_routes(router, "/outlets", create_outlet, ["POST"], 201)
add_routes(router, "/outlets", list_outlets, ["GET"])
