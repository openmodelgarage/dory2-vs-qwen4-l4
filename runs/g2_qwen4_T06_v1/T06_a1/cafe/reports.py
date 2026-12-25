"""Daily sales report (T06). The café's day and its hours are in New York time."""
from datetime import date, datetime
from decimal import Decimal
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Request

from .common import add_routes, db, fail, parse_dt
from .money import fmt, parse_money

router = APIRouter()

TIMEZONE = "America/New_York"
NY = ZoneInfo(TIMEZONE)
BAD_DATE = "date must be a day as YYYY-MM-DD"


def report_date(value) -> date:
    if not isinstance(value, str):
        fail(422, BAD_DATE)
    text = value.strip()
    if len(text) != 10 or text[4] != "-" or text[7] != "-":
        fail(422, BAD_DATE)
    try:
        return date(int(text[:4]), int(text[5:7]), int(text[8:10]))
    except ValueError:
        fail(422, BAD_DATE)


def local(created_at: str) -> datetime:
    """An order's time as Sam sees it: New York, day and hour alike."""
    return parse_dt(created_at).astimezone(NY)


def daily_report(request: Request):
    day = report_date(request.query_params.get("date"))
    hours = {hour: {"orders": 0, "sales": Decimal("0.00")} for hour in range(24)}
    items: dict[int, dict] = {}
    orders = 0
    sales = Decimal("0.00")
    with db(request).transaction() as conn:
        for row in conn.execute("SELECT * FROM orders ORDER BY id"):
            at = local(row["created_at"])
            if at.date() != day:
                continue
            orders += 1
            total = parse_money(row["total"])
            sales += total
            hours[at.hour]["orders"] += 1
            hours[at.hour]["sales"] += total
            for line in conn.execute("SELECT * FROM order_lines WHERE order_id = ? ORDER BY id", (row["id"],)):
                item = items.setdefault(line["item_id"], {"item_id": line["item_id"], "name": line["name"],
                                                          "qty": 0, "sales": Decimal("0.00")})
                item["qty"] += line["qty"]
                item["sales"] += parse_money(line["line_total"])
    return {
        "date": day.isoformat(),
        "timezone": TIMEZONE,
        "orders": orders,
        "sales": fmt(sales),
        "by_item": [{"item_id": item["item_id"], "name": item["name"], "qty": item["qty"], "sales": fmt(item["sales"])}
                    for item in (items[item_id] for item_id in sorted(items))],
        "by_hour": [{"hour": hour, "orders": hours[hour]["orders"], "sales": fmt(hours[hour]["sales"])}
                    for hour in range(24)],
    }


add_routes(router, "/reports/daily", daily_report, ["GET"])