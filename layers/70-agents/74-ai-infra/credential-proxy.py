#!/usr/bin/env python3
"""
NFP Host-Side Credential Injection Proxy & Default-Deny Egress Gate
===================================================================
Separates privileged host ("brain + credentials") from untrusted execution
sandboxes ("hands"). Sandboxes receive only placeholder tokens (__CRED_*__)
and zero raw API/SSH/cloud keys.

Security guarantees:
  1. Default-deny outbound egress: any destination host not in `allowed_hosts`
     is rejected with HTTP 403 EGRESS_DENIED.
  2. Scoped credential injection: placeholder `__CRED_<NAME>__` is replaced with
     its real secret ONLY when the target host is explicitly listed in that
     credential's `allowed_hosts`. Cross-host exfiltration attempts are rejected
     with HTTP 403 CREDENTIAL_SCOPE_VIOLATION and never leave the host.
  3. CONNECT tunneling enforces the exact same default-deny host allowlist.

Zero external dependencies (Python stdlib only).
"""

from __future__ import annotations

import dataclasses
import fnmatch
import http.client
import json
import os
import re
import select
import socket
import sys
import urllib.parse
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from socketserver import ThreadingMixIn
from typing import Any, Dict, List, Optional, Tuple

PLACEHOLDER_RE = re.compile(r"__CRED_[A-Z0-9_]+__")


@dataclasses.dataclass
class CredentialRule:
    placeholder: str
    allowed_hosts: List[str]
    secret_value: str


class CredentialPolicy:
    def __init__(
        self,
        allowed_hosts: List[str],
        credentials: Dict[str, CredentialRule],
        allow_loopback_upstream: bool = False,
    ):
        self.allowed_hosts = [h.strip().lower() for h in allowed_hosts if h.strip()]
        self.credentials = credentials
        self.allow_loopback_upstream = allow_loopback_upstream

    @classmethod
    def from_json_file(cls, path: Path) -> "CredentialPolicy":
        raw = json.loads(Path(path).read_text(encoding="utf-8"))
        allowed = raw.get("allowed_hosts", [])
        creds: Dict[str, CredentialRule] = {}
        for placeholder, spec in raw.get("credentials", {}).items():
            secret = ""
            if spec.get("secret_file") and os.path.isfile(spec["secret_file"]):
                secret = Path(spec["secret_file"]).read_text(encoding="utf-8").strip()
            elif spec.get("env_var"):
                secret = os.environ.get(spec["env_var"], "").strip()
            elif spec.get("secret_value"):
                secret = str(spec["secret_value"]).strip()
            creds[placeholder] = CredentialRule(
                placeholder=placeholder,
                allowed_hosts=[h.lower() for h in spec.get("allowed_hosts", [])],
                secret_value=secret,
            )
        return cls(
            allowed_hosts=allowed,
            credentials=creds,
            allow_loopback_upstream=bool(raw.get("allow_loopback_upstream", False)),
        )

    @staticmethod
    def _host_matches(host: str, patterns: List[str]) -> bool:
        h = host.strip().lower()
        for pat in patterns:
            if h == pat or fnmatch.fnmatch(h, pat):
                return True
        return False

    def is_host_allowed(self, host: str) -> bool:
        return self._host_matches(host, self.allowed_hosts)

    def inject_into_text(self, target_host: str, text: str) -> Tuple[Optional[str], Optional[str]]:
        """
        Replace any __CRED_*__ placeholders if and only if target_host is allowed
        for each referenced credential. Returns (new_text, error_reason).
        """
        found = set(PLACEHOLDER_RE.findall(text))
        if not found:
            return text, None

        out = text
        for ph in found:
            rule = self.credentials.get(ph)
            if rule is None:
                return None, f"Unknown credential placeholder '{ph}'"
            if not self._host_matches(target_host, rule.allowed_hosts):
                return (
                    None,
                    f"CREDENTIAL_SCOPE_VIOLATION: '{ph}' is not authorized for host '{target_host}'",
                )
            if not rule.secret_value:
                return None, f"Credential '{ph}' has no provisioned secret value"
            out = out.replace(ph, rule.secret_value)
        return out, None


class _ThreadedProxyServer(ThreadingMixIn, HTTPServer):
    daemon_threads = True


def make_proxy_server(
    policy: CredentialPolicy, host: str = "127.0.0.1", port: int = 8115
) -> _ThreadedProxyServer:
    class ProxyHandler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def log_message(self, fmt: str, *args: Any) -> None:
            pass

        def _send_json(self, status: int, payload: Dict[str, Any]) -> None:
            raw = json.dumps(payload).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)

        def do_CONNECT(self) -> None:
            host_port = self.path
            if ":" in host_port:
                target_host, port_s = host_port.rsplit(":", 1)
                target_port = int(port_s)
            else:
                target_host, target_port = host_port, 443

            if not policy.is_host_allowed(target_host):
                self._send_json(
                    403,
                    {
                        "error": "EGRESS_DENIED",
                        "host": target_host,
                        "reason": "Destination host is not on default-deny egress allowlist",
                    },
                )
                return

            try:
                upstream = socket.create_connection((target_host, target_port), timeout=10)
            except OSError as exc:
                self._send_json(502, {"error": "UPSTREAM_CONNECT_FAILED", "details": str(exc)})
                return

            self.send_response(200, "Connection Established")
            self.end_headers()
            self._tunnel(self.connection, upstream)

        @staticmethod
        def _tunnel(client_sock: socket.socket, upstream_sock: socket.socket) -> None:
            sockets = [client_sock, upstream_sock]
            try:
                while True:
                    readable, _, _ = select.select(sockets, [], [], 30.0)
                    if not readable:
                        break
                    for sock in readable:
                        data = sock.recv(8192)
                        if not data:
                            return
                        other = upstream_sock if sock is client_sock else client_sock
                        other.sendall(data)
            except OSError:
                pass
            finally:
                try:
                    upstream_sock.close()
                except OSError:
                    pass

        def _handle_http_forward(self, method: str) -> None:
            if self.path in ("/health", "/healthz") and method == "GET":
                self._send_json(
                    200,
                    {
                        "status": "ok",
                        "service": "agent-credential-proxy",
                        "allowed_hosts_count": len(policy.allowed_hosts),
                        "credentials_count": len(policy.credentials),
                    },
                )
                return

            parsed = urllib.parse.urlsplit(self.path)
            if parsed.scheme in ("http", "https") and parsed.hostname:
                scheme = parsed.scheme
                target_host = parsed.hostname
                target_port = parsed.port or (443 if scheme == "https" else 80)
                target_path = parsed.path or "/"
                if parsed.query:
                    target_path += f"?{parsed.query}"
            elif self.path.startswith("/proxy/"):
                # Reverse-proxy convenience: /proxy/<scheme>/<host[:port]>/<path>
                rest = self.path[len("/proxy/") :]
                parts = rest.split("/", 2)
                if len(parts) < 2:
                    self._send_json(400, {"error": "Malformed /proxy/<scheme>/<host>/<path>"})
                    return
                scheme = parts[0]
                host_part = parts[1]
                target_path = "/" + (parts[2] if len(parts) == 3 else "")
                if ":" in host_part:
                    target_host, port_s = host_part.rsplit(":", 1)
                    target_port = int(port_s)
                else:
                    target_host = host_part
                    target_port = 443 if scheme == "https" else 80
            else:
                self._send_json(404, {"error": "Not found"})
                return

            if not policy.is_host_allowed(target_host):
                self._send_json(
                    403,
                    {
                        "error": "EGRESS_DENIED",
                        "host": target_host,
                        "reason": "Destination host is not on default-deny egress allowlist",
                    },
                )
                return

            content_len = int(self.headers.get("Content-Length", "0"))
            raw_body = self.rfile.read(content_len) if content_len > 0 else b""

            # Inject credentials into headers with strict per-host scope verification
            forward_headers: Dict[str, str] = {}
            for k, v in self.headers.items():
                if k.lower() in ("host", "proxy-connection", "content-length", "connection"):
                    continue
                injected, err = policy.inject_into_text(target_host, v)
                if err:
                    self._send_json(403, {"error": "CREDENTIAL_SCOPE_VIOLATION", "reason": err})
                    return
                forward_headers[k] = injected or ""

            # Inject credentials into UTF-8 request body if text/JSON
            forward_body = raw_body
            if raw_body:
                try:
                    decoded = raw_body.decode("utf-8")
                    injected_body, err = policy.inject_into_text(target_host, decoded)
                    if err:
                        self._send_json(403, {"error": "CREDENTIAL_SCOPE_VIOLATION", "reason": err})
                        return
                    forward_body = (injected_body or "").encode("utf-8")
                except UnicodeDecodeError:
                    pass

            conn_cls = http.client.HTTPSConnection if scheme == "https" else http.client.HTTPConnection
            conn = conn_cls(target_host, target_port, timeout=15)
            try:
                conn.request(method, target_path, body=forward_body, headers=forward_headers)
                resp = conn.getresponse()
                resp_body = resp.read()
                self.send_response(resp.status, resp.reason)
                for hk, hv in resp.getheaders():
                    if hk.lower() in ("transfer-encoding", "connection", "content-length"):
                        continue
                    self.send_header(hk, hv)
                self.send_header("Content-Length", str(len(resp_body)))
                self.end_headers()
                self.wfile.write(resp_body)
            except Exception as exc:
                self._send_json(502, {"error": "UPSTREAM_REQUEST_FAILED", "details": str(exc)})
            finally:
                conn.close()

        def do_GET(self) -> None:
            self._handle_http_forward("GET")

        def do_POST(self) -> None:
            self._handle_http_forward("POST")

        def do_PUT(self) -> None:
            self._handle_http_forward("PUT")

        def do_DELETE(self) -> None:
            self._handle_http_forward("DELETE")

    return _ThreadedProxyServer((host, port), ProxyHandler)


def main() -> None:
    policy_path = Path(os.environ.get("CRED_PROXY_POLICY", "/etc/agent-cred-proxy/policy.json"))
    host = os.environ.get("CRED_PROXY_HOST", "127.0.0.1")
    port = int(os.environ.get("CRED_PROXY_PORT", "8115"))
    policy = CredentialPolicy.from_json_file(policy_path)
    srv = make_proxy_server(policy, host=host, port=port)
    sys.stderr.write(f"[agent-credential-proxy] Listening on {host}:{port}\n")
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        srv.server_close()


if __name__ == "__main__":
    main()
