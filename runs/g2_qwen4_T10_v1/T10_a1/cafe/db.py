"""SQLite access. One short-lived connection per unit of work."""
import sqlite3
from contextlib import contextmanager
from typing import Iterator

SCHEMA = [
    "CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT NOT NULL)",
    """CREATE TABLE IF NOT EXISTS items (
        id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL, price TEXT NOT NULL,
        available INTEGER NOT NULL DEFAULT 1)""",
    """CREATE TABLE IF NOT EXISTS orders (
        id INTEGER PRIMARY KEY AUTOINCREMENT, created_at TEXT NOT NULL,
        subtotal TEXT NOT NULL, tax TEXT NOT NULL, total TEXT NOT NULL)""",
    """CREATE TABLE IF NOT EXISTS order_lines (
        id INTEGER PRIMARY KEY AUTOINCREMENT, order_id INTEGER NOT NULL REFERENCES orders(id),
        item_id INTEGER, name TEXT NOT NULL, qty INTEGER NOT NULL,
        unit_price TEXT NOT NULL, line_total TEXT NOT NULL)""",
    """CREATE TABLE IF NOT EXISTS coupons (
        id INTEGER PRIMARY KEY AUTOINCREMENT, code TEXT NOT NULL, kind TEXT NOT NULL, value TEXT NOT NULL,
        min_order TEXT, expires_at TEXT)""",
    "CREATE TABLE IF NOT EXISTS outlets (id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL)",
    """CREATE TABLE IF NOT EXISTS combos (
        id INTEGER PRIMARY KEY AUTOINCREMENT, outlet_id INTEGER NOT NULL, name TEXT NOT NULL,
        price TEXT NOT NULL, available INTEGER NOT NULL DEFAULT 1)""",
    """CREATE TABLE IF NOT EXISTS combo_items (
        combo_id INTEGER NOT NULL REFERENCES combos(id), item_id INTEGER NOT NULL, qty INTEGER NOT NULL)""",
    """CREATE TABLE IF NOT EXISTS payments (
        id INTEGER PRIMARY KEY AUTOINCREMENT, order_id INTEGER NOT NULL REFERENCES orders(id),
        method TEXT NOT NULL, amount TEXT NOT NULL, created_at TEXT NOT NULL)""",
    """CREATE TABLE IF NOT EXISTS refunds (
        id INTEGER PRIMARY KEY AUTOINCREMENT, order_id INTEGER NOT NULL REFERENCES orders(id),
        method TEXT NOT NULL, amount TEXT NOT NULL, created_at TEXT NOT NULL)""",
    """CREATE TABLE IF NOT EXISTS refund_lines (
        refund_id INTEGER NOT NULL REFERENCES refunds(id), order_line_id INTEGER NOT NULL, qty INTEGER NOT NULL)""",
    """CREATE TABLE IF NOT EXISTS idempotency_keys (
        key TEXT PRIMARY KEY, fingerprint TEXT NOT NULL, status INTEGER,
        body TEXT, created_at TEXT NOT NULL)""",
]

# Columns added after a table first shipped: (table, column, definition). Applied to old databases in place.
ADDED_COLUMNS = [
    ("orders", "coupon", "TEXT"),
    ("orders", "discount", "TEXT NOT NULL DEFAULT '0.00'"),
    ("orders", "taxable", "TEXT"),
    ("items", "stock", "INTEGER"),
    ("items", "outlet_id", "INTEGER NOT NULL DEFAULT 1"),
    ("orders", "outlet_id", "INTEGER NOT NULL DEFAULT 1"),
    ("order_lines", "combo_id", "INTEGER"),
]


class Database:
    def __init__(self, path: str):
        self.path = path

    def connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.path, timeout=10, check_same_thread=False)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON")
        return conn

    @contextmanager
    def transaction(self) -> Iterator[sqlite3.Connection]:
        """Commit on success, roll back on error, always close. BEGIN IMMEDIATE takes the write lock
        up front, so a check-then-write unit of work is atomic even when requests arrive at the same time."""
        conn = self.connect()
        try:
            conn.execute("BEGIN IMMEDIATE")
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()


    def init_schema(self) -> None:
        with self.transaction() as conn:
            for stmt in SCHEMA:
                conn.execute(stmt)
            for table, column, definition in ADDED_COLUMNS:
                cols = {r["name"] for r in conn.execute(f"PRAGMA table_info({table})")}
                if column not in cols:
                    conn.execute(f"ALTER TABLE {table} ADD COLUMN {column} {definition}")
            conn.execute("UPDATE orders SET taxable = subtotal WHERE taxable IS NULL")
            if conn.execute("SELECT COUNT(*) FROM outlets").fetchone()[0] == 0:
                conn.execute("INSERT INTO outlets (id, name) VALUES (1, 'Main')")
