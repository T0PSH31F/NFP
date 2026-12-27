#!/usr/bin/env python3
"""
Phase 2 Verification: Hermes Agent v1.1.1+ declarative/mutable split,
strict guardrails, exclusive Phase 1 backbone wiring, and decoupled AsyncVoice.
"""

from __future__ import annotations

import json
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[4]


class TestHermesConfigGuardrails(unittest.TestCase):
    def test_hermes_declarative_split_and_no_migrate_clash(self) -> None:
        nix = (REPO_ROOT / "layers/70-agents/71-harness/hermes/hermes.nix").read_text(encoding="utf-8")

        # Override clash removed
        self.assertNotIn("system.activationScripts.hermes-migrate", nix)
        self.assertNotIn('model["default"] = "Free"', nix)
        self.assertNotIn('model["provider"] = "extreme-router"', nix)

        # Strict declarative /etc/hermes/config.yaml vs mutable /persist/var/lib/hermes
        self.assertIn('stateDir = "/persist/var/lib/hermes";', nix)
        self.assertIn('etc."hermes/config.yaml"', nix)
        self.assertIn("/persist/var/lib/hermes/.hermes/memories", nix)

        # Exclusive Phase 1 backbone wiring (no dead :20127/:20129/Bearer Langfuse)
        self.assertIn("routerEndpoints.llmGateway", nix)
        self.assertNotIn("127.0.0.1:20127/v1", nix)
        self.assertNotIn("Authorization=Bearer", nix)
        self.assertIn("OTEL_EXPORTER_OTLP_ENDPOINT=http://127.0.0.1:4318", nix)
        self.assertIn("gbrain-mcp.py", nix)
        self.assertIn("pi-durable-mcp.py", nix)
        self.assertIn("honcho_remote_mcp.py", nix)
        self.assertIn("provider: honcho", nix)
        self.assertIn("world_vault: gbrain", nix)
        self.assertIn("disabled_skills:", nix)
        self.assertNotIn("pi-a2a-mcp.py", nix)
        self.assertNotIn("brain_remote_mcp.py", nix)

        # Required Hermes v1.1.1+ guardrails
        for required in (
            'model: "tier-fast"',
            "max_steps: 20",
            "max_spawn_depth: 1",
            "max_concurrent_children: 3",
            "child_timeout_seconds: 600",
            "subagent_auto_approve: false",
            "on_failure: surface",
            "allowed_mcp_servers:",
            "write_approval: true",
            "read_only_observer: true",
        ):
            self.assertIn(required, nix, f"Missing Hermes guardrail: {required}")

        # Dashboard closed off global firewall
        self.assertNotIn("networking.firewall.allowedTCPPorts = [ 9119 ];", nix)
        self.assertIn("networking.firewall.interfaces.tailscale0.allowedTCPPorts = [ 9119 ];", nix)

    def test_async_voice_decoupled_behind_tailscale0(self) -> None:
        voice_nix = (REPO_ROOT / "layers/70-agents/71-harness/hermes/hermes-live-voice.nix").read_text(encoding="utf-8")
        voice_py = (REPO_ROOT / "layers/70-agents/72-voice/hermes-voice-daemon.py").read_text(encoding="utf-8")

        self.assertIn('default = "0.0.0.0";', voice_nix)
        self.assertIn("HERMES_LIVE_HOST=${cfg.host}", voice_nix)
        self.assertIn("STARVOX_MODELS_DIR=${cfg.modelsDir}", voice_nix)
        self.assertIn("networking.firewall.interfaces.tailscale0.allowedTCPPorts = [ cfg.port ];", voice_nix)
        self.assertNotIn("networking.firewall.allowedTCPPorts = [ cfg.port ];", voice_nix)
        self.assertNotIn("nfp-jev-classifier.service", voice_nix)
        self.assertIn("routerEndpoints.guardrails", voice_nix)
        self.assertIn('os.environ.get("HERMES_LIVE_HOST", "0.0.0.0")', voice_py)

    def test_hermes_flake_lock_present(self) -> None:
        lock = json.loads((REPO_ROOT / "flake.lock").read_text(encoding="utf-8"))
        locked = lock["nodes"]["hermes-agent"]["locked"]
        self.assertEqual(locked["owner"], "NousResearch")
        self.assertEqual(locked["repo"], "hermes-agent")
        self.assertEqual(len(locked["rev"]), 40)


if __name__ == "__main__":
    unittest.main()
