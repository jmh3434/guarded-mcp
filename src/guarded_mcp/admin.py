"""Manage keys and read the audit log. People use this, not agents."""

import argparse
import os
import sqlite3
import sys
from datetime import datetime

from .db import Database
from .guard import Guard
from .server import ALL_TOOLS, READ_TOOLS


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="guarded-mcp-admin", description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("sample-data", help="load made-up products")
    add = commands.add_parser("add-user", help="create a key, read-only unless --write")
    add.add_argument("name")
    add.add_argument("--write", action="store_true", help="also allow placing orders")
    commands.add_parser("revoke", help="turn off a user's key").add_argument("name")
    log = commands.add_parser("log", help="show recent calls")
    log.add_argument("--limit", type=int, default=20)
    args = parser.parse_args(argv)

    db = Database(os.environ.get("GUARDED_MCP_DB", "guarded-mcp.db"))
    guard = Guard(db)
    if args.command == "sample-data":
        db.load_sample_data()
        print("Sample products loaded.")
    elif args.command == "add-user":
        try:
            print(guard.issue_key(args.name, ALL_TOOLS if args.write else READ_TOOLS))
        except sqlite3.IntegrityError:
            sys.exit(f"{args.name} already has a key.")
        print("Save this key now. It can't be shown again.", file=sys.stderr)
    elif args.command == "revoke":
        if not guard.revoke(args.name):
            sys.exit(f"No user named {args.name}.")
        print(f"{args.name}'s key no longer works.")
    elif args.command == "log":
        with db.transaction() as conn:
            rows = conn.execute("SELECT * FROM audit_log ORDER BY id DESC LIMIT ?", (args.limit,))
            for r in rows.fetchall():
                at = datetime.fromtimestamp(r["at"]).strftime("%Y-%m-%d %H:%M:%S")
                fields = (at, r["user"], r["tool"], r["outcome"], r["arguments"], r["detail"])
                print("  ".join(fields).rstrip())
