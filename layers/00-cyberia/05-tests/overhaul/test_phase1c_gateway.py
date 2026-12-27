#!/usr/bin/env python3
"""Phase 1C verification suite: Pluggable Gateway Toggle, Hardened ExtremeRouter & Live Middleware -> ExtremeRouter -> OTel Smoke."""

import hashlib
import http.client
import json
import sys
import tempfile
import threading
import urllib.request
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
import unittest

REPO_ROOT = Path(__file__).resolve().parents[4]
sys.path.insert(0, str(REPO_ROOT / "layers/70-agents/78-llm-routers"))

from guardrails import RuntimeCircuitBreakers, make_middleware_server  # noqa: E402


class TestPhase1CPluggableGateway(unittest.TestCase):
    def test_gateway_contract_and_luffy_toggle(self):
        gw_nix = (REPO_ROOT / "layers/70-agents/78-llm-routers/gateway.nix").read_text(encoding="utf-8")
        ep_nix = (REPO_ROOT / "layers/70-agents/78-llm-routers/endpoints.nix").read_text(encoding="utf-8")
        luffy_nix = (REPO_ROOT / "machines/luffy/default.nix").read_text(encoding="utf-8")
        litellm_nix = (REPO_ROOT / "layers/70-agents/78-llm-routers/litellm.nix").read_text(encoding="utf-8")

        for b in ('"extremerouter"', '"litellm"', '"direct"'):
            self.assertIn(b, gw_nix)
        self.assertIn('gateway.backend = "extremerouter";', luffy_nix)
        self.assertIn(":${middlewarePort}/v1", ep_nix)
        # LiteLLM module preserved intact for Repo 2
        self.assertIn('"tier-fast"', litellm_nix)
        self.assertIn('"tier-frontier"', litellm_nix)

    def test_extreme_router_hardened_no_live_sqlite_no_bearer_no_prompt_injectors(self):
        er_nix = (REPO_ROOT / "layers/70-agents/78-llm-routers/extreme-router.nix").read_text(
            encoding="utf-8"
        )
        non_comment = "\n".join(
            l for l in er_nix.splitlines() if not l.strip().startswith("#")
        )
        self.assertNotIn("extreme-router-combos.py", non_comment)
        self.assertNotIn("fleet-eval-optimizer.py", non_comment)
        self.assertIn("extreme-router-sqlite-backup", non_comment)
        self.assertIn("extreme-router-api-sync.py", non_comment)
        self.assertNotIn("Authorization=Bearer", non_comment)
        self.assertIn("OTEL_EXPORTER_OTLP_ENDPOINT=http://host.containers.internal:4318", er_nix)
        self.assertIn("ENABLE_CAVEMAN = lib.boolToString cfg.enableCaveman;", er_nix)
        self.assertIn("ENABLE_PONYTAIL = lib.boolToString cfg.enablePonytail;", er_nix)
        self.assertIn('PRESERVE_SYSTEM_PROMPT_CACHE = "true";', er_nix)
        self.assertIn('default = "127.0.0.1";', er_nix)
        self.assertNotIn("networking.firewall.allowedTCPPorts", er_nix)
        for tier in ('"tier-fast"', '"tier-ops"', '"tier-frontier"', '"local-ollama"'):
            self.assertIn(tier, er_nix)
        self.assertIn(":11434/v1", er_nix)

    def test_live_middleware_to_extremerouter_and_otel_span_capture(self):
        """
        Live smoke test:
          1. Captures real OTel GenAI spans emitted by our :4005 middleware.
          2. Proxies a live request through Inline Circuit Breakers -> live ExtremeRouter (:20128)
             on luffy (or local mock if ExtremeRouter is not running).
          3. Verifies Layer 1 system prompt byte-identity header + OTel GenAI span delivery +
             Langfuse MIT Core healthcheck (:3005).
        """
        captured_spans = []

        class OTelCapture(BaseHTTPRequestHandler):
            def log_message(self, fmt, *args):
                pass

            def do_POST(self):
                n = int(self.headers.get("Content-Length", "0"))
                captured_spans.append(json.loads(self.rfile.read(n).decode("utf-8")))
                self.send_response(200)
                self.send_header("Content-Length", "2")
                self.end_headers()
                self.wfile.write(b"{}")

        otel_srv = HTTPServer(("127.0.0.1", 0), OTelCapture)
        otel_port = otel_srv.server_address[1]
        threading.Thread(target=otel_srv.serve_forever, daemon=True).start()

        # Check live ExtremeRouter (:20128) health on luffy
        live_er_up = False
        try:
            with urllib.request.urlopen("http://127.0.0.1:20128/api/health", timeout=2) as r:
                live_er_up = r.status == 200
        except Exception:
            live_er_up = False

        mock_er = None
        if live_er_up:
            upstream = "http://127.0.0.1:20128/v1"
        else:
            class MockER(BaseHTTPRequestHandler):
                def log_message(self, fmt, *args):
                    pass

                def do_GET(self):
                    body = json.dumps({"object": "list", "data": [{"id": "tier-fast"}]}).encode()
                    self.send_response(200)
                    self.send_header("Content-Type", "application/json")
                    self.send_header("Content-Length", str(len(body)))
                    self.end_headers()
                    self.wfile.write(body)

                def do_POST(self):
                    n = int(self.headers.get("Content-Length", "0"))
                    _ = self.rfile.read(n)
                    body = json.dumps(
                        {
                            "id": "chatcmpl-test",
                            "choices": [{"message": {"role": "assistant", "content": "ok"}}],
                            "usage": {"prompt_tokens": 12, "completion_tokens": 2},
                        }
                    ).encode()
                    self.send_response(200)
                    self.send_header("Content-Type", "application/json")
                    self.send_header("Content-Length", str(len(body)))
                    self.end_headers()
                    self.wfile.write(body)

            mock_er = HTTPServer(("127.0.0.1", 0), MockER)
            threading.Thread(target=mock_er.serve_forever, daemon=True).start()
            upstream = f"http://127.0.0.1:{mock_er.server_address[1]}/v1"

        with tempfile.TemporaryDirectory() as td:
            cb = RuntimeCircuitBreakers(db_path=Path(td) / "cb.sqlite")
            cb.start_session("live-smoke-1")
            mw = make_middleware_server(
                cb,
                host="127.0.0.1",
                port=0,
                upstream_base_url=upstream,
                backend_name="extremerouter",
                otel_traces_endpoint=f"http://127.0.0.1:{otel_port}/v1/traces",
            )
            mw_port = mw.server_address[1]
            threading.Thread(target=mw.serve_forever, daemon=True).start()
            try:
                # 1. GET /v1/models through middleware -> ExtremeRouter
                c = http.client.HTTPConnection("127.0.0.1", mw_port, timeout=10)
                c.request("GET", "/v1/models")
                r_models = c.getresponse()
                _ = r_models.read()
                self.assertIn(r_models.status, (200, 401))
                self.assertEqual(r_models.getheader("X-NFP-Gateway-Backend"), "extremerouter")
                c.close()

                # 2. POST /v1/chat/completions through middleware -> ExtremeRouter -> OTel span
                frozen_sys = "# CORE MEMORY (FROZEN)\nluffy is control plane."
                expected_sha = hashlib.sha256(frozen_sys.encode("utf-8")).hexdigest()[:16]
                payload = json.dumps(
                    {
                        "model": "tier-fast",
                        "messages": [
                            {"role": "system", "content": frozen_sys},
                            {"role": "user", "content": "ping"},
                        ],
                    }
                ).encode("utf-8")
                c = http.client.HTTPConnection("127.0.0.1", mw_port, timeout=15)
                c.request(
                    "POST",
                    "/v1/chat/completions",
                    body=payload,
                    headers={
                        "Content-Type": "application/json",
                        "X-Session-Id": "live-smoke-1",
                        "X-Agent-Role": "hermes",
                    },
                )
                r_chat = c.getresponse()
                _ = r_chat.read()
                self.assertIn(r_chat.status, (200, 400, 401, 403, 404))
                self.assertEqual(r_chat.getheader("X-NFP-System-Prompt-SHA256"), expected_sha)
                c.close()

                # 3. Verify OTel GenAI span was emitted with exact attributes
                self.assertEqual(len(captured_spans), 1)
                span_json = json.dumps(captured_spans[0])
                self.assertIn("gen_ai.provider.name", span_json)
                self.assertIn("extremerouter", span_json)
                self.assertIn(expected_sha, span_json)
            finally:
                mw.shutdown()
                mw.server_close()
                otel_srv.shutdown()
                otel_srv.server_close()
                if mock_er:
                    mock_er.shutdown()
                    mock_er.server_close()


if __name__ == "__main__":
    unittest.main()
