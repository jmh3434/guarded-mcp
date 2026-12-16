import pytest

from guarded_mcp import admin


@pytest.fixture(autouse=True)
def use_test_database(db, monkeypatch):
    monkeypatch.setenv("GUARDED_MCP_DB", db.path)


def test_new_users_are_read_only_by_default(capsys, guard):
    admin.main(["add-user", "ben"])
    admin.main(["add-user", "ana", "--write"])
    ben, ana = (guard.identify(key) for key in capsys.readouterr().out.split())
    assert "confirm_order" not in ben.tools
    assert "confirm_order" in ana.tools


def test_a_user_gets_one_key():
    admin.main(["add-user", "ben"])
    with pytest.raises(SystemExit, match="already has a key"):
        admin.main(["add-user", "ben"])


def test_revoke_and_log(capsys, guard, reader_key):
    guard.call(reader_key, "low_stock", {}, lambda caller: [])
    admin.main(["revoke", "ben"])
    admin.main(["log"])
    assert "ben  low_stock  ok" in capsys.readouterr().out


def test_revoking_a_stranger_fails():
    with pytest.raises(SystemExit, match="No user"):
        admin.main(["revoke", "nobody"])
