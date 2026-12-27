#!/usr/bin/env python3
"""
Stage 3 Verification: ARTEX >= v0.7.1 hardening, top-level-only Hermes native /mcp
pilot + artex-pilot skill, and Homepage Dashboard cards for EVA Command Center & overhaul UIs.
"""

from __future__ import annotations

import re
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[4]


class TestArtexPilotAndHomepage(unittest.TestCase):
    def test_artex_hardened_version_network_and_guardrails_routing(self) -> None:
        nix = (REPO_ROOT / "layers/20-services/27-automation/artex.nix").read_text(encoding="utf-8")

        m = re.search(r'ghcr\.io/baarai/artex:(\d+)\.(\d+)\.(\d+)', nix)
        self.assertIsNotNone(m, "ARTEX OCI image must be pinned to an explicit semver tag")
        ver = tuple(int(x) for x in m.groups())
        self.assertGreaterEqual(ver, (0, 7, 1), f"ARTEX must be >= 0.7.1, found {ver}")

        # LLM calls must traverse :4005/v1 inline circuit breakers (ending in /v1)
        self.assertIn('guardrailsPort = config.layers.layer-78.llm-routers.guardrails.port or 4005;', nix)
        self.assertIn('http://host.containers.internal:${toString guardrailsPort}/v1', nix)
        self.assertIn('"agent-guardrails.service"', nix)

        # Network isolation: recording proxy strictly 127.0.0.1; panel loopback + tailscale0 only
        self.assertIn('"127.0.0.1:${toString cfg.proxyPort}:8788"', nix)
        self.assertIn('"127.0.0.1:${toString cfg.port}:8787"', nix)
        self.assertIn('networking.firewall.interfaces.tailscale0.allowedTCPPorts', nix)
        self.assertNotIn("networking.firewall.allowedTCPPorts", nix)

    def test_artex_mcp_attached_top_level_hermes_only_not_subagents(self) -> None:
        catalog = (REPO_ROOT / "layers/70-agents/75-mcp/server-catalog.nix").read_text(encoding="utf-8")
        hermes = (REPO_ROOT / "layers/70-agents/71-harness/hermes/hermes.nix").read_text(encoding="utf-8")
        skill = REPO_ROOT / "layers/70-agents/79-skills/artex-pilot/SKILL.md"

        self.assertIn("artex = {", catalog)
        self.assertIn('transport = "streamable-http";', catalog)
        self.assertIn("/mcp", catalog)
        self.assertIn("${ARTEX_MCP_TOKEN}", catalog)

        # Ensure artex is NOT in any childAllowlists
        child_block = catalog.split("childAllowlists =", 1)[1]
        self.assertNotIn('"artex"', child_block)

        # Top-level Hermes mcp_servers includes artex
        self.assertIn("artex:", hermes)
        self.assertIn('url: "${artexMcpUrl}"', hermes)
        self.assertIn("skills/artex-pilot", hermes)

        # Subagents allowed_mcp_servers explicitly excludes artex
        subagents_block = hermes.split("allowed_mcp_servers:", 1)[1].split("memory:", 1)[0]
        self.assertNotIn("artex", subagents_block)

        # Skill exists and requires human approval gate
        self.assertTrue(skill.is_file(), "artex-pilot/SKILL.md missing")
        skill_text = skill.read_text(encoding="utf-8")
        self.assertIn("gate.nfp.nix", skill_text)
        self.assertIn("subagents", skill_text.lower())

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
