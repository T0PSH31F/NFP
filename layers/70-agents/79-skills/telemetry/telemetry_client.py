#!/usr/bin/env python3
"""
telemetry_client.py — OpenTelemetry & Langfuse v4 Python Helper for NFP Agents

Emits OTLP/HTTP JSON traces, metrics, and logs to Langfuse v4
(`<LANGFUSE_BASE_URL>/api/public/otel`, with `x-langfuse-ingestion-version: 4`)
or a standard OpenTelemetry Collector (`OTEL_EXPORTER_OTLP_ENDPOINT`, default
`http://127.0.0.1:4318`).

Follows Langfuse v4 observability best practices:
- Real W3C 32-hex traceId / 16-hex spanId with proper parentSpanId nesting
- Explicit observation types (`span`, `generation`, `agent`, `tool`, `retriever`, ...)
- Trace-level attributes (`langfuse.trace.name`, `langfuse.session.id`,
  `langfuse.user.id`, `langfuse.trace.tags`, `langfuse.trace.metadata.*`)
  propagated to every span in the trace
- Explicit `input` / `output` via `langfuse.observation.input` / `.output`
- Model name, parameters, and token usage on `generation` observations
- PII email redaction helper (`mask_pii`)
- Loopback/tailnet proxy bypass and non-fatal error handling
"""

from __future__ import annotations

import base64
import json
import os
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence


_EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
_VALID_OBS_TYPES = {
    "span",
    "generation",
    "event",
    "embedding",
    "agent",
    "tool",
    "chain",
    "retriever",
    "guardrail",
    "evaluator",
}


def mask_pii(value: Any) -> Any:
    """Recursively redact email addresses in strings/dicts/lists before tracing."""
    if isinstance(value, str):
        return _EMAIL_RE.sub("[redacted-email]", value)
    if isinstance(value, dict):
        return {k: mask_pii(v) for k, v in value.items()}
    if isinstance(value, list):
        return [mask_pii(v) for v in value]
    return value


def _to_otlp_attr(key: str, value: Any) -> Dict[str, Any]:
    if isinstance(value, bool):
        return {"key": key, "value": {"boolValue": value}}
    if isinstance(value, int):
        return {"key": key, "value": {"intValue": str(value)}}
    if isinstance(value, float):
        return {"key": key, "value": {"doubleValue": value}}
    if isinstance(value, (list, tuple)):
        return {
            "key": key,
            "value": {
                "arrayValue": {
                    "values": [{"stringValue": str(item)} for item in value]
                }
            },
        }
    return {"key": key, "value": {"stringValue": str(value)}}


def _load_sops_secret(name: str) -> str:
    for candidate in (
        Path.home() / ".config" / "sops-nix" / "secrets" / name,
        Path("/run/secrets") / name,
    ):
        try:
            if candidate.is_file():
                val = candidate.read_text(encoding="utf-8").strip()
                if val:
                    return val
        except OSError:
            continue
    return ""


def _is_local_host(url: str) -> bool:
    host = (urllib.parse.urlparse(url).hostname or "").lower()
    return host in {"127.0.0.1", "localhost", "::1"} or host.endswith(".nfp.nix")


class SpanContext:
    def __init__(
        self,
        client: "TelemetryClient",
        name: str,
        *,
        as_type: str = "span",
        attributes: Optional[Dict[str, Any]] = None,
        input_data: Any = None,
        output_data: Any = None,
        trace_id: Optional[str] = None,
        parent_span_id: Optional[str] = None,
        trace_attrs: Optional[Dict[str, Any]] = None,
        start_time_unix_nano: Optional[int] = None,
    ):
        self.client = client
        self.name = name
        self.as_type = as_type if as_type in _VALID_OBS_TYPES else "span"
        self.trace_id = trace_id or os.urandom(16).hex()
        self.span_id = os.urandom(8).hex()
        self.parent_span_id = parent_span_id
        self.trace_attrs: Dict[str, Any] = dict(trace_attrs or {})
        self.attributes: Dict[str, Any] = dict(attributes or {})
        self.attributes.setdefault("langfuse.observation.type", self.as_type)
        self.events: List[Dict[str, Any]] = []
        self.start_time_unix_nano = (
            start_time_unix_nano if start_time_unix_nano is not None else int(time.time() * 1e9)
        )
        self.end_time_unix_nano: Optional[int] = None
        self.status_code = 1  # 1 = OK, 2 = ERROR
        self.status_message = ""
        if input_data is not None:
            self.set_input(input_data)
        if output_data is not None:
            self.set_output(output_data)

    def set_attribute(self, key: str, value: Any) -> None:
        self.attributes[key] = value

    def set_metadata(self, key: str, value: Any, *, trace_level: bool = False) -> None:
        prefix = "langfuse.trace.metadata." if trace_level else "langfuse.observation.metadata."
        target = self.trace_attrs if trace_level else self.attributes
        target[f"{prefix}{key}"] = value

    def set_input(self, data: Any, *, redact_pii: bool = False) -> None:
        payload = mask_pii(data) if redact_pii else data
        self.attributes["langfuse.observation.input"] = (
            payload if isinstance(payload, str) else json.dumps(payload, default=str)
        )

    def set_output(self, data: Any, *, redact_pii: bool = False) -> None:
        payload = mask_pii(data) if redact_pii else data
        self.attributes["langfuse.observation.output"] = (
            payload if isinstance(payload, str) else json.dumps(payload, default=str)
        )

    def set_model(
        self,
        model: str,
        *,
        parameters: Optional[Dict[str, Any]] = None,
    ) -> None:
        self.attributes["gen_ai.request.model"] = model
        self.attributes["langfuse.observation.model.name"] = model
        if parameters:
            self.attributes["langfuse.observation.model.parameters"] = json.dumps(
                parameters, default=str
            )

    def set_usage(
        self,
        *,
        input_tokens: int = 0,
        output_tokens: int = 0,
        total_tokens: Optional[int] = None,
        cost_usd: Optional[float] = None,
    ) -> None:
        total = total_tokens if total_tokens is not None else (input_tokens + output_tokens)
        self.attributes["gen_ai.usage.input_tokens"] = input_tokens
        self.attributes["gen_ai.usage.output_tokens"] = output_tokens
        self.attributes["langfuse.observation.usage_details"] = json.dumps(
            {"input": input_tokens, "output": output_tokens, "total": total}
        )
        if cost_usd is not None:
            self.attributes["langfuse.observation.cost_details"] = json.dumps(
                {"total": float(cost_usd)}
            )

    def add_event(self, name: str, attributes: Optional[Dict[str, Any]] = None) -> None:
        self.events.append(
            {
                "timeUnixNano": str(int(time.time() * 1e9)),
                "name": name,
                "attributes": [
                    _to_otlp_attr(k, v) for k, v in (attributes or {}).items()
                ],
            }
        )

    def set_error(self, message: str) -> None:
        self.status_code = 2
        self.status_message = message
        self.attributes["langfuse.observation.level"] = "ERROR"
        self.attributes["error.message"] = message

    def __enter__(self) -> "SpanContext":
        self.client._span_stack.append(self)
        return self

    def __exit__(self, exc_type, exc_val, exc_tb) -> bool:
        self.end_time_unix_nano = int(time.time() * 1e9)
        if exc_type is not None:
            self.set_error(str(exc_val))
        if self.client._span_stack and self.client._span_stack[-1] is self:
            self.client._span_stack.pop()
        self.client._send_span(self)
        return False


class TelemetryClient:
    def __init__(
        self,
        service_name: str = "nfp-agent",
        endpoint: Optional[str] = None,
        timeout: float = 3.0,
        *,
        public_key: Optional[str] = None,
        secret_key: Optional[str] = None,
        project_id: Optional[str] = None,
        use_langfuse: Optional[bool] = None,
    ):
        self.service_name = service_name
        self.timeout = timeout
        self._span_stack: List[SpanContext] = []

        self.public_key = (
            public_key
            or os.environ.get("LANGFUSE_PUBLIC_KEY", "").strip()
            or _load_sops_secret("langfuse_public_key")
        )
        self.secret_key = (
            secret_key
            or os.environ.get("LANGFUSE_SECRET_KEY", "").strip()
            or _load_sops_secret("langfuse_secret_key")
        )
        self.project_id = project_id or os.environ.get("LANGFUSE_PROJECT_ID", "").strip()

        env_otel = os.environ.get("OTEL_EXPORTER_OTLP_ENDPOINT", "").strip()
        lf_host = (
            os.environ.get("LANGFUSE_BASE_URL", "").strip()
            or os.environ.get("LANGFUSE_HOST", "").strip()
        )
        if endpoint:
            self.endpoint = endpoint.rstrip("/")
        elif env_otel:
            self.endpoint = env_otel.rstrip("/")
        elif lf_host:
            self.endpoint = f"{lf_host.rstrip('/')}/api/public/otel"
        elif self.public_key and self.secret_key:
            self.endpoint = "http://127.0.0.1:3005/api/public/otel"
        else:
            self.endpoint = "http://127.0.0.1:4318"

        if use_langfuse is None:
            self.use_langfuse = "/api/public/otel" in self.endpoint or bool(
                self.public_key and self.secret_key and ":3005" in self.endpoint
            )
        else:
            self.use_langfuse = use_langfuse

    def _headers(self) -> Dict[str, str]:
        headers = {"Content-Type": "application/json"}
        if self.use_langfuse:
            headers["x-langfuse-ingestion-version"] = "4"
            if self.public_key and self.secret_key:
                tok = base64.b64encode(
                    f"{self.public_key}:{self.secret_key}".encode("utf-8")
                ).decode("ascii")
                headers["Authorization"] = f"Basic {tok}"
            elif self.secret_key:
                headers["Authorization"] = f"Bearer {self.secret_key}"
                if self.project_id:
                    headers["langfuse-project-id"] = self.project_id
        return headers

    def trace(
        self,
        name: str,
        attributes: Optional[Dict[str, Any]] = None,
        *,
        as_type: str = "span",
        trace_name: Optional[str] = None,
        session_id: Optional[str] = None,
        user_id: Optional[str] = None,
        tags: Optional[Sequence[str]] = None,
        metadata: Optional[Dict[str, Any]] = None,
        input_data: Any = None,
        output_data: Any = None,
    ) -> SpanContext:
        parent = self._span_stack[-1] if self._span_stack else None
        trace_attrs: Dict[str, Any] = dict(parent.trace_attrs) if parent else {}
        if trace_name:
            trace_attrs["langfuse.trace.name"] = trace_name
        elif not parent:
            trace_attrs["langfuse.trace.name"] = name
        if session_id:
            trace_attrs["langfuse.session.id"] = session_id
        if user_id:
            trace_attrs["langfuse.user.id"] = user_id
        if tags:
            trace_attrs["langfuse.trace.tags"] = list(tags)
        if metadata:
            for k, v in metadata.items():
                trace_attrs[f"langfuse.trace.metadata.{k}"] = (
                    v if isinstance(v, (str, bool, int, float)) else json.dumps(v, default=str)
                )

        return SpanContext(
            self,
            name,
            as_type=as_type,
            attributes=attributes,
            input_data=input_data,
            output_data=output_data,
            trace_id=parent.trace_id if parent else None,
            parent_span_id=parent.span_id if parent else None,
            trace_attrs=trace_attrs,
        )

    def record_metric(
        self,
        name: str,
        value: float,
        attributes: Optional[Dict[str, Any]] = None,
    ) -> bool:
        if self.use_langfuse:
            return False  # Langfuse OTel endpoint is traces-only
        payload = {
            "resourceMetrics": [
                {
                    "resource": {
                        "attributes": [
                            _to_otlp_attr("service.name", self.service_name),
                            _to_otlp_attr("host.name", os.uname().nodename),
                        ]
                    },
                    "scopeMetrics": [
                        {
                            "scope": {"name": "nfp.telemetry.client"},
                            "metrics": [
                                {
                                    "name": name,
                                    "gauge": {
                                        "dataPoints": [
                                            {
                                                "timeUnixNano": str(int(time.time() * 1e9)),
                                                "asDouble": float(value),
                                                "attributes": [
                                                    _to_otlp_attr(k, v)
                                                    for k, v in (attributes or {}).items()
                                                ],
                                            }
                                        ]
                                    },
                                }
                            ],
                        }
                    ],
                }
            ]
        }
        return self._post("/v1/metrics", payload)

    def emit_log(
        self,
        message: str,
        level: str = "INFO",
        attributes: Optional[Dict[str, Any]] = None,
    ) -> bool:
        if self.use_langfuse:
            return False  # Langfuse OTel endpoint is traces-only
        payload = {
            "resourceLogs": [
                {
                    "resource": {
                        "attributes": [
                            _to_otlp_attr("service.name", self.service_name),
                            _to_otlp_attr("host.name", os.uname().nodename),
                        ]
                    },
                    "scopeLogs": [
                        {
                            "scope": {"name": "nfp.telemetry.client"},
                            "logRecords": [
                                {
                                    "timeUnixNano": str(int(time.time() * 1e9)),
                                    "severityText": level.upper(),
                                    "body": {"stringValue": message},
                                    "attributes": [
                                        _to_otlp_attr(k, v)
                                        for k, v in (attributes or {}).items()
                                    ],
                                }
                            ],
                        }
                    ],
                }
            ]
        }
        return self._post("/v1/logs", payload)

    def _send_span(self, span: SpanContext) -> bool:
        merged_attrs = dict(span.trace_attrs)
        merged_attrs.update(span.attributes)
        span_obj: Dict[str, Any] = {
            "traceId": span.trace_id,
            "spanId": span.span_id,
            "name": span.name,
            "kind": 1,
            "startTimeUnixNano": str(span.start_time_unix_nano),
            "endTimeUnixNano": str(span.end_time_unix_nano or int(time.time() * 1e9)),
            "attributes": [_to_otlp_attr(k, v) for k, v in merged_attrs.items()],
            "events": span.events,
            "status": (
                {"code": span.status_code, "message": span.status_message}
                if span.status_message
                else {"code": span.status_code}
            ),
        }
        if span.parent_span_id:
            span_obj["parentSpanId"] = span.parent_span_id
        payload = {
            "resourceSpans": [
                {
                    "resource": {
                        "attributes": [
                            _to_otlp_attr("service.name", self.service_name),
                            _to_otlp_attr("host.name", os.uname().nodename),
                        ]
                    },
                    "scopeSpans": [
                        {
                            "scope": {"name": "nfp.telemetry.client"},
                            "spans": [span_obj],
                        }
                    ],
                }
            ]
        }
        return self._post("/v1/traces", payload)

    def _post(self, path: str, data: dict) -> bool:
        url = f"{self.endpoint}{path}"
        req = urllib.request.Request(
            url,
            data=json.dumps(data).encode("utf-8"),
            headers=self._headers(),
            method="POST",
        )
        opener = (
            urllib.request.build_opener(urllib.request.ProxyHandler({}))
            if _is_local_host(url)
            else urllib.request.build_opener()
        )
        try:
            with opener.open(req, timeout=self.timeout) as resp:
                return 200 <= resp.status < 300
        except Exception:
            # Telemetry failures must remain non-fatal to calling code.
            return False


if __name__ == "__main__":
    client = TelemetryClient(service_name="telemetry-test")
    with client.trace(
        "verify-langfuse-otel",
        as_type="agent",
        session_id="self-test-session",
        tags=["nfp", "self-test"],
        metadata={"feature": "telemetry-self-test"},
        input_data={"prompt": "self-test"},
    ) as root:
        with client.trace("run-health-check", as_type="tool") as child:
            child.set_output({"ok": True})
        root.set_output({"status": "completed"})
    print(f"Telemetry self-test finished (endpoint={client.endpoint}, langfuse={client.use_langfuse}).")
