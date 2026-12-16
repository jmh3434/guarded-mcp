"""SQLite schema, connections and made-up sample data."""

import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS products (
    sku TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    price_cents INTEGER NOT NULL CHECK (price_cents >= 0),
    on_hand INTEGER NOT NULL CHECK (on_hand >= 0),
    reorder_at INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS orders (
    id INTEGER PRIMARY KEY,
    customer TEXT NOT NULL,
    sku TEXT NOT NULL REFERENCES products (sku),
    quantity INTEGER NOT NULL CHECK (quantity > 0),
    unit_price_cents INTEGER NOT NULL,
    created_by TEXT NOT NULL,
    created_at REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS api_keys (
    key_hash TEXT PRIMARY KEY,
    user TEXT NOT NULL UNIQUE,
    tools TEXT NOT NULL,
    revoked INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS previews (
    token_hash TEXT PRIMARY KEY,
    user TEXT NOT NULL,
    payload TEXT NOT NULL,
    expires_at REAL NOT NULL,
    used_at REAL
);
CREATE TABLE IF NOT EXISTS audit_log (
    id INTEGER PRIMARY KEY,
    at REAL NOT NULL,
    user TEXT NOT NULL,
    tool TEXT NOT NULL,
    arguments TEXT NOT NULL,
    outcome TEXT NOT NULL CHECK (outcome IN ('ok', 'denied', 'error')),
    detail TEXT NOT NULL DEFAULT ''
);
"""

SAMPLE_PRODUCTS = [
    ("MUG-01", "Stoneware mug", 1400, 120, 40),
    ("MUG-02", "Travel mug", 2200, 18, 25),
    ("BAG-01", "Canvas tote", 1900, 64, 20),
    ("PEN-01", "Gel pen, 12 pack", 1100, 9, 30),
    ("NTE-01", "Dot grid notebook", 1600, 75, 30),
]


class Database:
    def __init__(self, path: str | Path):
        self.path = str(path)
        with self.transaction() as conn:
            for statement in SCHEMA.split(";"):
                conn.execute(statement)

    @contextmanager
    def transaction(self) -> Iterator[sqlite3.Connection]:
        """Open a connection and take the write lock up front.

        BEGIN IMMEDIATE means a check and the write that depends on it can't be split by
        another process, so two confirmations can't both sell the last item.
        """
        conn = sqlite3.connect(self.path, timeout=10, isolation_level=None)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON")
        try:
            conn.execute("BEGIN IMMEDIATE")
            yield conn
            conn.execute("COMMIT")
        except BaseException:
            if conn.in_transaction:
                conn.execute("ROLLBACK")
            raise
        finally:
            conn.close()

    def load_sample_data(self) -> None:
        with self.transaction() as conn:
            conn.executemany(
                "INSERT OR IGNORE INTO products VALUES (?, ?, ?, ?, ?)", SAMPLE_PRODUCTS
            )
