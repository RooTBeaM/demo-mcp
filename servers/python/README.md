# Python MCP server

FastMCP + Starlette bearer middleware. Streamable HTTP at `POST /mcp` on port `8001`.

## Run

```powershell
# from repo root, make sure .env exists
cd servers/python
uv sync                  # or:  pip install -r <(uv pip compile pyproject.toml)
uv run python server.py
```

Env vars consumed (loaded from repo-root `.env` if present):

| Var | Required | Default |
|---|---|---|
| `MCP_TOKEN` | yes | — |
| `TAVILY_API_KEY` | yes | — |
| `PORT` | no | `8001` |

## Smoke test (without the client)

```powershell
$Token = (Get-Content ../../.env | Select-String '^MCP_TOKEN=').ToString().Split('=',2)[1]
curl -X POST http://localhost:8001/mcp `
  -H "Authorization: Bearer $Token" `
  -H "Content-Type: application/json" `
  -H "Accept: application/json, text/event-stream" `
  -d '{"jsonrpc":"2.0","id":1,"method":"tools/list"}'
```

Missing/wrong token returns `401 unauthorized` with `WWW-Authenticate: Bearer`.
