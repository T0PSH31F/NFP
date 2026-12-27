# Agent Layers Architecture Map (`70-agents`)

> **Last updated:** 2026-12-27  
> For full visual architecture diagrams (Mermaid + SVGs), see [`docs/architecture/01-system-topology.md`](../../../docs/architecture/01-system-topology.md) and [`docs/architecture/02-memory-and-context-lifecycle.md`](../../../docs/architecture/02-memory-and-context-lifecycle.md).

## Overview

The `70-agents` layer structure divides AI capabilities across 10 focused sub-tiers (70–79) enforcing a strict **3-Agent Split** (**Hermes `v1.1.1+`** conversational front door, **Pi Durable `@earendil-works/pi-durable@1.12.0`** 24/7 workflows & Memo gates, and **unmodified AGY `1.5.29`** isolated worktree coding) backed by **Unified Command Center (`:3102` / `gate.nfp.nix`)**, **`herdr`** live PTY monitoring, a **4-Layer Memory Plane** (Layer 1 cache-frozen files, Layer 2 Honcho `:8000` + Observation Masking, Layer 3 GBrain `:8012` + 2-tier Calibre isolation, Layer 4 Write Firewall + Sleep Consolidation), and **Inline Circuit Breakers (`:4005`) -> ExtremeRouter (`:20128`)**.

```text
           +-----------------------------------------------------+
           |   Dual Oversight: herdr (Live PTY) +                |
           |   Unified Command Center (:3102 / gate.nfp.nix)     |
           +-------------------------+---------------------------+
                                     | WS (hello->snapshot->deltas) + Memos
           +-------------------------v---------------------------+
           |   71-harness (3-Agent Split)                        |
           |   Hermes v1.1.1+ (:8085) | Pi Durable (:8089)       |
           |   Unmodified AGY 1.5.29 (isolated git worktrees)    |
           +-----+-------------------+-------------------+-------+
                 |                   |                   |
                 v                   v                   v
+------------------------+ +--------------------+ +--------------------+
|  78-llm-routers        | | 75-mcp & 70-jev    | | 72-voice           |
|  Guardrails (:4005) -> | | mcptoon, nfp-todo, | | Starvox-64 (:8880) |
|  ExtremeRouter (:20128)| | jev-engine (:20130)| | voxtype, Wyoming   |
+-----------+------------+ +---------+----------+ +--------------------+
            |                        |
            v                        v
+------------------------+ +-------------------------------------------+
|  74-ai-infra           | | 73-memory (4-Layer Memory Plane)          |
|  Ollama CUDA (sanji    | | L1: MEMORY.md/USER.md (cache-frozen)      |
|  :11434), Cred Proxy   | | L2: Honcho (:8000 on tier-fast, Redis)    |
|  (:8115), bwrap/Podman | | L3: GBrain (:8012 SQLite WAL+FTS5 +       |
+------------------------+ |     calibre_catalog / 200-book LRU deep)  |
                           | L4: Write Firewall + Sleep Consolidation  |
                           +-------------------------------------------+
```

*(LLM Observability — OTel Collector `:4318`/`:8889`, Langfuse MIT Core `:3005`, ClickHouse `:8124`, and `langfuse-exporter :9898` — lives in `layers/20-services/26-monitoring/`.)*

---

## 1. Host Target Assignments (Machine x Tier Mapping)

| Tier | Host Placement | Primary Machine(s) | Active Components |
| :--- | :--- | :--- | :--- |
| `70-jev` | System-1 Email & Triage | `sanji`, `luffy` | `jev-engine` (`:20130`) |
| `71-harness` | 3-Agent Split & PTY Monitor | `luffy` (24/7), `sanji` (interactive) | Hermes `v1.1.1+` (`:8085`), Pi Durable TS (`:8089`), AGY `1.5.29` worktree adapter, `herdr` |
| `72-voice` | Neural TTS/STT & Dictation | `sanji`, `luffy` | Starvox-64 / AsyncVoice (`:8880`), `voxtype-onnx`, Wyoming (`:10200`–`:10400`) |
| `73-memory` | 4-Layer Memory Plane | `luffy` (clients on `sanji`) | Honcho (`:8000` + Redis `:6379`), GBrain (`:8012` + 2-tier Calibre isolation), Write Firewall & Sleep Consolidation |
| `74-ai-infra` | Inference & Execution Sandboxes | `sanji` (CUDA GPU), `luffy` + `sanji` (sandboxes) | Ollama CUDA (`sanji:11434`), Credential Proxy (`:8115`), `bwrap`/Podman (+ opt-in `luffy` `microvm.nix`) |
| `75-mcp` | Unified MCP Tooling | `sanji`, `luffy` | `mcptoon`, `nfp-todo`, `pi-a2a-mcp`, `honcho_remote_mcp`, `gbrain` (`search_library`/`deep_index_book`), `nfp-gate` compat |
| `76-orchestrators` | Legacy Orchestrators (disabled) | `luffy` (files kept, `enable = false`) | Superseded by Pi Durable (`:8089`) + Unified Command Center (`:3102`) |
| `77-dash-desk-ui` | Unified Command Center & Alerts | `luffy` (`:3102` / `gate.nfp.nix`), `sanji` (`approval-ui.py`) | Consolidated 5-view Eva UI, WS stream, Memo gates, `/steer`, Kill Switch, urgent push dispatcher |
| `78-llm-routers` | Guardrails & Pluggable Gateway | `luffy` (`:4005` -> `:20128`) | Inline Circuit Breakers (`:4005`), ExtremeRouter (`127.0.0.1:20128`), LiteLLM (`:4000`, opt-in for Repo 2) |
| `79-skills` | Shared Skill Catalog | `sanji`, `luffy` | Declarative skills (noisy GUI skills excluded from Hermes auto-inject via `disabled_skills`) |

---

## 2. Active Network Port Registry (`70-agents`)

| Port | Service Name | Module Location | Status / Notes | Machine(s) |
| :--- | :--- | :--- | :--- | :--- |
| **3102** | Unified Command Center | `77-dash-desk-ui/agent-oversight.nix` | **Active** — 5-view Eva UI, `gate.nfp.nix` behind Authentik, WS + Memo gates + urgent alerts | `luffy` |
| **4005** | Inline Circuit Breakers | `78-llm-routers/guardrails.nix` | **Active** — Synchronous `$3/$15` caps, `2.5x/5x` velocity, 3-retry loop halt, `/v1/global-pause` | `luffy` |
| **8000** | Honcho | `73-memory/honcho.nix` | **Active** — Layer 2 dialectic memory on `tier-fast` (`127.0.0.1` + `tailscale0`, Redis `:6379`) | `luffy` |
| **8012** | GBrain (MIT) | `73-memory/gbrain.nix` | **Active** — Layer 3 SQLite WAL + FTS5 + 2-tier Calibre (`calibre_catalog` + 200-book LRU `calibre_deep`) | `luffy` |
| **8085** | Hermes Gateway | `71-harness/hermes/hermes.nix` | **Active** — Hermes `v1.1.1+` conversational front door & MCP gateway | `sanji`, `luffy` |
| **8089** | Pi Durable Daemon | `71-harness/pi-durable-ts.nix` | **Active** — `@earendil-works/pi-durable@1.12.0` TS daemon, Memos, sole `todo.md` watcher | `sanji`, `luffy` |
| **8115** | Credential Injection Proxy | `74-ai-infra/credential-proxy.nix` | **Active** — Host-side `__CRED_*__` placeholder swap & default-deny egress | `sanji`, `luffy` |
| **8880** | Hermes Live Voice / Starvox-64 | `71-harness/hermes/hermes-live-voice.nix` | **Active** — Decoupled AsyncVoice (`starvox-64 speak`, tailnet) | `sanji`, `luffy` |
| **9377** | CamoFox Browser | `20-services/24-communication/camofox-browser.nix` | **Active** — Anti-detection headless browser CDP | `sanji`, `luffy` |
| **10200** | Wyoming Piper | `72-voice/wyoming.nix` | **Active** — Wyoming TTS endpoint (Tailnet-only) | `luffy` |
| **10300** | Wyoming Whisper | `72-voice/wyoming.nix` | **Active** — Wyoming STT endpoint (Tailnet-only) | `luffy` |
| **10400** | Wyoming OpenWakeWord | `72-voice/wyoming.nix` | **Active** — Wyoming wake word endpoint (Tailnet-only) | `luffy` |
| **11434** | Ollama (CUDA) | `74-ai-infra/ollama.nix` | **Active** — `pkgs.ollama-cuda` on `sanji` (`nfp.services.ollama.host = "sanji"`) | `sanji` |
| **20128** | ExtremeRouter | `78-llm-routers/extreme-router.nix` | **Active** — Primary gateway backend (`127.0.0.1` + `tailscale0` only, OTel -> `:4318`) | `luffy` |
| **20130** | Jev Engine | `70-jev/jev-engine.nix` | **Active** — System-1 discriminative email & triage daemon | `sanji`, `luffy` |

### Disabled-by-Default / Opt-In Legacy Modules (Files Preserved on Disk)

| Port | Service | Module Location | Disposition |
| :--- | :--- | :--- | :--- |
| **3000** | Hermes Workspace | `71-harness/hermes/workspace.nix` | Disabled (`enable = false`) |
| **3006** | AionUI | `76-orchestrators/aionui.nix` | Disabled (`enable = false`) |
| **3099** | Mission Control | `76-orchestrators/mission-control.nix` | Disabled (`enable = false`) |
| **3101** | Paperclip | `76-orchestrators/paperclip.nix` | Disabled (`enable = false`) |
| **3103** | NFP Gate (standalone) | `77-dash-desk-ui/nfp-gate.nix` | Disabled (`enable = false`; consolidated into `:3102`) |
| **3456** | GNO | `73-memory/gno.nix` | Disabled (`enable = false`) |
| **4000** | LiteLLM Gateway (MIT) | `78-llm-routers/litellm.nix` | Opt-in (`gateway.backend = "litellm"`; preserved for Repo 2) |
| **7777** | Polyfloor API | `76-orchestrators/polyfloor.nix` | Disabled (`enable = false`) |
| **8010** | Brain Service | `73-memory/brain-service.nix` | Disabled (`enable = false`; kept on disk for `ingest_calibre_ai.py`) |
| **8096** | Jarvis PWA (`sanji`) | `77-dash-desk-ui/jarvis-pwa.nix` | Disabled (`enable = false`; superseded by `:3102`) |
| **9119** | Hermes Dashboard | `71-harness/hermes/dashboard.nix` | Disabled (`enable = false`; superseded by `:3102`) |
| **20127** | Jev Pre-Flight Chat Proxy | `78-llm-routers/jev.nix` | Disabled (`enable = false`) |
| **20129** | OmniRoute | `78-llm-routers/omniroute.nix` | Disabled (`enable = false`) |

> [!NOTE]
> Retired/decommissioned hosts (`z0r0` retired 2026-12-11, `nami` decommissioned 2026-10-14) and removed legacy components (`Kong`, `EverOS`, `ContextForge`, `Open WebUI`, `FreeLLMAPI`, `FreeLLMPool`, `Manifest`) are not part of active routing.
