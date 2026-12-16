from concurrent.futures import ThreadPoolExecutor

import pytest

from guarded_mcp.guard import ToolFailure
from guarded_mcp.store import PREVIEW_SECONDS


@pytest.fixture
def ana(guard, writer_key):
    return guard.identify(writer_key)


def on_hand(query, sku):
    return query("SELECT on_hand FROM products WHERE sku = ?", sku)[0]["on_hand"]


def test_preview_changes_nothing(store, ana, query):
    preview = store.preview_order(ana, "Riverside Cafe", "MUG-01", 10)
    assert preview["total"] == "$140.00"
    assert on_hand(query, "MUG-01") == 120
    assert query("SELECT * FROM orders") == []


def test_confirm_places_the_previewed_order(store, ana, query):
    token = store.preview_order(ana, "Riverside Cafe", "MUG-01", 10)["token"]
    assert store.confirm_order(ana, token)["status"] == "ordered"
    assert on_hand(query, "MUG-01") == 110
    (order,) = query("SELECT customer, quantity, created_by FROM orders")
    assert order == {"customer": "Riverside Cafe", "quantity": 10, "created_by": "ana"}


def test_a_token_works_once(store, ana, query):
    token = store.preview_order(ana, "Riverside Cafe", "MUG-01", 10)["token"]
    store.confirm_order(ana, token)
    with pytest.raises(ToolFailure, match="already confirmed"):
        store.confirm_order(ana, token)
    assert on_hand(query, "MUG-01") == 110


def test_a_token_expires(store, ana, clock):
    token = store.preview_order(ana, "Riverside Cafe", "MUG-01", 10)["token"]
    clock.now += PREVIEW_SECONDS + 1
    with pytest.raises(ToolFailure, match="expired"):
        store.confirm_order(ana, token)


def test_a_token_belongs_to_one_user(store, guard, ana):
    token = store.preview_order(ana, "Riverside Cafe", "MUG-01", 10)["token"]
    cara = guard.identify(guard.issue_key("cara", {"preview_order", "confirm_order"}))
    with pytest.raises(ToolFailure, match="No preview"):
        store.confirm_order(cara, token)


def test_a_price_change_cancels_the_preview(store, ana, db):
    token = store.preview_order(ana, "Riverside Cafe", "MUG-01", 10)["token"]
    with db.transaction() as conn:
        conn.execute("UPDATE products SET price_cents = 1500 WHERE sku = 'MUG-01'")
    with pytest.raises(ToolFailure, match="price changed"):
        store.confirm_order(ana, token)


def test_two_orders_cannot_sell_the_same_stock(store, ana, query):
    # 18 travel mugs on hand, and two previews for 10 each.
    tokens = [store.preview_order(ana, c, "MUG-02", 10)["token"] for c in ("Cafe A", "Cafe B")]

    def confirm(token):
        try:
            return store.confirm_order(ana, token)["status"]
        except ToolFailure:
            return "refused"

    with ThreadPoolExecutor(2) as pool:
        assert sorted(pool.map(confirm, tokens)) == ["ordered", "refused"]
    assert on_hand(query, "MUG-02") == 8


@pytest.mark.parametrize(
    ("customer", "sku", "quantity", "message"),
    [
        ("  ", "MUG-01", 1, "Customer is required"),
        ("Cafe A", "MUG-01", 0, "at least 1"),
        ("Cafe A", "NOPE", 1, "No product"),
        ("Cafe A", "PEN-01", 10, "Only 9"),
    ],
)
def test_bad_orders_are_refused(store, ana, customer, sku, quantity, message):
    with pytest.raises(ToolFailure, match=message):
        store.preview_order(ana, customer, sku, quantity)


def test_search_treats_wildcards_as_text(store):
    assert store.search_products("%") == []
    assert [p["sku"] for p in store.search_products("mug")] == ["MUG-01", "MUG-02"]


def test_low_stock(store):
    assert [p["sku"] for p in store.low_stock()] == ["PEN-01", "MUG-02"]
