# NFP Services Reference

> **Last updated:** 2026-12-27  
> Ports, URLs, and runtime architecture for active services across the fleet (`luffy`, `sanji`, `chopper`).  
> For visual architecture diagrams and daily workflows, see [`docs/architecture/01-system-topology.md`](../../../docs/architecture/01-system-topology.md) and [`docs/OPERATING_PLAYBOOK.md`](../../../docs/OPERATING_PLAYBOOK.md).

## Machine Roles

| Machine | LAN IP | Tailnet DNS | Role | Active Services |
|---------|--------|-------------|------|-----------------|
| **luffy** (X299 Homelab, 62 GiB) | 192.168.1.54 | `luffy.nfp.nix` (`100.64.0.3`) | Headscale control plane + AdGuard (`100.64.0.3:53`), AI Control Plane, Memory Plane, Observability & Media Hub | Unified Command Center (`:3102` / `gate.nfp.nix`), Inline Circuit Breakers (`:4005`), ExtremeRouter (`127.0.0.1:20128`), Pi Durable (`:8089`), Hermes (`:8085`, `:8880`), Honcho (`:8000` + Redis `:6379`), GBrain (`:8012`), OTel Collector (`:4318`/`:8889`), Langfuse MIT Core (`:3005` + ClickHouse `:8124`), VictoriaMetrics (`:8428`), Loki (`:3100`), Grafana (`:3008`), `ntfy-sh` (`:8099`), Credential Proxy (`:8115`), Caddy, Authentik (`:9000`/`:9443`), Matrix (`:8008`), PostgreSQL 16 (`:5432`), `*arr`/media |
| **sanji** (Dell Precision 7680, 16 GiB) | 192.168.1.68 | `sanji.nfp.nix` (`100.64.0.6`) | Mobile workstation, local CUDA inference, interactive coding & PTY monitoring (`--accept-dns=true`) | Ollama CUDA (`:11434`), `herdr` live PTY monitor, AGY (`1.5.29` worktrees + `agy acp`), Hermes CLI/gateway (`:8085`, `:8880`), Pi Durable client/worker (`:8089`), Credential Proxy (`:8115`), Jev Engine (`:20130`), `voxtype-onnx`, `approval-ui.py` -> `luffy:3102` |
| **chopper** (Pixel 10 Pro XL) | — | `chopper.nfp.nix` (`100.64.0.2`) | Mobile operator & urgent push receiver | Tailnet PWA (`https://gate.nfp.nix`), urgent push pings via Matrix / `ntfy-sh` / Telegram |

> *Retired hosts*: `z0r0` retired 2026-12-11 (hardware merged into `luffy`; `archive/machines/z0r0`), `nami` decommissioned 2026-10-14 (`archive/machines/nami`).  
> *Disabled-by-default legacy UIs/daemons (kept on disk, `enable = false`)*: `nfp-gate :3103`, `hermes-dashboard :9119`, `jarvis-pwa :8096` (on `sanji`), `nfp-todo-web :8765`, `omniroute :20129`, `nfp-jev-classifier :20127`, `headroom-proxy :8789`, `brain-service :8010`, `polyfloor :7777`, `paperclip :3101`, `aionui :3006`, `mission-control :3099`, `gno :3456`, `hermes-workspace :3000`.

---

## sanji Services (Workstation & Local CUDA Inference)

| Port | Service | URL | Notes |
|------|---------|-----|-------|
| 53 | *AdGuard via Tailnet* | `http://luffy.nfp.nix:53` | Headscale MagicDNS (`100.64.0.3:53`) |
| 4318 | OTel Collector (HTTP OTLP) | `http://127.0.0.1:4318` | Forwards spans/metrics/logs to `luffy`; internal metrics on `:8889` |
| 8085 | Hermes Agent Gateway (`v1.1.1+`) | `http://127.0.0.1:8085` | Conversational front door & `SKILL.md` loop |
| 8089 | Pi Durable (`@earendil-works/pi-durable@1.12.0`) | `http://127.0.0.1:8089/healthz` | Durable TypeScript workflow worker |
| 8115 | Credential Injection Proxy | `http://127.0.0.1:8115` | Default-deny egress & `__CRED_*__` placeholder swap |
| 8880 | Hermes Live Voice / Starvox-64 | `http://sanji.nfp.nix:8880` | Decoupled AsyncVoice (`starvox-64 speak`) |
| 9377 | CamoFox Browser | `http://127.0.0.1:9377` | Anti-detection headless browser CDP |
| 11434 | Ollama (CUDA) | `http://sanji.nfp.nix:11434` | RTX 1000 Ada local inference (`nfp.services.ollama.host = "sanji"`) |
| 20130 | Jev Engine | `http://127.0.0.1:20130` | Deterministic System-1 email & discriminative triage |
| 23373 | Beeper Desktop API/MCP | `http://127.0.0.1:23373` | Local Beeper REST/MCP bridge |

---

## luffy Services

### AI Control Plane, Memory & Observability (Tailnet-Only)

| URL / Endpoint | Backend Port | Service | Auth / Binding |
|----------------|-------------|---------|----------------|
| `https://gate.nfp.nix` | 3102 | **Unified Command Center** (Eva telemetry UI, WS `hello -> snapshot -> deltas`, Memos, `/steer`, Kill Switch, Spend, Memory Hygiene) | Tailnet + Authentik `forward_auth` (local/tailnet CLI & alert clients hit `:3102` directly) |
| `http://luffy.nfp.nix:4005/v1` | 4005 | **Inline Circuit Breakers & Guardrails** (`$3/$15` caps, `2.5x/5x` velocity, 3-retry halt, `POST /v1/global-pause`) | Tailnet/loopback; fronts ExtremeRouter (`127.0.0.1:20128`) |
| `http://127.0.0.1:20128` | 20128 | **ExtremeRouter** (`gateway.backend = "extremerouter"`) | Loopback + `tailscale0` only (LiteLLM `:4000` kept buildable for Repo 2) |
| `http://luffy.nfp.nix:8089` | 8089 | **Pi Durable Daemon** (Memos, sole `todo.md` watcher, Observation Masking) | Tailnet/loopback |
| `http://luffy.nfp.nix:8000` | 8000 | **Honcho** (Layer 2 dialectic memory on `tier-fast`, Redis `:6379`) | Loopback + `tailscale0` only |
| `http://luffy.nfp.nix:8012` | 8012 | **GBrain (MIT)** (Layer 3 SQLite WAL + FTS5 + 2-tier Calibre isolation) | Loopback + `tailscale0` only |
| `http://luffy.nfp.nix:4318` | 4318 | **OTel Collector** (internal metrics `:8889`) | Routes GenAI spans to Langfuse `:3005`, metrics to VictoriaMetrics `:8428`, logs to Loki `:3100` |
| `https://langfuse.nfp.nix` | 3005 | **Langfuse MIT Core** (ClickHouse `:8124`, exporter `:9898`, zero `/ee`) | Tailnet + Authentik/Langfuse login |
| `https://grafana.nfp.nix` | 3008 | **Grafana** (VictoriaMetrics `:8428` + Loki `:3100` + Netdata `:19999`) | `admin` / sops `grafana_admin_password` |
| `https://ntfy.nfp.nix` | 8099 | **ntfy-sh** (hardened `auth-default-access = deny-all`) | Token auth; receives urgent-only Command Center push pings |
| `http://127.0.0.1:8115` | 8115 | **Credential Injection Proxy** | Loopback; default-deny sandbox egress gate |
| `http://127.0.0.1:8766` | 8766 | **AgentaFlow Books MCP** (`agentaflow-books-mcp.service`) | Loopback FastMCP server |

### Web Services (via Caddy reverse proxy)

| URL | Backend Port | Service | Default Login |
|-----|-------------|---------|---------------|
| `https://lovelain.duckdns.org` | 3007 | Homepage Dashboard | See widgets below |
| `https://adguard.lovelain.duckdns.org` | 3002 | AdGuard Home | Configured via sops/first login |
| `https://n8n.lovelain.duckdns.org` | 5678 | n8n workflow | Set on first login |
| `https://vault.lovelain.duckdns.org` | 8222 | Vaultwarden | Register first account (becomes admin) |
| `https://spotify.lovelain.duckdns.org` | 3457 | Your Spotify | Set on first login |
| `https://headscale.lovelain.duckdns.org` | 8086 | Headscale | CLI `headscale` on luffy |
| `https://matrix.lovelain.duckdns.org` | 8008 / 8443 | Matrix Synapse | Admin: `t0psh31f` |
| `https://element.lovelain.duckdns.org` | 8444 | Element Web | Login via Matrix |
| `https://crawl4ai.nfp.nix` | 32775 | Crawl4AI | Tailnet-only (no public WAN route) |
| `https://simstudio.lovelain.duckdns.org` | 32790 | Sim Studio | Tailnet/Caddy |
| `https://maxkb.lovelain.duckdns.org` | 32784 | MaxKB | Set on first login |
| `https://spacedrive.lovelain.duckdns.org` | 32768 | Spacedrive | Tailnet/Caddy |
| `https://kavita.lovelain.duckdns.org` | 5050 | Kavita e-reader | Set on first login |
| `https://calibre.nfp.nix` | 7119 | Calibre-Web | Tailnet-only e-book reader |

### Direct Port Access (luffy LAN / Tailnet)

| Port | Service | Auth / Notes |
|------|---------|--------------|
| 22 | SSH | User `t0psh31f` via SSH key |
| 53 | AdGuard DNS | Tailnet + LAN DNS |
| 3007 | Homepage Dashboard | Widgets configured via sops |
| 5000 | Harmonia (Nix binary cache) | LAN/Tailnet signed binary cache |
| 5432 | PostgreSQL 16 (`luffy` only; disabled on `sanji`) | `scram-sha-256` / peer auth (`max_connections=250`, `shared_buffers=4GB`); backs Langfuse, Honcho, Authentik, GBrain, homelab DBs |
| 5678 | n8n | Set on first login |
| 8008 | Matrix Synapse (internal) | Token auth; urgent push ping target |
| 8084 | Paperless-ngx | Document archive |
| 8096 | Jellyfin | Media server (`luffy` only; `jarvis-pwa` disabled on `sanji`) |
| 8123 | Home Assistant | Smart home hub |
| 8222 | Vaultwarden | Password vault |
| 8888 | SearXNG | Meta search engine |
| 9000 / 9443 | Authentik | Identity Provider & SSO `forward_auth` |
| 19999 | Netdata | Real-time 1s host telemetry |

### Media Services (luffy)

| Port | Service | Auth / Location |
|------|---------|-----------------|
| 7878 | Radarr | API key in `/var/lib/radarr` |
| 8787 | Readarr | API key in `/var/lib/readarr` |
| 8989 | Sonarr | API key in `/var/lib/sonarr` |
| 9696 | Prowlarr | API key in `/var/lib/prowlarr` |
| 6767 | Bazarr | Subtitle manager |
| 8686 | Lidarr | Music manager |
| 8096 | Jellyfin | Media playback |
| 7119 | Calibre-Web | E-book library |
| 13378 | Audiobookshelf | Audiobooks & podcasts |
| 8098 | RomM | ROM manager |
| 8095 | qBittorrent | Download client |
| 6800 | Aria2 RPC | Auto-generated secret |
| 8081 | SABnzbd | Usenet client |

### Mautrix Bridges (luffy — Matrix <-> Chat)

| Port | Bridge | Port | Bridge |
|------|--------|------|--------|
| 29317 | WhatsApp | 29318 | Signal |
| 29319 | Facebook | 29320 | Google Chat |
| 29327 | Twitter | 29328 | Telegram |
| 29330 | Instagram | 29334 | Discord |
| 29335 | Slack | 29336 | Google Messages |

---

## Hermes Agent (`sanji` & `luffy` — `v1.1.1+`)

| Endpoint | Port | Purpose |
|----------|------|---------|
| MCP Gateway | 8085 | Conversational front door & tool orchestration |
| Live Voice (Starvox-64) | 8880 | Decoupled AsyncVoice (`starvox-64 speak`) |
| CamoFox Browser | 9377 | Anti-detection headless browser |
| Legacy Dashboard | 9119 | **Disabled** (`enable = false`; superseded by Unified Command Center `:3102`) |

Declarative `/etc/hermes/config.yaml` enforces subagent bounds (`max_spawn_depth: 1`, `max_concurrent_children: 3`, `child_timeout_seconds: 600`, `subagent_auto_approve: false`, `memory.write_approval: true`), while mutable `state.db`, `MEMORY.md`, `USER.md`, and `SKILL.md` live under `/persist/var/lib/hermes`.

---

## Credential Management

| Source | Format | How to Read |
|--------|--------|-------------|
| **Clan vars** (preferred for all new services) | Nix-defined + sops backend | `clan vars list <machine>` |
| **sops secrets** (`external_services.yaml`) | Encrypted at rest | `sops layers/00-cyberia/03-treasure/secrets/external_services.yaml` |
| **Credential Injection Proxy (`:8115`)** | Runtime `__CRED_*__` placeholder swap | Sandboxes never receive raw API/SSH secrets |

---

## Quick Verification Commands

```bash
# Check active agent control plane on luffy
systemctl status agent-oversight agent-guardrails pi-durable extreme-router honcho gbrain

# Verify ports and configuration drift
./layers/00-cyberia/06-scripts/check-ports-drift.sh
./layers/00-cyberia/06-scripts/nfp-check.sh eval all

# Inspect open sockets
ss -tlnp
```

## CLI-Only Tools & Harnesses

| CLI Tool | Purpose | Primary Location | Command |
|----------|---------|------------------|---------|
| **AGY (`1.5.29`)** | Unmodified surgical coding worker (worktrees + `agy acp`) | `layers/70-agents/71-harness/agy-worktree-adapter.py` | `agy` / `docs/agy-acp.md` |
| **`herdr`** | Daily live PTY / tmux agent monitoring TUI | `layers/70-agents/71-harness/herdr.nix` | `herdr` |
| **Hermes CLI** | Hermes autonomous agent CLI (`v1.1.1+`) | `layers/70-agents/71-harness/hermes/` | `hermes` |
| **OpenCode** | Opt-in terminal AI agent | `layers/70-agents/71-harness/opencode.nix` | `opencode` |
| **Claude Code** | Opt-in Anthropic CLI agent | `layers/70-agents/71-harness/claude-code.nix` | `claude` |
| **clan** | Clan machine deployment CLI | `flake.nix` | `clan machines update` |
