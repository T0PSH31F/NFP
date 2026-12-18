# NFP ↔ Jarvis Enterprise Architecture & Separation of Concerns

> **Canonical Reference** for how `github:T0PSH31F/NFP` (Personal Fleet Flake) and `github:T0PSH31F/Jarvis` (Enterprise Product Engine) fit together with zero duplicate daemons.

---

## 1. Strict Repository Separation of Concerns

| Concern | Owner Repo | Local Path / Flake Input | Responsibilities |
| :--- | :--- | :--- | :--- |
| **Product Engine & Multi-Tenant Appliance** | `T0PSH31F/Jarvis` | `/home/t0psh31f/Clan/Jarvis` (`inputs.jarvis` in NFP `flake.nix`) | `options.services.jarvis` / `jarvis`, white-label branding, `jarvis-pwa-server (:8096)`, `jarvis-screenpipe`, `jarvis-task-watcher`, `jarvis-dream-cycle`, `jarvis-reflection`, `jarvis-oncall-agent`, `jarvis-installer`, `customers/template/`, `targets/` (ISO/QCOW2/Podman), `scripts/{run_evals,roi_parser,setup_wizard,provision_customer,overseer_deploy}.py` |
| **Personal Fleet OS, Hardware & Shared AI Mesh** | `T0PSH31F/NFP` | `/home/t0psh31f/Clan/NFP` | Hardware/desktop configs (`luffy`, `sanji`; `z0r0` retired 2026-12-11), SOPS/Clan secrets, `extreme-router (:20128)`, `omniroute (:20129)`, `nfp-jev-classifier (:20127)`, `jev-engine (:20130)`, `email-triage-daemon`, `pi-durable-daemon (:8089)`, `hermes`, `polyfloor`, `nfp-approval-watcher`, `brain-service (:8010)`, `honcho`, `gno`, `langfuse (:3005)`, `homepage-dashboard` |

**Invariant**: Never duplicate `Jarvis` product modules inside `NFP/layers/`. Modify `Jarvis` in `/home/t0psh31f/Clan/Jarvis` and bump `inputs.jarvis` in NFP.

---

## 2. Zero-Conflict Active Ownership Matrix

| Function | Canonical Owner | Host(s) | Disabled Duplicate |
| :--- | :--- | :--- | :--- |
| **Web Command Center (PWA + A2UI)** | `jarvis-pwa-server` (`:8096`, `Clan/Jarvis`) | `sanji` | Removed `ollama-ui`, `open-webui`, `sillytavern` |
| **Desktop Approval Pop-ups** | `nfp-approval-watcher` (`zenity`, `NFP`; "Open Dashboard" → `:8096`) | `sanji` | Removed redundant `:8108` HTTP server; uses `jarvis-pwa-server (:8096)` |
| **Desktop Perception (Screenpipe)** | `jarvis-screenpipe` (`Clan/Jarvis`) | `sanji` | `layers.layer-40.desktop.screenpipe.enable = false` |
| **Todo / Task Watcher** | `jarvis-task-watcher` (`Clan/Jarvis`) | `sanji` | `layers.layer-73.memory.task-watcher.enable = false` |
| **Nightly Dream Cycle & Reflection** | `jarvis-dream-cycle.timer` (`Clan/Jarvis`) | `sanji` | `layers.layer-71.harness.dream-cycle.enable = false` |
| **Email Triage & Spam Suppression** | `email-triage-daemon` + `jev-engine (:20130)` (`NFP`) | `sanji` | `services.jarvis.emailTriage.enable = false` |
| **System-1 Pre-Flight Proxy & Guard** | `nfp-jev-classifier` (`:20127`, `NFP`, upstream `100.64.0.1:20128`) | `sanji`, `luffy` | `services.jarvis.core.enable = false`; removed `jev-router-plugin` |
| **24/7 Durable Coding Harness** | `pi-durable-daemon` (`:8089`, `NFP`) + `hermes` | `sanji` | `services.jarvis.harness.enable = false` |
| **Primary / Secondary LLM Routers** | `extreme-router (:20128)` + `omniroute (:20129)` on `luffy` | `luffy` | Removed `manifest`, `freellmapi`, `freellmpool`, `litellm`; migrated off retired `z0r0` |
| **Memory & Observability** | `brain-service (:20120)` + `honcho` + `gno` + `langfuse (:3005)` | `luffy` | Removed `context-forge` |
| **Orchestrators & Pipelines** | `hermes`, `pi`, `polyfloor` + `luffy` (`paperclip`, `aionui`, `mission-control`, `lead-triage-webhook`, `ad-hook-miner`) | `sanji`, `luffy` | Removed dormant `opencompany`, `langgraph` |

---

## 3. Decommissioned Modules (Audit Cleanup)

- **Legacy Chat UIs**: `ollama-ui.nix`, `open-webui.nix`, `sillytavern.nix`
- **Superseded LLM Routers**: `manifest.nix`, `freellmapi.nix` (+ `gen-freellmapi-config.sh`), `freellmpool.nix`, `litellm.nix`, `jev-router-plugin.nix` (+ `jev-router-proxy.py`)
- **Dormant Orchestrators & Overlapping Memory**: `opencompany.nix`, `langgraph.nix`, `context-forge.nix`
