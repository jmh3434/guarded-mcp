# guarded-mcp

An MCP server that lets an AI agent read business data freely, but makes it show its work before it changes anything.

I build AI agents that work on live business data. The hard part isn't giving an agent a tool. It's making sure a confused agent can't do real damage with it. This is a small, complete example of how I handle that, using a made-up shop.

[![CI](https://github.com/jmh3434/guarded-mcp/actions/workflows/ci.yml/badge.svg)](https://github.com/jmh3434/guarded-mcp/actions/workflows/ci.yml)

## How an order works

```mermaid
sequenceDiagram
  participant P as Person
  participant A as Agent
  participant S as guarded-mcp
  P->>A: Order 10 mugs for Riverside Cafe
  A->>S: preview_order
  S-->>A: Total, plus a one-time token
  A->>P: 10 mugs, $140.00. OK?
  P->>A: Yes
  A->>S: confirm_order(token)
  S-->>A: Order placed
```

`confirm_order` takes the token and nothing else, so the agent can't change the customer or quantity after the preview.

## What it protects against

| Problem | What stops it |
| --- | --- |
| The agent uses a tool it shouldn't | Each key has its own list of tools |
| The agent places something different from what it showed | The token is tied to the exact preview |
| The agent retries and orders twice | A token works once |
| A yes from an hour ago gets used now | Tokens expire after 5 minutes |
| The price changed after the preview | The order is refused |
| Two orders go for the last item | The stock check and the sale happen in one transaction |
| Nobody knows what the agent did | Every call is logged, including the denied ones |
| The database leaks | Keys and tokens are stored as hashes |

## Try it

You need Python 3.11 or newer.

```
git clone https://github.com/jmh3434/guarded-mcp
cd guarded-mcp
python -m venv .venv && source .venv/bin/activate
pip install -e .

guarded-mcp-admin sample-data
guarded-mcp-admin add-user james --write
```

The last command prints a key. Add the server to Claude Code with it:

```
claude mcp add guarded-mcp \
  -e GUARDED_MCP_KEY=your-key \
  -e GUARDED_MCP_DB="$PWD/guarded-mcp.db" \
  -- "$PWD/.venv/bin/guarded-mcp"
```

Then ask: *"What's running low? Order 5 canvas totes for Riverside Cafe."*

`guarded-mcp-admin log` shows everything the agent tried.

## How it's laid out

| File | Job |
| --- | --- |
| `server.py` | The MCP tools. Thin on purpose |
| `guard.py` | Keys, permissions and the audit log |
| `store.py` | The business rules. Knows nothing about MCP |
| `db.py` | SQLite tables and transactions |

## Decisions and tradeoffs

- **The server can't prove a person said yes.** The agent holds the token, so it could confirm on its own. The server guarantees that what gets ordered is what was previewed. For a real human check, keep your MCP client's approval prompt on for `confirm_order`.
- **SQLite, with one write lock.** Every transaction takes the lock first. That's slow for a busy shop and simple to trust for a small one. With Postgres I'd lock just the product row.
- **The key is checked on every call.** It costs one small query, and revoking a key works right away.
- **The audit log is written after the action.** If the process dies between the two, an order could go through without its log line. The order itself still records who placed it. To close that gap, I'd write both in one transaction.
- **One key per server process.** That fits local use over stdio. A shared server over HTTP would need OAuth.

## Tests

```
pip install pytest ruff
pytest
```

The tests cover expired, reused and stolen tokens, two orders racing for the same stock, and secrets staying out of the database. The server tests go through a real MCP client.

## About

Built by [James Hunt](https://github.com/jmh3434) with Claude Code. All the data is made up.
