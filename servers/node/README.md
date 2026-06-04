# Node MCP server

`@modelcontextprotocol/sdk` + Express bearer middleware. Streamable HTTP at
`POST /mcp` on port `8002`. Stateless: a fresh `McpServer` + transport per request.

## Run

```powershell
cd servers/node
npm install              # or: pnpm install
npm start
```

Env vars (loaded from repo-root `.env` via dotenv):

| Var | Required | Default |
|---|---|---|
| `MCP_TOKEN` | yes | — |
| `TAVILY_API_KEY` | yes | — |
| `PORT` | no | `8002` |

## Notes

- Requires Node 20+ (uses `node:crypto.timingSafeEqual`, ESM, `undici`).
- `.env` is loaded from repo root automatically; a local `.env` in `servers/node` overrides it.
