# demo-mcp

Three MCP servers exposing the **same two tools** (Tavily web search + Yahoo Finance ticks),
implemented in Python, Node.js, and Rust — plus a Python client that drives them with
Gemini in a loop until you `exit`.

```
demo-mcp/
├── servers/
│   ├── python/   FastMCP                     -> http://localhost:8001/mcp
│   ├── node/     @modelcontextprotocol/sdk   -> http://localhost:8002/mcp
│   └── rust/     rmcp                        -> http://localhost:8003/mcp
└── client/       google-genai + mcp          -> python client.py --server {python|node|rust}
```

## Shared tool contracts

Identical across all three servers (same names, same arg schema, same response shape):

```jsonc
// web_search
input:  { "query": string, "max_results"?: int=5 }       // clamped 1..10
output: { "results": [ { "title": str, "url": str, "snippet": str } ] }

// get_stock_ticks
input:  { "symbol": string, "days"?: int=7 }             // clamped 1..30
output: {
  "symbol": str,
  "ticks": [ { "date": "YYYY-MM-DD", "open": f64, "high": f64, "low": f64, "close": f64, "volume": i64 } ]
}
```

## Transport & auth

All three servers use **MCP Streamable HTTP** at `POST /mcp` and require an
`Authorization: Bearer $MCP_TOKEN` header. Anything else returns `401` with
`WWW-Authenticate: Bearer`. Constant-time comparison; no other auth surface.

## Setup

1. `cp .env.example .env` and fill in:
   - `MCP_TOKEN` — any long random string (shared across servers + client)
   - `TAVILY_API_KEY` — from https://tavily.com
   - `GEMINI_API_KEY` — from https://aistudio.google.com/app/apikey
2. Install/run one of the servers (see `servers/<lang>/README.md` for per-language steps).
3. Install + run the client (see `client/README.md`).

## Quick start (Python end-to-end)

```powershell
# Terminal 1 — Python server
cd servers/python
uv sync
uv run python server.py

# Terminal 2 — client
cd client
uv sync
uv run python client.py --server python
```

Then chat. Type `exit` or `quit` (or Ctrl-C) to end.

## Why three implementations?

To show that the **MCP contract is the integration boundary** — the client doesn't
care whether the server is Python, Node, or Rust. Same tool names, same schemas,
same auth, same wire format. Swap the `--server` flag and the chat keeps working.
