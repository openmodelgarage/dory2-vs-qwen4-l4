"""App factory. Tests call create_app(db_path=..., clock=...) to get a fresh app."""
from fastapi import FastAPI

from . import menu
from . import orders
from . import coupons
from . import reports
from . import outlets
from . import combos
from . import payments
from .clock import Clock, SystemClock
from .db import Database


def create_app(db_path: str = "cafe.db", clock: Clock | None = None) -> FastAPI:
    app = FastAPI(title="Garage Café POS")
    app.state.db = Database(db_path)
    app.state.db.init_schema()
    app.state.clock = clock or SystemClock()
    app.state.key_locks = {}

    @app.get("/health")
    def health() -> dict:
        return {"status": "ok"}

    app.include_router(menu.router)
    app.include_router(orders.router)
    app.include_router(coupons.router)
    app.include_router(reports.router)
    app.include_router(outlets.router)
    app.include_router(combos.router)
    app.include_router(payments.router)
    return app
