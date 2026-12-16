"""These go through a real MCP client, the way an agent would."""

import anyio
import pytest
from mcp import Client

from guarded_mcp.guard import AccessDenied
from guarded_mcp.server import ALL_TOOLS, build_server


@pytest.fixture
def call(guard, store):
    def run(key, tool, **arguments):
        async def go():
            async with Client(build_server(guard, store, key)) as client:
                return await client.call_tool(tool, arguments)

        return anyio.run(go)

    return run


def text(result):
    return " ".join(block.text for block in result.content)


def test_every_tool_is_listed_with_hints(guard, store, writer_key):
    async def go():
        async with Client(build_server(guard, store, writer_key)) as client:
            return (await client.list_tools()).tools

    tools = {tool.name: tool for tool in anyio.run(go)}
    assert set(tools) == ALL_TOOLS
    assert tools["search_products"].annotations.read_only_hint
    assert tools["confirm_order"].annotations.destructive_hint


def test_order_from_start_to_finish(call, writer_key, query):
    preview = call(writer_key, "preview_order", customer="Cafe A", sku="BAG-01", quantity=2)
    assert not preview.is_error
    done = call(writer_key, "confirm_order", token=preview.structured_content["token"])
    assert done.structured_content["total"] == "$38.00"
    assert len(query("SELECT * FROM orders")) == 1


def test_read_only_key_cannot_order(call, reader_key, query):
    assert not call(reader_key, "low_stock").is_error
    result = call(reader_key, "preview_order", customer="Cafe A", sku="BAG-01", quantity=2)
    assert result.is_error
    assert "not allowed" in text(result)
    assert query("SELECT * FROM previews") == []


def test_revoked_key_stops_working(call, guard, reader_key):
    guard.revoke("ben")
    assert "revoked" in text(call(reader_key, "low_stock"))


def test_every_attempt_is_logged(call, reader_key, query):
    call(reader_key, "search_products", text="mug")
    call(reader_key, "preview_order", customer="Cafe A", sku="BAG-01", quantity=2)
    call("made-up-key", "low_stock")
    log = query("SELECT user, tool, outcome FROM audit_log ORDER BY id")
    assert [tuple(row.values()) for row in log] == [
        ("ben", "search_products", "ok"),
        ("ben", "preview_order", "denied"),
        ("unknown", "low_stock", "denied"),
    ]


def test_secrets_are_never_stored(call, writer_key, query):
    preview = call(writer_key, "preview_order", customer="Cafe A", sku="BAG-01", quantity=2)
    token = preview.structured_content["token"]
    call(writer_key, "confirm_order", token=token)
    tables = ("api_keys", "previews", "audit_log", "orders")
    saved = str([query(f"SELECT * FROM {table}") for table in tables])
    assert token not in saved
    assert writer_key not in saved


def test_unexpected_errors_do_not_leak(call, store, reader_key, query, monkeypatch):
    def broken():
        raise RuntimeError("secret database path")

    monkeypatch.setattr(store, "low_stock", broken)
    result = call(reader_key, "low_stock")
    assert "Something went wrong" in text(result)
    assert "secret" not in text(result)
    assert "secret database path" in query("SELECT detail FROM audit_log")[0]["detail"]


def test_unknown_key_is_denied(guard):
    with pytest.raises(AccessDenied):
        guard.identify("nope")
