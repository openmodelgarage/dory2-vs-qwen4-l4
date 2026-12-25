# Garage Café POS

Billing and inventory API for a coffee shop. FastAPI + SQLite (the `sqlite3` module) + pytest.

## Run
- Tests: `python -m pytest -q`
- Server: `uvicorn cafe.main:create_app --factory --reload`

## Conventions (the tests rely on these)
- `cafe.main.create_app(db_path, clock=None)` builds a ready app. Set up or upgrade the database inside
  `create_app()`; tests may not run startup events. Opening an existing database file must keep its data.
- Use SQLite through the `sqlite3` module (see `cafe/db.py`). The database path comes from `create_app()`.
- Time: anything that records or compares times uses `app.state.clock.now()` (timezone-aware UTC).
  Return times in JSON as ISO 8601 strings with a UTC offset.
- Money: Decimal dollars with two decimals (cents). In JSON, send money as a string with two decimals ("4.50");
  a JSON number with the same value (4.5) is also accepted. The tests compare money to the cent.
  Requests may send money as a string or a number. Use `cafe/money.py`.
- Errors: return the HTTP status codes given in each request; the body is `{"detail": "..."}`.
- IDs are integers assigned by the app. Lists are sorted by id unless a request says otherwise.
- New fields may be added to responses later; existing fields and routes keep working.
