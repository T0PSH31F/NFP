#!/usr/bin/env python3
"""
GBrain (MIT) Scoped MCP Bridge (stdio JSON-RPC 2.0)
Wraps the Phase 1 GBrain HTTP server (`luffy:8012`) with strict agent scoping
and Layer 4 Write-Admission Firewall passthrough.
Replaces legacy brain_remote_mcp.py (:8010) and honcho_remote_mcp.py (:8000).
"""

from __future__ import annotations

import json
import os
import sys
import urllib.error
import urllib.request
from typing import Any, Dict

GBRAIN_URL = os.environ.get("GBRAIN_URL", "http://127.0.0.1:8012").rstrip("/")
GBRAIN_AGENT_ID = os.environ.get("GBRAIN_AGENT_ID", "hermes")

TOOLS = [
    {
        "name": "gbrain_search",
        "description": "Search GBrain (MIT) project and world knowledge (strictly excludes calibre_catalog and calibre_deep by default).",
        "inputSchema": {
            "type": "object",
            "properties": {
                "query": {"type": "string", "description": "Search query"},
                "collection": {"type": "string", "description": "Optional explicit collection filter"},
                "limit": {"type": "integer", "description": "Max hits (default 5)"},
            },
            "required": ["query"],
        },
    },
    {
        "name": "search_library",
        "description": "Fast metadata, author, tag, and synopsis search strictly over the isolated calibre_catalog namespace.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "query": {"type": "string", "description": "Book title, author, tag, or synopsis query"},
                "limit": {"type": "integer", "description": "Max catalog hits (default 10)"},
            },
            "required": ["query"],
        },
    },
    {
        "name": "deep_index_book",
        "description": "Lazy on-demand full-text chunking and indexing for a single requested book into bounded calibre_deep (200-book LRU cap).",
        "inputSchema": {
            "type": "object",
            "properties": {
                "book_id": {"type": "string", "description": "Calibre book_id from search_library"},
                "title": {"type": "string", "description": "Optional book title override"},
                "text": {"type": "string", "description": "Optional extracted book text for on-demand chunking"},
            },
            "required": ["book_id"],
        },
    },
    {
        "name": "gbrain_write",
        "description": "Propose a memory write through the Layer 4 Write-Admission Firewall (provenance + injection defense).",
        "inputSchema": {
            "type": "object",
            "properties": {
                "content": {"type": "string", "description": "Concise factual statement"},
                "title": {"type": "string", "description": "Short entry title"},
                "collection": {"type": "string", "description": "Collection name (default general)"},
                "scope": {"type": "string", "description": "shared or private (default shared)"},
                "source_uri": {"type": "string", "description": "Provenance source URI"},
                "prompt_hash": {"type": "string", "description": "Prompt hash for provenance"},
            },
            "required": ["content"],
        },
    },
    {
        "name": "gbrain_core_prefix",
        "description": "Load the cache-frozen Layer 1 core memory prefix (MEMORY.md <= 2,200 chars, USER.md <= 1,375 chars).",
        "inputSchema": {"type": "object", "properties": {}},
    },
    {
        "name": "gbrain_metrics",
        "description": "Return GBrain health and contradiction/supersession metrics.",
        "inputSchema": {"type": "object", "properties": {}},
    },
]


def _http_json(method: str, path: str, body: Dict[str, Any] | None = None) -> Dict[str, Any]:
    url = f"{GBRAIN_URL}{path}"
    data = json.dumps(body).encode("utf-8") if body is not None else None
    headers = {"Content-Type": "application/json", "X-Agent-Id": GBRAIN_AGENT_ID}
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=15) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        raw = exc.read().decode("utf-8", errors="replace")
        try:
            return json.loads(raw)
        except Exception:
            return {"error": f"HTTP {exc.code}", "detail": raw[:400]}
    except Exception as exc:
        return {"error": "unreachable", "detail": str(exc)}


def handle_rpc(msg: Dict[str, Any]) -> Dict[str, Any]:
    req_id = msg.get("id")
    method = msg.get("method", "")
    params = msg.get("params") or {}

    if method == "initialize":
        return {
            "jsonrpc": "2.0",
            "id": req_id,
            "result": {
                "protocolVersion": "2024-11-05",
                "capabilities": {"tools": {}},
                "serverInfo": {"name": "gbrain-mit-mcp", "version": "1.0.0"},
            },
        }
    if method == "tools/list":
        return {"jsonrpc": "2.0", "id": req_id, "result": {"tools": TOOLS}}
    if method == "tools/call":
        name = params.get("name")
        args = params.get("arguments") or {}
        if name in ("gbrain_search", "search_memory"):
            res = _http_json(
                "POST",
                "/v1/search",
                {
                    "query": str(args.get("query", "")),
                    "agent_id": GBRAIN_AGENT_ID,
                    "collection": args.get("collection"),
                    "limit": int(args.get("limit", 5)),
                },
            )
        elif name == "search_library":
            res = _http_json(
                "POST",
                "/v1/library/search",
                {
                    "query": str(args.get("query", "")),
                    "limit": int(args.get("limit", 10)),
                },
            )
        elif name == "deep_index_book":
            payload: Dict[str, Any] = {"book_id": str(args.get("book_id", ""))}
            if args.get("title"):
                payload["title"] = str(args["title"])
            if args.get("text") is not None:
                payload["text"] = str(args["text"])
            res = _http_json("POST", "/v1/library/deep-index", payload)
        elif name == "gbrain_write":
            res = _http_json(
                "POST",
                "/v1/write",
                {
                    "content": str(args.get("content", "")),
                    "title": str(args.get("title", "")),
                    "collection": str(args.get("collection", "general")),
                    "scope": str(args.get("scope", "shared")),
                    "writer": GBRAIN_AGENT_ID,
                    "source_uri": str(args.get("source_uri", f"mcp://{GBRAIN_AGENT_ID}")),
                    "prompt_hash": str(args.get("prompt_hash", "")),
                },
            )
        elif name == "gbrain_core_prefix":
            res = _http_json("GET", "/v1/core-prefix")
        elif name == "gbrain_metrics":
            res = _http_json("GET", "/v1/metrics")
        else:
            return {"jsonrpc": "2.0", "id": req_id, "error": {"code": -32601, "message": f"Unknown tool: {name}"}}
        return {
            "jsonrpc": "2.0",
            "id": req_id,
            "result": {"content": [{"type": "text", "text": json.dumps(res, indent=2)}]},
        }

    return {"jsonrpc": "2.0", "id": req_id, "result": {}}


def main() -> None:
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            msg = json.loads(line)
            if "id" in msg:
                sys.stdout.write(json.dumps(handle_rpc(msg)) + "\n")
                sys.stdout.flush()
        except Exception:
            continue


if __name__ == "__main__":
    main()
