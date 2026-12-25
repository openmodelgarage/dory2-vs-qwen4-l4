"""Outlets (T07)."""
from fastapi import APIRouter, Body, Request

from .common import add_routes, db, fail, name_field


router = APIRouter()


def outlet_out(row) -> dict:
    return {"id": row["id"], "name": row["name"]}


def get_outlets(request: Request) -> list[dict]:
    with db(request).transaction() as conn:
        rows = conn.execute("SELECT * FROM outlets ORDER BY id").fetchall()
        return [outlet_out(r) for r in rows]


def create_outlet(request: Request, payload: dict = Body(...)) -> dict:
    name = name_field(payload.get("name"))
    with db(request).transaction() as conn:
        if conn.execute("SELECT 1 FROM outlets WHERE name = ?", (name,)).fetchone():
            fail(409, "an outlet with this name already exists")
        cur = conn.execute("INSERT INTO outlets (name) VALUES (?)", (name,))
        return outlet_out(conn.execute("SELECT * FROM outlets WHERE id = ?", (cur.lastrowid,)).fetchone())


add_routes(router, "/", get_outlets, ["GET"])
add_routes(router, "/", create_outlet, ["POST"], 201)
