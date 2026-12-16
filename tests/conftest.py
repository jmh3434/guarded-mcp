import pytest

from guarded_mcp.db import Database
from guarded_mcp.guard import Guard
from guarded_mcp.server import ALL_TOOLS, READ_TOOLS
from guarded_mcp.store import Store


class Clock:
    def __init__(self):
        self.now = 1_000_000.0

    def __call__(self) -> float:
        return self.now


@pytest.fixture
def clock():
    return Clock()


@pytest.fixture
def db(tmp_path):
    database = Database(tmp_path / "test.db")
    database.load_sample_data()
    return database


@pytest.fixture
def guard(db, clock):
    return Guard(db, clock)


@pytest.fixture
def store(db, clock):
    return Store(db, clock)


@pytest.fixture
def writer_key(guard):
    return guard.issue_key("ana", ALL_TOOLS)


@pytest.fixture
def reader_key(guard):
    return guard.issue_key("ben", READ_TOOLS)


@pytest.fixture
def query(db):
    def run(sql, *params):
        with db.transaction() as conn:
            return [dict(row) for row in conn.execute(sql, params)]

    return run
