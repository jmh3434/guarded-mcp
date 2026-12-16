"""The MCP layer: tool names, descriptions and hints. Each tool goes through the guard."""

import os
import sys
from collections.abc import Callable
from typing import Any

from mcp.server import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp.types import ToolAnnotations

from .db import Database
from .guard import AccessDenied, Caller, Guard, ToolFailure
from .store import Store

READ = ToolAnnotations(read_only_hint=True, open_world_hint=False)
PREVIEW = ToolAnnotations(read_only_hint=False, destructive_hint=False, open_world_hint=False)
WRITE = ToolAnnotations(read_only_hint=False, destructive_hint=True, open_world_hint=False)

READ_TOOLS = {"search_products", "low_stock"}
WRITE_TOOLS = {"preview_order", "confirm_order"}
ALL_TOOLS = READ_TOOLS | WRITE_TOOLS


def build_server(guard: Guard, store: Store, key: str) -> MCPServer:
    server = MCPServer(
        "guarded-mcp",
        instructions=(
            "Look things up freely. To place an order, call preview_order, show the preview to"
            " the person you're working with, and call confirm_order only after they say yes."
        ),
    )

    def guarded(tool: str, arguments: dict[str, Any], action: Callable[[Caller], Any]) -> Any:
        try:
            return guard.call(key, tool, arguments, action)
        except (AccessDenied, ToolFailure) as problem:
            raise ToolError(str(problem)) from problem
        except Exception as problem:
            # The details are in the audit log. The agent doesn't need our internals.
            raise ToolError("Something went wrong on the server.") from problem

    @server.tool(annotations=READ)
    def search_products(text: str) -> list[dict[str, Any]]:
        """Find products by name or SKU. Returns up to 20."""
        return guarded("search_products", {"text": text}, lambda _: store.search_products(text))

    @server.tool(annotations=READ)
    def low_stock() -> list[dict[str, Any]]:
        """List products at or below their reorder point, lowest first."""
        return guarded("low_stock", {}, lambda _: store.low_stock())

    @server.tool(annotations=PREVIEW)
    def preview_order(customer: str, sku: str, quantity: int) -> dict[str, Any]:
        """Price an order and check stock without placing it. Returns a token for confirm_order."""
        return guarded(
            "preview_order",
            {"customer": customer, "sku": sku, "quantity": quantity},
            lambda caller: store.preview_order(caller, customer, sku, quantity),
        )

    @server.tool(annotations=WRITE)
    def confirm_order(token: str) -> dict[str, Any]:
        """Place the exact order from a preview. Ask the person first. Each token works once."""
        return guarded(
            "confirm_order",
            {"token": token},
            lambda caller: store.confirm_order(caller, token),
        )

    return server


def main() -> None:
    key = os.environ.get("GUARDED_MCP_KEY")
    if not key:
        sys.exit("Set GUARDED_MCP_KEY. Create a key with: guarded-mcp-admin add-user NAME")
    db = Database(os.environ.get("GUARDED_MCP_DB", "guarded-mcp.db"))
    build_server(Guard(db), Store(db), key).run()
