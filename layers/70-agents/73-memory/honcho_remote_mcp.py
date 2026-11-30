#!/usr/bin/env python3
"""Lightweight HTTP-backed MCP stdio proxy for remote Honcho Memory API (luffy.nfp.nix:8000)."""

import json
import os
import sys
import urllib.parse
import urllib.request

HONCHO_URL = os.environ.get("HONCHO_URL", "http://luffy.nfp.nix:8000").rstrip("/")
HONCHO_WORKSPACE = os.environ.get("HONCHO_WORKSPACE", "default")

TOOLS = [
    {
        "name": "honcho_health",
        "description": "Check Honcho Memory API health on luffy (:8000).",
        "inputSchema": {"type": "object", "properties": {}},
    },
    {
        "name": "honcho_list_peers",
        "description": "List peers/users tracked in a Honcho workspace.",
        "inputSchema": {
            "type": "object",
            "properties": {"workspace": {"type": "string", "description": "Workspace ID (default: default)"}},
        },
    },
    {
        "name": "honcho_list_sessions",
        "description": "List conversation sessions in a Honcho workspace.",
        "inputSchema": {
            "type": "object",
            "properties": {"workspace": {"type": "string", "description": "Workspace ID (default: default)"}},
        },
    },
    {
        "name": "honcho_chat",
        "description": "Query Honcho dialectic memory about a peer/user (e.g. preferences, history, context).",
        "inputSchema": {
            "type": "object",
            "properties": {
                "peer_id": {"type": "string", "description": "Peer ID (e.g. erik or t0psh31f)"},
                "query": {"type": "string", "description": "Question about the peer's preferences or history"},
                "workspace": {"type": "string", "description": "Workspace ID (default: default)"},
            },
            "required": ["peer_id", "query"],
        },
    },
    {
        "name": "honcho_add_message",
        "description": "Record a message into a Honcho session so Honcho builds longitudinal user memory.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "session_id": {"type": "string", "description": "Session ID"},
                "peer_id": {"type": "string", "description": "Author peer ID"},
                "content": {"type": "string", "description": "Message text"},
                "workspace": {"type": "string", "description": "Workspace ID (default: default)"},
            },
            "required": ["session_id", "peer_id", "content"],
        },
    },
]


def _call_api(path: str, payload: dict | None = None, method: str = "GET") -> dict:
    data = json.dumps(payload).encode("utf-8") if payload is not None else None
    req = urllib.request.Request(
        f"{HONCHO_URL}{path}",
        data=data,
        headers={"Content-Type": "application/json"},
        method=method,
    )
    with urllib.request.urlopen(req, timeout=30) as resp:
        raw = resp.read().decode("utf-8")
        return json.loads(raw) if raw.strip().startswith(("{", "[")) else {"status": resp.status, "body": raw}


def main() -> None:
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            req = json.loads(line)
        except Exception:
            continue
        req_id = req.get("id")
        method = req.get("method", "")
        params = req.get("params") or {}

        if method == "initialize":
            resp = {
                "jsonrpc": "2.0", "id": req_id,
                "result": {"protocolVersion": "2024-11-05", "capabilities": {"tools": {}}, "serverInfo": {"name": "honcho-mcp", "version": "1.0.0"}},
            }
        elif method == "tools/list":
            resp = {"jsonrpc": "2.0", "id": req_id, "result": {"tools": TOOLS}}
        elif method == "tools/call":
            name = params.get("name", "")
            args = params.get("arguments") or {}
            ws = urllib.parse.quote(str(args.get("workspace") or HONCHO_WORKSPACE), safe="")
            try:
                if name == "honcho_health":
                    out = _call_api("/v3/workspaces/list", {}, "POST")
                elif name == "honcho_list_peers":
                    out = _call_api(f"/v3/workspaces/{ws}/peers/list", {}, "POST")
                elif name == "honcho_list_sessions":
                    out = _call_api(f"/v3/workspaces/{ws}/sessions/list", {}, "POST")
                elif name == "honcho_chat":
                    pid = urllib.parse.quote(str(args.get("peer_id", "")), safe="")
                    out = _call_api(f"/v3/workspaces/{ws}/peers/{pid}/chat", {"query": str(args.get("query", ""))}, "POST")
                elif name == "honcho_add_message":
                    sid = urllib.parse.quote(str(args.get("session_id", "")), safe="")
                    out = _call_api(
                        f"/v3/workspaces/{ws}/sessions/{sid}/messages",
                        {"messages": [{"peer_id": str(args.get("peer_id", "")), "content": str(args.get("content", ""))}]},
                        "POST",
                    )
                else:
                    out = {"error": f"Unknown tool: {name}"}
                resp = {"jsonrpc": "2.0", "id": req_id, "result": {"content": [{"type": "text", "text": json.dumps(out, indent=2)}]}}
            except Exception as exc:
                resp = {"jsonrpc": "2.0", "id": req_id, "result": {"content": [{"type": "text", "text": json.dumps({"error": str(exc)})}], "isError": True}}
        elif req_id is not None:
            resp = {"jsonrpc": "2.0", "id": req_id, "error": {"code": -32601, "message": f"Method not found: {method}"}}
        else:
            continue
        sys.stdout.write(json.dumps(resp) + "\n")
        sys.stdout.flush()


if __name__ == "__main__":
    main()
