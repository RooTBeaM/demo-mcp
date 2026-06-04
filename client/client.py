"""REPL client: connect to one demo MCP server, loop with Gemini until the user exits.

Usage:
    python client.py --server {python|node|rust}

Reads MCP_TOKEN, GEMINI_API_KEY, GEMINI_MODEL from the repo-root `.env`.
Type `exit`, `quit`, or Ctrl-C to end the chat.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import sys
from datetime import date
from pathlib import Path
from typing import Any

from dotenv import load_dotenv
from google import genai
from google.genai import types as gtypes
from mcp import ClientSession
from mcp.client.streamable_http import streamablehttp_client

# Load repo-root .env regardless of cwd.
load_dotenv(Path(__file__).resolve().parents[1] / ".env")
load_dotenv()  # also pick up local .env if present

SERVERS = {
    "python": "http://localhost:8001/mcp",
    "node": "http://localhost:8002/mcp",
    "rust": "http://localhost:8003/mcp",
}

def system_prompt() -> str:
    return (
        "You are a helpful assistant with web search and stock data tools. "
        f"Today's date is {date.today().isoformat()}."
    )

# Fields Gemini's FunctionDeclaration schema doesn't accept — strip them recursively
# from the MCP-provided JSON Schema before declaring the tool.
_ALLOWED_SCHEMA_KEYS = {
    "type", "description", "properties", "required", "items", "enum",
    "format", "nullable", "minimum", "maximum",
}


def _clean_schema(s: Any) -> Any:
    if not isinstance(s, dict):
        return s
    out: dict[str, Any] = {}
    for k, v in s.items():
        if k not in _ALLOWED_SCHEMA_KEYS:
            continue
        if k == "properties" and isinstance(v, dict):
            out[k] = {pk: _clean_schema(pv) for pk, pv in v.items()}
        elif k == "items":
            out[k] = _clean_schema(v)
        else:
            out[k] = v
    return out


def mcp_tool_to_gemini(tool) -> gtypes.FunctionDeclaration:
    schema = tool.inputSchema or {"type": "object", "properties": {}}
    return gtypes.FunctionDeclaration(
        name=tool.name,
        description=tool.description or "",
        parameters=_clean_schema(schema),
    )


def _extract_tool_payload(result) -> dict:
    """Convert an MCP CallToolResult into a JSON-serializable dict for Gemini."""
    structured = getattr(result, "structuredContent", None)
    if structured:
        return structured if isinstance(structured, dict) else {"result": structured}
    chunks: list[str] = []
    for c in result.content or []:
        text = getattr(c, "text", None)
        if text:
            chunks.append(text)
    joined = "\n".join(chunks).strip()
    if not joined:
        return {"result": ""}
    try:
        parsed = json.loads(joined)
        return parsed if isinstance(parsed, dict) else {"result": parsed}
    except json.JSONDecodeError:
        return {"result": joined}


async def chat_loop(server_name: str) -> None:
    url = SERVERS[server_name]
    token = os.environ.get("MCP_TOKEN")
    if not token:
        sys.exit("MCP_TOKEN is required (set it in .env)")
    if not os.environ.get("GEMINI_API_KEY"):
        sys.exit("GEMINI_API_KEY is required (set it in .env)")

    model = os.environ.get("GEMINI_MODEL", "gemini-3.1-flash-lite")
    gemini = genai.Client(api_key=os.environ["GEMINI_API_KEY"])

    headers = {"Authorization": f"Bearer {token}"}
    async with streamablehttp_client(url, headers=headers) as (read, write, _close):
        async with ClientSession(read, write) as session:
            await session.initialize()
            tools_resp = await session.list_tools()
            fn_decls = [mcp_tool_to_gemini(t) for t in tools_resp.tools]
            gemini_tools = [gtypes.Tool(function_declarations=fn_decls)]
            tool_names = [t.name for t in tools_resp.tools]

            print(f"Connected to '{server_name}' MCP server at {url}")
            print(f"Tools: {tool_names}")
            print(f"Model: {model}")
            print("Type 'exit' or 'quit' (or Ctrl-C) to end.\n")

            history: list[gtypes.Content] = []
            config = gtypes.GenerateContentConfig(
                system_instruction=system_prompt(),
                tools=gemini_tools,
            )

            while True:
                try:
                    user_input = input("you> ").strip()
                except (EOFError, KeyboardInterrupt):
                    print()
                    return
                if not user_input:
                    continue
                if user_input.lower() in {"exit", "quit"}:
                    return

                history.append(
                    gtypes.Content(role="user", parts=[gtypes.Part.from_text(text=user_input)])
                )

                # Inner loop: keep calling Gemini until it returns a plain-text reply
                # (no function_call parts). On each tool call, dispatch to MCP and
                # feed the response back as a function_response part.
                while True:
                    resp = gemini.models.generate_content(
                        model=model,
                        contents=history,
                        config=config,
                    )
                    if not resp.candidates:
                        print("bot> (no response)\n")
                        break
                    cand = resp.candidates[0]
                    parts = (cand.content.parts if cand.content else None) or []
                    history.append(cand.content)

                    fn_calls = [p.function_call for p in parts if getattr(p, "function_call", None)]
                    if not fn_calls:
                        text = "".join(p.text for p in parts if getattr(p, "text", None))
                        print(f"bot> {text.strip()}\n")
                        break

                    fn_response_parts: list[gtypes.Part] = []
                    for fc in fn_calls:
                        args = dict(fc.args) if fc.args else {}
                        print(f"  [tool] {fc.name}({json.dumps(args, ensure_ascii=False)})")
                        try:
                            result = await session.call_tool(fc.name, args)
                            payload = _extract_tool_payload(result)
                            if getattr(result, "isError", False):
                                payload = {"error": payload.get("result", payload)}
                        except Exception as e:  # network / protocol failure
                            payload = {"error": f"{type(e).__name__}: {e}"}
                        fn_response_parts.append(
                            gtypes.Part.from_function_response(name=fc.name, response=payload)
                        )

                    history.append(gtypes.Content(role="user", parts=fn_response_parts))


def main() -> None:
    p = argparse.ArgumentParser(description="MCP demo client")
    p.add_argument("--server", choices=list(SERVERS.keys()), required=True,
                   help="Which language demo server to connect to.")
    args = p.parse_args()
    try:
        asyncio.run(chat_loop(args.server))
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
