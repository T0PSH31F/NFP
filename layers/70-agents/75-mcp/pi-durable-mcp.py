#!/usr/bin/env python3
"""
Pi Durable (MIT TS) MCP Submission Bridge (stdio JSON-RPC 2.0)
Replaces legacy Python pi-a2a-mcp.py.
Proxies stdio MCP tool calls directly to the @earendil-works/pi-durable HTTP MCP endpoint
(`POST http://127.0.0.1:8089/mcp` on luffy, or `http://luffy.nfp.nix:8089/mcp`).
"""

from __future__ import annotations

import json
import os
import sys
import urllib.error
import urllib.request
from typing import Any, Dict

PI_DURABLE_URL = os.environ.get("PI_DURABLE_URL", "http://127.0.0.1:8089").rstrip("/")


def forward_mcp(msg: Dict[str, Any]) -> Dict[str, Any]:
    req_id = msg.get("id")
    data = json.dumps(msg).encode("utf-8")
    req = urllib.request.Request(
        f"{PI_DURABLE_URL}/mcp",
        data=data,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=190) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        raw = exc.read().decode("utf-8", errors="replace")
        return {
            "jsonrpc": "2.0",
            "id": req_id,
            "error": {"code": -32000, "message": f"Pi Durable HTTP {exc.code}: {raw[:300]}"},
        }
    except Exception as exc:
        return {
            "jsonrpc": "2.0",
            "id": req_id,
            "error": {"code": -32001, "message": f"Pi Durable unreachable at {PI_DURABLE_URL}/mcp: {exc}"},
        }


def main() -> None:
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            msg = json.loads(line)
            if "id" in msg:
                sys.stdout.write(json.dumps(forward_mcp(msg)) + "\n")
                sys.stdout.flush()
        except Exception:
            continue


if __name__ == "__main__":
    main()
