# Observability Coverage Matrix & Architecture Audit

**Status**: Verified Phase 4 Audit  
**Date**: 2026-12-27  
**Authority**: Antigravity / NFP Fleet  

---

## 1. Unified Telemetry Model (`luffy` Control Plane)

NFP adheres strictly to the following division of observability responsibilities (all central telemetry services run on **`luffy`**; `nami` was decommissioned 2026-10-14 and `z0r0` was retired 2026-12-11):

- **VictoriaMetrics (`luffy:8428`) + `vmalert` (`:8429`)**: Numerical metrics, PromQL time-series storage, recording rules, and alert evaluation.
- **Loki (`luffy:3100`)**: Log aggregation, indexing, and structured systemd journal streaming.
- **Grafana (`luffy:3008` / `https://grafana.nfp.nix`)**: Unified visualization layer, dashboards, and Explore correlation across VictoriaMetrics + Loki.
- **OTel Collector (`:4318` HTTP OTLP, internal metrics `:8889`) + Grafana Alloy**: Collects GenAI/OpenInference traces (with PII/secret redaction) and routes them via `otlphttp/langfuse` (HTTP Basic `base64(pk:sk)`) to Langfuse MIT Core, metrics to VictoriaMetrics, and logs to Loki.
- **Langfuse MIT Core (`luffy:3005` / `https://langfuse.nfp.nix`)**: Dedicated LLM & agent trace authority (`LANGFUSE_EE_LICENSE_KEY` unset, zero `/ee` features), backed by loopback ClickHouse (`:8124`), Valkey, MinIO on `/storage`, and custom `langfuse-exporter` (`:9898`) querying ClickHouse.
- **Urgent Push Alerting (`ntfy-sh :8099` + Matrix `:8008` + Telegram)**: Hardened `ntfy-sh` (`auth-default-access = deny-all`) and Matrix/Telegram receive deduplicated outbound pings from Unified Command Center (`:3102`) strictly on `Needs Approval` and `Breaker Tripped`.
- **Netdata (`:19999`)**: Primary real-time high-definition host telemetry engine (1s granularity CPU, RAM, disk, network, per-process vitals). Glances is decommissioned.

---

## 2. Host Observability Coverage

| Host | Role | Node Exporter | Netdata (:19999) | Glances | OTel Collector (:4318/:8889) | Loki Shipping | VictoriaMetrics Scrape | Healthcheck Target | Status |
| :--- | :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| **sanji** | Workstation / CUDA Inference | Yes (`:9100`) | **Yes** (Primary) | **Purged** | Yes | Yes (systemd journal) | Yes | Yes | Nominal |
| **luffy** | Homelab / AI Control Plane & PKB Hub | Yes (`:9100`) | **Yes** (Primary) | **Purged** | Yes | Yes (systemd journal) | Yes | Yes | Nominal |

---

## 3. Service Observability Coverage Matrix

| Service | Host | User UI / Endpoint | /metrics / Health | Scrape / Ship | Loki Logs | Grafana Link | Alert Rule | Trace Authority | Notes |
| :--- | :--- | :--- | :---: | :---: | :---: | :---: | :---: | :---: | :--- |
| **Unified Command Center** | `luffy` | `https://gate.nfp.nix` (`:3102`) | `/api/health` (`:3102`) | Yes | Yes | Yes (deep links) | Yes (Urgent Push) | OTel -> Langfuse | Consolidates Inbox, Memos, `/steer`, Kill Switch, Spend, Memory |
| **Inline Circuit Breakers** | `luffy` | `http://luffy.nfp.nix:4005/v1` | `/health` (`:4005`) | Yes | Yes | Yes | Yes (`2.5x`/`5x`/loop) | OTel -> Langfuse | Synchronous `$3/$15` caps, 3-retry halt, global pause |
| **ExtremeRouter** | `luffy` | `http://127.0.0.1:20128` | `/health` (`:20128`) | Yes | Yes | Yes | Yes | OTel (`:4318`) -> Langfuse | Primary gateway (`127.0.0.1` + `tailscale0` only) |
| **Pi Durable Daemon** | `luffy`, `sanji` | `http://127.0.0.1:8089` | `/healthz` (`:8089`) | Yes | Yes | Yes | Yes | OTel -> Langfuse | `@earendil-works/pi-durable@1.12.0` TS workflows + Memos |
| **Hermes Agent (`v1.1.1+`)** | `luffy`, `sanji` | `http://127.0.0.1:8085` | Health API (`:8085`) | No | Yes | Yes | Yes | OTel -> Langfuse | Conversational front door; Starvox-64 voice on `:8880` |
| **Honcho (Layer 2 Memory)** | `luffy` | `http://luffy.nfp.nix:8000` | `/v1/health` (`:8000`) | No | Yes | Yes | No | OTel -> Langfuse | Routed on `tier-fast`, Redis `:6379`, tailnet/loopback only |
| **GBrain (Layer 3 Memory)** | `luffy` | `http://luffy.nfp.nix:8012` | `/health` (`:8012`) | No | Yes | Yes | No | OTel -> Langfuse | SQLite WAL + FTS5 + 2-tier Calibre isolation |
| **OTel Collector** | `luffy`, `sanji` | `http://127.0.0.1:4318` | Yes (`:8889`) | Yes | Yes | Yes | Yes | OTel Pipeline | Redacts PII/secrets; routes to Langfuse, VM, Loki |
| **Langfuse MIT Core** | `luffy` | `https://langfuse.nfp.nix` (`:3005`) | `langfuse-exporter` (`:9898`) | Yes | Yes | Yes | Yes | **Langfuse (ClickHouse `:8124`)** | Pure MIT Core (`LANGFUSE_EE_LICENSE_KEY` unset) |
| **VictoriaMetrics + vmalert** | `luffy` | `http://luffy.nfp.nix:8428` | Yes (`:8428`/`:8429`) | Yes | Yes | Yes | Yes | N/A | Central TSDB & alerting engine |
| **Grafana** | `luffy` | `https://grafana.nfp.nix` (`:3008`) | Yes (`:3008`) | Yes | Yes | Yes | Yes | N/A | Dashboards & Explore |
| **Loki** | `luffy` | `http://luffy.nfp.nix:3100` | Yes (`:3100`) | Yes | Yes | Yes | Yes | N/A | Log aggregation target |
| **Netdata** | `luffy`, `sanji` | `http://{host}.nfp.nix:19999` | Yes (`:19999`) | Yes | Yes | Yes | Yes | N/A | Real-time 1s host vitals |
| **ntfy-sh** | `luffy` | `https://ntfy.nfp.nix` (`:8099`) | Health (`:8099`) | Yes | Yes | Yes | No | N/A | Hardened (`deny-all`); urgent push target |
| **Matrix Synapse** | `luffy` | `https://matrix.lovelain.duckdns.org` | Yes (`:8008`/`:9092`) | Yes | Yes | Yes | Yes | N/A | Homeserver & urgent push target |
| **AdGuard Home** | `luffy` | `https://adguard.lovelain.duckdns.org` | Yes (`:3002`) | Yes | Yes | Yes | Yes | N/A | DNS & ad blocking |
| **Caddy** | `luffy` | Reverse proxy (`:80`/`:443`) | Yes (`:2019`) | Yes | Yes | Yes | Yes | N/A | TLS & Authentik `forward_auth` |
| **Headscale** | `luffy` | `https://headscale.lovelain.duckdns.org` | Yes (`:8086`) | Yes | Yes | Yes | Yes | N/A | Tailscale control plane (`nfp.nix`) |
| **SearXNG** | `luffy` | `http://luffy.nfp.nix:8888` | Health (`:8888`) | No | Yes | Yes | No | N/A | Meta search engine (OTel metrics moved off `:8888` to `:8889`) |
| **n8n** | `luffy` | `https://n8n.lovelain.duckdns.org` | Health (`:5678`) | No | Yes | Yes | No | N/A | Workflow automation |
| **Home Assistant** | `luffy` | `http://luffy.nfp.nix:8123` | API (`:8123`) | No | Yes | Yes | No | N/A | Smart home hub |
| **Media Stack (`*arr`, Jellyfin, Calibre-Web, Audiobookshelf, RomM, Komga)** | `luffy` | `*.nfp.nix` | API / Actuator | Partial | Yes | Yes | Partial | N/A | Core homelab media suite |

---

## 4. Distributed Tracing Architecture

1. **Active LLM & Agent Tracing**:
   - All active AI services (Hermes `v1.1.1+`, Pi Durable `:8089`, AGY `stream-json` wrapper, Inline Circuit Breakers `:4005`, ExtremeRouter `:20128`, Honcho `:8000`, GBrain `:8012`) emit OTel GenAI/OpenInference spans to the local OTel Collector (`:4318`), which redacts PII/secrets and forwards via HTTP Basic auth to **Langfuse MIT Core (`luffy:3005`)**.
   - `langfuse-exporter` (`:9898`) reads ClickHouse (`127.0.0.1:8124`) to expose spend, token, and trace latency metrics into VictoriaMetrics (`:8428`) and Grafana (`:3008`).
2. **Non-LLM Microservice Tracing (Tempo / Jaeger)**:
   - Neither Tempo nor Jaeger is deployed in the current pass to preserve RAM.
   - Non-LLM infrastructure services (Caddy, Headscale, Authentik, Matrix Synapse) ship structured logs to Loki (`:3100`) and metrics to VictoriaMetrics (`:8428`).
   - If general microservice tracing is needed later, deploy Grafana Tempo on `luffy` behind the existing OTel Collector (`:4318`).
