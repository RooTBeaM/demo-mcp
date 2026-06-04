// Node MCP server — Tavily search + Yahoo Finance ticks.
// Streamable HTTP at POST /mcp on port 8002. Bearer auth on every request.

import { config as dotenvConfig } from 'dotenv';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import crypto from 'node:crypto';
import express from 'express';

// Load .env from repo root regardless of cwd.
const __dirname = path.dirname(fileURLToPath(import.meta.url));
dotenvConfig({ path: path.resolve(__dirname, '../../../.env') });
dotenvConfig(); // also pick up a local .env if present
import { request as httpRequest } from 'undici';
import { z } from 'zod';
import yahooFinance from 'yahoo-finance2';
import { McpServer } from '@modelcontextprotocol/sdk/server/mcp.js';
import { StreamableHTTPServerTransport } from '@modelcontextprotocol/sdk/server/streamableHttp.js';

const MCP_TOKEN = process.env.MCP_TOKEN;
const TAVILY_API_KEY = process.env.TAVILY_API_KEY;
const PORT = Number(process.env.PORT ?? 8002);

if (!MCP_TOKEN || !TAVILY_API_KEY) {
  console.error('[demo-mcp-node] MCP_TOKEN and TAVILY_API_KEY are required');
  process.exit(1);
}

// yahoo-finance2 prints a chatty notice on startup; silence it.
yahooFinance.suppressNotices?.(['yahooSurvey']);

function constantTimeEquals(a, b) {
  const ab = Buffer.from(a);
  const bb = Buffer.from(b);
  if (ab.length !== bb.length) return false;
  return crypto.timingSafeEqual(ab, bb);
}

function bearerAuth(req, res, next) {
  const header = req.headers.authorization ?? '';
  if (!header.startsWith('Bearer ')) {
    res.set('WWW-Authenticate', 'Bearer realm="mcp"');
    return res.status(401).json({ error: 'unauthorized' });
  }
  const token = header.slice(7).trim();
  if (!constantTimeEquals(token, MCP_TOKEN)) {
    res.set('WWW-Authenticate', 'Bearer realm="mcp"');
    return res.status(401).json({ error: 'unauthorized' });
  }
  next();
}

function buildServer() {
  const server = new McpServer({ name: 'demo-mcp-node', version: '0.1.0' });

  server.registerTool(
    'web_search',
    {
      description: 'Search the web via Tavily. Returns up to `max_results` hits (clamped 1..10).',
      inputSchema: {
        query: z.string().describe('Search query.'),
        max_results: z.number().int().optional().describe('Maximum hits (default 5, max 10).'),
      },
    },
    async ({ query, max_results }) => {
      const n = Math.max(1, Math.min(10, Number(max_results ?? 5)));
      const { body, statusCode } = await httpRequest('https://api.tavily.com/search', {
        method: 'POST',
        headers: { 'content-type': 'application/json' },
        body: JSON.stringify({
          api_key: TAVILY_API_KEY,
          query,
          search_depth: 'basic',
          max_results: n,
        }),
      });
      if (statusCode >= 400) {
        const err = await body.text();
        throw new Error(`Tavily ${statusCode}: ${err}`);
      }
      const data = await body.json();
      const results = (data.results ?? []).map((x) => ({
        title: x.title ?? '',
        url: x.url ?? '',
        snippet: x.content ?? '',
      }));
      const payload = { results };
      return {
        content: [{ type: 'text', text: JSON.stringify(payload) }],
        structuredContent: payload,
      };
    },
  );

  server.registerTool(
    'get_stock_ticks',
    {
      description:
        'Daily OHLCV ticks from Yahoo Finance for the last `days` trading days (clamped 1..30).',
      inputSchema: {
        symbol: z.string().describe('Ticker symbol, e.g. AAPL.'),
        days: z.number().int().optional().describe('Trading days to return (default 7, max 30).'),
      },
    },
    async ({ symbol, days }) => {
      const d = Math.max(1, Math.min(30, Number(days ?? 7)));
      const end = new Date();
      const start = new Date(end);
      start.setDate(end.getDate() - d - 10); // buffer for weekends/holidays
      const rows = await yahooFinance.historical(symbol, {
        period1: start,
        period2: end,
        interval: '1d',
      });
      const ticks = rows.slice(-d).map((r) => ({
        date: new Date(r.date).toISOString().slice(0, 10),
        open: Number(r.open),
        high: Number(r.high),
        low: Number(r.low),
        close: Number(r.close),
        volume: Number(r.volume),
      }));
      const payload = { symbol: symbol.toUpperCase(), ticks };
      return {
        content: [{ type: 'text', text: JSON.stringify(payload) }],
        structuredContent: payload,
      };
    },
  );

  return server;
}

const app = express();
app.use(express.json());

// Stateless MCP: build a fresh server + transport per request. Simplest reliable shape.
app.post('/mcp', bearerAuth, async (req, res) => {
  try {
    const transport = new StreamableHTTPServerTransport({
      sessionIdGenerator: undefined,
      enableJsonResponse: true,
    });
    res.on('close', () => {
      transport.close();
    });
    const server = buildServer();
    await server.connect(transport);
    await transport.handleRequest(req, res, req.body);
  } catch (err) {
    console.error('[demo-mcp-node] request error:', err);
    if (!res.headersSent) {
      res.status(500).json({ error: 'internal_error', message: String(err?.message ?? err) });
    }
  }
});

// MCP clients sometimes probe with GET/DELETE for SSE/session lifecycle. We're stateless;
// reject cleanly so they fall back to POST.
app.get('/mcp', bearerAuth, (_req, res) => res.status(405).json({ error: 'method_not_allowed' }));
app.delete('/mcp', bearerAuth, (_req, res) => res.status(405).json({ error: 'method_not_allowed' }));

app.listen(PORT, () => {
  console.log(`[demo-mcp-node] listening on http://0.0.0.0:${PORT}/mcp`);
});
