#!/usr/bin/env python3
"""Phase 1B verification suite: OTel GenAI Collector, Langfuse MIT Core & ClickHouse Exporter."""

import base64
import json
import sys
from pathlib import Path
import unittest

REPO_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO_ROOT / "layers/20-services/26-monitoring"))

from otel_genai import (  # noqa: E402
    build_langfuse_basic_auth_header,
    build_otlp_span_payload,
    redact_pii_and_secrets,
)


class TestOTelAndLangfuseMIT(unittest.TestCase):
    def test_langfuse_relocated_and_mit_core_only(self):
        self.assertFalse(
            (REPO_ROOT / "layers/70-agents/73-memory/langfuse.nix").exists(),
            "Old 73-memory/langfuse.nix must be removed after relocation to 26-monitoring/",
        )
        lf_path = REPO_ROOT / "layers/20-services/26-monitoring/langfuse.nix"
        self.assertTrue(lf_path.exists())
        text = lf_path.read_text(encoding="utf-8")
        self.assertIn('"lightweight"', text)
        self.assertIn('"full"', text)
        self.assertIn("!(commonLangfuseEnv ? LANGFUSE_EE_LICENSE_KEY)", text)

    def test_telemetry_nix_fixes_debug_blackhole_basic_auth_and_port_8889(self):
        text = (REPO_ROOT / "layers/20-services/26-monitoring/telemetry.nix").read_text(
            encoding="utf-8"
        )
        self.assertNotIn("debug = { };", text)
        self.assertIn("otlphttp/langfuse", text)
        self.assertIn("Basic \\${env:LANGFUSE_OTLP_BASIC_AUTH}", text)
        self.assertIn("prometheusremotewrite/victoriametrics", text)
        self.assertIn("http://127.0.0.1:8428/api/v1/write", text)
        self.assertIn("otlphttp/loki", text)
        self.assertIn("attributes/redact_pii", text)
        self.assertIn("default = 8889;", text)
        self.assertNotIn("8888 # OTel", text)

    def test_langfuse_exporter_queries_clickhouse_not_postgres(self):
        text = (REPO_ROOT / "layers/20-services/26-monitoring/monitoring.nix").read_text(
            encoding="utf-8"
        )
        exporter_block = text.split("langfuse-exporter = {")[1].split("alloy = {")[0]
        self.assertIn("http://127.0.0.1:8124", exporter_block)
        self.assertIn("query_clickhouse", exporter_block)
        self.assertIn("DynamicUser = true;", exporter_block)
        self.assertNotIn("PSQL_BIN", exporter_block)

    def test_otel_basic_auth_and_pii_redaction(self):
        hdr = build_langfuse_basic_auth_header("pk-lf-123", "sk-lf-456")
        self.assertTrue(hdr.startswith("Basic "))
        decoded = base64.b64decode(hdr.split(" ", 1)[1]).decode("utf-8")
        self.assertEqual(decoded, "pk-lf-123:sk-lf-456")

        payload = build_otlp_span_payload(
            service_name="hermes-agent",
            span_name="delegate to pi",
            span_kind="TOOL",
            provider_name="anthropic",
            model="tier-ops",
            input_tokens=120,
            output_tokens=45,
            mcp_server="gbrain",
            mcp_tool="gbrain_search",
            extra_attributes={
                "input.prompt": "Email alice@example.com with key sk-ant-secret1234567890 and SSN 123-45-6789 and Bearer eyJhbGciOiJIUzI1NiJ9",
                "authorization": "Bearer topsecret",
            },
        )
        raw_json = json.dumps(payload)
        self.assertIn("gen_ai.provider.name", raw_json)
        self.assertIn("openinference.span.kind", raw_json)
        self.assertIn("mcp.server.name", raw_json)
        self.assertIn("mcp.tool.name", raw_json)
        self.assertNotIn("alice@example.com", raw_json)
        self.assertNotIn("sk-ant-secret1234567890", raw_json)
        self.assertNotIn("123-45-6789", raw_json)
        self.assertNotIn("topsecret", raw_json)
        self.assertIn("[REDACTED_EMAIL]", raw_json)
        self.assertIn("[REDACTED_API_KEY]", raw_json)
        self.assertIn("[REDACTED_SSN]", raw_json)
        self.assertIn("[REDACTED_FIELD]", raw_json)


if __name__ == "__main__":
    unittest.main()
