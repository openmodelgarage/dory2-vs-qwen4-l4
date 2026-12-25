"""Daily sales report (T06)."""
from collections import defaultdict
from datetime import date
from decimal import Decimal
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Request

from .common import add_routes, db, parse_dt
from .money import fmt, parse_money

router = APIRouter()

NYT = ZoneInfo("America/New_York")


def daily_report(request: Request, date: date) -> dict:
    with db(request).transaction() as conn:
        orders = conn.execute("SELECT * FROM orders").fetchall()
        by_hour = [{"hour": h, "orders": 0, "sales": Decimal("0.00")} for h in range(24)]
        by_item = defaultdict(lambda: {"name": "", "qty": 0, "sales": Decimal("0.00")})
        total_orders = 0
        total_sales = Decimal("0.00")
        for o in orders:
            dt = parse_dt(o["created_at"]).astimezone(NYT)
            if dt.date() != date:
                continue
            total_orders += 1
            total_sales += parse_money(o["total"])
            by_hour[dt.hour]["orders"] += 1
            by_hour[dt.hour]["sales"] += parse_money(o["total"])
            for ln in conn.execute("SELECT * FROM order_lines WHERE order_id = ?", (o["id"],)).fetchall():
                entry = by_item[ln["item_id"]]
                if entry["name"] == "":
                    entry["name"] = ln["name"]
                entry["qty"] += ln["qty"]
                entry["sales"] += parse_money(ln["line_total"])
        by_item_list = [
            {"item_id": k, "name": v["name"], "qty": v["qty"], "sales": fmt(v["sales"])}
            for k, v in sorted(by_item.items())
        ]
        by_hour_out = [
            {"hour": b["hour"], "orders": b["orders"], "sales": fmt(b["sales"])}
            for b in by_hour
        ]
        return {
            "date": date.isoformat(),
            "timezone": "America/New_York",
            "orders": total_orders,
            "sales": fmt(total_sales),
            "by_item": by_item_list,
            "by_hour": by_hour_out,
        }


add_routes(router, "/reports/daily", daily_report, ["GET"])
