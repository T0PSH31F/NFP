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

NFP operates a strict **3-Agent Non-Overlapping Architecture** structured across tiers `70-agents` (with full visual diagrams in [docs/architecture/01-system-topology.md](docs/architecture/01-system-topology.md)):

* **1. Conversational Front Door & Voice (`71-harness/hermes`, `72-voice`)**:
  - **Hermes Agent `v1.1.1+` (`:8085`)**: Declarative `/etc/hermes/config.yaml` with bounded research subagents (`max_spawn_depth: 1`, `max_concurrent_children: 3`, `max_steps: 20`, `subagent_auto_approve: false`), official Layer 2 Honcho `MemoryProvider`, and decoupled **Starvox-64 / AsyncVoice (`:8880`)** + local GLaDOS Piper neural synthesis.
  - **Global Push-to-Talk Dictation (`voxtype-onnx`)**: `Right Alt` push-to-talk running **NVIDIA Parakeet TDT 0.6B v3 (`int8`)** on CPU AVX2 + Wayland injection (`Super + V` for `glados-ptt`).
* **2. 24/7 Durable Workflow Kernel (`71-harness/pi-durable-ts.nix`, `services/pi-durable/`)**:
  - Pure Nix `@earendil-works/pi-durable@1.12.0` (MIT TS, `:8089`) with SQLite WAL + `ExecStartPre` backups, explicit `replay: "safe"` tool audit, Memo Approval Hook, live `/v1/steer` + `/v1/read-only`, and sole watcher of `~/Notes/EverOS/todo.md`.
* **3. Surgical Coding Worker (`71-harness/antigravity.nix`, `agy_worktree_adapter.py`)**:
  - Unmodified `agy` (`1.5.29`) strictly inside isolated git worktrees (`agy -p --sandbox --mode accept-edits --effort high --output-format stream-json`) with stripped host secrets + independent Evaluator verification gate, plus IDE `agy acp` support ([docs/agy-acp.md](docs/agy-acp.md)).
* **Dual Oversight Surfaces (`herdr` + Unified Command Center `77-dash-desk-ui`)**:
  - **`herdr`**: Primary daily live PTY/terminal multiplexer for active agent sessions.
  - **Unified Command Center (`luffy:3102` / `https://gate.nfp.nix`)**: Consolidates `agent-oversight`, `nfp-gate`, and `approval-ui.py` into ONE lean Evangelion Tactical Telemetry (`data-theme="eva"`) control plane behind Tailscale + Authentik SSO, with `hello -> snapshot -> deltas` WebSocket, `requestId` idempotency, and urgent-only **Matrix Synapse (`:8008`) + hardened `ntfy-sh` (`:8099`)** push alerts (`Needs Approval` / `Breaker Tripped` only; optional Telegram bridge off by default). Redundant UIs (`nfp-gate :3103`, `hermes-dashboard :9119`, `jarvis-pwa :8096`, `nfp-todo-web :8765`) are cleanly disabled via `enable = false`.
* **Pluggable LLM Gateway & Inline Circuit Breakers (`78-llm-routers`, `70-jev`)**:
  - Synchronous inline `/v1` circuit-breaker middleware (`luffy:4005`, `tailscale0`: 3-retry loop halt, `$3/$15` caps, `2.5x/5x` velocity, Global Pause, fixed `damage_control.py`) fronting hardened `ExtremeRouter` (`127.0.0.1:20128` on `luffy`, with pure MIT `LiteLLM OSS :4000` preserved for Repo 2) and `sanji:11434` `pkgs.ollama-cuda`.
  - `jev-engine` (`:20130`) handles discriminative System-1 email & filesystem triage (`nfp-jev-classifier :20127` chat proxy disabled).
* **Unified 4-Layer Memory & Observability (`73-memory`, `26-monitoring`)**:
  - **Layer 1**: Cache-frozen `MEMORY.md` (`<= 2,200` chars) + `USER.md` (`<= 1,375` chars).
  - **Layer 2**: **Honcho (`:8000` + Redis `:6379`)** routed to `:4005/v1` on **`tier-fast`** + Pi Durable `$0` Observation Masking.
  - **Layer 3**: **GBrain MIT (`:8012`, SQLite WAL + FTS5)** project vault strictly isolated from 2-tier Calibre (`calibre_catalog` metadata-only `12.23 MiB` via `search_library`, plus lazy `deep_index_book` into 200-book LRU `calibre_deep`).
  - **Layer 4**: Write-Admission Firewall + overnight Sleep Consolidation (strictly skipping `calibre_*`).
  - **Observability**: OTel Collector (`:4318`, metrics `:8889`) with PII redaction -> **Langfuse MIT Core (`:3005`, zero `/ee`)** + ClickHouse (`:8124`) + `langfuse-exporter` (`:9898`) -> VictoriaMetrics (`:8428`), Loki (`:3100`), Grafana (`:3008`).
* **MCP Control Surface (`75-mcp`)**: `mcptoon` gateway unifying `mcp-nixos`, `nfp-todo`, `gbrain` (`gbrain_search`, `search_library`, `deep_index_book`), `honcho`, `pi-durable-mcp`, `nfp-gate` (`:3102`), `agentaflow-books-mcp` (`:8766`), `starvox-64`, `phone-mcp` (`chopper`), and `codegraph`.

---

## 🚀 Quickstart & Session Workflow

### 1. Initialize Workspace

Clone the repository and run the session initialization harness:

```bash
git clone https://github.com/T0PSH31F/NFP.git
cd NFP
./init.sh
./.agent-overhaul/init.sh
```

`./init.sh` verifies dependencies, linter compliance (`nixfmt`, `deadnix`, `statix`), `feature_list.json` schema validity, and machine top-level evaluation (`nfp-check.sh eval` offloads heavy workstation evals from `sanji` to `luffy`). [`.agent-overhaul/init.sh`](.agent-overhaul/init.sh) runs the non-mutating overhaul harness cold-start check (toolchain, lock status, RAM headroom, feature status).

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

Visual architecture diagrams and operator guides live under `docs/`, with deep service references under `layers/00-cyberia/01-docs/`:

* **[01-system-topology.md](docs/architecture/01-system-topology.md)** — Fleet topology, 3-agent split, dual `herdr` + Command Center oversight, gateway & OTel spine (Mermaid + SVG)
* **[02-memory-and-context-lifecycle.md](docs/architecture/02-memory-and-context-lifecycle.md)** — 4-Layer Memory Plane, Honcho `tier-fast`, GBrain + 2-tier Calibre isolation (Mermaid + SVG)
* **[03-governance-and-security-boundaries.md](docs/architecture/03-governance-and-security-boundaries.md)** — Brain vs. hands isolation, `:8115` Credential Proxy, `:4005` Circuit Breakers & Memo Approval Gate (Mermaid + SVG)
* **[OPERATING_PLAYBOOK.md](docs/OPERATING_PLAYBOOK.md)** — Daily operator workflows, `herdr`, `gate.nfp.nix`, `search_library`/`deep_index_book`, and Clan cutover checklist (Mermaid + SVG)
* **[agy-acp.md](docs/agy-acp.md)** — Unmodified `agy acp` setup for JetBrains & Zed (including `AGY_ENABLE_SHARED_SERVER=1` workaround)
* **[INDEX.md](layers/00-cyberia/01-docs/INDEX.md)** — Documentation index & Tailnet topology map
* **[agent-onboarding.md](layers/00-cyberia/01-docs/agent-onboarding.md)** — Architectural blueprint & system boot sequence
* **[agent-layers.md](layers/00-cyberia/01-docs/agent-layers.md)** — 70-agents tier request flows, host mapping, and active port table
* **[ports.md](layers/00-cyberia/01-docs/ports.md)** — Fleet port allocation registry
* **[services.md](layers/00-cyberia/01-docs/services.md)** — Active service URLs & endpoints
* **[observability-coverage-matrix.md](layers/00-cyberia/01-docs/observability-coverage-matrix.md)** — Fleet OTel, Langfuse MIT, VictoriaMetrics, Loki & Grafana coverage
* **[NUMBERING.md](layers/NUMBERING.md)** — Canonical layer numbering standard & CI governance

### Upstream Clan-Core Documentation

Instead of vendoring static PDF snapshots in-repo, refer directly to upstream Clan documentation:

* **[Clan Docs Home](https://docs.clan.lol/)** — Architecture, inventory, and CLI reference
* **[Clan Vars & Secrets](https://docs.clan.lol/guides/vars/vars-backend/)** — `clan.core.vars` generators and SOPS/age secret storage
* **[Clan Modules & Services](https://docs.clan.lol/guides/services/community/)** — Composing `clan.service` modules across machines
* **[Clan Networking & Backups](https://docs.clan.lol/guides/networking/networking/)** — Mesh transport, deployment parameters, and Borg/Restic backups

---

## 📜 License

Distributed under the MIT License. See `LICENSE` for details.
