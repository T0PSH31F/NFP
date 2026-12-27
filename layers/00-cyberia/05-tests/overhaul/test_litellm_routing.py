#!/usr/bin/env python3
"""Phase 1B verification suite: Pure MIT LiteLLM OSS 70/20/10 routing & 23-key parity."""

from pathlib import Path
import unittest

REPO_ROOT = Path(__file__).resolve().parents[4]


class TestLiteLLMRouting(unittest.TestCase):
    def setUp(self):
        self.litellm_nix = (
            REPO_ROOT / "layers/70-agents/78-llm-routers/litellm.nix"
        ).read_text(encoding="utf-8")
        self.secrets_nix = (
            REPO_ROOT / "layers/70-agents/78-llm-routers/router-secrets.nix"
        ).read_text(encoding="utf-8")
        self.endpoints_nix = (
            REPO_ROOT / "layers/70-agents/78-llm-routers/endpoints.nix"
        ).read_text(encoding="utf-8")

    def test_70_20_10_tiers_and_fallbacks_defined(self):
        for tier in ('"tier-fast"', '"tier-ops"', '"tier-frontier"', '"local-ollama"', '"embeddings"'):
            self.assertIn(tier, self.litellm_nix, f"Missing routing tier {tier}")
        self.assertIn('routing_strategy = "simple-shuffle";', self.litellm_nix)
        self.assertIn("cooldown_time = 60;", self.litellm_nix)
        self.assertIn("cache_control_injection_points", self.litellm_nix)
        self.assertIn("fallbacks =", self.litellm_nix)

    def test_pure_mit_oss_no_enterprise_sso_or_ee_license(self):
        self.assertNotIn("LITELLM_LICENSE", self.litellm_nix)
        self.assertNotIn("SSO_CLIENT_ID", self.litellm_nix)
        self.assertIn('callbacks = [ "otel" ];', self.litellm_nix)
        self.assertIn("networking.firewall.interfaces.tailscale0.allowedTCPPorts", self.litellm_nix)
        self.assertNotIn("networking.firewall.allowedTCPPorts", self.litellm_nix)

    def test_verified_sops_key_rotation_parity(self):
        expected_env_vars = [
            "ANTHROPIC_API_KEY",
            "GEMINI_API_KEY",
            "GEMINI_API_KEY_LL",
            "OPENROUTER_API_KEY",
            "OPENROUTER_API_KEY_2",
            "OPENROUTER_API_KEY_3",
            "GROQ_API_KEY",
            "GROQ_API_KEY_LL",
            "CEREBRAS_API_KEY",
            "MISTRAL_API_KEY",
            "MISTRAL_API_KEY_2",
            "CHUTES_API_KEY_WE77",
            "CHUTES_API_KEY_LL",
            "GITHUB_MODELS_API",
            "NVIDIA_API_KEY",
            "NVIDIA_API_KEY_LL",
            "CLOUDFLARE_API_KEY",
            "COHERE_API_KEY",
            "COHERE_API_KEY_2",
            "QWENCLOUD_API_KEY",
            "XIAOMI_MIMO_API_KEY_WRIGHT",
            "XIAOMI_MIMO_API_KEY_JASMINE",
            "NOUS_API_KEY",
        ]
        for key in expected_env_vars:
            self.assertIn(key, self.secrets_nix, f"Missing {key} in router-secrets.nix")
            self.assertIn(f"os.environ/{key}", self.litellm_nix, f"Missing {key} in litellm.nix model_list")
        # Ensure broken Bearer OTel header is eliminated
        self.assertNotIn("Authorization=Bearer", self.secrets_nix)

    def test_endpoints_expose_canonical_llm_gateway(self):
        self.assertIn("llmGateway = lib.mkOption", self.endpoints_nix)
        self.assertIn("guardrails = lib.mkOption", self.endpoints_nix)


if __name__ == "__main__":
    unittest.main()
