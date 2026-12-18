# Agent Layers Architecture Map (`70-agents`)

## Overview

The `70-agents` layer structure divides AI capabilities across 10 focused sub-tiers (70–79): deterministic pre-flight decision engines (`70-jev`), user-facing agent harnesses (`71-harness`), voice engines (`72-voice`), memory/RAG databases (`73-memory`), inference hardware infrastructure (`74-ai-infra`), Model Context Protocol (MCP) tool catalogs (`75-mcp`), multi-agent orchestrators (`76-orchestrators`), web/desktop UIs (`77-dash-desk-ui`), LLM routing proxies (`78-llm-routers`), and skill packages (`79-skills`).

```
                  +-----------------------------------+
                  |  77-dash-desk-ui / 71-harness     |
                  | (Jarvis PWA, Hermes, Pi, Agy)     |
                  +-----------------+-----------------+
                                    |
          +-------------------------+-------------------------+
          |                         |                         |
          v                         v                         v
+-------------------+     +-------------------+     +-------------------+
|  78-llm-routers   |     |    75-mcp         |     |    72-voice       |
| (Extreme, Omni,   |     | (mcptoon,         |     | (voxtype-onnx,    |
|  70-jev :20127)   |     |  nfp-todo, phone) |     |  GLaDOS, Wyoming) |
+---------+---------+     +---------+---------+     +-------------------+
          |                         |
          v                         v
+-------------------+     +-------------------+
|   74-ai-infra     |     |    73-memory      |
| (Ollama CUDA)     |     | (brain-service,   |
|                   |     |  Honcho, GNO)     |
+-------------------+     +-------------------+
```

---

## 1. Host Target Assignments (Machine × Tier Mapping)

| Tier | Host Placement | Primary Machine(s) | Enabling Tag / Scope |
| :--- | :--- | :--- | :--- |
| `70-jev` | Edge Router & Email Triage | `sanji`, `luffy` | `ai-router`, `workstation`, `homelab` |
| `71-harness` | Workstation & Homelab | `sanji`, `luffy` | `ai-agent`, `workstation`, `development` |
| `72-voice` | Local Dictation & Neural Voice | `sanji`, `luffy` | `desktop`, `ai-agent`, `homelab` |
| `73-memory` | Central PKB & Observability | `luffy` (clients on `sanji`) | `pkb-node`, `ai-server` |
| `74-ai-infra` | Local GPU Inference | `sanji`, `luffy` | `ai-inference`, `gpu-compute` |
| `75-mcp` | Unified MCP Gateway (`mcptoon`) | `sanji`, `luffy` | `ai-agent`, `workstation` |
| `76-orchestrators` | Central Orchestrators & Clients | `luffy` (server), `sanji` (client + `hermes`) | `ai-server`, `agent-orchestrator` |
| `77-dash-desk-ui` | Jarvis PWA Command Center | `sanji` | `layers.layer-77.dash-desk-ui.jarvis-pwa` |
| `78-llm-routers` | ExtremeRouter & OmniRoute + Jev | `luffy` (`:20128`, `:20129`), `sanji`/`luffy` (`:20127`) | `ai-server`, `ai-router` |
| `79-skills` | Flake-wide Package Catalog | `sanji`, `luffy` | Declarative defaults |

---

## 2. Active Network Port Registry (`70-agents`)

| Port | Service Name | Module Location | Service Description | Machine(s) |
| :--- | :--- | :--- | :--- | :--- |
| **3005** | Langfuse | `73-memory/langfuse.nix` | LLM Observability & Tracing | `luffy` |
| **3006** | AionUI | `76-orchestrators/aionui.nix` | AI Cowork Web Interface (clients on `sanji`) | `luffy` |
| **3099** | Mission Control | `76-orchestrators/mission-control.nix` | Fleet Agent Control Dashboard (clients on `sanji`) | `luffy` |
| **3101** | Paperclip | `76-orchestrators/paperclip.nix` | Multi-agent task queue engine (clients on `sanji`) | `luffy` |
| **3456** | GNO | `73-memory/gno.nix` | Knowledge graph & hybrid search | `luffy` |
| **7777** | Polyfloor API | `76-orchestrators/polyfloor.nix` | Polyfloor FastAPI (Tailnet-only) | `luffy` |
| **8010** | Brain-service | `73-memory/brain-service.nix` | PKB RAG ingestion, MCP & query API | `luffy` |
| **8085** | Hermes Gateway | `71-harness/hermes/hermes.nix` | Hermes API gateway endpoint | `sanji`, `luffy` |
| **8089** | Pi Durable Daemon | `71-harness/pi-coding-agent.nix` | 24/7 durable Pi coding agent | `sanji`, `luffy` |
| **8096** | Jarvis PWA | `77-dash-desk-ui/` | Split-Canvas PWA Command Center | `sanji` |
| **8880** | Hermes Live Voice | `71-harness/hermes/hermes-live-voice.nix` | Live voice server | `sanji`, `luffy` |
| **9119** | Hermes Dashboard | `71-harness/hermes/dashboard.nix` | Hermes status REST API | `sanji`, `luffy` |
| **9377** | Camoufox Browser | `71-harness/hermes/hermes.nix` | Anti-detection headless browser | `sanji`, `luffy` |
| **10200** | Wyoming Piper | `72-voice/wyoming.nix` | Wyoming TTS endpoint (Tailnet-only) | `luffy` |
| **10300** | Wyoming Whisper | `72-voice/wyoming.nix` | Wyoming STT endpoint (Tailnet-only) | `luffy` |
| **10400** | Wyoming OpenWakeWord | `72-voice/wyoming.nix` | Wyoming wake word endpoint (Tailnet-only) | `luffy` |
| **11434** | Ollama | `74-ai-infra/ollama.nix` | Local LLM inference (CUDA on `sanji`) | `sanji`, `luffy` |
| **20127** | Jev Pre-Flight Proxy | `78-llm-routers/jev.nix` | System-1 pre-flight LLM router (`127.0.0.1:20127`) | `sanji`, `luffy` |
| **20128** | ExtremeRouter | `78-llm-routers/extreme-router.nix` | Primary multi-provider LLM router | `luffy` |
| **20129** | OmniRoute | `78-llm-routers/omniroute.nix` | Fallback LLM router & quota engine | `luffy` |
| **20130** | Jev Engine | `70-jev/jev-engine.nix` | Discriminative triage & email engine | `sanji`, `luffy` |

> [!NOTE]
> Retired/decommissioned hosts (`z0r0` retired 2026-12-11, `nami` decommissioned 2026-10-14) and superseded modules (`Kong`, `EverOS`, `ContextForge`, `Open WebUI`, `FreeLLMAPI`, `FreeLLMPool`, `Manifest`) have been removed from active routing.
