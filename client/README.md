# Demo MCP client (Python + Gemini)

REPL: connect to one of the three demo MCP servers, loop with Gemini calling
the server's tools, until the user types `exit`/`quit` or hits Ctrl-C.

## Run

```powershell
# Assumes one of the servers is already running (see servers/<lang>/README.md).
cd client
uv sync
uv run python client.py --server python   # or: --server node, --server rust
```

Env vars (loaded from repo-root `.env`):

| Var | Required | Default |
|---|---|---|
| `MCP_TOKEN` | yes | — |
| `GEMINI_API_KEY` | yes | — |
| `GEMINI_MODEL` | no | `gemini-3.1-flash-lite` |

## What it does, turn by turn

1. Opens a Streamable HTTP MCP session to `http://localhost:{8001|8002|8003}/mcp`
   with `Authorization: Bearer $MCP_TOKEN`.
2. Calls `tools/list`, converts each MCP tool's JSON Schema into a Gemini
   `FunctionDeclaration` (stripping fields Gemini doesn't accept).
3. REPL loop:
   - Reads a line from stdin.
   - Sends the conversation to Gemini with the tool declarations.
   - If Gemini returns `function_call` part(s) → calls each tool via MCP,
     feeds the JSON result back as a `function_response` part, then asks
     Gemini again. Repeats until Gemini returns a plain text reply.
   - Prints the reply, then prompts for the next line.
4. Exits cleanly on `exit`, `quit`, EOF, or Ctrl-C.

## Sample prompts

- `What's been happening with NVDA this week?` (likely calls `web_search` + `get_stock_ticks`)
- `Get me 5 days of TSLA closes.` (calls `get_stock_ticks` with `days=5`)
- `Find news about the latest Anthropic announcement.` (calls `web_search`)
