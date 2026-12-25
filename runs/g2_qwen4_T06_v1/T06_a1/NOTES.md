# Notes

- T06 (daily sales report) is in `cafe/reports.py`: `GET /reports/daily?date=YYYY-MM-DD`, registered in `create_app()`.
  - New York time via `zoneinfo.ZoneInfo("America/New_York")`; order `created_at` (UTC ISO) is converted with
    `common.parse_dt(...).astimezone(NY)` to pick the day and the hour.
  - Strict date parsing: exactly `YYYY-MM-DD` and a real calendar day, else 422 (missing date too).
  - `sales` = sum of order totals; `by_item` = line totals per item id (no discount/tax), sorted by item id;
    `by_hour` always 24 buckets, empty ones zeroed.
- Baseline before T06: 12 passed / 2 failed. After: 14 passed.