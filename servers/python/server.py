"""Python MCP server — Tavily search + Yahoo Finance ticks.

Streamable HTTP at POST /mcp on port 8001 (override with PORT env var).
Requires Authorization: Bearer $MCP_TOKEN on every request.
"""

from __future__ import annotations

import hmac
import os
from datetime import datetime, timedelta, timezone

import httpx
import uvicorn
import yfinance as yf
from dotenv import load_dotenv
from mcp.server.fastmcp import FastMCP
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.responses import JSONResponse

load_dotenv()

MCP_TOKEN = os.environ["MCP_TOKEN"]
TAVILY_API_KEY = os.environ["TAVILY_API_KEY"]
PORT = int(os.environ.get("PORT", "8001"))


class BearerAuthMiddleware(BaseHTTPMiddleware):
    """Reject any request lacking a valid Bearer token."""

    async def dispatch(self, request, call_next):
        auth = request.headers.get("authorization", "")
        if not auth.startswith("Bearer "):
            return _unauthorized()
        token = auth[7:].strip()
        if not hmac.compare_digest(token.encode(), MCP_TOKEN.encode()):
            return _unauthorized()
        return await call_next(request)


def _unauthorized() -> JSONResponse:
    return JSONResponse(
        {"error": "unauthorized"},
        status_code=401,
        headers={"WWW-Authenticate": 'Bearer realm="mcp"'},
    )


mcp = FastMCP("demo-mcp-python", host="0.0.0.0", port=PORT, streamable_http_path="/mcp")


@mcp.tool()
async def web_search(query: str, max_results: int = 5) -> dict:
    """Search the web via Tavily. Returns up to `max_results` hits (clamped 1..10)."""
    n = max(1, min(10, int(max_results)))
    async with httpx.AsyncClient(timeout=30.0) as client:
        r = await client.post(
            "https://api.tavily.com/search",
            json={
                "api_key": TAVILY_API_KEY,
                "query": query,
                "search_depth": "basic",
                "max_results": n,
            },
        )
        r.raise_for_status()
        data = r.json()
    results = [
        {
            "title": item.get("title", ""),
            "url": item.get("url", ""),
            "snippet": item.get("content", ""),
        }
        for item in data.get("results", [])
    ]
    return {"results": results}


@mcp.tool()
async def get_stock_ticks(symbol: str, days: int = 7) -> dict:
    """Daily OHLCV ticks from Yahoo Finance for the last `days` trading days (clamped 1..30)."""
    d = max(1, min(30, int(days)))
    end = datetime.now(timezone.utc).date()
    # Buffer for weekends/holidays so we still get `d` rows back.
    start = end - timedelta(days=d + 10)
    hist = yf.Ticker(symbol).history(
        start=start.isoformat(),
        end=(end + timedelta(days=1)).isoformat(),
        interval="1d",
        auto_adjust=False,
    )
    hist = hist.tail(d)
    ticks = [
        {
            "date": ts.strftime("%Y-%m-%d"),
            "open": float(row["Open"]),
            "high": float(row["High"]),
            "low": float(row["Low"]),
            "close": float(row["Close"]),
            "volume": int(row["Volume"]),
        }
        for ts, row in hist.iterrows()
    ]
    return {"symbol": symbol.upper(), "ticks": ticks}


def main() -> None:
    app = mcp.streamable_http_app()
    app.add_middleware(BearerAuthMiddleware)
    print(f"[demo-mcp-python] listening on http://0.0.0.0:{PORT}/mcp")
    uvicorn.run(app, host="0.0.0.0", port=PORT, log_level="info")


if __name__ == "__main__":
    main()
