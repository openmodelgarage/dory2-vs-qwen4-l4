"""Shared helpers for the route modules."""
import threading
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


_key_locks_guard = threading.Lock()


def key_lock(request: Request, key: str) -> threading.Lock:
    """Requests that share an idempotency key are handled one at a time (within this process), so a
    retry either waits for the first request and replays its response or finds it already recorded."""
    locks = request.app.state.key_locks
    with _key_locks_guard:
        lock = locks.get(key)
        if lock is None:
            lock = locks[key] = threading.Lock()
    return lock


def outlet_of(request: Request) -> int:
    """The outlet a request is for: /outlets/{outlet_id}/... or outlet 1 on the original routes."""
    raw = request.path_params.get("outlet_id", 1)
    try:
        outlet_id = int(raw)
    except (TypeError, ValueError):
        fail(404, "unknown outlet")
    with db(request).transaction() as conn:
        if not conn.execute("SELECT 1 FROM outlets WHERE id = ?", (outlet_id,)).fetchone():
            fail(404, "unknown outlet")
    return outlet_id


def add_routes(router: APIRouter, path: str, endpoint, methods: list[str], status_code: int = 200) -> None:
    """Register a route for outlet 1 (original path) and for every outlet (/outlets/{outlet_id}/...)."""
    router.add_api_route(path, endpoint, methods=methods, status_code=status_code)
    router.add_api_route("/outlets/{outlet_id}" + path, endpoint, methods=methods, status_code=status_code)
