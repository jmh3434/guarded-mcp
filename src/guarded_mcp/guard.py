"""Who is calling, what they may call, and a record of every attempt."""

import hashlib
import json
import secrets
import time
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from .db import Database


class AccessDenied(Exception):
    """The key is unknown or revoked, or it isn't allowed to use this tool."""


class ToolFailure(Exception):
    """An expected problem that is safe to show to the agent."""


@dataclass(frozen=True)
class Caller:
    user: str
    tools: frozenset[str]


def digest(secret: str) -> str:
    # Keys and tokens are 256 bits of randomness, so a fast hash is enough. A password
    # would need a slow one.
    return hashlib.sha256(secret.encode()).hexdigest()


class Guard:
    def __init__(self, db: Database, clock: Callable[[], float] = time.time):
        self.db = db
        self.clock = clock

    def issue_key(self, user: str, tools: set[str]) -> str:
        """Create a key. Only its hash is stored, so this is the one chance to see it."""
        key = "gmcp_" + secrets.token_urlsafe(32)
        with self.db.transaction() as conn:
            conn.execute(
                "INSERT INTO api_keys (key_hash, user, tools) VALUES (?, ?, ?)",
                (digest(key), user, json.dumps(sorted(tools))),
            )
        return key

    def revoke(self, user: str) -> bool:
        with self.db.transaction() as conn:
            changed = conn.execute("UPDATE api_keys SET revoked = 1 WHERE user = ?", (user,))
            return changed.rowcount > 0

    def identify(self, key: str) -> Caller:
        with self.db.transaction() as conn:
            row = conn.execute(
                "SELECT user, tools FROM api_keys WHERE key_hash = ? AND revoked = 0",
                (digest(key),),
            ).fetchone()
        if row is None:
            raise AccessDenied("Unknown or revoked API key.")
        return Caller(row["user"], frozenset(json.loads(row["tools"])))

    def call(self, key: str, tool: str, arguments: dict[str, Any], action: Callable[[Caller], Any]):
        """Check access, run the action, and log the result whatever happens.

        The key is checked on every call, so revoking one takes effect right away.
        """
        user = "unknown"
        try:
            caller = self.identify(key)
            user = caller.user
            if tool not in caller.tools:
                raise AccessDenied(f"{user} is not allowed to use {tool}.")
            result = action(caller)
        except AccessDenied as problem:
            self._log(user, tool, arguments, "denied", str(problem))
            raise
        except Exception as problem:
            self._log(user, tool, arguments, "error", f"{type(problem).__name__}: {problem}")
            raise
        self._log(user, tool, arguments, "ok")
        return result

    def _log(self, user: str, tool: str, arguments: dict, outcome: str, detail: str = "") -> None:
        # A confirmation token is a credential until it's used, so it never reaches the log.
        safe = {k: "[hidden]" if k == "token" else v for k, v in arguments.items()}
        with self.db.transaction() as conn:
            conn.execute(
                "INSERT INTO audit_log (at, user, tool, arguments, outcome, detail)"
                " VALUES (?, ?, ?, ?, ?, ?)",
                (self.clock(), user, tool, json.dumps(safe), outcome, detail),
            )
