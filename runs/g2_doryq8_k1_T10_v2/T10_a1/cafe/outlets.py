"""Outlets (T07). Outlet 1 ("Main") is created automatically."""
from fastapi import APIRouter, Body, Request

from .common import db, name_field

router = APIRouter()


@router.post("/outlets", status_code=201)
def create_outlet(request: Request, payload: dict = Body(...)):
    name = name_field(payload.get("name"))
    with db(request).transaction() as conn:
        cur = conn.execute("INSERT INTO outlets (name) VALUES (?)", (name,))
        return {"id": cur.lastrowid, "name": name}


@router.get("/outlets")
def list_outlets(request: Request):
    with db(request).transaction() as conn:
        return [{"id": r["id"], "name": r["name"]} for r in conn.execute("SELECT * FROM outlets ORDER BY id")]
