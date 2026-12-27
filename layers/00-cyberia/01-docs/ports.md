# Port Allocation Registry

> **Last updated:** 2026-12-27  
> **Purpose:** Canonical reference for all network port allocations across the active fleet (`luffy`, `sanji`) to prevent conflicts.  
> **NOTE:** This port allocation registry MUST be regenerated/updated whenever service port assignments or module defaults change. Validate with `layers/00-cyberia/06-scripts/check-ports-drift.sh`.

## Legend
- **luffy** = Upgraded X299 Intel i9-9980XE homelab, AI router & PKB hub (`100.64.0.3` `luffy.nfp.nix` / LAN `192.168.1.54`)
- **sanji** = Dell Precision 7680 mobile workstation & local inference (`100.64.0.6` `sanji.nfp.nix` / LAN `192.168.1.68`)
- **chopper** = Pixel 10 Pro XL mobile agent node (`100.64.0.2`)
- **z0r0** = ~~LG Gram 17 workstation~~ **RETIRED 2026-12-11** (hardware merged into `luffy`; archived at `archive/machines/z0r0/`)
- **nami** = ~~Cloud control plane~~ **DECOMMISSIONED 2026-10-14** (archived at `archive/machines/nami/`)
- **Both** = Deployed across both active nodes (`luffy` and `sanji`)
- **Tailnet** = `nfp.nix` MagicDNS via Headscale on `luffy`; **WAN** = `lovelain.duckdns.org` via Caddy/ACME on `luffy`

---

## Unified Fleet Port Registry

| Port     | Service                | Host   | Config Module Location                             | Notes / Interface               |
|:--------:|:-----------------------|:------:|:---------------------------------------------------|:--------------------------------|
| **22**   | SSH                    | Both   | System Foundation                                  | Secure Shell access             |
| **53**   | AdGuard DNS            | luffy  | `layers/20-services/21-networking/adguard.nix`    | DNS resolution & filtering      |
| **389**  | Vaultwarden LDAP       | luffy  | `layers/20-services/25-data/vaultwarden.nix`      | Internal LDAP auth              |
| **465**  | Himalaya SMTPS         | Both   | `layers/50-cli-tui-programs/53-tools/`             | Email client SMTP               |
| **993**  | Himalaya IMAPS         | Both   | `layers/50-cli-tui-programs/53-tools/`             | Email client IMAP               |
| **1055** | Tailscale Sidecar SOCKS5| luffy  | `layers/20-services/21-networking/tailscale-sidecar.nix` | Isolated SOCKS5 proxy listener (`127.0.0.1:1055`) |
| **1056** | Tailscale Sidecar HTTP  | luffy  | `layers/20-services/21-networking/tailscale-sidecar.nix` | Isolated HTTP proxy listener (`127.0.0.1:1056`) |
| **1080** | sing-box SOCKS5        | luffy  | `machines/luffy/default.nix`                       | Authenticated loopback SOCKS5 for `socks-tunnel` (`127.0.0.1:1080`) |
| **3000** | Hermes Workspace (disabled) | Both   | `layers/70-agents/71-harness/hermes/workspace.nix` | Disabled (`enable = false`); superseded by Unified Command Center `:3102` |
| **3002** | AdGuard Web            | luffy  | `layers/20-services/21-networking/adguard.nix`    | AdGuard Admin Dashboard         |
| **3005** | Langfuse MIT Core      | luffy  | `layers/20-services/26-monitoring/langfuse.nix`   | LLM Observability & OTel Traces (MIT Core, ClickHouse + Valkey + MinIO on `/storage`) |
| **3006** | AionUI (disabled)      | luffy  | `layers/70-agents/76-orchestrators/aionui.nix`    | Disabled (`enable = false`); kept on disk |
| **3007** | Homepage Dashboard     | luffy  | `layers/20-services/26-monitoring/homepage-dashboard.nix` | Homelab Service Portal |
| **3008** | Grafana                | luffy  | `layers/20-services/26-monitoring/monitoring.nix` | System Observability Dashboard  |
| **3011** | DSH Web UI             | Both   | `layers/70-agents/71-harness/dsh.nix`             | DSH web service (moved from :3007) |
| **3012** | Karakeep               | luffy  | `layers/20-services/24-communication/karakeep.nix`| Bookmark manager (moved from :3007) |
| **3050** | Headplane              | luffy  | `machines/luffy/default.nix`                       | Headscale Web UI                |
| **3099** | Mission Control (disabled) | luffy  | `layers/70-agents/76-orchestrators/mission-control.nix` | Disabled (`enable = false`); kept on disk |
| **3100** | Loki                   | luffy  | `layers/20-services/26-monitoring/monitoring.nix` | Log Aggregation Backend         |
| **3101** | Paperclip (disabled)   | luffy  | `layers/70-agents/76-orchestrators/paperclip.nix` | Disabled (`enable = false`); kept on disk |
| **3102** | Unified Command Center | luffy  | `layers/70-agents/77-dash-desk-ui/agent-oversight.nix` | Consolidated Inbox, Memos, `/steer`, Kill Switch, Spend, Memory & Urgent Push (`gate.nfp.nix` behind Authentik) |
| **3103** | NFP Gate (disabled)    | luffy  | `layers/70-agents/77-dash-desk-ui/nfp-gate.nix` | Disabled (`enable = false`); consolidated into Unified Command Center `:3102` (CLI/MCP compat preserved) |
| **3456** | GNO (disabled)         | luffy  | `layers/70-agents/73-memory/gno.nix`              | Disabled (`enable = false`); kept on disk |
| **3457** | YourSpotify Client     | luffy  | `layers/20-services/24-communication/your-spotify.nix` | Spotify Listening Analytics UI  |
| **3458** | YourSpotify API        | luffy  | `layers/20-services/24-communication/your-spotify.nix` | Spotify Listening Analytics API (moved from :3456) |
| **4000** | LiteLLM Gateway (opt-in) | luffy  | `layers/70-agents/78-llm-routers/litellm.nix`     | Pure MIT LiteLLM OSS Gateway (`gateway.backend = "litellm"`; preserved for Repo 2) |
| **4005** | Agent Guardrails       | luffy  | `layers/70-agents/78-llm-routers/guardrails.nix`  | Deterministic Inline Runtime Circuit Breakers (`$3/$15`, `2.5x/5x`, 3-retry, `/v1/global-pause`) |
| **4310** | Nod (n8n Labs)         | luffy  | `layers/70-agents/71-harness/nod.nix`              | Personal AI Agent Server & Sandbox UI |
| **4318** | OTel Collector (HTTP)  | Both   | `layers/20-services/26-monitoring/telemetry.nix`  | OTLP HTTP receiver -> Langfuse (`:3005`), VictoriaMetrics (`:8428`), Loki (`:3100`) |
| **5000** | Harmonia Nix Cache     | luffy  | `layers/20-services/28-clan-services/`             | Binary Cache Server             |
| **5050** | Kavita                 | luffy  | `layers/20-services/26-monitoring/`                | E-book & Digital Library        |
| **5432** | PostgreSQL             | Both   | `layers/20-services/25-data/postgresql-vectordb.nix` | Relational & pgvector Database |
| **5678** | N8N Webhook            | luffy  | `machines/luffy/default.nix`                       | Workflow Automation Webhook     |
| **5680** | OpenCompany UI         | luffy  | `layers/70-agents/76-orchestrators/opencompany.nix`| AI Org Web Interface            |
| **5681** | OpenCompany Backend    | luffy  | `layers/70-agents/76-orchestrators/opencompany.nix`| AI Org Python Server            |
| **6080** | Camofox VNC            | Both   | `layers/20-services/24-communication/camofox-browser.nix` | Anti-bot Browser VNC Viewport |
| **6379** | Redis (Honcho)         | luffy  | `layers/70-agents/73-memory/honcho.nix`            | Loopback Redis cache for Honcho (`127.0.0.1:6379`) |
| **6380** | Nextcloud              | luffy  | `layers/20-services/25-data/nextcloud.nix`         | Cloud File Synchronization      |
| **6381** | Redis (Authentik)      | luffy  | `layers/20-services/21-networking/authentik.nix`   | Dedicated Redis session store   |
| **6767** | Bazarr                 | luffy  | `layers/20-services/23-media/media-stack.nix`     | Subtitle Manager                |
| **6800** | Aria2                  | luffy  | `layers/20-services/23-media/download-clients.nix`| Download Daemon RPC             |
| **7119** | CalibreWeb             | luffy  | `layers/20-services/23-media/calibre-web.nix`     | E-book Web Reader               |
| **7120** | Jellystat              | luffy  | `layers/20-services/23-media/jellystat.nix`       | Jellyfin Analytics & Stats      |
| **7777** | Polyfloor API (disabled) | luffy  | `layers/70-agents/76-orchestrators/polyfloor.nix` | Disabled (`enable = false`); kept on disk |
| **7878** | Radarr                 | luffy  | `layers/20-services/23-media/media-stack.nix`     | Movie Management                |
| **8000** | Honcho                 | luffy  | `layers/70-agents/73-memory/honcho.nix`           | Layer 2 Dialectic Memory on `tier-fast` (`127.0.0.1` + `tailscale0`, Redis `:6379`) |
| **8008** | Matrix Synapse         | luffy  | `machines/luffy/default.nix`                       | Matrix Federation & Homeserver  |
| **8010** | Brain Service (disabled) | luffy  | `layers/70-agents/73-memory/brain-service.nix`    | Disabled (`enable = false`); kept on disk for `ingest_calibre_ai.py` |
| **8012** | GBrain Memory (MIT)    | luffy  | `layers/70-agents/73-memory/gbrain.nix`           | Layer 3 SQLite WAL + FTS5 Memory Plane + 2-tier Calibre isolation (`calibre_catalog` + 200-book LRU `calibre_deep`) |
| **8080** | Signal CLI             | Both   | `layers/20-services/24-communication/`             | Signal Messenger REST Daemon    |
| **8081** | SABnzbd                | luffy  | `layers/20-services/23-media/usenet.nix`           | Usenet download client          |
| **8082** | Homepage Dashboard (alt)| luffy | `layers/20-services/26-monitoring/`                | Internal Dashboard Port         |
| **8084** | Paperless-ngx          | luffy  | `machines/luffy/default.nix`                       | Document Archival System        |
| **8085** | Hermes Agent Gateway   | Both   | `layers/70-agents/71-harness/hermes/hermes.nix`   | Hermes Agent MCP Control Gateway|
| **8086** | Headscale              | luffy  | `layers/20-services/21-networking/headscale.nix`  | Tailscale Control Plane         |
| **8089** | Pi Durable Daemon      | Both   | `layers/70-agents/71-harness/pi-durable-ts.nix`   | `@earendil-works/pi-durable@1.12.0` TS workflows, Memos & sole `todo.md` watcher |
| **8095** | qBittorrent WebUI      | luffy  | `layers/20-services/23-media/download-clients.nix`| Torrent Client Web Interface    |
| **8096** | Jellyfin               | luffy  | `media-stack.nix` (`luffy`) / `jarvis-pwa` disabled (`sanji`)| Jellyfin (`luffy`); `jarvis-pwa` disabled on `sanji` (`enable = false`) |
| **8098** | RomM                   | luffy  | `layers/20-services/23-media/romm.nix`             | ROM Manager & Web Emulator      |
| **8099** | ntfy-sh                | Both   | `layers/20-services/26-monitoring/ntfy-sh.nix`     | Push Notification Service       |
| **8100** | Local TTS (Piper/F5)   | Both   | `layers/70-agents/72-voice/voice.nix`              | Local TTS server (moved from :8098) |
| **8101** | LocalAI                | luffy  | `layers/70-agents/74-ai-infra/localai.nix`         | LocalAI inference (moved from :8081) |
| **8102** | llama-swap Proxy       | Both   | `layers/70-agents/74-ai-infra/llama-swap.nix`      | llama-swap proxy (moved from :8085) |
| **8110** | For Sale$$$ Studio     | Both   | `~/Projects/For_Sale$$$`                           | Resale Upload, AI Pricing, CRM & Thermal Label Portal (moved from :8099 to avoid `ntfy-sh`) |
| **8115** | Credential Proxy       | Both   | `layers/70-agents/74-ai-infra/credential-proxy.nix` | Host-Side Credential Injection Proxy & Default-Deny Egress Gate |
| **8123** | Home Assistant         | luffy  | `layers/20-services/27-automation/home-assistant.nix` | Smart Home Automation Hub       |
| **8124** | ClickHouse HTTP (Langfuse) | luffy | `layers/20-services/26-monitoring/langfuse.nix` | Loopback-only Langfuse MIT Core TSDB (container `:8123`) |
| **8191** | FlareSolverr           | luffy  | `layers/20-services/23-media/flaresolverr.nix`    | Prowlarr Cloudflare Proxy       |
| **8384** | Syncthing Web GUI      | Both   | `layers/20-services/25-data/syncthing.nix`         | Syncthing Web Management UI     |
| **8428** | VictoriaMetrics        | luffy  | `layers/20-services/26-monitoring/monitoring.nix` | Single-node TSDB                |
| **8429** | vmalert                | luffy  | `layers/20-services/26-monitoring/monitoring.nix` | VictoriaMetrics Alerting Engine |
| **8443** | HTTPS Alt 1            | luffy  | `machines/luffy/default.nix`                       | Secondary TLS Ingress           |
| **8444** | Element Web            | luffy  | `machines/luffy/default.nix`                       | Matrix Client Web App           |
| **8686** | Lidarr                 | luffy  | `layers/20-services/23-media/media-stack.nix`     | Music Collection Manager        |
| **8765** | NFP Todo Web (disabled)| Both   | `layers/40-desktop/48-rofi/todo-system.nix`       | Disabled by default (`enableWebUi = false`); superseded by Unified Command Center `:3102` Kanban |
| **8766** | AgentaFlow Books MCP   | luffy  | `layers/20-services/27-automation/agentaflow-gateway.nix` | Autonomous Books Factory FastMCP Server (`agentaflow-books-mcp.service`) |
| **8787** | Readarr                | luffy  | `layers/20-services/23-media/media-stack.nix`     | Book Collection Manager (ARTEX container `:8787` remapped to `:8790` to avoid collision) |
| **8790** | ARTEX WebUI & `/mcp`   | luffy  | `layers/20-services/27-automation/artex.nix`      | Autonomous Pentest Panel (`artex.nfp.nix`, container `:8787`, `tailscale0`/`127.0.0.1`, LLM -> `:4005/v1`) |
| **8791** | ARTEX Recording Proxy  | luffy  | `layers/20-services/27-automation/artex.nix`      | Traffic Capture MITM Proxy (container `:8788`, strictly `127.0.0.1`) |
| **8880** | Hermes Live Voice      | Both   | `layers/70-agents/71-harness/hermes/hermes-live-voice.nix` | Real-time Voice Gateway |
| **8888** | SearXNG                | luffy  | `layers/20-services/27-automation/`               | Meta Search Engine              |
| **8889** | OTel Collector Metrics | Both   | `layers/20-services/26-monitoring/telemetry.nix`  | Internal Prometheus metrics (moved off `:8888` to avoid SearXNG collision) |
| **8989** | Sonarr                 | luffy  | `layers/20-services/23-media/media-stack.nix`     | TV Series Management            |
| **9000** | Authentik Web / OIDC   | luffy  | `layers/20-services/21-networking/authentik.nix`  | Identity Provider & SSO Gateway |
| **9100** | Node Exporter          | Both   | `layers/20-services/26-monitoring/`                | Node Hardware Stats Daemon      |
| **9115** | Blackbox Exporter      | luffy  | `layers/20-services/26-monitoring/`                | HTTP Probe Exporter             |
| **9119** | Hermes Dashboard (disabled) | Both | `layers/70-agents/71-harness/hermes/dashboard.nix`| Disabled (`enable = false`); superseded by Unified Command Center `:3102` |
| **9187** | Postgres Exporter      | Both   | `layers/20-services/26-monitoring/`                | PostgreSQL Database Metrics     |
| **9377** | Camofox Browser        | Both   | `layers/20-services/24-communication/camofox-browser.nix` | Anti-Detection Browser CDP (anti-bot/multi-account) |
| **9443** | Authentik HTTPS        | luffy  | `layers/20-services/21-networking/authentik.nix`  | Authentik HTTPS / Outpost       |
| **9586** | WireGuard Exporter     | Both   | `layers/20-services/26-monitoring/`                | WireGuard Mesh VPN Metrics      |
| **9696** | Prowlarr               | luffy  | `layers/20-services/23-media/media-stack.nix`     | Indexer Proxy Manager           |
| **9898** | Langfuse Exporter      | luffy  | `layers/20-services/26-monitoring/monitoring.nix` | Custom Langfuse Metrics Exporter|
| **10200**| Wyoming Piper          | Both   | `layers/70-agents/72-voice/wyoming.nix`           | Wyoming TTS Endpoint            |
| **10300**| Wyoming Whisper        | Both   | `layers/70-agents/72-voice/wyoming.nix`           | Wyoming STT Endpoint            |
| **10400**| Wyoming OpenWakeWord   | Both   | `layers/70-agents/72-voice/wyoming.nix`           | Wyoming Wake Word Endpoint      |
| **11434**| Ollama (CUDA)          | sanji  | `layers/70-agents/74-ai-infra/ollama.nix`         | Local CUDA LLM Inference (`pkgs.ollama-cuda`, `nfp.services.ollama.host = "sanji"`) |
| **13378**| Audiobookshelf         | luffy  | `layers/20-services/23-media/nixarr.nix`          | Audiobooks & Podcasts Server    |
| **19999**| Netdata                | Both   | `layers/20-services/26-monitoring/`               | Real-time 1s Host Telemetry (replaces purged Glances) |
| **20127**| Jev Router Pre-Flight (disabled) | Both | `layers/70-agents/78-llm-routers/jev.nix` | Disabled (`enable = false`); superseded by `:4005` -> `:20128` |
| **20128**| ExtremeRouter          | luffy  | `layers/70-agents/78-llm-routers/extreme-router.nix` | Primary LLM router (`127.0.0.1` + `tailscale0` only, OTel -> `:4318`) |
| **20129**| OmniRoute (disabled)   | luffy  | `layers/70-agents/78-llm-routers/omniroute.nix`   | Disabled (`enable = false`); kept on disk |
| **20130**| Jev Engine             | Both   | `layers/70-agents/70-jev/jev-engine.nix`          | Jev System-1 decision & email triage daemon |
| **20131**| Lead Triage Webhook    | luffy  | `layers/20-services/22-ai/lead-triage-webhook.nix`| Inbound lead qualification webhook |
| **20132**| Jev Metrics Exporter   | luffy  | `layers/20-services/26-monitoring/jev-exporter.nix`| Jev System-1 Prometheus exporter |
| **21027**| Syncthing Discovery    | Both   | `layers/20-services/25-data/syncthing.nix`         | Syncthing UDP Discovery         |
| **21116**| RustDesk Signal        | luffy  | `layers/20-services/24-communication/rustdesk.nix`| Remote Desktop Signaling        |
| **22000**| Syncthing Sync         | Both   | `layers/20-services/25-data/syncthing.nix`         | Syncthing Peer Transfer Port    |
| **23373**| Beeper Desktop API/MCP | sanji  | `layers/60-gui-programs/68-communication/beeper.nix`| Beeper local REST API & MCP Server |
| **25600**| Komga                  | luffy  | `layers/20-services/26-monitoring/`                | Comic & Manga Server            |
| **29317**| Mautrix WhatsApp       | luffy  | `layers/20-services/24-communication/`             | WhatsApp Matrix Bridge          |
| **29318**| Mautrix Signal         | luffy  | `layers/20-services/24-communication/`             | Signal Matrix Bridge            |
| **32768**| Spacedrive             | luffy  | `machines/luffy/containers.nix`                    | Distributed File Manager        |
| **32775**| Crawl4AI               | luffy  | `layers/00-cyberia/01-docs/services.md`            | Static web scraping (when enabled) |
| **32784**| MaxKB                  | luffy  | `layers/20-services/26-monitoring/`                | Knowledge Base AI System        |
| **32790**| SimStudio              | luffy  | `machines/luffy/containers.nix`                    | Multi-agent Workflow Sandbox    |
| **51820**| WireGuard VPN          | Both   | `clan.nix`                                         | Encrypted Mesh VPN Port         |

---

## Retired / Superseded Services

| Port | Service | Status | Notes |
|:----:|:--------|:-------|:------|
| 3001 | FreeLLMAPI | Retired | Replaced by `ExtremeRouter (:20128)` + `OmniRoute (:20129)` |
| 8083 | FreeLLMPool | Retired | Replaced by `ExtremeRouter (:20128)` |
| 8090–8093 | Kong / EverOS | Retired | Superseded by `ExtremeRouter` & `brain-service`/`honcho` |
| 8094 | ContextForge | Retired | EverMind `@evermind-ai/context-forge` decommissioned 2026-11-30 |
| 8789 | Headroom Proxy | Retired (opt-in) | Disabled by default to prevent double compression before `:20128` |
| 32776 | Skyvern | Retired | Redundant with `Crawl4AI (:32775)` and `CamoFox (:9377)` |

---

## Fleet Port Rules

1. **Before adding a new service**, check this file for the desired port.
2. **Default ports** (e.g., 3000, 8080, 8000) are often claimed — always verify.
3. **Document immediately** when assigning a port to a new service.
4. **Services should use the same port across machines** — use module defaults, don't override per-machine.
5. **Prefer high ports** (8000+) for custom services to avoid system conflicts.
6. **Media band 7100–7199 reserved** for user-data media services (`CalibreWeb :7119`, `Jellystat :7120`).
