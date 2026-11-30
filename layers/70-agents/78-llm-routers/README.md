# Tier 78 — LLM Routers (`78-llm-routers`)

## Tier Purpose

The `78-llm-routers` tier is responsible for unified API gateways, LLM load balancers, rate limiters, fallback proxies, and multi-provider request routers. It contains ExtremeRouter, OmniRoute, and Jev Tier Router (Kong, FreeLLMAPI, FreeLLMPool, and Manifest are decommissioned). Low-level inference engines (74-ai-infra), agent harnesses (71-harness), and memory DBs (73-memory) do NOT belong here.

## Module Registry

| Module | Description | Option Path | Default Port(s) | Service Type | Enabling Tag(s) |
| :--- | :--- | :--- | :--- | :--- | :--- |
| `extreme-router.nix` | ExtremeRouter OCI container proxy — primary LLM router with 536+ models, 7 native combos, RTK/Headroom/Caveman token optimization, & `/v1/*` endpoints. | `layers.layer-78.llm-routers.extreme-router` | 20128 | Always-on OCI container service (on `z0r0`) | `ai-router`, `ai-agent`, `workstation` |
| `omniroute.nix` | OmniRoute Next.js OCI container LLM routing & fallback gateway (`Failover` + `auto/*` combos). | `services.ai-services.omniroute` | 20129 | Always-on OCI container service (on `luffy`) | `ai-router`, `homelab` |
| `jev-router-plugin.nix` | Jev Tier Router — decision-only streaming pre-flight proxy forwarding to ExtremeRouter. | `layers.layer-78.llm-routers.jev-router-plugin` | 20127 | Always-on systemd service | `ai-router`, `ai-agent`, `homelab` |

> [!NOTE]
> **Dual Router Architecture**: ExtremeRouter runs on `z0r0` on port `20128` (tailnet + local), while OmniRoute runs on `luffy` on port `20129` with an ExtremeRouter upstream node (`xr`). Harnesses connect directly to `ExtremeRouter` (`z0r0.nfp.nix:20128/v1`), `OmniRoute` (`luffy.nfp.nix:20129/v1`), or local `Jev` (`127.0.0.1:20127/v1`).

## Tier Relationships

- **Sits In Front Of**: Backends in `74-ai-infra` (Ollama `:11434`, llama.cpp `:8080`, vLLM `:8000`) and external cloud APIs (OpenAI, Anthropic, Gemini, OpenRouter).
- **Sits Behind**: Client harnesses in `71-harness` (OpenCode, Hermes, Pi, Codex, Claude Code, Antigravity), orchestrators in `76-orchestrators` (Polyfloor, LangGraph), and desktop UIs in `77-dash-desk-ui`.

> [!NOTE]
> **Polyfloor model discovery**: Polyfloor (`76-orchestrators/polyfloor.nix`) points `services.polyfloor.routerEndpoint` directly at `ExtremeRouter` (`http://z0r0.nfp.nix:20128/v1` from `luffy`, or `http://127.0.0.1:20128/v1` local) and enumerates models via `GET {base}/models`.
