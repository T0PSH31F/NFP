#!/usr/bin/env python3
"""Phase 1A verification suite: Day-1 security/firewall lockdown, secret hygiene, host split & :8766 decoupling."""

import hashlib
import hmac
import importlib.util
from pathlib import Path
import unittest

REPO_ROOT = Path(__file__).resolve().parents[2]


def _read(rel_path: str) -> str:
    return (REPO_ROOT / rel_path).read_text(encoding="utf-8")


class TestPhase1ASecurityLockdown(unittest.TestCase):
    def test_no_global_firewall_openings_on_hardened_services(self):
        hardened_modules = [
            "layers/70-agents/73-memory/honcho.nix",
            "layers/70-agents/78-llm-routers/omniroute.nix",
            "layers/70-agents/71-harness/hermes/workspace.nix",
            "layers/70-agents/79-skills/ai-packages.nix",
            "layers/20-services/22-ai/lead-triage-webhook.nix",
            "layers/20-services/26-monitoring/ntfy-sh.nix",
            "layers/70-agents/70-jev/jev-exporter.nix",
        ]
        for rel in hardened_modules:
            text = _read(rel)
            self.assertNotIn(
                "networking.firewall.allowedTCPPorts",
                text,
                f"Global firewall opening still present in {rel}",
            )

    def test_omniroute_no_persistent_plaintext_env_on_disk(self):
        text = _read("layers/70-agents/78-llm-routers/omniroute.nix")
        self.assertNotIn('cat "${toString cfg.environmentFile}" > "$ENV_FILE"', text)
        self.assertIn('rm -f "$DATA_DIR/.env"', text)

    def test_ntfy_disables_anonymous_read_write(self):
        text = _read("layers/20-services/26-monitoring/ntfy-sh.nix")
        self.assertNotIn('auth-default-access: "read-write"', text)
        self.assertIn('auth-default-access: "deny-all"', text)
        self.assertIn('listen-http: "127.0.0.1:${toString cfg.port}"', text)

    def test_jev_exporter_runs_unprivileged(self):
        text = _read("layers/70-agents/70-jev/jev-exporter.nix")
        self.assertNotIn('User = "root"', text)
        self.assertIn("DynamicUser = true;", text)

    def test_postgresql_no_loopback_trust_and_tuned_for_luffy(self):
        text = _read("layers/20-services/25-data/postgresql-vectordb.nix")
        for line in text.splitlines():
            stripped = line.strip()
            if stripped.startswith("#"):
                continue
            self.assertNotRegex(stripped, r"\btrust\b", f"Found trust auth rule: {stripped}")
        self.assertIn("max_connections = lib.mkDefault 250;", text)
        self.assertIn('shared_buffers = lib.mkDefault "4GB";', text)

    def test_host_role_split_sanji_and_luffy(self):
        sanji = _read("machines/sanji/default.nix")
        luffy = _read("machines/luffy/default.nix")
        ollama = _read("layers/70-agents/74-ai-infra/ollama.nix")
        self.assertIn("postgresql.enable = lib.mkForce false;", sanji)
        self.assertIn("services.magnitude-inference.enable = lib.mkForce false;", sanji)
        self.assertIn("pkgs.ollama-cuda", ollama)
        self.assertIn('host = "sanji";', ollama)
        self.assertIn("layers.layer-75.mcp.headroom.enable = false;", luffy)

    def test_agentaflow_books_mcp_renamed_preserving_port_8766(self):
        text = _read("layers/20-services/27-automation/agentaflow-gateway.nix")
        self.assertIn("systemd.services.agentaflow-books-mcp =", text)
        self.assertNotIn("systemd.services.pi-durable-runner =", text)
        self.assertIn("--port 8766", text)

    def test_lead_triage_webhook_auth_bearer_and_hmac(self):
        mod_path = REPO_ROOT / "layers/20-services/22-ai/lead-triage-webhook.py"
        spec = importlib.util.spec_from_file_location("lead_triage_webhook", mod_path)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)

        secret = "super-secret-webhook-token-123"
        body = b'{"company":"Acme","email":"cto@acme.com"}'
        valid_sig = "sha256=" + hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()

        self.assertFalse(mod.verify_webhook_auth({}, body, secret))
        self.assertFalse(mod.verify_webhook_auth({"Authorization": "Bearer wrong"}, body, secret))
        self.assertFalse(mod.verify_webhook_auth({"X-Webhook-Signature": "sha256=deadbeef"}, body, secret))
        self.assertTrue(mod.verify_webhook_auth({"Authorization": f"Bearer {secret}"}, body, secret))
        self.assertTrue(mod.verify_webhook_auth({"X-Webhook-Signature": valid_sig}, body, secret))
        # Fail closed when token missing
        self.assertFalse(mod.verify_webhook_auth({"Authorization": f"Bearer {secret}"}, body, ""))


if __name__ == "__main__":
    unittest.main()
