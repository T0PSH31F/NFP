#!/usr/bin/env python3
"""
NFP ARTEX (BaaRai/ARTEX >= v0.7.2) Stdio MCP Server
Exposes ARTEX's authenticated HTTP REST API over MCP JSON-RPC 2.0 stdio transport
matching upstream cmd/artex-mcp-server's exact 10 tools, with automatic JWT login
and transparent 401 token refresh.

Strictly attached to top-level Hermes ONLY (never child subagents).
"""

from __future__ import annotations

import json
import os
import sys
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any

PROTOCOL_VERSION = "2024-11-05"
SERVER_NAME = "artex-mcp-server"
SERVER_VERSION = "0.7.2-nfp"
MAX_HTTP_BODY_BYTES = 512 * 1024
DEFAULT_TIMEOUT = 30


class _NoRedirectHandler(urllib.request.HTTPRedirectHandler):
    """Refuse HTTP redirects so Bearer tokens can never leak to another origin."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


TOOLS: list[dict[str, Any]] = [
    {
        "name": "artex_health",
        "description": "Check ARTEX server health (/api/health).",
        "inputSchema": {"type": "object", "properties": {}, "additionalProperties": False},
    },
    {
        "name": "artex_list_tasks",
        "description": "List all ARTEX autonomous pentest tasks (/api/tasks).",
        "inputSchema": {"type": "object", "properties": {}, "additionalProperties": False},
    },
    {
        "name": "artex_get_task",
        "description": "Fetch full details and status for a single ARTEX task by task_id.",
        "inputSchema": {
            "type": "object",
            "properties": {"task_id": {"type": "string"}},
            "required": ["task_id"],
        },
    },
    {
        "name": "artex_create_task",
        "description": "Create a new ARTEX pentest task (REQUIRES prior human Memo approval via gate.nfp.nix).",
        "inputSchema": {
            "type": "object",
            "properties": {
                "target": {"type": "string"},
                "name": {"type": "string"},
                "scope": {"type": "array", "items": {"type": "string"}},
                "extra": {"type": "object"},
            },
            "required": ["target"],
        },
    },
    {
        "name": "artex_list_findings",
        "description": "List verified vulnerability findings (/api/exploration/findings), optionally filtered by task_id.",
        "inputSchema": {
            "type": "object",
            "properties": {"task_id": {"type": "string"}},
        },
    },
    {
        "name": "artex_get_task_coverage",
        "description": "Inspect exploration coverage metrics for an ARTEX task.",
        "inputSchema": {
            "type": "object",
            "properties": {"task_id": {"type": "string"}},
            "required": ["task_id"],
        },
    },
    {
        "name": "artex_get_task_frontier",
        "description": "Inspect the active exploration frontier for an ARTEX task.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "task_id": {"type": "string"},
                "limit": {"type": "integer"},
            },
            "required": ["task_id"],
        },
    },
    {
        "name": "artex_get_task_egress",
        "description": "Inspect the operator-owned egress allowlist and blocked requests for an ARTEX task.",
        "inputSchema": {
            "type": "object",
            "properties": {"task_id": {"type": "string"}},
            "required": ["task_id"],
        },
    },
    {
        "name": "artex_get_task_report",
        "description": "Fetch the traffic-backed vulnerability report for an ARTEX task.",
        "inputSchema": {
            "type": "object",
            "properties": {"task_id": {"type": "string"}},
            "required": ["task_id"],
        },
    },
    {
        "name": "artex_start_finding_retest",
        "description": "Trigger a targeted retest of a verified ARTEX finding (REQUIRES human approval).",
        "inputSchema": {
            "type": "object",
            "properties": {
                "finding_id": {"type": "string"},
                "notes": {"type": "string"},
            },
            "required": ["finding_id"],
        },
    },
]


class ArtexClient:
    def __init__(
        self,
        base_url: str,
        token: str = "",
        username: str = "admin",
        password: str = "",
        password_file: str = "",
        timeout: int = DEFAULT_TIMEOUT,
    ) -> None:
        raw = base_url.strip().rstrip("/")
        parsed = urllib.parse.urlparse(raw)
        if parsed.scheme not in ("http", "https") or not parsed.netloc:
            raise ValueError("ARTEX_URL must be an http:// or https:// URL with a host")
        if parsed.username or parsed.password:
            raise ValueError("ARTEX_URL must not embed credentials; pass ARTEX_TOKEN or ARTEX_PASSWORD")
        self.base_url = raw
        self.token = token.strip()
        self.username = username.strip() or "admin"
        self.password = password.strip()
        if not self.password and password_file and Path(password_file).is_file():
            self.password = Path(password_file).read_text(encoding="utf-8").strip()
        self.timeout = timeout
        self._opener = urllib.request.build_opener(_NoRedirectHandler())

    def _sanitize(self, text: str) -> str:
        for secret in (self.token, self.password):
            if secret:
                text = text.replace(secret, "[REDACTED]")
        return text

    def login(self) -> str:
        if not self.password:
            raise RuntimeError(
                "ARTEX credentials not configured: set ARTEX_TOKEN or ARTEX_PASSWORD in /run/secrets/artex-mcp-env"
            )
        payload = json.dumps({"username": self.username, "password": self.password}).encode("utf-8")
        req = urllib.request.Request(
            f"{self.base_url}/api/auth/login",
            data=payload,
            headers={"Accept": "application/json", "Content-Type": "application/json"},
            method="POST",
        )
        try:
            with self._opener.open(req, timeout=self.timeout) as resp:
                data = json.loads(resp.read(MAX_HTTP_BODY_BYTES).decode("utf-8"))
        except urllib.error.HTTPError as exc:
            body = exc.read(512).decode("utf-8", "replace").strip()
            raise RuntimeError(f"ARTEX login HTTP {exc.code}: {self._sanitize(body)}") from exc
        except Exception as exc:
            raise RuntimeError(f"ARTEX login failed: {self._sanitize(str(exc))}") from exc
        tok = str(data.get("token") or "").strip()
        if not tok:
            raise RuntimeError("ARTEX login response missing token field")
        self.token = tok
        return tok

    def request(
        self,
        method: str,
        path: str,
        body: dict[str, Any] | None = None,
        *,
        require_auth: bool = True,
    ) -> str:
        if require_auth and not self.token and self.password:
            self.login()

        def _once() -> tuple[int, bytes]:
            data = json.dumps(body).encode("utf-8") if body is not None else None
            headers = {"Accept": "application/json"}
            if data is not None:
                headers["Content-Type"] = "application/json"
            if self.token:
                headers["Authorization"] = f"Bearer {self.token}"
            req = urllib.request.Request(
                f"{self.base_url}{path}",
                data=data,
                headers=headers,
                method=method,
            )
            try:
                with self._opener.open(req, timeout=self.timeout) as resp:
                    return resp.status, resp.read(MAX_HTTP_BODY_BYTES + 1)
            except urllib.error.HTTPError as exc:
                return exc.code, exc.read(MAX_HTTP_BODY_BYTES + 1)

        try:
            status, raw = _once()
        except Exception as exc:
            raise RuntimeError(f"ARTEX request failed: {self._sanitize(str(exc))}") from exc

        if status == 401 and require_auth and self.password:
            self.login()
            try:
                status, raw = _once()
            except Exception as exc:
                raise RuntimeError(f"ARTEX retry failed: {self._sanitize(str(exc))}") from exc

        if 300 <= status < 400:
            raise RuntimeError(
                f"ARTEX server returned redirect HTTP {status} (redirects refused to protect credentials)"
            )
        truncated = len(raw) > MAX_HTTP_BODY_BYTES
        if truncated:
            raw = raw[:MAX_HTTP_BODY_BYTES]
        text = raw.decode("utf-8", "replace")
        if status < 200 or status >= 300:
            snippet = self._sanitize(text.strip())[:512]
            raise RuntimeError(f"ARTEX API HTTP {status}: {snippet}")
        if truncated:
            text += "\n[response truncated at 512 KiB]"
        return text

    def call_tool(self, name: str, arguments: dict[str, Any] | None) -> str:
        args = arguments or {}
        if name == "artex_health":
            return self.request("GET", "/api/health", require_auth=False)
        if name == "artex_list_tasks":
            return self.request("GET", "/api/tasks")
        if name == "artex_get_task":
            tid = urllib.parse.quote(str(args["task_id"]).strip(), safe="")
            return self.request("GET", f"/api/tasks/{tid}")
        if name == "artex_create_task":
            payload: dict[str, Any] = {"target": str(args["target"]).strip()}
            if args.get("name"):
                payload["name"] = str(args["name"])
            if args.get("scope"):
                payload["scope"] = list(args["scope"])
            if isinstance(args.get("extra"), dict):
                payload.update(args["extra"])
            return self.request("POST", "/api/tasks", payload)
        if name == "artex_list_findings":
            path = "/api/exploration/findings"
            if args.get("task_id"):
                q = urllib.parse.urlencode({"task_id": str(args["task_id"]).strip()})
                path = f"{path}?{q}"
            return self.request("GET", path)
        if name == "artex_get_task_coverage":
            tid = urllib.parse.quote(str(args["task_id"]).strip(), safe="")
            return self.request("GET", f"/api/tasks/{tid}/coverage")
        if name == "artex_get_task_frontier":
            tid = urllib.parse.quote(str(args["task_id"]).strip(), safe="")
            path = f"/api/tasks/{tid}/coverage/frontier"
            if args.get("limit"):
                path = f"{path}?limit={int(args['limit'])}"
            return self.request("GET", path)
        if name == "artex_get_task_egress":
            tid = urllib.parse.quote(str(args["task_id"]).strip(), safe="")
            return self.request("GET", f"/api/tasks/{tid}/egress")
        if name == "artex_get_task_report":
            tid = urllib.parse.quote(str(args["task_id"]).strip(), safe="")
            return self.request("GET", f"/api/report?task={tid}")
        if name == "artex_start_finding_retest":
            fid = urllib.parse.quote(str(args["finding_id"]).strip(), safe="")
            body = {"notes": str(args.get("notes") or "")} if args.get("notes") else {}
            return self.request("POST", f"/api/exploration/findings/{fid}/retests", body)
        raise ValueError(f"Unknown ARTEX MCP tool: {name}")


def handle_rpc(client: ArtexClient, req: dict[str, Any]) -> dict[str, Any] | None:
    req_id = req.get("id")
    method = str(req.get("method") or "")
    params = req.get("params") or {}

    def ok(result: Any) -> dict[str, Any]:
        return {"jsonrpc": "2.0", "id": req_id, "result": result}

    def err(code: int, message: str) -> dict[str, Any]:
        return {"jsonrpc": "2.0", "id": req_id, "error": {"code": code, "message": message}}

    if method == "initialize":
        return ok(
            {
                "protocolVersion": PROTOCOL_VERSION,
                "capabilities": {"tools": {}},
                "serverInfo": {"name": SERVER_NAME, "version": SERVER_VERSION},
            }
        )
    if method in ("notifications/initialized", "notifications/cancelled"):
        return None
    if method == "ping":
        return ok({})
    if method == "tools/list":
        return ok({"tools": TOOLS})
    if method == "tools/call":
        name = str(params.get("name") or "").strip()
        if not name:
            return err(-32602, "invalid tools/call params")
        try:
            text = client.call_tool(name, params.get("arguments"))
            return ok({"content": [{"type": "text", "text": text}]})
        except Exception as exc:
            return ok({"content": [{"type": "text", "text": str(exc)}], "isError": True})
    return err(-32601, f"method not found: {method}")


def main() -> int:
    client = ArtexClient(
        base_url=os.environ.get("ARTEX_URL", "http://127.0.0.1:8790"),
        token=os.environ.get("ARTEX_TOKEN", os.environ.get("ARTEX_MCP_TOKEN", "")),
        username=os.environ.get("ARTEX_USERNAME", "admin"),
        password=os.environ.get("ARTEX_PASSWORD", ""),
        password_file=os.environ.get("ARTEX_PASSWORD_FILE", ""),
    )
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            req = json.loads(line)
        except json.JSONDecodeError:
            sys.stdout.write(
                json.dumps({"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": "parse error"}}) + "\n"
            )
            sys.stdout.flush()
            continue
        resp = handle_rpc(client, req)
        if resp is not None:
            sys.stdout.write(json.dumps(resp) + "\n")
            sys.stdout.flush()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
