"""Shared helpers for the route modules."""
import sqlite3
from datetime import datetime, timezone
from decimal import Decimal

from fastapi import APIRouter, HTTPException, Request

from .db import Database
from .money import parse_money


def db(request: Request) -> Database:
    return request.app.state.db


def now(request: Request) -> datetime:
    return request.app.state.clock.now()


def iso(dt: datetime) -> str:
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc).isoformat()


def parse_dt(value: str) -> datetime:
    dt = datetime.fromisoformat(value)
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def fail(status: int, detail: str):
    raise HTTPException(status_code=status, detail=detail)


def require_outlet(conn: sqlite3.Connection, outlet_id: int) -> None:
    if not conn.execute("SELECT 1 FROM outlets WHERE id = ?", (outlet_id,)).fetchone():
        fail(404, "unknown outlet")


def money_field(value, name: str, allow_zero: bool = False) -> Decimal:
    try:
        amount = parse_money(value)
    except ValueError:
        fail(422, f"{name} must be an amount with at most two decimals")
    if amount < 0 or (amount == 0 and not allow_zero):
        fail(422, f"{name} must be positive")
    return amount


def int_field(value, name: str, minimum: int) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value < minimum:
        fail(422, f"{name} must be a whole number of at least {minimum}")
    return value


def name_field(value, name: str = "name") -> str:
    if not isinstance(value, str) or not value.strip():
        fail(422, f"{name} must not be empty")
    return value.strip()


def add_routes(router: APIRouter, path: str, endpoint, methods: list[str], status_code: int = 200) -> None:
    router.add_api_route(path, endpoint, methods=methods, status_code=status_code)
