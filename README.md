# Nix Flake Pirates (NFP)

> **☠️ Nix Flake Pirates (NFP) Configuration**

![One Piece Theme](assets/character.gif)

[![NixOS](https://img.shields.io/badge/NixOS-Unstable-blue.svg?style=for-the-badge&logo=nixos&logoColor=white)](https://nixos.org)
[![Clan-Core](https://img.shields.io/badge/Clan-Core-orange.svg?style=for-the-badge&logo=rust&logoColor=white)](https://docs.clan.lol)
[![Umbriel](https://img.shields.io/badge/Umbriel-Wayland-9cf.svg?style=for-the-badge&logo=wayland&logoColor=white)](https://github.com/noctalia-dev/umbriel)
[![Sops-Nix](https://img.shields.io/badge/Sops-Encrypted-green.svg?style=for-the-badge&logo=lock&logoColor=white)](https://github.com/Mic92/sops-nix)

> **"Wealth, fame, power. Gold Roger, the King of the Pirates, attained this and everything else the world had to offer."**

Welcome to the **Nix Flake Pirates (NFP)** NixOS configuration repository. This system is a highly modular, declarative, and reproducible infrastructure built on **Clan-Core** and `flake-parts`, featuring a 10-layer dendritic module architecture, self-hosted AI agent swarm control plane, and zero-trust impermanence persistence.

---

## 🏴‍☠️ The Grand Line Fleet

| Character | Machine | Role | Specs & Tags | State |
| :---: | :---: | :---: | :---: | :---: |
| ![Luffy](assets/machines/luffy.png) | **luffy** | Homelab, AI Router & PKB Hub | **Server / Desktop**: X299 Intel i9-9980XE (18c/36t), **RAM**: 62 GiB, **GPU**: Quadro P620, **Storage**: 6TB `/Vegapunk_Records` Btrfs pool (`100.64.0.3` / `192.168.1.54`)<br/>**Tags**: `server`, `homelab`, `desktop`, `development`, `ai-agent`, `ai-server`, `pkb-node`, `gpu-compute`, `cache-server`, `media`, `network-router`, `intel-9th-gen` | 🟢 Active |
| ![Sanji](assets/machines/sanji.png) | **sanji** | Mobile Workstation & Local Inference | **Mobile Workstation**: Dell Precision 7680, **CPU**: i7-13850HX, **RAM**: 16 GiB, **GPU**: RTX 1000 Ada (`100.64.0.6` / `192.168.1.68`)<br/>**Tags**: `desktop`, `workstation`, `laptop`, `gaming`, `development`, `intel-13th-gen`, `gpu-compute`, `ai-agent`, `ai-router`, `ai-inference`, `agent-orchestrator` | 🟢 Active |

* **Mobile Agent Node**: `chopper` (Pixel 10 Pro XL, `100.64.0.2`) connected via Tailnet / Termux MCP bridge (`phone-mcp`).
* **Staged / Disabled Host**: `franky` (`staged/machines/franky/` — leftover pre-upgrade `luffy` chassis: Intel i7-9700F, Gigabyte B365M, 24GB RAM; intentionally disabled outside `machines/` & [clan.nix](clan.nix) pending `/storage` repair, `z0r0` home backup, `luffy` 1TB NVMe migration, and 500GB NVMe handoff).
* **Archived / Retired Hosts**: `z0r0` (decommissioned 2026-12-11 — hardware merged into `luffy`, archived at `archive/machines/z0r0` and `archive/vars/per-machine/z0r0`); `nami` (decommissioned 2026-10-14 — archived at `archive/machines/nami`).

---

## 🏛️ Dendritic Layer Architecture (v2)

Configuration logic is strictly compartmentalized across 10 numbered layers. See [layers/NUMBERING.md](layers/NUMBERING.md) for full governance specs and sub-layer numbering registries.

| Layer Band | Name | Description & Contents |
|:---|:---|:---|
| **00–09** | `00-cyberia` | System documentation, asset templates, tests, audit scripts (`nfp-check.sh`), Clan inventory |
| **10–19** | `10-system` | Core OS foundation, CPU/GPU drivers, users, Btrfs impermanence, kernel/OOM optimizations |
| **20–29** | `20-services` | Networking (Headscale, AdGuard, Caddy, Authentik, Portal), media (`nixarr`), storage (`syncthing`, `restic`), monitoring (`VictoriaMetrics`, `Grafana`, `disk-health`, `homepage-dashboard`) |
| **30–39** | `30-environments` | Unified DE experience (`noctalia` + `quickshell-hud`, `nixarchy-rise`, greeter/theming) |
| **40–49** | `40-desktop` | Wayland compositors (`umbriel` default, `hyprland`, `niri`), file managers, launchers (`rofi`, `vicinae`) |
| **50–59** | `50-cli-tui-programs` | Shells (`zsh`, `nushell`), editors (`neovim`/`nvf`, `helix`), multiplexers (`zellij`, `tmux`), `yazi` |
| **60–69** | `60-gui-programs` | Desktop apps (`brave`, `librewolf`, `camofox`), media (`feishin`), dev IDEs, security containers |
| **70–79** | `70-agents` | 10-tier Agent Subsystem: `70-jev`, `71-harness`, `72-voice`, `73-memory`, `74-ai-infra`, `75-mcp`, `76-orchestrators`, `77-dash-desk-ui`, `78-llm-routers`, `79-skills` |
| **80–89** | `80-lib` | Functional Nix library (`mkDendriticModule`), overlays, custom derivations (`homepage-dashboard`) |
| **90–99** | `90-profiles` | Machine profile tag aggregators (`tags/`) |

---

## 🤖 AI Swarm Control Plane & Agent Ecosystem

NFP includes a production-grade multi-agent autonomous framework structured across tiers 70–79:

* **Voice-to-Voice AI & Dictation (`72-voice`)**:
  - **Aperture Science Neural Voice:** Fully local GLaDOS vocal synthesis via Piper ONNX (`glados-speak`, `glados-tts-cli`) and `hermes-live-voice`.
  - **Global Push-to-Talk Dictation (`voxtype-onnx`):** `Right Alt` push-to-talk running **NVIDIA Parakeet TDT 0.6B v3 (`int8`)** on CPU AVX2 via `onnxruntime` (with `small.en` CPU Whisper fallback) and `wtype` Wayland injection.
  - **Voice Chamber Shortcuts:** `Super + V` (`glados-ptt`), `Super + Shift + V` (`glados-voice --tui`), and `Super + Shift + A -> V/D`.
* **Agent Harnesses (`71-harness`)**: Hermes Agent Gateway (`:8085`), `pi-durable-daemon` (`:8089`), OpenCode, Antigravity IDE (`agy`), Claude Code, Codex, Kiro CLI, Herdr.
* **LLM Routing & Token Guard (`78-llm-routers`, `70-jev`)**: `nfp-jev-classifier` (`:20127` System-1 pre-flight proxy), `ExtremeRouter` (`:20128` on `luffy`), `OmniRoute` (`:20129` on `luffy`).
* **Autonomous Email Triage (`70-jev`)**: Himalaya IMAP daemon + Jev Engine (`:20130`) sorting messages into domain anchors with proactive GLaDOS vocal alerts.
* **Memory & PKB (`73-memory`)**: `brain-service` (`:8010` on `luffy`, FastAPI + pgvector + MCP), `Honcho` (`luffy`), `GNO`, `Langfuse` (`:3005` on `luffy`).
* **Inference Runtimes (`74-ai-infra`)**: Ollama (`:11434` CUDA on `sanji` RTX 1000 Ada and `luffy`), `llama.cpp`, `vLLM`.
* **Orchestration & UIs (`76-orchestrators`, `77-dash-desk-ui`)**: Single-instance `Paperclip` (`:3101`), `AionUI` (`:3006`), `Mission Control` (`:3099`), and `Polyfloor` (`:7777`) on `luffy` with fleet client wiring; `Jarvis PWA` (`:8096`) on `sanji`.
* **MCP Control Surface (`75-mcp`)**: `mcptoon` gateway unifying `mcp-nixos`, `nfp-todo`, `brain`, `nfp-dashboard`, `phone-mcp` (`chopper`), and `pi-a2a`.

---

## 🚀 Quickstart & Session Workflow

### 1. Initialize Workspace

Clone the repository and run the session initialization harness:

```bash
git clone https://github.com/T0PSH31F/NFP.git
cd NFP
./init.sh
```

`./init.sh` verifies dependencies, linter compliance (`nixfmt`, `deadnix`, `statix`), `feature_list.json` schema validity, and machine top-level evaluation (`nfp-check.sh eval` offloads heavy workstation evals from `sanji` to `luffy`).

### 2. Fleet Deployment

NFP uses **Clan-Core** for declarative machine updates:

```bash
# Update all machines in the fleet
clan machines update

# Target a specific host
clan machines update sanji
clan machines update luffy
```

---

## 📚 Core System Documentation

Detailed technical references are maintained under `layers/00-cyberia/01-docs/`:

* **[INDEX.md](layers/00-cyberia/01-docs/INDEX.md)** — Documentation index & Tailnet topology map
* **[agent-onboarding.md](layers/00-cyberia/01-docs/agent-onboarding.md)** — Architectural blueprint & system boot sequence
* **[agent-layers.md](layers/00-cyberia/01-docs/agent-layers.md)** — 70-agents tier request flows, host mapping, and port table
* **[tag-matrix.md](layers/00-cyberia/01-docs/tag-matrix.md)** — Machine × Tag profile matrix and rationale
* **[harness.md](layers/00-cyberia/01-docs/harness.md)** — Harness specification & session verification workflow
* **[ai-stack.md](layers/00-cyberia/01-docs/ai-stack.md)** — Complete AI infrastructure & MCP server map
* **[ports.md](layers/00-cyberia/01-docs/ports.md)** — Fleet port allocation registry
* **[services.md](layers/00-cyberia/01-docs/services.md)** — Active service URLs & endpoints
* **[deployment.md](layers/00-cyberia/01-docs/deployment.md)** — Deployment commands & CI/CD workflows
* **[herdr-fleet.md](layers/00-cyberia/01-docs/herdr-fleet.md)** — Multi-node persistent agent workspaces (`sanji`, `luffy`, `chopper`)
* **[NUMBERING.md](layers/NUMBERING.md)** — Canonical layer numbering standard & CI governance

---

## 📜 License

Distributed under the MIT License. See `LICENSE` for details.
