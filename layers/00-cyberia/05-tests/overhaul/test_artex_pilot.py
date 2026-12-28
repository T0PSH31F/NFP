#!/usr/bin/env python3
"""
Stage 3/4 Verification: ARTEX >= v0.7.1 hardening, top-level-only Hermes v0.7.2 stdio MCP
bridge (artex-mcp.py) + artex-pilot skill, Mautrix bridgev2 pickle_key vars, and Homepage Dashboard
cards for EVA Command Center & overhaul UIs.
"""

from __future__ import annotations

import http.server
import importlib.util
import json
import re
import threading
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[4]


def _load_artex_mcp():
    mod_path = REPO_ROOT / "layers/70-agents/75-mcp/artex-mcp.py"
    spec = importlib.util.spec_from_file_location("artex_mcp", mod_path)
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class TestArtexPilotAndHomepage(unittest.TestCase):
    def test_artex_hardened_version_network_and_guardrails_routing(self) -> None:
        nix = (REPO_ROOT / "layers/20-services/27-automation/artex.nix").read_text(encoding="utf-8")

        m = re.search(r"ghcr\.io/baarai/artex:(\d+)\.(\d+)\.(\d+)", nix)
        self.assertIsNotNone(m, "ARTEX OCI image must be pinned to an explicit semver tag")
        ver = tuple(int(x) for x in m.groups())
        self.assertGreaterEqual(ver, (0, 7, 1), f"ARTEX must be >= 0.7.1, found {ver}")

        # LLM calls must traverse :4005/v1 inline circuit breakers (ending in /v1)
        self.assertIn("guardrailsPort = config.layers.layer-78.llm-routers.guardrails.port or 4005;", nix)
        self.assertIn("http://host.containers.internal:${toString guardrailsPort}/v1", nix)
        self.assertIn('"agent-guardrails.service"', nix)

        # Network isolation: recording proxy strictly 127.0.0.1; panel loopback + tailscale0 only
        self.assertIn('"127.0.0.1:${toString cfg.proxyPort}:8788"', nix)
        self.assertIn('"127.0.0.1:${toString cfg.port}:8787"', nix)
        self.assertIn("networking.firewall.interfaces.tailscale0.allowedTCPPorts", nix)
        self.assertNotIn("networking.firewall.allowedTCPPorts", nix)

    def test_artex_mcp_attached_top_level_hermes_only_not_subagents(self) -> None:
        catalog = (REPO_ROOT / "layers/70-agents/75-mcp/server-catalog.nix").read_text(encoding="utf-8")
        hermes = (REPO_ROOT / "layers/70-agents/71-harness/hermes/hermes.nix").read_text(encoding="utf-8")
        skill = REPO_ROOT / "layers/70-agents/79-skills/artex-pilot/SKILL.md"

        self.assertIn("artex = {", catalog)
        self.assertIn("artex-mcp.py", catalog)
        self.assertIn("ARTEX_URL", catalog)

        # Ensure artex is NOT in any childAllowlists
        child_block = catalog.split("childAllowlists =", 1)[1]
        self.assertNotIn('"artex"', child_block)

        # Top-level Hermes mcp_servers includes artex stdio bridge
        self.assertIn("artex:", hermes)
        self.assertIn("artex-mcp.py", hermes)
        self.assertIn('ARTEX_URL: "${artexBaseUrl}"', hermes)
        self.assertIn("skills/artex-pilot", hermes)

        # Subagents allowed_mcp_servers explicitly excludes artex
        subagents_block = hermes.split("allowed_mcp_servers:", 1)[1].split("memory:", 1)[0]
        self.assertNotIn("artex", subagents_block)

        # Skill exists and requires human approval gate
        self.assertTrue(skill.is_file(), "artex-pilot/SKILL.md missing")
        skill_text = skill.read_text(encoding="utf-8")
        self.assertIn("gate.nfp.nix", skill_text)
        self.assertIn("subagents", skill_text.lower())

    def test_artex_mcp_stdio_login_refresh_and_tools(self) -> None:
        mod = _load_artex_mcp()
        state = {"logins": 0, "tasks_calls": 0}

        class MockArtex(http.server.BaseHTTPRequestHandler):
            def log_message(self, format, *args):  # noqa: A002
                pass

            def do_GET(self):
                if self.path == "/api/health":
                    self.send_response(200)
                    self.end_headers()
                    self.wfile.write(b'{"ok":true}')
                    return
                if self.path == "/api/tasks":
                    state["tasks_calls"] += 1
                    auth = self.headers.get("Authorization", "")
                    if state["tasks_calls"] == 1 and auth == "Bearer stale-jwt":
                        self.send_response(401)
                        self.end_headers()
                        self.wfile.write(b'{"error":"expired"}')
                        return
                    if auth != "Bearer fresh-jwt":
                        self.send_response(401)
                        self.end_headers()
                        return
                    self.send_response(200)
                    self.end_headers()
                    self.wfile.write(json.dumps({"items": [{"id": "t-1"}]}).encode())
                    return
                self.send_response(404)
                self.end_headers()

            def do_POST(self):
                if self.path == "/api/auth/login":
                    n = int(self.headers.get("Content-Length", "0"))
                    body = json.loads(self.rfile.read(n).decode())
                    if body.get("password") == "secret-pass":
                        state["logins"] += 1
                        self.send_response(200)
                        self.end_headers()
                        self.wfile.write(b'{"token":"fresh-jwt"}')
                        return
                    self.send_response(401)
                    self.end_headers()
                    return
                self.send_response(404)
                self.end_headers()

        srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), MockArtex)
        port = srv.server_address[1]
        t = threading.Thread(target=srv.serve_forever, daemon=True)
        t.start()
        try:
            client = mod.ArtexClient(
                base_url=f"http://127.0.0.1:{port}",
                token="stale-jwt",
                password="secret-pass",
            )
            listed = mod.handle_rpc(client, {"jsonrpc": "2.0", "id": 1, "method": "tools/list"})
            names = {tool["name"] for tool in listed["result"]["tools"]}
            self.assertEqual(len(names), 10)
            self.assertIn("artex_list_tasks", names)
            self.assertIn("artex_list_findings", names)

            # Stale token triggers automatic 401 -> /api/auth/login refresh -> 200 retry
            res = mod.handle_rpc(
                client,
                {
                    "jsonrpc": "2.0",
                    "id": 2,
                    "method": "tools/call",
                    "params": {"name": "artex_list_tasks", "arguments": {}},
                },
            )
            self.assertFalse(res["result"].get("isError", False))
            self.assertIn("t-1", res["result"]["content"][0]["text"])
            self.assertEqual(state["logins"], 1)
        finally:
            srv.shutdown()
            srv.server_close()

    def test_mautrix_pickle_keys_declared_via_clan_vars(self) -> None:
        nix = (REPO_ROOT / "layers/20-services/24-communication/mautrix.nix").read_text(encoding="utf-8")
        self.assertIn("clan.core.vars.generators.mautrix-pickle-keys", nix)
        self.assertIn('pickle_key = "$MAUTRIX_WHATSAPP_PICKLE_KEY";', nix)
        self.assertIn('pickle_key = "$MAUTRIX_SIGNAL_PICKLE_KEY";', nix)

    def test_homepage_dashboard_cards_include_eva_command_center_and_overhaul_stack(self) -> None:
        oversight = (REPO_ROOT / "layers/70-agents/77-dash-desk-ui/agent-oversight.nix").read_text(encoding="utf-8")
        pi_ts = (REPO_ROOT / "layers/70-agents/71-harness/pi-durable-ts.nix").read_text(encoding="utf-8")
        guardrails = (REPO_ROOT / "layers/70-agents/78-llm-routers/guardrails.nix").read_text(encoding="utf-8")
        voice = (REPO_ROOT / "layers/70-agents/71-harness/hermes/hermes-live-voice.nix").read_text(encoding="utf-8")
        honcho = (REPO_ROOT / "layers/70-agents/73-memory/honcho.nix").read_text(encoding="utf-8")
        hermes = (REPO_ROOT / "layers/70-agents/71-harness/hermes/hermes.nix").read_text(encoding="utf-8")

        self.assertIn('title = "Unified Command Center (EVA)";', oversight)
        self.assertIn('dashboardUrl = "https://gate.${tailnetDomain}";', oversight)
        self.assertIn("order = 1;", oversight)

        self.assertIn("nfp.services.pi-durable =", pi_ts)
        self.assertIn('title = "Pi Durable Kernel";', pi_ts)
        self.assertIn("nfp.services.agent-guardrails =", guardrails)
        self.assertIn("nfp.services.hermes-live-voice =", voice)
        self.assertIn("nfp.services.honcho =", honcho)

        # Retired :9119 dashboard card only enabled if hermes-dashboard itself is enabled
        self.assertIn("enable = config.layers.layer-76.hermes-dashboard.enable;", hermes)


if __name__ == "__main__":
    unittest.main()
