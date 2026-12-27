# NFP Agentic Layer Overhaul — Phase 0 Forensic Audit & ADRs

> **Audit Date:** 2026-12-25  
> **Baseline Commit:** `cc5ab1ab` (`main`) on host `luffy` (`100.64.0.3`)  
> **Scope:** Complete forensic inventory of `/home/t0psh31f/Clan/NFP`, conflict-elimination matrix, Architecture Decision Records (ADRs), and clean boundary specification for commercial Repo 2 (`../agent-os-flake`).  
> **Status:** **PHASE 0 STOP GATE** — Zero application code modified. Awaiting operator approval before creating `feat/agentic-layer-overhaul` and executing Phase 1.

---

## 1. Executive Summary & Live Fleet Baseline

NFP currently operates a two-host NixOS Clan fleet plus one mobile node:
- **`luffy` (`100.64.0.3`, X299 i9-9980XE, 62 GiB RAM, Quadro P620, 6 TB `/Vegapunk_Records`)**: Primary homelab server, Nix binary cache, PostgreSQL 16 + pgvector host, AI control plane, media/PKB hub, and local desktop.
- **`sanji` (`100.64.0.6`, Dell Precision 7680, i7-13850HX, 16 GiB RAM, RTX 1000 Ada)**: Mobile workstation, local GPU inference (`ollama`, `magnitude`), and `inputs.jarvis` dogfooding host.
- **`chopper` (`100.64.0.2`, Pixel 10 Pro XL)**: Mobile Termux/Shizuku node (`phone-mcp`).
- **Retired / Staged**: `z0r0` (retired 2026-12-11, archived in `archive/machines/z0r0`), `nami` (retired 2026-10-14, no archive), `franky` (staged in `staged/machines/franky`).

### Critical Forensic Findings Driving This Overhaul
1. **Severe Agent & Harness Sprawl (25+ Overlapping Coding Agents)**: `71-harness/`, `79-skills/ai-packages.nix`, and `79-skills/llm-agents-catalog.nix` simultaneously install/configure `antigravity`, `pi`, `hermes`, `opencode`, `claude-code`, `codex`, `aider-chat`, `crush`, `dsh`, `kiro-cli`, `gitlab-duo`, `nod`, `herdr`, `kilocode-cli`, `goose-cli`, `kimi-code`, `letta-code`, `localgpt`, `mistral-vibe`, `opencode2`, `openfang`, `prime-agent`, `qoder-cli`, `bb-app`, `freebuff`, `jcode`, `librechat`, `cherry-studio`, `lmstudio`, and `nextjs-ollama-llm-ui`.
2. **Active Runtime Races, Broken Loops & Dead Stubs**:
   - `hermes-ratchet.service` (running on **both** `luffy` and `sanji`) directly races with `pi-durable-daemon.py` over `## Hermes` / `@hermes` tasks in `todo.md` and runs forbidden local `nix eval` on `sanji`.
   - `executor.service` (`:8105`, unregistered) runs a fake `python3 -m http.server 8105` on an empty directory on **both** hosts.
   - `polyfloor.service` (`:7777`, >1 GiB) runs on **both** hosts despite docs claiming `luffy`-only.
   - `pi-durable-daemon.py` (`:8089`) is a custom Python `asyncio` wrapper around `pi` CLI, NOT `@earendil-works/pi-durable` (TypeScript MIT), while `pi-durable-runner.service` (`:8766`) is an unrelated FastMCP server running out of mutable `~/Projects/Autonomous_Income/Books/.venv`.
   - `hermes-agent` is pinned to `v1.0.6` (34 commits behind target `v1.1.1+`), lives in `71-harness/hermes/` under stale namespace `options.layers.layer-76.hermes`, and has a `hermes-migrate` activation script that overwrites `model.default = "Free"` fighting `/etc/hermes/config.yaml`.
   - Fake/orphan scripts: `oncall_agent.py` (appends dummy comment to `damage_control.py`), `ui_replicator.py` (fakes hill-climbing via `touch render.png`), `news_curator.py` (orphan), `hermes-evaluator.nix` (unused), `asr-tts/agent.py` (broken prototype), `mistral-mcp.nix` (placeholder `AAAA` hashes), `telemetry-mcp.json` (no server on `:8097`).
3. **4 Overlapping LLM Proxies & Broken Router Wiring**:
   - Active simultaneously: `ExtremeRouter` (`luffy:20128`), `OmniRoute` (`sanji:20128`, fork/sibling via `podman-compose` writing decrypted secrets to `/var/lib/omniroute/.env`), `nfp-jev-classifier` (`:20127` on both; missing `import subprocess` causing silent `NameError`!), and `headroom-proxy` (`luffy:8789`, explicitly enabled in `machines/luffy/default.nix:291` causing double compression!).
   - `extreme-router-combos.py` and `fleet-eval-optimizer.py` mutate ExtremeRouter's internal SQLite DB directly (the latter while live!).
   - `claude-code.nix` and `codex.nix` default to `luffy:20129` (disabled OmniRoute).
   - `ollama.nix` ignores `acceleration = "cuda"` on `sanji` (hardcodes `pkgs.ollama-vulkan`) and competes with `magnitude-inference` (`:11436`) for RTX 1000 Ada VRAM.
4. **4 Fragmented Memory Substrates with Broken APIs**:
   - `brain-service` (`luffy:8010`, LlamaIndex + pgvector): `brain_remote_mcp.py` sends `{"content": ...}` to `/remember` which requires `text` (guaranteed HTTP 422), omits `BRAIN_API_KEY`, `brain_chat` discards filtered nodes, and `_brain-mcp-wrapper.nix` hardcodes `127.0.0.1:11434`.
   - `honcho` (`luffy:8000` + dedicated `honcho-redis :6379`): `AUTH_USE_AUTH="false"` on global firewall, no LLM API key wired.
   - `memory-vault` (15m git auto-commit duplicating Syncthing) + `memory-governance` (no-op shell check).
   - `gno` (`:3456`, disabled `:latest` OCI).
   - `.agents/memory/playbook.md` bloated/corrupted to 805 lines / 131 KB of duplicate `2026-12-16` entries.
5. **Blackholed OTel Telemetry & Langfuse EE License Exposure**:
   - `layers/20-services/26-monitoring/telemetry.nix` exports all OTel pipelines on `luffy` **only to `debug = {}`** (all traces/metrics/logs are dropped!), and opens TCP `8888` colliding with `searxng`.
   - `extreme-router.nix` & `router-secrets.nix` send `Authorization=Bearer` to Langfuse `/api/public/otel` instead of required `Basic base64(pk:sk)`.
   - `monitoring.nix`'s `langfuse-exporter` (`:9898`) queries Postgres `traces`/`observations` tables removed in Langfuse v3/v4 (moved to ClickHouse `:8124`).
   - `langfuse.nix` runs standard `ghcr.io/langfuse/langfuse:4` (bundles dual-licensed `/ee` modules) and sits in `73-memory/` instead of observability.
6. **3+ Overlapping Approval Queues & 7+ Overlapping Control UIs**:
   - Approval queues split across `nfp-gate :3103`, `agent-oversight :3102` (Grill-Me Decision Inbox + HITL cards), legacy `~/.local/share/nfp-alerts/pending_approvals`, and `jarvis-pwa` (`sanji:8096`).
   - Active control UIs: `agent-oversight :3102`, `nfp-gate :3103`, `hermes-dashboard :9119`, `hermes-workspace :3000`, `polyfloor :7777` (both hosts), `nfp-todo-web :8765` (both hosts), `jarvis-pwa :8096` (`sanji`), `sim-studio-ui :32790` (`luffy`).
7. **Critical Security & Secret-Hygiene Exposures**:
   - **Plaintext LUKS and root passwords** committed in `layers/00-cyberia/01-docs/agent-onboarding.md:266,356-357`.
   - Unauthenticated global firewall openings on `honcho :8000`, `omniroute :20128`, `lead-triage-webhook :20131`, `ntfy-sh :8099` (`read-write`), `jev-exporter :20132` (runs as `root`), `hermes-workspace :3000`, and `ai-packages.nix` (`:3004`).
   - Decrypted secrets written to persistent disk in `/var/lib/omniroute/.env`.
   - `damage_control.py` creates `active_overrides` table but never checks it; Postgres `pg_hba.conf` trusts loopback for `brain_db`/`polyfloor`/`paperclip`.
8. **Severe Documentation Drift**:
   - Top-level `docs/` does not exist; 20+ conflicting port definitions across `ports.md`, `services.md`, `agent-layers.md`, `observability-coverage-matrix.md`, and `70-agents/*/README.md`.
   - `77-dash-desk-ui/README.md` is 100% obsolete; `76-orchestrators/README.md`, `74-ai-infra/README.md`, `73-memory/README.md`, `78-llm-routers/README.md` all cite deleted modules or wrong ports.
   - 57 upstream Clan PDFs (17 MB, including case-duplicate `vars.pdf`/`Vars.pdf`) sit in `01-docs/Clan-Docs/`.

---

## 2. Current Use-Case Inventory (Zero-Loss Preservation Contract)

Every real NFP workflow below is explicitly accounted for so zero required functionality is lost during the overhaul.

### A. Non-Agentic Core Infrastructure (UNTOUCHED / PRESERVED 100%)
| Domain | Concrete Workflows & Services | Target Disposition |
| :--- | :--- | :--- |
| **Clan Fleet & Provisioning** | `clan machines update` (`luffy`, `sanji`, staged `franky`), `clan.core.vars` + `sops-nix`, `nfp-installer-iso`, `nfp-check.sh` (`sanji -> luffy` remote eval offload), `clan-update-watch.sh`, `nfp-doctor.sh` | **KEEP** (fix stale `z0r0`/`nami` refs in `deploy.sh`, `validate-*.sh`, `nfp-doctor.sh`) |
| **Impermanence & Boot** | LUKS + Btrfs `@root` rollback, `session-resilience.nix` (`util-linux`/`getty` GC pinning), `nix-safe-gc`, `restic` + restore drill, `hardening.nix` (`clamav`, kernel sysctls) | **KEEP** |
| **Mesh, DNS, Ingress & SSO** | Headscale (`:8086`) + Headplane (`:3050`) `nfp.nix`, Tailscale + `sing-box` SOCKS (`:1080`), AdGuard (`:53`/`:3002`), Caddy WAN/Tailnet, Authentik SSO (`:9000`/`:9443`), LoveLain Guest Portal | **KEEP** |
| **Binary Cache & CI** | Harmonia (`:5000`) + `nixos-passthru-cache`, `treefmt-nix`, `deadnix`, `statix`, `layer-numbering-check` | **KEEP** |
| **Desktop & Dev Environment** | Layer 30 (`noctalia`, `nixarchy-rise`, `end4`), Layer 40 (`umbriel`, `hyprland`, `niri`), `vicinae`, `nixvim`/Yazelix/`zellij`/`yazi`, browsers (`brave`, `librewolf`, `camofox`), gaming, security tools | **KEEP** |
| **Media, Library & Storage** | `nixarr`/`*arr`, Jellyfin (`:8096`), Navidrome/`slskd`/Feishin, Calibre-Web (`:7119`), Kavita (`:5050`), Audiobookshelf (`:13378`), Komga (`:25600`), RomM (`:8098`), Immich, Syncthing, Buffalo NAS, `storage-organizer` | **KEEP** |
| **Self-Hosted Apps & Bridges** | PostgreSQL 16 (`:5432`), Vaultwarden (`:8222`), Nextcloud (`:6380`), Paperless-ngx (`:8084`), Karakeep (`:3012`), SearXNG (`:8888`), Home Assistant (`:8123`), `n8n` (`:5678`), Matrix Synapse (`:8008`) + Element + Mautrix + `signal-cli-daemon`, Medusa, Novu, RustDesk | **KEEP** (harden `ntfy-sh :8099`, tune Postgres `max_connections`/`shared_buffers`) |
| **Core Monitoring** | VictoriaMetrics (`:8428`), `vmalert`, Loki (`:3100`), Grafana (`:3008`), Alloy, Netdata (`:19999`), Homepage (`:3007`) | **KEEP** (fix `telemetry.nix` exporters, `langfuse-exporter`, and OTel `:8888` port collision) |

### B. Real Agentic & Domain Automation Workflows (PRESERVED & RE-ARCHITECTED ON CLEAN 3-AGENT STACK)
| # | Workflow | Today's Implementation | Clean Target Owner |
| :-: | :--- | :--- | :--- |
| 1 | **Conversational Front Door & Cross-Channel Dictation** | Hermes (`:8085`, CLI, Matrix/Discord/Signal, Camoufox) | **Hermes Agent v1.1.1+** (Plane 1) |
| 2 | **Two-Way Voice & GLaDOS Vocalization** | `Starvox-64` (`:8880`), `starvox-response-channel.py` (Quickshell VAD popup), `wyoming-faster-whisper` (`luffy:10300`), `voxtype-onnx` PTT | **Decoupled Voice Module** (Plane 1 optional AsyncVoice / Starvox-64 adapter; fix `0.0.0.0:8880` bind & unify `starvox-64 speak`) |
| 3 | **24/7 Durable Multi-Step Missions & Scheduled Cycles** | `agent-oversight` timers (`hermes-6h-summary`, `promo-hunter`, `affiliate-hunter`, `books-pipeline`, `freelance-hunter`, `web-builder`), `pi-crypto-cycle`, `hermes-ratchet` | **Pi Durable (`@earendil-works/pi-durable`, TS MIT)** (Plane 2) — single crash-safe workflow kernel with SQLite WAL + Background Owner/Reporter tasks + Memo approval gates |
| 4 | **Surgical Repo Coding, Refactoring & Verification** | Mix of `antigravity`, `opencode`, `claude-code`, `codex`, `pi`, `aider` | **Unmodified `agy` CLI / ACP** (Plane 3) inside isolated git worktrees + independent Evaluator verification gate |
| 5 | **Unified HITL Approval, KYC, Ephemeral Secrets, Decision Inbox & Oversight** | Split across `nfp-gate :3103`, `agent-oversight :3102`, `approval-ui.py`, `jarvis-pwa :8096`, legacy A2UI cards | **Unified Command Center** (Plane 4, single pane of glass on `:3102` + `gate.nfp.nix` alias) using `hello -> snapshot -> deltas` WebSocket + Pi Durable Memos + desktop SSE/WS popup watcher |
| 6 | **Multi-Agent Shared Todo Blackboard** | `nfp-todo` (`~/Notes/EverOS/todo.md`, Rofi `Super+.`, MCP, `:8765`) | **KEEP & WRAP** as MCP tool + Command Center view (strictly eliminating the `pi-durable` vs `hermes-ratchet` polling race) |
| 7 | **PKB Book/Doc RAG & Longitudinal User Memory** | `brain-service :8010` (208+ Calibre books) + `honcho :8000` + `memory-vault` | **Unified 4-Layer Memory Plane** (Layer 1 cache-frozen prefix, Layer 2 Observation Masking + pre-rot compaction, Layer 3 **GBrain MIT** on host Postgres+pgvector + optional **Zep/Graphiti Apache-2.0**, Layer 4 Write-Admission Firewall + Sleep-Time Consolidation). Migrate Calibre book corpus & user facts cleanly before retiring `brain-service` & `honcho`. |
| 8 | **Zero-Token Pre-Flight Triage & Domain Pipelines** | `jev-engine :20130`, `email-triage-daemon` (`sanji` 5m), `fs-organizer-daemon`, `recovery-organizer`, `book-vault-purifier`, `lead-triage-webhook :20131`, `ad-hook-miner`, `agentaflow-gateway :8402` + Books FastMCP (`:8766`) | **KEEP & WRAP** `jev-engine :20130` strictly as a discriminative System-1 classifier service (NOT an OpenAI chat proxy!); migrate `damage_control.py` into the Phase 1 deterministic runtime guard; keep NFP business vertical pipelines private in NFP (never exported to Repo 2). |
| 9 | **Scoped MCP Tool Catalog & Hardware Bridges** | `mcptoon` + `server-catalog.nix` (`mcp-nixos`, `github`, `chopper-phone`, `vaultwarden`, `starvox-64`, `codegraph`, `searxng`, `ha-mcp`, `grafana`, `beeper`, `nfp-dashboard`, `jev-decision`, `nfp-todo`) | **KEEP & HARDEN** (pin/remove unpinned `npx`, add scoped child-agent MCP inheritance allowlists, register Books MCP `:8766`, retire broken `mistral-mcp` & orphan `telemetry-mcp.json`) |
| 10 | **Declarative Skills** | `79-skills/` (11 NFP domain skills + 36 RTK/Ponytail/AntiSlop/ECC skills + `nix-skills`) | **KEEP & CONSOLIDATE** (wire NFP domain skills cleanly to Hermes + AGY; purge non-declarative 498-file Arch `desktop-customization` and fake `ui_replicator`/`reverse_engineer`) |

---

## 3. Redundancy & Conflict Matrix (Every File / Service / Agent / Store / Doc)

Legend:
- **KEEP**: Core NFP infrastructure or clean utility retained as-is (minor bugfix/hygiene only).
- **MIGRATE/WRAP**: Real NFP workflow preserved and refactored/re-wired onto the new 3-agent + LiteLLM + 4-Layer Memory + Command Center backbone.
- **REPLACE**: Overlapping, legacy, or architecturally conflicting component superseded by a target Phase 1–3 replacement (gated behind verification + operator sign-off before destructive removal).
- **DELETE**: Dead, stub, broken, fake, or stale artifact with zero real runtime value (gated behind operator sign-off).

### 3.1 `layers/70-agents/71-harness/` (Agents & Harnesses)
| File / Component | Current State | Action | Rationale |
| :--- | :--- | :--- | :--- |
| `71-harness/hermes/hermes.nix` + `skins/` | Active (v1.0.6, `layer-76` ns) | **MIGRATE/WRAP** | Upgrade flake input to `v1.1.1+`; normalize namespace; remove `hermes-migrate` model-override clash; enforce orchestrator/subagent split, `max_spawn_depth: 1`, `max_concurrent_children: 3`, `child_timeout_seconds: 600`, explicit subagent step cap, `subagent_auto_approve: false`, scoped child MCPs, `memory.write_approval: true`, LiteLLM endpoint, OTel observer hooks. |
| `71-harness/hermes/hermes-live-voice.nix` | Active (`127.0.0.1:8880`) | **MIGRATE/WRAP** | Decouple as optional AsyncVoice/Starvox-64 frontend; fix `HERMES_LIVE_HOST` bind (`0.0.0.0` behind `tailscale0` firewall); point LLM leg at LiteLLM. |
| `71-harness/hermes/dashboard.nix` (`:9119`) | Active (both hosts) | **REPLACE** | Superseded by Unified Command Center (`:3102`) + Langfuse deep links; disable by default (optional debug-only). |
| `71-harness/hermes/workspace.nix` (`:3000`) | Active (both hosts, unauth `0.0.0.0`) | **DELETE** | Unauthenticated third-party web UI duplicating Hermes CLI/Desktop and Unified Command Center. |
| `71-harness/hermes/hermes-evaluator.nix` | Disabled/Unused | **DELETE** | Dead module; replaced by Phase 2/3 Evaluator verification gates + Langfuse evals. |
| `71-harness/hermes/open-skills.nix` | Active (unwired store) | **DELETE** | Redundant third skill directory not symlinked into Hermes; consolidate skills in `79-skills/`. |
| `71-harness/pi-coding-agent.nix` + `pi-durable-daemon.py` (`:8089`) | Active (custom Python A2A) | **REPLACE** | Replace custom Python `pi-durable-daemon.py` with pinned `@earendil-works/pi-durable` (MIT TypeScript) kernel + SQLite WAL + pre-upgrade backup + `replay: "safe"` tool audit + Memo Approval Hook + Background Owner/Reporter tasks + 409 Conflict shared state. Migrate `pi-crypto-cycle` timer & standing missions into Pi Durable workflows. |
| `71-harness/antigravity.nix` | Active (both hosts) | **MIGRATE/WRAP** | Retain unmodified `agy` (`1.5.29`) strictly for surgical coding via `agy acp` + headless isolated git worktree adapter (`agy -p "<spec>" --sandbox --mode accept-edits --effort high --output-format stream-json`) with stream-json -> OTel/Command Center parser + Evaluator gate. Remove unused `defaultModel`; unify skill symlinks. |
| `71-harness/codegraph.nix` | Active (both hosts) | **KEEP** | Valuable semantic AST code graph tool for AGY/Hermes/Pi (not a competing agent). |
| `71-harness/opencode.nix` + `opencode/` (994 LOC) | Active (unpinned `npx`) | **REPLACE / DELETE** | Redundant coding harness duplicating AGY/Pi; invokes unpinned `npx oh-my-opencode-slim` and dead `npx context-mode`. Migrate Lumify MCP endpoint into `75-mcp/server-catalog.nix` if still used before deletion. |
| `71-harness/claude-code.nix` | Active (broken OmniRoute `:20129`) | **DELETE** | Redundant coding CLI overlapping AGY. (Available only as optional enterprise BYOK adapter in Repo 2.) |
| `71-harness/codex.nix` | Active (broken OmniRoute `:20129`) | **DELETE** | Redundant coding CLI overlapping AGY. |
| `71-harness/aider-chat.nix` | Active (both hosts) | **DELETE** | Redundant coding CLI overlapping AGY; pollutes global `OPENAI_API_BASE`. |
| `71-harness/crush.nix` | Active (both hosts) | **DELETE** | Redundant TUI coding harness with hardcoded `claude-sonnet-4`. |
| `71-harness/dsh.nix` | Active (both hosts) | **DELETE** | Redundant DeepSeek harness; pollutes global `OPENAI_MODEL = "Free"`. |
| `71-harness/kilocode.nix` | Disabled | **DELETE** | Dead module; remove `kilocode-cli` from `llm-agents-catalog.nix`. |
| `71-harness/kiro-cli.nix` | Active (both hosts) | **DELETE** | Redundant coding CLI; corrupts `## Claude` todo mapping. |
| `71-harness/gitlab.nix` | Active (both hosts) | **DELETE** | Redundant GitLab Duo AI assistant (NFP repos live on GitHub; keep plain `glab` only if explicitly needed). |
| `71-harness/nod.nix` (`:4310`) | Desktop on, Server off | **DELETE** | Competing personal AI agent + imperative Flatpak/git-clone stack duplicating Hermes + Camoufox. |
| `71-harness/herdr.nix` | Active (both hosts) | **DELETE** | Terminal multiplexer overlapping Zellij/Yazelix; hardcodes `opencode` workspace. |
| `71-harness/oncall_agent.py` | Called by `jev_classifier` | **DELETE** | Fake stub (appends dummy comment to `damage_control.py`). Replace real incident handling with a Pi Durable workflow. |
| `71-harness/news_curator.py` | Orphan | **DELETE** | Zero runtime callers, zero feed ingestion. |
| `71-harness/telemetry-agent.yaml` | Orphan | **DELETE** | Unused `donut-telemetry-agent` spec. |
| `71-harness/prompts/*.md` + `__pycache__/` | Unused / bytecode | **DELETE** | Unimported duplicate prompts + committed `.pyc` files. |

### 3.2 `layers/70-agents/72-voice/` (Voice Plane)
| File / Component | Current State | Action | Rationale |
| :--- | :--- | :--- | :--- |
| `72-voice/wyoming.nix` (`luffy:10200/10300/10400`) | Active (`luffy`) | **KEEP** | Clean native NixOS STT/TTS/Wakeword backbone for `starvox-response-channel` & Home Assistant. |
| `72-voice/hyprwhspr.nix` (`voxtype-onnx`) | Active (both desktops) | **KEEP** | Global Wayland PTT dictation; fix conflict with `ai-packages.nix` forcing `hyprwhspr-rs`. |
| `72-voice/hermes-voice-daemon.py`, `kokoro_tts.py`, `distributed_tts_router.py`, `persona_manager.py`, `configs/personas/*.json` | Active (`:8880`) | **MIGRATE/WRAP** | Preserve GLaDOS/Starvox-64 11-persona TTS + response channel cleanly as Hermes's decoupled AsyncVoice module; move ONNX model paths out of `/home/t0psh31f/Projects/GLaDOS` to configurable `/persist/var/lib/starvox/models`; fix `0.0.0.0:8880` bind. |
| `72-voice/starvox-response-channel.py` + `response-popup/shell.qml` | Active | **KEEP** | Working Wayland Quickshell 2-way voice reply overlay. |
| `72-voice/voice.nix` (`:8097`/`:8100`) | Disabled (`:latest` OCI) | **DELETE** | Superseded by Wyoming + Starvox-64 + `voxtype-onnx`. |
| `72-voice/asr-tts/{agent-audio.nix,agent.py}` | Disabled/Broken | **DELETE** | Broken early prototype with shell-injection bug. |
| `72-voice/nfp_voice_interrupter.py` + legacy `personas.json` | Dead/Diverged | **DELETE** | Zero callers; stale persona registry diverging from `configs/personas/*.json`. |
| `72-voice/f5tts_server.py`, `voice_samples_init.py`, 34 `.wav` files, `__pycache__/` | Unmanaged / Binary bloat | **MIGRATE/WRAP or DELETE** | Move binary `.wav` voice samples out of Git (to `/persist/var/lib/starvox/samples` or LFS/external store) and either wrap F5-TTS properly as an optional systemd unit or prune if Kokoro/Piper suffice. |

### 3.3 `layers/70-agents/73-memory/` & Observability (Memory & OTel Plane)
| File / Component | Current State | Action | Rationale |
| :--- | :--- | :--- | :--- |
| `73-memory/brain-service.nix` + `brain_server.py` + `brain_remote_mcp.py` + `ingest_calibre_ai.py` (`:8010`) | Active (`luffy`, broken MCP) | **REPLACE** | Migrate 208+ Calibre book embeddings/metadata & PKB knowledge into **Layer 3 GBrain (MIT)** on host PostgreSQL 16 + pgvector with scoped MCP + Write-Admission Firewall. Retire `brain-service` only after verified parity & data migration. |
| `73-memory/honcho.nix` + `honcho_remote_mcp.py` (`:8000` + `honcho-redis :6379`) | Active (`luffy`, unauth global!) | **REPLACE** | Migrate peer/session temporal memory into **Layer 1 (`USER.md`/`MEMORY.md`) + Layer 3 (GBrain MIT + optional Zep/Graphiti Apache-2.0)** + **Layer 4 Sleep-Time Consolidation**. Eliminates unauthenticated `:8000` exposure and `honcho-redis :6379`. |
| `73-memory/gno.nix` (`:3456`) | Disabled (`:latest` OCI) | **DELETE** | Redundant unpinned container superseded by GBrain/Zep. |
| `73-memory/memory-governance.nix` | Active (no-op stub) | **REPLACE** | Replace fake shell check with real **Layer 4 Write-Admission Firewall** (provenance tagging, append-only supersession, prompt-injection rejection of raw URLs/code/imperatives, Git-audited diffs) + read-only verifier timer. |
| `73-memory/memory-vault.nix` | Active (15m git timer) | **MIGRATE/WRAP** | Evolve into Layer 1/4 Git-audited core memory repo (`MEMORY.md <= 2,200 chars`, `USER.md <= 1,375 chars`) + overnight sleep-time consolidation timer (`pi-sleep-agent` / GBrain Dream Cycles); drop unused `/var/lib/memory` persistence. |
| `73-memory/langfuse.nix` (`:3005`) | Active (`luffy`, EE image in `73-memory/`) | **MIGRATE/WRAP** | Relocate out of `73-memory/` into observability (`26-monitoring/langfuse.nix`); enforce strict **Langfuse MIT Core** (strip `/ee` commercial modules / OSS-only build, no `LANGFUSE_EE_LICENSE_KEY`); add `observability.profile = "full" | "lightweight"` toggle; fix ClickHouse metrics exporter (`langfuse-exporter :9898`). |
| `20-services/26-monitoring/telemetry.nix` (`:4318`) | Active (**blackholed to `debug`**) | **MIGRATE/WRAP** | Wire real OTel Collector exporters: `otlphttp/langfuse` (HTTP `Basic base64(pk:sk)` + PII/secret redaction processor), `prometheusremotewrite` (VictoriaMetrics `:8428`), `loki` (`:3100`); move OTel internal metrics off `:8888` (collides with SearXNG!) to `:8889`. |
| `20-services/25-data/postgresql-vectordb.nix` (`:5432`) | Active (`luffy` & unnecessary on `sanji`) | **KEEP & TUNE** | Tune `max_connections = 250`, `shared_buffers = 4GB` on 62 GiB `luffy` to back LiteLLM + GBrain + Langfuse + homelab; tighten `pg_hba.conf` loopback `trust` rules; stop enabling Postgres on `sanji` via `ai-router`. |

### 3.4 `layers/70-agents/74-ai-infra/` (Inference & Sandboxing)
| File / Component | Current State | Action | Rationale |
| :--- | :--- | :--- | :--- |
| `74-ai-infra/ollama.nix` (`sanji:11434`) | Active (`sanji`, ignores `cuda`!) | **KEEP & FIX** | Primary local GPU inference + embeddings backend on `sanji`; fix `acceleration = "cuda"` -> `pkgs.ollama-cuda` (instead of hardcoded `ollama-vulkan`) and fix `nfp.services.ollama.host = "sanji"` (currently `"nami"`!). |
| `74-ai-infra/magnitude.nix` (`sanji:11436`) | Active (`sanji`, VRAM clash) | **REPLACE / DISABLE** | Competes with Ollama for RTX 1000 Ada VRAM on 16 GiB `sanji`. Disable by default (keep optional or remove in favor of single Ollama + LiteLLM routing). |
| `74-ai-infra/llama-cpp.nix`, `llama-swap.nix`, `localai.nix` | All disabled | **DELETE** | 3 unused inference engines (`localai` unpinned `:latest`); LiteLLM handles any OpenAI-compatible upstream cleanly. |
| `74-ai-infra/agent-sandbox.nix` | Active (Podman/bwrap CLI) | **REPLACE / UPGRADE** | Upgrade into **Phase 1 Host-Side Credential Injection Proxy + Egress Allowlist + `microvm.nix` Disposable Execution MicroVMs** (with bwrap fallback on nested/non-KVM dev hosts) so execution hands never touch raw host secrets. |

### 3.5 `layers/70-agents/75-mcp/` (MCP Control Surface)
| File / Component | Current State | Action | Rationale |
| :--- | :--- | :--- | :--- |
| `75-mcp/server-catalog.nix` + `mcptoon.nix` | Active (30 servers) | **MIGRATE/WRAP** | Retain `mcptoon` + declarative catalog; enforce **scoped child-agent MCP allowlists** (read-only subsets for subagents, no blanket write MCPs); replace unpinned `npx -y`/`uv tool run` entries with pinned Nix derivations; wire `brain`/`gbrain`, `books-mcp :8766`, and `nfp-dashboard` URL for `sanji`; swap `pi-a2a` to new TS Pi Durable bridge. |
| `75-mcp/phone-mcp.nix` + `chopper_bridge.py`, `vaultwarden-mcp.py`, `starvox-64-mcp.py`, `nfp-todo-mcp.py`, `nfp-dashboard-mcp.py`, `lxconnect.nix` | Active | **KEEP** | Real NFP capabilities (`chopper` Pixel control, scoped Vaultwarden, Starvox-64 TTS, shared `todo.md`, read-only dashboard). Fix `nfp-dashboard-mcp` `sanji` URL & `nfp-todo-mcp` Ollama fallback URL. |
| `75-mcp/jev-mcp.nix` + `jev-mcp.py` | Active (broken relative paths) | **MIGRATE/WRAP** | Fix broken `../jev/` -> `../70-jev/` paths and Calibre vault paths; keep strictly for Jev System-1 discriminative classification. |
| `75-mcp/pi-a2a-mcp.py` | Active (old Python Pi) | **REPLACE** | Replace with clean Hermes <-> Pi Durable (`@earendil-works/pi-durable`) work-order submission & status summary MCP/tools. |
| `75-mcp/glados-alert.py` | Active (legacy `.local/bin`) | **MIGRATE/WRAP** | Route alerts through Unified Command Center + `starvox-64 speak` + `ntfy-sh`; remove hardcoded `/home/t0psh31f/Projects/GLaDOS/.venv` fallbacks. |
| `75-mcp/headroom.nix` (`luffy:8789`) | Active (**double-compression bug**) | **DELETE** | Explicitly retired by design; LiteLLM + Layer 2 Observation Masking own context/token hygiene cleanly. |
| `75-mcp/_brain-mcp-wrapper.nix` | Active (broken env/Ollama) | **DELETE** | Retired with `brain-service` once GBrain MCP takes over. |
| `75-mcp/mistral-mcp.nix` | Disabled (broken `AAAA` hash) | **DELETE** | Unbuildable stub; redundant with LiteLLM. |
| `75-mcp/telemetry-mcp.json` | Orphan stub (`:8097`) | **DELETE** | No server exists on `:8097`. |
| `75-mcp/mcp.nix` | Legacy alias | **DELETE** | Prune alias once callers use canonical `layers.layer-75.mcp`. |

### 3.6 `layers/70-agents/76-orchestrators/` (Orchestration Plane)
| File / Component | Current State | Action | Rationale |
| :--- | :--- | :--- | :--- |
| `76-orchestrators/hermes-ratchet.nix` + `hermes-ratchet.py` | Active on **both** (races Pi + evals on `sanji`!) | **REPLACE** | Absorbed into **Pi Durable (`@earendil-works/pi-durable`)** + **AGY Isolated Worktree Coding Worker** with Evaluator verification gate (eliminates `todo.md` race and `sanji` local `nix eval` violation). |
| `76-orchestrators/executor.nix` (`:8105`) | Active on **both** (fake `http.server`!) | **DELETE** | Pure empty stub burning a systemd unit and port on both hosts. |
| `76-orchestrators/polyfloor.nix` + `polyfloor-secrets.nix` (`:7777`) | Active on **both** (>1 GiB) | **REPLACE / DELETE** | Overlapping multi-agent orchestrator superseded by Pi Durable + Unified Command Center. Also remove `inputs.polyfloor` from `flake.nix` once retired. |
| `76-orchestrators/paperclip.nix` (`:3101`) | Disabled server, dangling `sanji` client | **DELETE** | Redundant orchestrator; cleans up dead `sanji` client config and stale `ports.md` entry. |
| `76-orchestrators/aionui.nix` (`:3006`) | Disabled fleet-wide | **DELETE** | Redundant Electron WebUI. |
| `76-orchestrators/mission-control.nix` (`:3099`) | Disabled fleet-wide | **DELETE** | Superseded by Unified Command Center (`:3102`). |

### 3.7 `layers/70-agents/77-dash-desk-ui/` & `inputs.jarvis` (Command Center Plane)
| File / Component | Current State | Action | Rationale |
| :--- | :--- | :--- | :--- |
| `77-dash-desk-ui/agent-oversight.nix`, `agent_oversight.py`, `oversight_summary.py` (`luffy:3102`) | Active (primary ops console) | **MIGRATE/WRAP** | Evolve/rebuild into the **Unified Command Center** (`:3102` + `gate.nfp.nix` alias) with `hello -> snapshot -> deltas` WebSocket, idempotent `requestId`, Ambient Agent Inbox, Pi Durable Memo Approval Queue, Live Run Monitor (`/steer` + Read-Only Kill Switch), Circuit-Breaker/Budget Panel (2.5x/5x velocity), Memory Write-Approval & Git-Diff Queue, and Langfuse/worktree deep links. Preserve inline `/api/file-preview`, clickable links, and standing-mission views (moved to Pi Durable scheduling). |
| `77-dash-desk-ui/nfp-gate.nix`, `nfp-gate.py`, `nfp-gate/index.html` (`luffy:3103`) | Active (fleet HITL/KYC gate) | **MIGRATE/WRAP (MERGE)** | Merge NFP Gate's KYC/manual/ephemeral-secret pickup & Books outbox directly into the **Unified Command Center** Approval Queue & Pi Durable Memos (keeping `gate.nfp.nix` Caddy route + `nfp-gate` CLI/MCP compatibility shim so existing scripts/books pipeline never break!). |
| `77-dash-desk-ui/approval-ui.nix` + `approval-ui.py` | Active (both desktops) | **MIGRATE/WRAP** | Retarget desktop popup watcher to Unified Command Center WebSocket/SSE stream; retire legacy `~/.local/share/nfp-alerts/pending_approvals` polling fallback once migrated. |
| `77-dash-desk-ui/a2ui_action_card_schema.json` | Active schema | **KEEP / EVOLVE** | Keep as typed action-card payload contract for Memo Approval Cards. |
| `77-dash-desk-ui/jarvis-contracts.nix` + `inputs.jarvis` (`sanji:8096`) | Active on `sanji` (`jarvis-pwa`) | **REPLACE** | Decouple `inputs.jarvis` from `all-layers.nix` and `machines/sanji/default.nix` once Unified Command Center + Phase 1 sandboxing/circuit-breakers supersede `jarvis-pwa` & `jarvis-bwrap-exec`. (Repo 2 `../agent-os-flake` supersedes `../Jarvis` cleanly.) |
| `77-dash-desk-ui/chat-guis.nix` | Disabled | **DELETE** | Unused (`newelle`, `cheating-daddy`). |

### 3.8 `layers/70-agents/78-llm-routers/` & `70-jev/` (Gateway & Pre-Flight Plane)
| File / Component | Current State | Action | Rationale |
| :--- | :--- | :--- | :--- |
| `78-llm-routers/extreme-router.nix`, `extreme-router-combos.py`, `fleet-eval-optimizer.py` (`luffy:20128`) | Active (brittle SQLite mutators, Bearer OTel bug) | **REPLACE** | Replace with **Unified LiteLLM Gateway** (`luffy:4000` or `:20128` compat alias) enforcing declarative 70/20/10 tiered routing (`tier-fast` ~70%, `tier-ops` ~20%, `tier-frontier` ~10%), provider-native prompt caching, unified cost attribution, and valid OTel/Langfuse Basic Auth callbacks. |
| `78-llm-routers/omniroute.nix`, `omniroute-provision.py` (`sanji:20128`) | Active (`sanji`, unpinned `:latest`, leaks `.env`!) | **REPLACE / DELETE** | Eliminate duplicate router codebase; `sanji` routes through `luffy` LiteLLM with clean local Ollama fallback inside LiteLLM config (or lightweight local LiteLLM fallback if offline). |
| `78-llm-routers/router-secrets.nix` | Active (23 provider SOPS keys) | **MIGRATE/WRAP** | Reuse all 23 provider API keys to feed **LiteLLM** + **Host-Side Credential Injection Proxy**; add missing `CEREBRAS_API_KEY_LL` & `openrouter_api_key_{2,3}`; fix Langfuse OTLP `Basic` auth header; migrate new service-scoped secrets to `clan.core.vars`. |
| `78-llm-routers/endpoints.nix` | Active | **MIGRATE/WRAP** | Point all agents cleanly at unified `llmGateway` (LiteLLM) instead of masking ExtremeRouter vs OmniRoute behind `endpoints.extremeRouter`. |
| `78-llm-routers/jev.nix`, `jev_classifier.py`, `jev_rules.json` (`:20127`) | Active (3rd chat proxy + `NameError` bug!) | **REPLACE / REFACTOR** | Stop running a 3rd `/v1/chat/completions` proxy. Keep deterministic webhook/email/event triage inside `70-jev/jev-engine.nix` (`:20130`) and move destructive-command gating into Phase 1 **Inline Runtime Circuit Breakers & Policy Guard**. |
| `78-llm-routers/damage_control.py` | Active (broken `active_overrides`) | **MIGRATE/WRAP** | Move into Phase 1 deterministic runtime guard; fix `active_overrides` check and wire overrides directly to Pi Durable Memo approvals. |
| `70-jev/jev-engine.nix` (`:20130`), `email-triage-daemon`, `fs-organizer-daemon`, `recovery-organizer`, `book-vault-purifier`, `22-ai/ad-hook-miner.nix`, `22-ai/lead-triage-webhook.nix` (`:20131`), `27-automation/agentaflow-gateway.nix` (`:8402`/`:8766`) | Active NFP domain pipelines | **KEEP & HARDEN** | Real NFP business/personal workflows (stay strictly private in NFP, NOT Repo 2). Harden `lead-triage-webhook :20131` (bind tailnet + add HMAC/token auth), run `jev-exporter :20132` as unprivileged user on tailnet only, and decouple `agentaflow-gateway`'s Books MCP (`:8766`) naming from Pi Durable. |

### 3.9 `layers/70-agents/79-skills/` & `layers/90-profiles/tags/`
| File / Component | Current State | Action | Rationale |
| :--- | :--- | :--- | :--- |
| `79-skills/` (11 NFP domain skills + 36 RTK/Ponytail/AntiSlop/ECC skills + `nix-skills.nix`) | Active (split wiring) | **KEEP & UNIFY** | Unify skill discovery cleanly for Hermes (`SKILL.md` Learning Loop) and AGY without dual home-dir duplication. |
| `79-skills/desktop-customization/` (498 files) | Symlinked to Hermes | **DELETE** | Arch/KDE `sudo pacman` + imperative `pip install` bloat violating NFP declarative Nix rules. |
| `79-skills/{ui_replicator,reverse_engineer}/` | Dead/Mock | **DELETE** | Fake hill-climbing script (`touch render.png`) and unused HTML regex scraper. |
| `79-skills/ai-packages.nix` | Enabled globally on all hosts! | **REPLACE / TRIM** | Remove global `enable = true`, TCP `3004` firewall hole, `hyprwhspr-rs` conflict, and competing harnesses/UIs (`goose-cli`, `opencode`, `librechat`, `cherry-studio`, `lmstudio`, `nextjs-ollama-llm-ui`). |
| `79-skills/llm-agents-catalog.nix` | Active (~55 pkgs) | **TRIM** | Strip 15+ redundant coding harnesses/orchestrators (`bb-app`, `freebuff`, `jcode`, `kilocode-cli`, `kimi-code`, `letta-code`, `localgpt`, `mistral-vibe`, `opencode2`, `openfang`, `prime-agent`, `qoder-cli`, `agent-deck`, `agentdesk`, `gascity`, `luvus`, `openhands-agent-canvas`, `orca`, duplicate desktop GUIs). Keep only explicitly needed utilities (`voxtype-onnx` override, `hister`, `codegraph`, etc.). |
| `79-skills/skill_generator.py` | Active (OpenCode paths) | **MIGRATE/WRAP** | Retarget from deleted OpenCode dir to Hermes/AGY canonical skill root + `starvox-64 speak`. |
| `79-skills/ai-services.nix` & `90-profiles/tags/ai-server.nix` | Legacy shims | **DELETE** | Remove deprecated meta-switches once callers are clean; simplify `ai-agent.nix`, `agent-orchestrator.nix`, `ai-router.nix`, `development.nix` to enable strictly the 3-agent architecture. |

### 3.10 Scripts, Root Files & Documentation
| File / Component | Current State | Action | Rationale |
| :--- | :--- | :--- | :--- |
| `06-scripts/{clan-validate,setup-persistence,copy-github-subfolder}.sh`, `scripts/__pycache__/` | Dead/Broken | **DELETE** | Grandlix-Gang dead scripts + broken GitHub `svn export` + orphaned bytecode. |
| `deploy.sh`, `06-scripts/{validate-impermanence,validate-tailnet-mesh,validate-services-and-homepage,nfp-doctor}.sh`, `06-scripts/nfp-ai-health.py`, `09-tools/fix-persist-permissions.sh` | Active (drifted) | **MIGRATE/WRAP** | Strip `z0r0`/`nami`/retired service refs; update `nfp-ai-health.py` to probe new LiteLLM, Pi Durable TS, Hermes v1.1.1+, GBrain, Command Center, and OTel/Langfuse endpoints. |
| `01-docs/agent-onboarding.md` (plaintext passwords!), `01-docs/Clan-Docs/*.pdf` (17 MB), `01-docs/agentbox-instructions.md`, `01-docs/ai-agents.md`, `01-docs/adr/0001-*`, `clean-state-checklist.md`, `tasklist.md`, `build.log`, `result-*`, `.syncthing.flake.lock.tmp`, `.agents/memory/playbook.md` (131 KB dupes), `.agents/rules/organization.md` | Stale / Leaked / Bloated | **DELETE / REWRITE** | Purge plaintext passwords immediately (and advise key/password rotation if pushed publicly!), remove stale root junk & 17 MB duplicate PDFs, rewrite canonical docs under `docs/` (with Mermaid + verified SVGs) + sync `layers/00-cyberia/01-docs/ports.md`, `services.md`, `layers/NUMBERING.md`, `README.md`, and `AGENTS.md`. |

---

## 4. Architecture Decision Records (ADRs) — Optimal Upgrade Decisions

### ADR-001: Pluggable Backend-Agnostic LLM Gateway (`gateway.backend = extremerouter | litellm | direct`)
- **Decision (Updated Phase 1C):** Front all agents behind a single local inline circuit-breaker & OpenAI `/v1` proxy middleware (`luffy:4005`, `endpoints.llmGateway`) supporting a declarative toggle `layers.layer-78.llm-routers.gateway.backend`:
  - **`NFP` (`luffy`):** Uses `gateway.backend = "extremerouter"` with hardened ExtremeRouter (`127.0.0.1:20128`, all verified SOPS keys + `sanji:11434` Ollama CUDA in `tier-fast`/`tier-ops`/`tier-frontier` combos, `ExecStartPre` SQLite backups + declarative HTTP API sync replacing live SQLite mutation scripts, OTel routed to `:4318` -> HTTP Basic -> Langfuse MIT Core, and `Ponytail`/`Caveman`/`Headroom` prompt injectors disabled so Layer 1 cache-frozen prefixes stay byte-identical).
  - **`Repo 2` (`../agent-os-flake`):** Preserves our verified Pure MIT **LiteLLM OSS** module (`litellm.nix`, `:4000`, host Postgres spend ledger, 23-key 70/20/10 rotation, prompt caching) buildable and evaluated cleanly via `gateway.backend = "litellm"`.
- **Why this eliminates duplication:** Eliminates `OmniRoute`, `nfp-jev-classifier :20127`, `headroom-proxy :8789`, and 933 lines of brittle SQLite mutation scripts while enforcing every circuit breaker and OTel GenAI span in one backend-agnostic `:4005` middleware.

### ADR-002: Deterministic Inline Runtime Circuit Breakers (Outside LLM Control)
- **Decision**: Implement a shared deterministic enforcement library (`agent-guardrails`) placed inline before every model call (LiteLLM pre-call hook + Pi Durable/Hermes runtime interceptor) and tool call:
  1. **Problem-Level Loop Detection**: Hash `(tool_name, normalized_target, error_signature)`; halt & escalate to Command Center after **3 consecutive identical or semantically equivalent failed retries** on the same target.
  2. **Hard Per-Session Spend Caps**: Runtime-enforced USD ceilings (defaults: `$3` routine, `$15` deep multi-step, configurable up to `$50` via Memo override) checked synchronously before every LLM call — never waiting for delayed provider billing webhooks.
  3. **Aggregate Velocity Guardrails**: Track rolling 24h spend against 7-day daily baseline; emit warning alert (`ntfy` + Command Center + Starvox-64) at **2.5x baseline** and trigger automatic **halt + approval gate** at **5x baseline**.
  4. **Time & Step Ceilings**: Per-tool timeout (`30s` default, overridable for builds/tests), per-run wall-clock ceiling (`15m` default or `3x` baseline), and hard step limit (`100` steps default).
  5. **Destructive Command Guard**: Integrate fixed `damage_control.py` (with working Pi Durable Memo-backed `active_overrides`) so destructive commands require human Memo approval.

### ADR-003: Brain vs. Hands Security Boundary — Host-Side Credential Proxy + `microvm.nix` Isolation
- **Decision**: Strictly separate privileged host control plane ("brain + credentials") from untrusted execution ("hands"):
  - **Host-Side Credential Injection Proxy**: Execution sandboxes receive **placeholder tokens** (`__CRED_GITHUB__`, `__CRED_LLM__`) and zero SSH/cloud/API keys. Outbound HTTPS goes through a host-side proxy that swaps placeholders for real secrets **only** when the destination host matches an explicit per-tool egress allowlist; all other egress is **default-deny**.
  - **Execution Isolation**: Add `microvm.nix` (Firecracker / Cloud Hypervisor) sharing host `/nix/store` read-only over `virtio-fs` with ephemeral overlayfs root for high-isolation tool/coding execution (and clean `bwrap` + network namespace fallback for nested environments where KVM is unavailable).

### ADR-004: Unified 4-Layer Memory Architecture (L1 Frozen Prefix → L2 Honcho → L3 GBrain → L4 Firewall + Sleep)
- **Decision**: Consolidate memory into four strictly non-overlapping layers backed by NFP's existing host PostgreSQL 16 + `pgvector`:
  - **Layer 1 (Cache-Frozen Core Prefix)**: `MEMORY.md` (`<= 2,200 chars`) + `USER.md` (`<= 1,375 chars`), total `< 1,500 tokens`, **frozen at session start** so provider prompt-cache prefixes stay hot (50–90% cache discount).
  - **Layer 2 (Honcho Dialectic User Model + In-Session Context Hygiene)**:
    - **Honcho (`luffy:8000`, `tailscale0`/`127.0.0.1` only, `honcho-redis` `127.0.0.1:6379`)** is NFP's primary Layer 2 dialectic user-modeling & cross-agent session understanding layer (Hermes official `MemoryProvider` slot + scoped MCP access for Pi Durable/AGY). Its background deriver/dialectic/summary LLM legs route strictly through `http://host.containers.internal:4005/v1` (`tier-fast`) so they respect circuit breakers and emit traces to Langfuse (`:3005`).
    - *Context Hygiene*: Tier 1 ($0 compute) **Observation Masking** replaces tool outputs older than `8–12` turns (`exclude_tools`, `clear_at_least`); Tier 2 fallback runs **Pre-Rot Background Compaction** over immutable SQLite transcript search.
  - **Layer 3 (GBrain World/Book/Project Vault — Dual External Ground Truth)**:
    - *Personal/World Knowledge*: **GBrain (MIT, `luffy:8012`)** on host Postgres + `pgvector` exposed over one scoped MCP server (`gbrain-mcp.py`) holding structured world knowledge, project graphs, and the **9,489 migrated Calibre books** (zero role overlap with Honcho). `brain-service.nix` stays disabled on disk holding `ingest_calibre_ai.py` until an incremental Calibre-to-GBrain sync timer lands.
    - *24/7 Task Ground Truth*: Standardized repo/workspace harness (`init.sh`, `feature_list.json`, atomic Git commits, independent test receipts).
  - **Layer 4 (Write-Admission Firewall & Sleep-Time Consolidation)**:
    - Every automated shared write (including `honcho_add_message` in `honcho_remote_mcp.py` and `gbrain_write`) requires provenance (`writer`, `timestamp`, `prompt_hash`, `source_uri`) and uses **append-only supersession**.
    - Automated memory writes containing raw URLs, fenced code blocks, or imperative prompt-injection instructions are **deterministically rejected** and queued for human review.
    - Overnight systemd timer runs **Sleep-Time Consolidation** + read-only **Contradiction/Supersession Verifier**; all Layer 1 core memory & `SKILL.md` diffs are committed and audited in Git.
  - *(Phase 4 `layers/00-cyberia/01-docs/architecture/02-memory-and-context-lifecycle.md` visualizes this exact L1 → L2 Honcho → L3 GBrain → L4 Firewall/Sleep flow with Mermaid + SVG.)*

### ADR-005: Unified OpenTelemetry GenAI -> Self-Hosted Langfuse MIT Core
- **Decision**: Fix `telemetry.nix` so the host OTel Collector (`:4318`) becomes the single telemetry spine for Hermes (read-only observer hooks), Pi Durable (task/tool wrappers), LiteLLM, and AGY stream-json adapters:
  - Emit standard **OTel GenAI** (`gen_ai.provider.name`, token/cost attributes), **OpenInference** span kinds (`AGENT`, `CHAIN`, `LLM`, `TOOL`, `RETRIEVER`), and `mcp.*` attributes.
  - Apply an OTel Collector **PII & secret redaction processor** before export; keep audit logs append-only and read-only to all agents.
  - Export traces to **Langfuse MIT Core** (strictly without `/ee` commercial modules, using HTTP `Basic base64(pk:sk)` auth), metrics to VictoriaMetrics (`:8428`), logs to Loki (`:3100`).
  - Provide `observability.profile = "full" | "lightweight"` (`full` = Langfuse MIT Core + ClickHouse + Valkey + MinIO; `lightweight` = OTel Collector + SQLite/VictoriaMetrics only, saving ~8 GiB RAM on smaller appliances).

### ADR-006: Strict 3-Agent Non-Overlap + Unified Command Center
- **Hermes Agent (`v1.1.1+`, MIT, Python)**: Sole conversational front door, `SKILL.md` Learning Loop, bounded parallel research subagents (`max_spawn_depth: 1`, `max_concurrent_children: 3`, `child_timeout_seconds: 600`, explicit subagent step cap, `subagent_auto_approve: false`, scoped child MCPs, `--on-subagent-failure surface`, `memory.write_approval: true`), optional decoupled AsyncVoice/Starvox-64. Dispatches durable jobs to Pi Durable and surgical coding specs to AGY.
- **Pi Durable (`@earendil-works/pi-durable`, MIT, TypeScript)**: Sole 24/7 crash-safe workflow & mass-orchestration kernel. Pinned version + `ExecStartPre` automated SQLite WAL backup; explicit `replay: "safe"` vs unmarked side-effecting tool registry; custom **Approval Hook + first-committed-wins Memo Gate**; Background Owner & Reporter tasks; atomic JSON shared state with optimistic `409 Conflict` versioning; pluggable store/runner interface (SQLite WAL default; Hatchet/Temporal/Cloudflare DO HA-ready). Zero Pi Roam alpha dependency.
- **AGY (`agy 1.5.29`, unmodified Go binary)**: Sole surgical coding worker invoked inside isolated git worktrees via `agy acp` (IDE/Zed with `agy server` workaround documented) or headless `agy -p "<spec>" --sandbox --mode accept-edits --effort high --output-format stream-json`, wrapped with stream-json -> OTel/Command Center deltas + independent **Evaluator verification gate**. Zero binary patching, zero OAuth extraction/proxying.
- **Unified Command Center (`:3102` + `gate.nfp.nix`) & `herdr` Live-Terminal Watcher**: **`herdr`** (`71-harness/herdr.nix`, kept enabled with zero port collisions) is the primary **live-terminal agent monitoring surface**. The Unified Command Center consolidates `agent-oversight` + `nfp-gate` into ONE lightweight Web/TUI plane over `hello -> snapshot -> deltas` WebSocket with `requestId` idempotency, owning: (a) Ambient Agent Inbox, (b) Verification & Pi Durable Memo Approval Queue, (c) Governance, mid-flight `/steer` & one-click Read-Only Tool Kill Switch, (d) Circuit-Breaker & Budget Velocity Panel, (e) Memory Write-Approval & Git-Diff Review Queue, and (f) Deep links to Langfuse traces & Git worktree diffs.

---

## 5. Repo 2 Commercial Boundary Spec (`../agent-os-flake`)

> **Confirmation Requested in Phase 0**: Confirm target path `../agent-os-flake` (`/home/t0psh31f/Clan/agent-os-flake`), cleanly superseding the earlier `../Jarvis` prototype.

### Strictly Included in Repo 2 (`../agent-os-flake` — 100% Permissive MIT / Apache-2.0 Base)
| Flake Module (`nixosModules.*`) | Scope & Commercial License Compliance |
| :--- | :--- |
| `agent-os.core` | System users, declarative vs mutable `/var/lib/agent-os` state separation, hardened systemd unit defaults, automated pre-upgrade SQLite backup `ExecStartPre` hooks. |
| `agent-os.gateway` | Pluggable commercial gateway (`gateway.backend = "litellm" \| "direct"`, pure MIT LiteLLM OSS default), 70/20/10 routing policies, inline runtime circuit breakers, host-side credential injection proxy & default-deny egress allowlists. |
| `agent-os.billing` | Configurable commercial token-billing switch (`retainer-allowance` \| `prepaid-wallet` \| `cost-plus` \| `byok`), append-only SQLite/Postgres `token_usage_ledger` + `tenant_wallets`, synchronous pre-call enforcement, signed top-up webhook (`stripe` \| `x402-usdc` \| `custom`), and `agent-os-billing export` CLI. |
| `agent-os.memory` | GBrain (MIT) (SQLite WAL + FTS5 lightweight default + optional Postgres `pgvector` + scoped MCP), optional Zep/Graphiti (Apache-2.0) toggle, Layer 1 cache-frozen core, Layer 2 Observation Masking + compaction, Layer 4 Write-Admission Firewall & sleep-time consolidation systemd timers. |
| `agent-os.pi-durable` | Pinned `@earendil-works/pi-durable@1.12.0` (MIT) `buildNpmPackage` systemd service, `replay: "safe"` registry, Approval Hook + Memo bridge, 409-guarded atomic state store. *(Zero Pi Roam alpha.)* |
| `agent-os.hermes` | Pinned `hermes-agent` (`v1.1.1+`, MIT) wrapped defensively with fallback packaging, declarative `config.yaml`, `sops-nix`/`agenix` `environmentFiles`, `addToSystemPackages`, explicit step/budget/approval guardrails. |
| `agent-os.coding-worker` | Pluggable **ACP Coding Worker** + isolated git worktree runner + Evaluator gate. Ships ONLY permissive/BYOK defaults (Apache-2.0 Gemini CLI w/ Vertex/API keys, OpenCode, Pi CLI) + optional `extraAcpAdapters` hook for customer-licensed `agy`/Claude Code/Codex under buyer's own vendor agreements. *(Never bundles or patches closed-source `agy` or pools OAuth.)* |
| `agent-os.command-center` | Reverse-proxied Web/TUI Unified Command Center (`hello -> snapshot -> deltas`) with **neutral corporate dark/light default theme (`data-theme="corporate-dark"`, NOT NFP Eva skin)**, auth + TLS/Tailscale options, Memo Approval UI, `/steer`, Read-Only Kill Switch, Governance + Billing Burn-Rate/Wallet panel, Memory Diff queue, and deduplicated urgent push alerts (`ntfy`/webhook/Matrix/Slack). |
| `agent-os.observability` | OpenTelemetry Collector (`:4318`, internal metrics `:8889`) + PII redaction + `observability.profile = "lightweight" \| "full"` (default `"lightweight"`; `"full"` enables **Langfuse MIT Core strictly excluding `/ee` commercial modules**). |
| `agent-os.sandboxes` | `microvm.nix` Firecracker / Cloud Hypervisor disposable execution microVMs sharing host `/nix/store` read-only over `virtio-fs`, default-deny egress firewall, zero host secrets inside guest (with automatic `bwrap` Landlock/seccomp fallback when KVM is unavailable). |
| **3 Deployment Presets, Packaging, Tests & Compliance** | 3 turnkey presets (`smb-vps`, `smb-appliance`, `enterprise`), hermetic `nixosChecks` VM integration tests (`nixosTest` with local mock OpenAI upstream), auto-generated `LICENSES.md` + CycloneDX/SPDX SBOM verifying every bundled derivation's license, `examples/customer-deployment/` (flake, config, `.sops.yaml` template, ISO & QCOW2 cloud image targets), `docs/{DEPLOYMENT_GUIDE,SECURITY_MODEL,BILLING_OPERATIONS,OPERATOR_WORKFLOW}.md` (Mermaid + verified SVGs). |

### Strictly Kept Private in Repo 1 (`NFP` Only — Never Exported to Repo 2)
- Hardware & personal fleet configs (`machines/luffy`, `machines/sanji`, `clan.nix`, `staged/machines/franky`, `luffy`/`sanji` LUKS/Btrfs/impermanence).
- Personal secrets, SOPS keys, Headscale `nfp.nix` / `lovelain.lol` / `lovelain.duckdns.org` domains, Authentik, Matrix/Mautrix bridges, Vaultwarden, Syncthing.
- Media/desktop/gaming layers (`30-environments`, `40-desktop`, `50-cli-tui-programs`, `60-gui-programs`, `nixarr`, Calibre/Kavita/Jellyfin/Immich).
- Personal/business vertical automations: GLaDOS/Starvox-64 persona pack, `chopper-phone` Pixel MCP, `nfp-todo` personal EverOS board, `jev-engine` personal email/FS/book-purifier/lead-triage/ad-hook-miner pipelines, `agentaflow-gateway` x402 / Books Factory (`:8402`/`:8766`), standing personal missions (`promo-hunter`, `affiliate-hunter`, `crypto-cycle`, `freelance-hunter`, `web-builder`), `For Sale$$$` integration.

---

## 6. Approved Amendments (Locked 2026-12-27)

Phase 0 was **APPROVED** with the following 8 mandatory amendments binding across Phases 1–5:

1. **Amendment 1 — Phase 1A Day-1 Security & Secret Lockdown (Execute FIRST):**
   - Immediately close global firewall openings and bind internal services strictly to `tailscale0` or `127.0.0.1`: `honcho :8000`, `omniroute :20128`, `hermes-workspace :3000`, `ai-packages.nix :3004`, `lead-triage-webhook :20131` (add constant-time Bearer/HMAC auth), `ntfy-sh :8099` (disable anonymous `read-write`, restrict to `tailscale0` + loopback), and `jev-exporter :20132` (run as unprivileged systemd user, not `root`).
   - Eliminate persistent decrypted `/var/lib/omniroute/.env` — load router/agent secrets exclusively from `sops-nix` tmpfs (`/run/secrets`).
   - Tighten `25-data/postgresql-vectordb.nix` `pg_hba.conf` to remove unauthenticated loopback `trust` for `brain_db`, `polyfloor`, and `paperclip`.
   - Operator action reminder tracked in `progress.md`: rotate previously scrubbed LUKS/root passwords from commit `5a23bf56` if history was ever pushed remotely.
2. **Amendment 2 — Strict Host Role Split (`luffy` Control Plane vs. `sanji` Thin Leaf):**
   - **`luffy` (`100.64.0.3`, 62 GiB RAM):** Sole host for PostgreSQL 16 + `pgvector` (`max_connections = 250`, `shared_buffers = 4GB`), Unified LiteLLM Gateway, Inline Circuit Breakers, Host Credential Injection Proxy, GBrain MIT MCP memory, Pi Durable 24/7 kernel, Unified Command Center (`:3102` + `gate.nfp.nix`), OTel Collector (`:4318`, internal metrics `:8889`), and Langfuse MIT Core (`:3005`).
   - **`sanji` (`100.64.0.6`, 16 GiB RAM, 6 GB VRAM):** Disable PostgreSQL, disable `magnitude-inference :11436`, fix `74-ai-infra/ollama.nix` (`pkgs.ollama-cuda` + `nfp.services.ollama.host = "sanji"` on `tailscale0` for `luffy`'s LiteLLM), and run only local `agy` CLI/ACP, thin Hermes shell pointed at `luffy`, `voxtype-onnx` PTT + `starvox-response-channel.py`, and `nfp-todo` Rofi UI.
3. **Amendment 3 — Pragmatic Sandbox Tiering:**
   - In Repo 1 (`NFP`) Phase 1: Pair Host-Side Credential Injection Proxy (`__CRED_*__` placeholder swap only on allowlisted outbound HTTPS hosts, default-deny egress) with hardened **`bwrap` (Landlock/seccomp-ready, proxy-only networking) and hardened Podman** as the working default across `luffy` & `sanji`.
   - Keep `microvm.nix` (Firecracker/Cloud Hypervisor sharing host `/nix/store` RO via `virtio-fs`) as an **opt-in `luffy`-only high-isolation profile** in `NFP` (and flagship `agent-os.sandboxes` module in Repo 2 `../agent-os-flake` with `bwrap` fallback).
4. **Amendment 4 — Pure MIT LiteLLM OSS + Full 23-Key Rotation Parity:**
   - Strictly **MIT LiteLLM OSS** (zero Enterprise SSO/RBAC/UI dependencies).
   - Migrate all verified SOPS keys from `78-llm-routers/router-secrets.nix` (explicitly adding `openrouter_api_key_{2,3}` + `cohere_api_key{,_2}`, `qwencloud_api_key`, `xiaomi_mimo_api_key_{wright,jasmine}`, and `sanji` Ollama; noting `cerebras_api_key_ll` is absent from `external_services.yaml` so `cerebras_api_key` serves Cerebras cleanly) into LiteLLM `model_list` groups for **70/20/10 tiered routing** (`tier-fast`, `tier-ops`, `tier-frontier`) with multi-key rotation (`simple-shuffle`/`least-busy`), `cooldown_time`, provider-native prompt caching, and automatic fallback chains.
   - Enforce all deterministic circuit breakers & fixed `damage_control.py` (`active_overrides` enforcement) in our own synchronous inline pre-call middleware outside both LLM and LiteLLM Enterprise.
   - Keep `70-jev/jev-engine :20130` strictly as discriminative System-1 classifier; retire `nfp-jev-classifier :20127` OpenAI chat proxy and disable `headroom-proxy :8789` on `luffy`.
5. **Amendment 5 — Declarative Nix Packaging for Pi Durable & `:8766` Decoupling:**
   - Immediately rename `pi-durable-runner.service :8766` -> `agentaflow-books-mcp.service` (keeping `:8766` and FastMCP interface intact for `~/Projects/Autonomous_Income/Books`).
   - In Phase 2, package `@earendil-works/pi-durable` (TS) as a pure Nix derivation (`buildNpmPackage` / locked lockfile) wrapping WS `hello -> snapshot -> deltas` + `requestId`, Hermes MCP work-envelope bridge, `ExecStartPre` SQLite backups, `replay: "safe"` registry, and Memo Approval Hook.
6. **Amendment 6 — Zero-Loss Calibre Migration & Explicit Layer 2 Observation Masking:**
   - Build and run `migrate_calibre_to_gbrain` migrating the 208+ Calibre book corpus from `brain-service :8010` into Layer 3 GBrain (MIT) on `luffy`'s Postgres 16 + `pgvector`; keep `brain-service :8010` active until **5 representative retrieval queries** pass verification on GBrain.
   - Implement Layer 2 Observation Masking concretely for Pi Durable's pre-model context transform (masking tool outputs older than 8–12 turns, `exclude_tools`, `clear_at_least`, plus 200k/250k pre-rot background compaction over immutable SQLite `search_history`), and pair Hermes with `context-mode` MCP in Phase 2.
   - Layer 4 Write-Admission Firewall with provenance `(writer, timestamp, prompt_hash, source_uri)`, append-only supersession, prompt-injection rejection (raw URLs, code blocks, imperative instructions), and overnight sleep-time consolidation + read-only contradiction verifier auditing `MEMORY.md` (<=2,200 chars), `USER.md` (<=1,375 chars), and `SKILL.md` diffs in Git.
7. **Amendment 7 — Hermes Declarative/Mutable Split & Single `todo.md` Watcher:**
   - In Phase 2, remove `hermes-migrate` override clash: `/etc/hermes/config.yaml` strictly declarative; mutable state (`state.db`, `MEMORY.md`, `USER.md`, Git-tracked `SKILL.md`) under `/persist/var/lib/hermes`.
   - Retire `hermes-ratchet.service` and make Pi Durable the sole watcher/dispatcher for `~/Notes/EverOS/todo.md`.
8. **Amendment 8 — Verified Langfuse MIT Core + Clean Repo 2 Option Namespace:**
   - Relocate `73-memory/langfuse.nix` -> `26-monitoring/langfuse.nix`, enforce **Langfuse MIT Core only** (`LANGFUSE_EE_LICENSE_KEY` unset, zero `/ee` features), add `observability.profile = "full" | "lightweight"`, fix `26-monitoring/telemetry.nix` (real `otlphttp/langfuse` HTTP `Basic base64(pk:sk)` + PII/secret redaction, VictoriaMetrics `:8428`, Loki `:3100`; move OTel internal metrics `:8888` -> `:8889`), and rewrite `langfuse-exporter :9898` to query ClickHouse `:8124`.
   - Keep Repo 2 (`../agent-os-flake`) `services.agent-os.*` option namespace clean and NFP-agnostic with default `observability.profile = "lightweight"`.
