//! Rust MCP server — Tavily search + Yahoo Finance ticks.
//!
//! Streamable HTTP at POST /mcp on port 8003. Bearer auth on every request.

use std::sync::Arc;

use anyhow::Result;
use axum::{
    extract::Request,
    http::{header, StatusCode},
    middleware::{self, Next},
    response::{IntoResponse, Response},
    Router,
};
use reqwest::Client as HttpClient;
use rmcp::{
    handler::server::{router::tool::ToolRouter, wrapper::Parameters},
    model::{
        CallToolResult, Content, Implementation, ProtocolVersion, ServerCapabilities, ServerInfo,
    },
    schemars, tool, tool_handler, tool_router,
    transport::streamable_http_server::{
        session::local::LocalSessionManager, StreamableHttpService,
    },
    ErrorData as McpError, ServerHandler,
};
use serde::Deserialize;
use serde_json::{json, Value};
use time::{format_description::well_known::Iso8601, OffsetDateTime};
use yahoo_finance_api::YahooConnector;

#[derive(Debug, Deserialize, schemars::JsonSchema)]
struct WebSearchArgs {
    /// Search query.
    query: String,
    /// Maximum hits (default 5, max 10).
    #[serde(default)]
    max_results: Option<u32>,
}

#[derive(Debug, Deserialize, schemars::JsonSchema)]
struct GetStockTicksArgs {
    /// Ticker symbol, e.g. AAPL.
    symbol: String,
    /// Trading days to return (default 7, max 30).
    #[serde(default)]
    days: Option<u32>,
}

#[derive(Clone)]
struct DemoServer {
    tool_router: ToolRouter<Self>,
    http: HttpClient,
    tavily_key: Arc<String>,
}

#[tool_router]
impl DemoServer {
    fn new(tavily_key: String) -> Self {
        Self {
            tool_router: Self::tool_router(),
            http: HttpClient::new(),
            tavily_key: Arc::new(tavily_key),
        }
    }

    #[tool(description = "Search the web via Tavily. Returns up to `max_results` hits (clamped 1..10).")]
    async fn web_search(
        &self,
        Parameters(WebSearchArgs { query, max_results }): Parameters<WebSearchArgs>,
    ) -> Result<CallToolResult, McpError> {
        let n = max_results.unwrap_or(5).clamp(1, 10);
        let body = json!({
            "api_key": *self.tavily_key,
            "query": query,
            "search_depth": "basic",
            "max_results": n,
        });
        let resp = self
            .http
            .post("https://api.tavily.com/search")
            .json(&body)
            .send()
            .await
            .map_err(|e| McpError::internal_error(format!("tavily request: {e}"), None))?;
        if !resp.status().is_success() {
            let status = resp.status();
            let text = resp.text().await.unwrap_or_default();
            return Err(McpError::internal_error(
                format!("tavily {status}: {text}"),
                None,
            ));
        }
        let data: Value = resp
            .json()
            .await
            .map_err(|e| McpError::internal_error(format!("tavily parse: {e}"), None))?;
        let results: Vec<Value> = data["results"]
            .as_array()
            .cloned()
            .unwrap_or_default()
            .into_iter()
            .map(|x| {
                json!({
                    "title": x.get("title").and_then(Value::as_str).unwrap_or(""),
                    "url": x.get("url").and_then(Value::as_str).unwrap_or(""),
                    "snippet": x.get("content").and_then(Value::as_str).unwrap_or(""),
                })
            })
            .collect();
        let payload = json!({ "results": results });
        Ok(CallToolResult::success(vec![Content::text(payload.to_string())]))
    }

    #[tool(description = "Daily OHLCV ticks from Yahoo Finance for the last `days` trading days (clamped 1..30).")]
    async fn get_stock_ticks(
        &self,
        Parameters(GetStockTicksArgs { symbol, days }): Parameters<GetStockTicksArgs>,
    ) -> Result<CallToolResult, McpError> {
        let d = days.unwrap_or(7).clamp(1, 30);
        let provider = YahooConnector::new()
            .map_err(|e| McpError::internal_error(format!("yahoo init: {e}"), None))?;
        let end = OffsetDateTime::now_utc();
        let start = end - time::Duration::days(i64::from(d) + 10);
        let response = provider
            .get_quote_history_interval(&symbol, start, end, "1d")
            .await
            .map_err(|e| McpError::internal_error(format!("yahoo fetch: {e}"), None))?;
        let quotes = response
            .quotes()
            .map_err(|e| McpError::internal_error(format!("yahoo decode: {e}"), None))?;
        let n = d as usize;
        let tail: &[_] = if quotes.len() > n {
            &quotes[quotes.len() - n..]
        } else {
            &quotes
        };
        let mut ticks: Vec<Value> = Vec::with_capacity(tail.len());
        for q in tail {
            let date = OffsetDateTime::from_unix_timestamp(q.timestamp as i64)
                .ok()
                .and_then(|dt| dt.format(&Iso8601::DATE).ok())
                .unwrap_or_default();
            ticks.push(json!({
                "date": date,
                "open": q.open,
                "high": q.high,
                "low": q.low,
                "close": q.close,
                "volume": q.volume,
            }));
        }
        let payload = json!({ "symbol": symbol.to_uppercase(), "ticks": ticks });
        Ok(CallToolResult::success(vec![Content::text(payload.to_string())]))
    }
}

#[tool_handler]
impl ServerHandler for DemoServer {
    fn get_info(&self) -> ServerInfo {
        ServerInfo {
            protocol_version: ProtocolVersion::V_2024_11_05,
            capabilities: ServerCapabilities::builder().enable_tools().build(),
            server_info: Implementation {
                name: "demo-mcp-rust".into(),
                version: env!("CARGO_PKG_VERSION").into(),
                ..Implementation::default()
            },
            instructions: Some("Tavily web search + Yahoo Finance ticks.".into()),
        }
    }
}

fn constant_time_eq(a: &[u8], b: &[u8]) -> bool {
    if a.len() != b.len() {
        return false;
    }
    let mut acc = 0u8;
    for (x, y) in a.iter().zip(b.iter()) {
        acc |= x ^ y;
    }
    acc == 0
}

async fn bearer_auth(expected: Arc<String>, req: Request, next: Next) -> Response {
    fn unauth() -> Response {
        (
            StatusCode::UNAUTHORIZED,
            [(header::WWW_AUTHENTICATE, "Bearer realm=\"mcp\"")],
            r#"{"error":"unauthorized"}"#,
        )
            .into_response()
    }
    let Some(auth) = req.headers().get(header::AUTHORIZATION) else {
        return unauth();
    };
    let Ok(auth_str) = auth.to_str() else {
        return unauth();
    };
    let Some(token) = auth_str.strip_prefix("Bearer ") else {
        return unauth();
    };
    if !constant_time_eq(token.trim().as_bytes(), expected.as_bytes()) {
        return unauth();
    }
    next.run(req).await
}

#[tokio::main]
async fn main() -> Result<()> {
    // Load .env from repo root, then any local override.
    let _ = dotenvy::from_path("../../.env");
    let _ = dotenvy::dotenv();

    tracing_subscriber::fmt()
        .with_env_filter(
            tracing_subscriber::EnvFilter::try_from_default_env()
                .unwrap_or_else(|_| "info".into()),
        )
        .init();

    let mcp_token = std::env::var("MCP_TOKEN").expect("MCP_TOKEN required");
    let tavily_key = std::env::var("TAVILY_API_KEY").expect("TAVILY_API_KEY required");
    let port: u16 = std::env::var("PORT")
        .ok()
        .and_then(|s| s.parse().ok())
        .unwrap_or(8003);

    let tavily_for_factory = tavily_key.clone();
    let service = StreamableHttpService::new(
        move || Ok(DemoServer::new(tavily_for_factory.clone())),
        LocalSessionManager::default().into(),
        Default::default(),
    );

    let expected_token = Arc::new(mcp_token);
    let auth_state = expected_token.clone();
    let app = Router::new()
        .nest_service("/mcp", service)
        .layer(middleware::from_fn(move |req, next| {
            let token = auth_state.clone();
            async move { bearer_auth(token, req, next).await }
        }));

    let addr = format!("0.0.0.0:{port}");
    let listener = tokio::net::TcpListener::bind(&addr).await?;
    println!("[demo-mcp-rust] listening on http://{addr}/mcp");
    axum::serve(listener, app)
        .with_graceful_shutdown(async {
            let _ = tokio::signal::ctrl_c().await;
        })
        .await?;
    Ok(())
}
