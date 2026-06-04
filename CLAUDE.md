# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## What this repo is

Three MCP servers exposing **the same two tools** (`web_search` via Tavily,
`get_stock_ticks` via Yahoo Finance), implemented in Python, Node.js, and Rust —
plus a Python REPL client that drives them with Gemini via function-calling.
The point of the demo is that the **MCP wire contract is the integration
boundary**: the client is identical regardless of which server it talks to.

## The one rule that matters most

**Any change to a tool's name, argument schema, or response shape must land in
all three servers simultaneously.** The client converts each server's
`tools/list` output into Gemini `FunctionDeclaration`s at startup, so a drift
in any one server breaks tool-calling for that lane only — and the failure
mode (Gemini calling a tool with wrong args) is easy to miss. The canonical
contract is documented in the top-level `README.md` under "Shared tool
contracts" and mirrored in `servers/<lang>/server.*`.

Argument clamps are part of the contract: `max_results` is clamped to `1..10`,
`days` to `1..30`. All three servers must clamp identically.

## Architecture

- **Transport**: All three servers use **MCP Streamable HTTP** at `POST /mcp`,
  stateless (no session reuse). Ports are fixed: Python 8001, Node 8002, Rust 8003.
- **Auth**: Single shared `MCP_TOKEN` env var, checked via
  `Authorization: Bearer <token>` on every request. 401 + `WWW-Authenticate: Bearer`
  on failure. Constant-time compare in every implementation — don't replace with `==`.
- **Env loading**: Every component (3 servers + client) loads `.env` from the
  **repo root**, not from its own directory. If you add new env vars, document
  them in `.env.example` at the root.
- **Client tool-call loop**: `client/client.py` runs an inner loop that keeps
  calling Gemini as long as the response contains `function_call` parts. Each
  call is dispatched to MCP via `session.call_tool`, and the result is appended
  to `history` as a `function_response` part. The loop exits when Gemini
  returns plain text. JSON Schema fields Gemini doesn't accept are stripped by
  `_clean_schema` — if you add fields to a tool's schema, check that helper.

## Per-server notes

- **Python (`servers/python/`)**: FastMCP from the `mcp` SDK. Bearer auth is a
  Starlette `BaseHTTPMiddleware` wrapping `mcp.streamable_http_app()`.
- **Node (`servers/node/`)**: `@modelcontextprotocol/sdk` on Express. Stateless
  pattern — a fresh `McpServer` + `StreamableHTTPServerTransport` is built per
  request inside the `POST /mcp` handler. Don't try to share one transport
  across requests.
- **Rust (`servers/rust/`)**: `rmcp` 0.6 + axum. The `rmcp` API has shifted
  across 0.4 → 0.6 (macros + transport module paths). If a build breaks after
  bumping the crate, the symbols most likely to have moved are listed in
  `servers/rust/README.md`.

## Running

```powershell
# Each server (pick one; per-lang README has details):
cd servers/python && uv sync && uv run python server.py
cd servers/node   && npm install && npm start
cd servers/rust   && cargo run --release

# Client (point at whichever server you started):
cd client && uv sync && uv run python client.py --server {python|node|rust}
```

There are no tests, no linter config, and no CI in this repo yet. Don't invent
commands for them — add real config first if you need them.

## Things to verify before recommending changes

- The `gemini-3.1-flash-lite` model ID in `.env.example` is unverified — confirm
  via `WebSearch`/`WebFetch` before relying on it. The client reads
  `GEMINI_MODEL` from env so it's swappable without code changes.
- The `rmcp` crate API may have changed since this was written; check
  `cargo doc -p rmcp --open` rather than guessing.
