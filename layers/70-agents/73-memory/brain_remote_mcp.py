#!/usr/bin/env python3
"""Lightweight HTTP-backed MCP stdio proxy for remote Brain Service (luffy.nfp.nix:8010)."""

import json
import os
import sys
import urllib.parse
import urllib.request

BRAIN_URL = os.environ.get("BRAIN_URL", "http://luffy.nfp.nix:8010").rstrip("/")
BRAIN_API_KEY = os.environ.get("BRAIN_API_KEY", "")

TOOLS = [
    {
        "name": "brain_query",
        "description": "Query the NFP Brain RAG knowledge base (including ingested Calibre AI books & notes) and return a grounded answer with source citations.",
        "inputSchema": {
            "type": "object",
            "properties": {"question": {"type": "string", "description": "Question or summary request"}},
            "required": ["question"],
        },
    },
    {
        "name": "brain_remember",
        "description": "Store a note or fact directly into the NFP Brain RAG vector index.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "content": {"type": "string", "description": "Text to remember"},
                "source": {"type": "string", "description": "Optional source tag"},
            },
            "required": ["content"],
        },
    },
    {
        "name": "brain_ingest_file",
        "description": "Ingest a single PDF/EPUB/Markdown/HTML book or file path on luffy into the Brain RAG index.",
        "inputSchema": {
            "type": "object",
            "properties": {"path": {"type": "string", "description": "Absolute path on luffy (e.g. inside /Vegapunk_Records/CalibreLibrary)"}},
            "required": ["path"],
        },
    },
    {
        "name": "brain_ingest_directory",
        "description": "Recursively ingest all supported books/documents in a directory on luffy into the Brain RAG index.",
        "inputSchema": {
            "type": "object",
            "properties": {"directory": {"type": "string", "description": "Directory path on luffy"}},
            "required": ["directory"],
        },
    },
    {
        "name": "brain_list_books",
        "description": "List files and books currently ingested in the Brain RAG manifest.",
        "inputSchema": {"type": "object", "properties": {}},
    },
]


def _call_api(path: str, payload: dict | None = None, method: str = "GET") -> dict:
    headers = {"Content-Type": "application/json"}
    if BRAIN_API_KEY:
        headers["Authorization"] = f"Bearer {BRAIN_API_KEY}"
    data = json.dumps(payload).encode("utf-8") if payload is not None else None
    req = urllib.request.Request(f"{BRAIN_URL}{path}", data=data, headers=headers, method=method)
    with urllib.request.urlopen(req, timeout=180) as resp:
        return json.loads(resp.read().decode("utf-8"))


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
                "result": {"protocolVersion": "2024-11-05", "capabilities": {"tools": {}}, "serverInfo": {"name": "brain-mcp", "version": "1.0.0"}},
            }
        elif method == "tools/list":
            resp = {"jsonrpc": "2.0", "id": req_id, "result": {"tools": TOOLS}}
        elif method == "tools/call":
            name = params.get("name", "")
            args = params.get("arguments") or {}
            try:
                if name == "brain_query":
                    out = _call_api("/retrieve", {"question": str(args.get("question", ""))}, "POST")
                elif name == "brain_remember":
                    out = _call_api("/remember", {"content": str(args.get("content", "")), "source": str(args.get("source", "agent"))}, "POST")
                elif name == "brain_ingest_file":
                    q = urllib.parse.urlencode({"path": str(args.get("path", ""))})
                    out = _call_api(f"/ingest/path?{q}", None, "POST")
                elif name == "brain_ingest_directory":
                    q = urllib.parse.urlencode({"directory": str(args.get("directory", ""))})
                    out = _call_api(f"/ingest/directory?{q}", None, "POST")
                elif name == "brain_list_books":
                    m = _call_api("/manifest", None, "GET")
                    files = list((m.get("files") or {}).keys())
                    out = {"count": len(files), "files": files[:100]}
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
