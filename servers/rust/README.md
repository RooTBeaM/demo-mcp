# Rust MCP server

`rmcp` (official Rust SDK) + axum bearer middleware. Streamable HTTP at
`POST /mcp` on port `8003`.

## Run

```powershell
cd servers/rust
cargo run --release
```

First build will fetch and compile rmcp + axum + reqwest (a few minutes).

Env vars (loaded from repo-root `.env` via dotenvy):

| Var | Required | Default |
|---|---|---|
| `MCP_TOKEN` | yes | — |
| `TAVILY_API_KEY` | yes | — |
| `PORT` | no | `8003` |
| `RUST_LOG` | no | `info` |

## Notes on rmcp version

`Cargo.toml` pins `rmcp = "0.6"`. The rmcp API has evolved across 0.4 → 0.6
(notably the `#[tool_router]`/`#[tool_handler]` macros and the
`StreamableHttpService` constructor). If a newer rmcp is released with breaking
changes, the symbols most likely to shift are:

- `transport::streamable_http_server::{StreamableHttpService, session::local::LocalSessionManager}`
- `handler::server::{router::tool::ToolRouter, tool::Parameters}`
- `CallToolResult::success(vec![Content::text(...)])`

If `cargo build` fails, `cargo doc --open -p rmcp` is the fastest way to check
the current shape.
