"""The business rules. Nothing in here knows about MCP."""

import json
import secrets
import time
from collections.abc import Callable
from typing import Any

from .db import Database
from .guard import Caller, ToolFailure, digest

PREVIEW_SECONDS = 300


def dollars(cents: int) -> str:
    return f"${cents // 100:,}.{cents % 100:02d}"


class Store:
    def __init__(self, db: Database, clock: Callable[[], float] = time.time):
        self.db = db
        self.clock = clock

    def search_products(self, text: str) -> list[dict[str, Any]]:
        # instr() instead of LIKE, so % and _ in the search text are just characters.
        with self.db.transaction() as conn:
            rows = conn.execute(
                "SELECT * FROM products WHERE instr(lower(name), lower(?)) > 0"
                " OR instr(lower(sku), lower(?)) > 0 ORDER BY sku LIMIT 20",
                (text, text),
            ).fetchall()
        return [
            {
                "sku": r["sku"],
                "name": r["name"],
                "price": dollars(r["price_cents"]),
                "on_hand": r["on_hand"],
            }
            for r in rows
        ]

    def low_stock(self) -> list[dict[str, Any]]:
        with self.db.transaction() as conn:
            rows = conn.execute(
                "SELECT sku, name, on_hand, reorder_at FROM products"
                " WHERE on_hand <= reorder_at ORDER BY on_hand"
            ).fetchall()
        return [dict(r) for r in rows]

    def preview_order(self, caller: Caller, customer: str, sku: str, quantity: int) -> dict:
        """Work out the order and hand back a token. Nothing is sold yet."""
        customer = customer.strip()
        if not customer:
            raise ToolFailure("Customer is required.")
        if quantity < 1:
            raise ToolFailure("Quantity must be at least 1.")
        token = secrets.token_urlsafe(32)
        with self.db.transaction() as conn:
            product = self._product_with_stock(conn, sku, quantity)
            payload = {
                "customer": customer,
                "sku": sku,
                "quantity": quantity,
                "unit_price_cents": product["price_cents"],
            }
            conn.execute(
                "INSERT INTO previews (token_hash, user, payload, expires_at) VALUES (?, ?, ?, ?)",
                (digest(token), caller.user, json.dumps(payload), self.clock() + PREVIEW_SECONDS),
            )
        return {
            "status": "preview only, nothing has been ordered",
            "customer": customer,
            "item": product["name"],
            "quantity": quantity,
            "total": dollars(product["price_cents"] * quantity),
            "token": token,
            "expires_in_seconds": PREVIEW_SECONDS,
        }

    def confirm_order(self, caller: Caller, token: str) -> dict:
        """Place exactly the order that was previewed.

        This takes a token and nothing else. The agent can't change the customer or the
        quantity between the preview a person saw and the order that gets placed.
        """
        now = self.clock()
        with self.db.transaction() as conn:
            row = conn.execute(
                "SELECT * FROM previews WHERE token_hash = ? AND user = ?",
                (digest(token), caller.user),
            ).fetchone()
            if row is None:
                raise ToolFailure("No preview matches that token.")
            if row["used_at"] is not None:
                raise ToolFailure("That preview was already confirmed.")
            if row["expires_at"] < now:
                raise ToolFailure("That preview expired. Make a new one.")

            order = json.loads(row["payload"])
            product = self._product_with_stock(conn, order["sku"], order["quantity"])
            if product["price_cents"] != order["unit_price_cents"]:
                raise ToolFailure("The price changed since the preview. Make a new one.")

            conn.execute(
                "UPDATE products SET on_hand = on_hand - ? WHERE sku = ?",
                (order["quantity"], order["sku"]),
            )
            placed = conn.execute(
                "INSERT INTO orders (customer, sku, quantity, unit_price_cents, created_by,"
                " created_at) VALUES (?, ?, ?, ?, ?, ?)",
                (
                    order["customer"],
                    order["sku"],
                    order["quantity"],
                    order["unit_price_cents"],
                    caller.user,
                    now,
                ),
            )
            conn.execute(
                "UPDATE previews SET used_at = ? WHERE token_hash = ?", (now, digest(token))
            )
        return {
            "status": "ordered",
            "order_id": placed.lastrowid,
            "total": dollars(order["unit_price_cents"] * order["quantity"]),
        }

    @staticmethod
    def _product_with_stock(conn, sku: str, quantity: int):
        product = conn.execute("SELECT * FROM products WHERE sku = ?", (sku,)).fetchone()
        if product is None:
            raise ToolFailure(f"No product with SKU {sku}.")
        if product["on_hand"] < quantity:
            raise ToolFailure(f"Only {product['on_hand']} of {sku} on hand.")
        return product
