# Notes

## T10 (idempotent payments + never oversell) — verified complete 2026-12-25
The previous session's implementation was already in place and correct; I verified it exhaustively and left the code unchanged.

How it works:
- `idempotency_keys` table (cafe/db.py): key, fingerprint (sha256 of outlet+order+canonical JSON body), status, body.
- `POST /orders/{id}/payments` with `Idempotency-Key` (cafe/payments.py `create_payment`):
  per-key in-process lock (common.py `key_lock`, app.state.key_locks) + claim row in a `BEGIN IMMEDIATE`
  transaction; replays stored status/body; fingerprint mismatch or unknown in-flight key -> 409.
  Failed responses (422/409/404) are stored and replayed too. No header -> old path.
- Stock (cafe/orders.py `create_order`): all stock needs aggregated, decremented with
  `UPDATE items SET stock = stock - ? WHERE id = ? AND stock >= ?` inside the order's single transaction;
  rowcount 0 -> 409 + full rollback. `Database.transaction()` uses BEGIN IMMEDIATE, so concurrent writers serialize.

Verification done (all passed):
- Full suite `python -m pytest -q`: 27 tests, 8 consecutive runs + under CPU load.
- Real uvicorn server: 10-thread same-key race -> one payment; 10-thread stock race on 3 units -> 3x201/7x409, stock 0.
- Two app instances on one DB file sharing a key: single charge. Restart (new app on same DB): replay works.
- 16-thread same-key race, 24-thread stock race, 422 replay equality, outlet-scoped routes with keys,
  cross-order key clash -> 409, already-paid 409 replay, refund + daily report consistency after stress.

Gotchas kept in mind:
- Tests may not rely on startup events; schema upgrade happens in `create_app()` (init_schema).
- Money is Decimal cents, JSON strings "4.50" (cafe/money.py); times via app.state.clock, ISO UTC.
- `outlet_of` reads path param outlet_id (default 1); `add_routes` registers both /path and /outlets/{id}/path.