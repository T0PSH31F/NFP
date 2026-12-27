#!/usr/bin/env python3
"""
NFP Unified OpenTelemetry GenAI & OpenInference Instrumentation Helper
======================================================================
Zero-dependency stdlib emitter for Hermes observer hooks, Pi Durable wrappers,
LiteLLM, and AGY stream-json adapters.

Standards enforced:
  - OpenTelemetry GenAI semantic conventions (`gen_ai.provider.name`, `gen_ai.request.model`,
    `gen_ai.usage.input_tokens`, `gen_ai.usage.output_tokens`)
  - OpenInference span kinds (`AGENT`, `CHAIN`, `LLM`, `TOOL`, `RETRIEVER`)
  - MCP attributes (`mcp.server.name`, `mcp.tool.name`)
  - Mandatory pre-emission PII & secret redaction (API keys, Bearer/Basic tokens, emails, SSNs)
  - Strict HTTP Basic Auth (`Basic base64(pk:sk)`) when posting directly to Langfuse OTLP
"""

from __future__ import annotations

import base64
import json
import os
import re
import time
import urllib.request
import uuid
from typing import Any, Dict, Optional

VALID_SPAN_KINDS = frozenset({"AGENT", "CHAIN", "LLM", "TOOL", "RETRIEVER"})

_REDACTION_PATTERNS = [
    (re.compile(r"\b(?:sk-[A-Za-z0-9_-]{12,}|ghp_[A-Za-z0-9]{20,}|gho_[A-Za-z0-9]{20,}|gsk_[A-Za-z0-9]{16,})\b"), "[REDACTED_API_KEY]"),
    (re.compile(r"\b(?:Bearer|Basic)\s+[A-Za-z0-9._+/=-]{12,}\b", re.I), "[REDACTED_AUTH_HEADER]"),
    (re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b"), "[REDACTED_EMAIL]"),
    (re.compile(r"\b\d{3}-\d{2}-\d{4}\b"), "[REDACTED_SSN]"),
    (re.compile(r"-----BEGIN [A-Z ]+PRIVATE KEY-----[\s\S]*?-----END [A-Z ]+PRIVATE KEY-----"), "[REDACTED_PRIVATE_KEY]"),
]


def redact_pii_and_secrets(value: Any) -> Any:
    if isinstance(value, str):
        out = value
        for pat, repl in _REDACTION_PATTERNS:
            out = pat.sub(repl, out)
        return out
    if isinstance(value, dict):
        sanitized: Dict[str, Any] = {}
        for k, v in value.items():
            kl = str(k).lower()
            if any(s in kl for s in ("password", "secret", "api_key", "authorization", "cookie", "token")):
                sanitized[k] = "[REDACTED_FIELD]"
            else:
                sanitized[k] = redact_pii_and_secrets(v)
        return sanitized
    if isinstance(value, list):
        return [redact_pii_and_secrets(x) for x in value]
    return value


def build_langfuse_basic_auth_header(public_key: str, secret_key: str) -> str:
    """Return strict HTTP Basic Authorization header value required by Langfuse OTLP."""
    raw = f"{public_key}:{secret_key}".encode("utf-8")
    return "Basic " + base64.b64encode(raw).decode("ascii")


def build_otlp_span_payload(
    service_name: str,
    span_name: str,
    span_kind: str,
    provider_name: str = "litellm",
    model: Optional[str] = None,
    input_tokens: Optional[int] = None,
    output_tokens: Optional[int] = None,
    mcp_server: Optional[str] = None,
    mcp_tool: Optional[str] = None,
    extra_attributes: Optional[Dict[str, Any]] = None,
    trace_id: Optional[str] = None,
) -> Dict[str, Any]:
    if span_kind not in VALID_SPAN_KINDS:
        raise ValueError(f"Invalid OpenInference span kind '{span_kind}'; expected one of {sorted(VALID_SPAN_KINDS)}")

    attrs: Dict[str, Any] = {
        "openinference.span.kind": span_kind,
        "gen_ai.provider.name": provider_name,
    }
    if model:
        attrs["gen_ai.request.model"] = model
    if input_tokens is not None:
        attrs["gen_ai.usage.input_tokens"] = int(input_tokens)
    if output_tokens is not None:
        attrs["gen_ai.usage.output_tokens"] = int(output_tokens)
    if mcp_server:
        attrs["mcp.server.name"] = mcp_server
    if mcp_tool:
        attrs["mcp.tool.name"] = mcp_tool
    if extra_attributes:
        attrs.update(extra_attributes)

    clean_attrs = redact_pii_and_secrets(attrs)
    now_ns = str(time.time_ns())
    tid = trace_id or uuid.uuid4().hex
    sid = uuid.uuid4().hex[:16]

    def _to_otlp_attr(k: str, v: Any) -> Dict[str, Any]:
        if isinstance(v, bool):
            return {"key": k, "value": {"boolValue": v}}
        if isinstance(v, int):
            return {"key": k, "value": {"intValue": str(v)}}
        if isinstance(v, float):
            return {"key": k, "value": {"doubleValue": v}}
        return {"key": k, "value": {"stringValue": str(v)}}

    return {
        "resourceSpans": [
            {
                "resource": {
                    "attributes": [
                        {"key": "service.name", "value": {"stringValue": service_name}},
                    ]
                },
                "scopeSpans": [
                    {
                        "scope": {"name": "nfp.otel.genai", "version": "1.0.0"},
                        "spans": [
                            {
                                "traceId": tid,
                                "spanId": sid,
                                "name": redact_pii_and_secrets(span_name),
                                "kind": 1,
                                "startTimeUnixNano": now_ns,
                                "endTimeUnixNano": now_ns,
                                "attributes": [_to_otlp_attr(k, v) for k, v in clean_attrs.items()],
                            }
                        ],
                    }
                ],
            }
        ]
    }


def emit_span(
    payload: Dict[str, Any],
    endpoint: str = "http://127.0.0.1:4318/v1/traces",
    public_key: Optional[str] = None,
    secret_key: Optional[str] = None,
) -> int:
    headers = {"Content-Type": "application/json"}
    if public_key and secret_key:
        headers["Authorization"] = build_langfuse_basic_auth_header(public_key, secret_key)
    req = urllib.request.Request(
        endpoint,
        data=json.dumps(payload).encode("utf-8"),
        headers=headers,
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=5) as resp:
        return resp.status
