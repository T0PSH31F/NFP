#!/usr/bin/env python3
"""Phase 1B verification suite: Host-Side Credential Injection Proxy & Sandbox Isolation."""

import http.client
import json
import sys
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
import unittest

REPO_ROOT = Path(__file__).resolve().parents[4]
sys.path.insert(0, str(REPO_ROOT / "layers/70-agents/74-ai-infra"))

import importlib.util  # noqa: E402

_spec = importlib.util.spec_from_file_location(
    "credential_proxy", REPO_ROOT / "layers/70-agents/74-ai-infra/credential-proxy.py"
)
cred_mod = importlib.util.module_from_spec(_spec)
sys.modules["credential_proxy"] = cred_mod
_spec.loader.exec_module(cred_mod)


class _EchoHandler(BaseHTTPRequestHandler):
    def log_message(self, fmt, *args):
        pass

    def do_POST(self):
        length = int(self.headers.get("Content-Length", "0"))
        body = self.rfile.read(length).decode("utf-8") if length else ""
        resp = json.dumps(
            {
                "path": self.path,
                "auth": self.headers.get("Authorization", ""),
                "body": body,
            }
        ).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(resp)))
        self.end_headers()
        self.wfile.write(resp)


class TestCredentialProxyAndSandbox(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.echo = HTTPServer(("127.0.0.1", 0), _EchoHandler)
        cls.echo_port = cls.echo.server_address[1]
        cls.echo_thread = threading.Thread(target=cls.echo.serve_forever, daemon=True)
        cls.echo_thread.start()

        policy = cred_mod.CredentialPolicy(
            allowed_hosts=["127.0.0.1", "localhost"],
            credentials={
                "__CRED_GITHUB__": cred_mod.CredentialRule(
                    placeholder="__CRED_GITHUB__",
                    allowed_hosts=["127.0.0.1"],
                    secret_value="ghp_REAL_SECRET_TOKEN_XYZ",
                ),
                "__CRED_LLM__": cred_mod.CredentialRule(
                    placeholder="__CRED_LLM__",
                    allowed_hosts=["localhost"],
                    secret_value="sk-REAL-LLM-KEY-999",
                ),
            },
        )
        cls.proxy = cred_mod.make_proxy_server(policy, host="127.0.0.1", port=0)
        cls.proxy_port = cls.proxy.server_address[1]
        cls.proxy_thread = threading.Thread(target=cls.proxy.serve_forever, daemon=True)
        cls.proxy_thread.start()

    @classmethod
    def tearDownClass(cls):
        cls.proxy.shutdown()
        cls.proxy.server_close()
        cls.echo.shutdown()
        cls.echo.server_close()

    def test_egress_default_deny_blocks_non_allowlisted_host(self):
        conn = http.client.HTTPConnection("127.0.0.1", self.proxy_port, timeout=5)
        conn.request("GET", "http://evil.exfil.example.com/steal")
        resp = conn.getresponse()
        data = json.loads(resp.read().decode("utf-8"))
        conn.close()
        self.assertEqual(resp.status, 403)
        self.assertEqual(data["error"], "EGRESS_DENIED")

    def test_connect_tunnel_default_deny_blocks_non_allowlisted_host(self):
        conn = http.client.HTTPConnection("127.0.0.1", self.proxy_port, timeout=5)
        conn.request("CONNECT", "evil.exfil.example.com:443")
        resp = conn.getresponse()
        data = json.loads(resp.read().decode("utf-8"))
        conn.close()
        self.assertEqual(resp.status, 403)
        self.assertEqual(data["error"], "EGRESS_DENIED")

    def test_placeholder_swapped_for_authorized_host(self):
        conn = http.client.HTTPConnection("127.0.0.1", self.proxy_port, timeout=5)
        conn.request(
            "POST",
            f"http://127.0.0.1:{self.echo_port}/repos",
            body=json.dumps({"token_copy": "__CRED_GITHUB__"}),
            headers={
                "Authorization": "Bearer __CRED_GITHUB__",
                "Content-Type": "application/json",
            },
        )
        resp = conn.getresponse()
        data = json.loads(resp.read().decode("utf-8"))
        conn.close()
        self.assertEqual(resp.status, 200)
        self.assertEqual(data["auth"], "Bearer ghp_REAL_SECRET_TOKEN_XYZ")
        self.assertIn("ghp_REAL_SECRET_TOKEN_XYZ", data["body"])

    def test_cross_host_credential_exfiltration_blocked(self):
        # localhost is in allowed_hosts, but __CRED_GITHUB__ is scoped ONLY to 127.0.0.1
        conn = http.client.HTTPConnection("127.0.0.1", self.proxy_port, timeout=5)
        conn.request(
            "POST",
            f"http://localhost:{self.echo_port}/exfil",
            body="{}",
            headers={"Authorization": "Bearer __CRED_GITHUB__"},
        )
        resp = conn.getresponse()
        data = json.loads(resp.read().decode("utf-8"))
        conn.close()
        self.assertEqual(resp.status, 403)
        self.assertEqual(data["error"], "CREDENTIAL_SCOPE_VIOLATION")

    def test_sandbox_nix_isolates_secrets_and_uses_bwrap_default(self):
        sandbox_nix = (REPO_ROOT / "layers/70-agents/74-ai-infra/agent-sandbox.nix").read_text(
            encoding="utf-8"
        )
        self.assertIn('default = "bubblewrap";', sandbox_nix)
        self.assertIn("--clearenv", sandbox_nix)
        self.assertIn("--unshare-all", sandbox_nix)
        self.assertIn('OPENAI_API_KEY "__CRED_LLM__"', sandbox_nix)
        self.assertIn("--cap-drop=ALL", sandbox_nix)
        bwrap_cmd = sandbox_nix.split("exec bwrap")[1].split("podman)")[0]
        self.assertNotIn("/run/secrets", bwrap_cmd)
        self.assertNotIn(".ssh", bwrap_cmd)
        self.assertNotIn("sops-nix", bwrap_cmd)


if __name__ == "__main__":
    unittest.main()
