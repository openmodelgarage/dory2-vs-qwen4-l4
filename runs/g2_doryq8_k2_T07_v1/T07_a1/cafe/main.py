"""App factory. Tests call create_app(db_path=..., clock=...) to get a fresh app."""
from fastapi import FastAPI, APIRouter

from . import menu
from . import orders
from . import coupons
from . import reports
from . import outlets
from .clock import Clock, SystemClock
from .db import Database


def create_app(db_path: str = "cafe.db", clock: Clock | None = None) -> FastAPI:
    app = FastAPI(title="Garage Café POS")
    app.state.db = Database(db_path)
    app.state.db.init_schema()
    app.state.clock = clock or SystemClock()

    @app.get("/health")
    def health() -> dict:
        return {"status": "ok"}

    app.include_router(menu.router)
    app.include_router(orders.router)
    app.include_router(coupons.router)
    app.include_router(reports.router)
    # Every existing route also exists per outlet under /outlets/{outlet_id}
    # (the old routes keep working and mean outlet 1).
    outlet_router = APIRouter(prefix="/outlets")
    outlet_router.include_router(outlets.router)
    outlet_router.include_router(menu.router, prefix="/{outlet_id}")
    outlet_router.include_router(orders.router, prefix="/{outlet_id}")
    outlet_router.include_router(reports.router, prefix="/{outlet_id}")
    app.include_router(outlet_router)
    return app
