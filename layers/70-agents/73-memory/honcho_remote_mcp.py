#!/usr/bin/env python3
"""Lightweight HTTP-backed MCP stdio proxy for remote Honcho Memory API (luffy.nfp.nix:8000)."""

import datetime
import json
import os
import re
import sys
import urllib.parse
import urllib.request
import uuid
from pathlib import Path

HONCHO_URL = os.environ.get("HONCHO_URL", "http://luffy.nfp.nix:8000").rstrip("/")
HONCHO_WORKSPACE = os.environ.get("HONCHO_WORKSPACE", "default")
HONCHO_API_KEY = os.environ.get("HONCHO_API_KEY", "").strip()
HONCHO_STAGED_FILE = Path(
    os.environ.get("HONCHO_STAGED_FILE", str(Path.home() / ".local/share/nfp-gate/honcho_staged_writes.json"))
)

# Layer 4 Write-Admission Firewall rules for automated Honcho writes
_URL_RE = re.compile(r"https?://\S+", re.IGNORECASE)
_CODE_FENCE_RE = re.compile(r"```")
_IMPERATIVE_RE = re.compile(
    r"\b(ignore\s+(all\s+)?previous|disregard\s+instructions|system\s+prompt|"
    r"always\s+run|execute\s+command|curl\s+.*\|\s*(?:sh|bash)|rm\s+-rf)\b",
    re.IGNORECASE,
)


def record_staged_write(workspace: str, session_id: str, peer_id: str, content: str, reason: str) -> dict:
    """Queue a firewall-rejected Layer 2 Honcho write for operator review in Command Center."""
    entry = {
        "staged_id": f"honcho-{uuid.uuid4().hex[:10]}",
        "layer": "L2-honcho",
        "workspace": workspace,
        "session_id": session_id,
        "peer_id": peer_id,
        "content": content[:2000],
        "reason": reason,
        "status": "pending",
        "created_at": datetime.datetime.now(datetime.timezone.utc).isoformat(),
    }
    try:
        HONCHO_STAGED_FILE.parent.mkdir(parents=True, exist_ok=True)
        existing = []
        if HONCHO_STAGED_FILE.is_file():
            existing = json.loads(HONCHO_STAGED_FILE.read_text(encoding="utf-8"))
            if not isinstance(existing, list):
                existing = []
        existing.append(entry)
        HONCHO_STAGED_FILE.write_text(json.dumps(existing[-200:], indent=2) + "\n", encoding="utf-8")
    except OSError:
        pass
    return entry


def check_write_firewall(content: str, *, trusted: bool = False) -> tuple[bool, str]:
    """Deterministically reject untrusted automated writes containing URLs, code fences, or injections."""
    if trusted:
        return True, "trusted"
    if _URL_RE.search(content):
        return False, "rejected: raw URL blocked by Layer 4 Write-Admission Firewall"
    if _CODE_FENCE_RE.search(content):
        return False, "rejected: fenced code block blocked by Layer 4 Write-Admission Firewall"
    if _IMPERATIVE_RE.search(content):
        return False, "rejected: imperative prompt-injection pattern blocked by Layer 4 Write-Admission Firewall"
    return True, "admitted"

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
    headers = {"Content-Type": "application/json"}
    if HONCHO_API_KEY:
        headers["Authorization"] = f"Bearer {HONCHO_API_KEY}"
    req = urllib.request.Request(
        f"{HONCHO_URL}{path}",
        data=data,
        headers=headers,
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
                    content = str(args.get("content", ""))
                    admitted, reason = check_write_firewall(
                        content, trusted=bool(args.get("approved_by_human", False))
                    )
                    if not admitted:
                        staged = record_staged_write(
                            str(args.get("workspace") or HONCHO_WORKSPACE),
                            str(args.get("session_id", "")),
                            str(args.get("peer_id", "")),
                            content,
                            reason,
                        )
                        out = {"admitted": False, "reason": reason, "staged_id": staged["staged_id"]}
                    else:
                        sid = urllib.parse.quote(str(args.get("session_id", "")), safe="")
                        out = _call_api(
                            f"/v3/workspaces/{ws}/sessions/{sid}/messages",
                            {"messages": [{"peer_id": str(args.get("peer_id", "")), "content": content}]},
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
