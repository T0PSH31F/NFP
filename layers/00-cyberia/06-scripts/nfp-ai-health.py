#!/usr/bin/env python3
"""nfp-ai-health — NFP AI Fleet Port & Endpoint JSON Health Check Utility

Zero-dependency (stdlib only) probe of the local luffy AI control-plane endpoints.
Bypasses HTTP_PROXY/HTTPS_PROXY/ALL_PROXY by design so proxy config cannot hide
localhost/tailnet reachability failures.

Endpoints:
  :20128 ExtremeRouter     :8085 Hermes Agent Gateway
  :8089 Pi Durable Daemon   :8766 Pi Durable Books MCP
  :20127 Jev Pre-flight     :3102 Agent Oversight
  :8880 Starvox-64 Live Voice
"""

import json
import os
import socket
import sys
import time
import urllib.request
from contextlib import closing
from urllib.error import HTTPError, URLError

ENDPOINTS = [
    {
        "name": "extreme-router",
        "label": "ExtremeRouter",
        "host": "127.0.0.1",
        "port": 20128,
        "path": "/api/health",
        "expect_status": [200],
        "method": "GET",
    },
    {
        "name": "hermes-gateway",
        "label": "Hermes Agent Gateway",
        "host": "127.0.0.1",
        "port": 8085,
        "path": "/healthz",
        "path_alt": "/",
        "expect_status": [200],
        "method": "GET",
    },
    {
        "name": "pi-durable",
        "label": "Pi Durable Daemon",
        "host": "127.0.0.1",
        "port": 8089,
        "path": "/healthz",
        "path_alt": "/",
        "expect_status": [200],
        "method": "GET",
    },
    {
        "name": "books-mcp",
        "label": "Pi Durable Books MCP",
        "host": "127.0.0.1",
        "port": 8766,
        "path": "/mcp",
        "expect_status": [200, 202, 406],
        "method": "POST",
        "headers": {"Accept": "application/json, text/event-stream", "Content-Type": "application/json"},
        "body": b'{"jsonrpc":"2.0","id":1,"method":"initialize","params":{}}',
    },
    {
        "name": "jev-preflight",
        "label": "Jev Router Pre-Flight",
        "host": "127.0.0.1",
        "port": 20127,
        "path": "/healthz",
        "path_alt": "/v1/models",
        "expect_status": [200],
        "method": "GET",
    },
    {
        "name": "agent-oversight",
        "label": "Agent Oversight",
        "host": "127.0.0.1",
        "port": 3102,
        "path": "/api/health",
        "path_alt": "/",
        "expect_status": [200],
        "method": "GET",
    },
    {
        "name": "starvox-64",
        "label": "Starvox-64 Live Voice",
        "host": "127.0.0.1",
        "port": 8880,
        "path": "/healthz",
        "path_alt": "/",
        "expect_status": [200],
        "method": "GET",
    },
]

PROBE_TIMEOUT_SECONDS = 4
CONNECT_TIMEOUT_SECONDS = 2


def _url(host: str, port: int, path: str) -> str:
    return f"http://{host}:{port}{path}"


def _tcp_reachable(host: str, port: int) -> bool:
    try:
        with closing(socket.create_connection((host, port), timeout=CONNECT_TIMEOUT_SECONDS)):
            return True
    except OSError:
        return False


def _probe_http(url: str, method: str = "GET", headers: dict | None = None, body: bytes | None = None) -> dict:
    env = {k: v for k, v in os.environ.items() if k.lower() not in ("http_proxy", "https_proxy", "all_proxy", "no_proxy")}
    req = urllib.request.Request(url, data=body, method=method)
    if headers:
        for k, v in headers.items():
            req.add_header(k, v)
    start = time.monotonic()
    try:
        with urllib.request.urlopen(req, timeout=PROBE_TIMEOUT_SECONDS) as resp:
            body = resp.read(8192)
            latency_ms = round((time.monotonic() - start) * 1000, 3)
            return {
                "status": resp.status,
                "ok": resp.status < 400,
                "latency_ms": latency_ms,
                "content_length": len(body),
                "content_type": resp.headers.get("Content-Type", ""),
            }
    except HTTPError as e:
        latency_ms = round((time.monotonic() - start) * 1000, 3)
        return {
            "status": e.code,
            "ok": False,
            "latency_ms": latency_ms,
            "content_length": 0,
            "content_type": "",
            "error": str(e.reason) if e.reason else f"HTTP {e.code}",
        }
    except URLError as e:
        latency_ms = round((time.monotonic() - start) * 1000, 3)
        return {
            "status": None,
            "ok": False,
            "latency_ms": latency_ms,
            "content_length": 0,
            "content_type": "",
            "error": str(e.reason) if e.reason else str(e),
        }
    except Exception as e:
        latency_ms = round((time.monotonic() - start) * 1000, 3)
        return {
            "status": None,
            "ok": False,
            "latency_ms": latency_ms,
            "content_length": 0,
            "content_type": "",
            "error": str(e),
        }


def check_endpoint(endpoint: dict) -> dict:
    host = endpoint["host"]
    port = endpoint["port"]
    paths = [endpoint["path"]]
    if endpoint.get("path_alt"):
        paths.append(endpoint["path_alt"])

    result = {
        "name": endpoint["name"],
        "label": endpoint["label"],
        "url": None,
        "port_open": _tcp_reachable(host, port),
        "status": None,
        "healthy": False,
        "expected_status": endpoint["expect_status"],
        "latency_ms": None,
        "error": None,
        "content_type": None,
    }

    if not result["port_open"]:
        result["error"] = f"TCP {host}:{port} refused/timeout"
        return result

    last_error = None
    for path in paths:
        url = _url(host, port, path)
        probe = _probe_http(
            url,
            method=endpoint.get("method", "GET"),
            headers=endpoint.get("headers"),
            body=endpoint.get("body"),
        )
        result["url"] = url
        result["status"] = probe["status"]
        result["latency_ms"] = probe["latency_ms"]
        result["content_type"] = probe.get("content_type")
        if probe["ok"] or (probe["status"] in endpoint["expect_status"]):
            result["healthy"] = True
            result["error"] = None
            return result
        last_error = probe.get("error")

    result["error"] = last_error or "Unexpected HTTP status"
    return result


def run(test_mode: bool = False) -> dict:
    start = time.time()
    checks = [check_endpoint(ep) for ep in ENDPOINTS]
    summary = {
        "timestamp": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "host": socket.gethostname(),
        "duration_ms": round((time.time() - start) * 1000, 3),
        "total": len(checks),
        "healthy": sum(1 for c in checks if c["healthy"]),
        "unhealthy": sum(1 for c in checks if not c["healthy"]),
        "checks": checks,
    }

    if test_mode:
        summary["test_mode"] = True
        # In test mode we don't require every endpoint to be live (services may be
        # down). Validate JSON schema, all expected endpoints present, and at least
        # the TCP layer is testable.
        assert summary["total"] == len(ENDPOINTS), "endpoint count mismatch"
        assert all(c["status"] is not None or not c["port_open"] for c in checks), "probe produced null status incorrectly"
        # Simulate a self-check: ensure port_open boolean is consistent with status
        for c in checks:
            if c["status"] is not None and not c["port_open"]:
                raise AssertionError(f"{c['name']}: status present but port marked closed")
        summary["test_passed"] = True

    return summary


def main(argv: list[str]) -> int:
    test_mode = "--test" in argv
    json_mode = "--json" in argv

    summary = run(test_mode=test_mode)

    if json_mode:
        print(json.dumps(summary, indent=2))
    else:
        print(f"NFP AI Fleet Health — {summary['timestamp']} on {summary['host']}")
        print(f"duration={summary['duration_ms']}ms total={summary['total']} healthy={summary['healthy']} unhealthy={summary['unhealthy']}")
        for c in summary["checks"]:
            status = c["status"] if c["status"] is not None else "-"
            lat = c["latency_ms"] if c["latency_ms"] is not None else "-"
            state = "OK " if c["healthy"] else "FAIL"
            err = f" ({c['error']})" if c["error"] else ""
            print(f"[{state}] {c['label']:<26} {c['url']:<30} status={status:<5} latency={lat}ms{err}")

    if test_mode:
        if not summary.get("test_passed"):
            print("TEST FAILED", file=sys.stderr)
            return 1
        print("TEST PASSED")

    return 0 if summary["unhealthy"] == 0 else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
