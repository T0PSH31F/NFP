<p align="center">
  <img src="layers/00-cyberia/02-assets/branding/nfp-hero-banner.jpg" width="100%" alt="Nix Flake Pirates (NFP) Hero Banner" />
</p>

<h1 align="center">Nix Flake Pirates (NFP)</h1>

<p align="center">
  <strong>Declarative Clan-Core NixOS Fleet, 10-Layer Dendritic Architecture &amp; 3-Agent AI Control Plane</strong>
</p>

<p align="center">
  <a href="https://nixos.org"><img src="https://img.shields.io/badge/NixOS-Unstable-blue.svg?style=for-the-badge&logo=nixos&logoColor=white" alt="NixOS Unstable" /></a>
  <a href="https://docs.clan.lol"><img src="https://img.shields.io/badge/Clan-Core-orange.svg?style=for-the-badge&logo=rust&logoColor=white" alt="Clan-Core" /></a>
  <a href="https://github.com/noctalia-dev/umbriel"><img src="https://img.shields.io/badge/Umbriel-Wayland-9cf.svg?style=for-the-badge&logo=wayland&logoColor=white" alt="Umbriel Wayland" /></a>
  <a href="https://github.com/Mic92/sops-nix"><img src="https://img.shields.io/badge/Sops-Encrypted-green.svg?style=for-the-badge&logo=lock&logoColor=white" alt="Sops-Nix" /></a>
</p>

<p align="center">
  <a href="layers/00-cyberia/01-docs/architecture/01-system-topology.md">Architecture</a> &middot;
  <a href="layers/00-cyberia/01-docs/architecture/02-memory-and-context-lifecycle.md">Memory Plane</a> &middot;
  <a href="layers/00-cyberia/01-docs/architecture/03-governance-and-security-boundaries.md">Governance</a> &middot;
  <a href="layers/00-cyberia/01-docs/OPERATING_PLAYBOOK.md">Operating Playbook</a> &middot;
  <a href="#meet-the-fleet">Fleet</a>
</p>

> **"Wealth, fame, power. Gold Roger, the King of the Pirates, attained this and everything else the world had to offer."**

Welcome to the **Nix Flake Pirates (NFP)** NixOS configuration repository—a modular, reproducible infrastructure built on **Clan-Core** and `flake-parts`, featuring a 10-layer dendritic module architecture, a strict 3-agent AI control plane, and zero-trust Btrfs impermanence persistence.

---

## Meet the Fleet

<table>
  <tr>
    <td align="center" valign="top" width="50%">
      <a href="layers/00-cyberia/02-assets/branding/luffy-mascot-hires.png">
        <img src="layers/00-cyberia/02-assets/branding/luffy-mascot.gif" width="320" alt="Luffy — NFP Control Plane Server Mascot" />
      </a>
      <h3><code>luffy</code> — <code>100.64.0.3</code> Control Plane</h3>
      <p align="left">
        <strong>Hardware:</strong> Alienware Area-51 R5 X299 (<code>i9-9980XE</code> 18c/36t), 62 GiB RAM, Quadro P620, 6 TB <code>/Vegapunk_Records</code> Btrfs pool (LAN <code>192.168.1.54</code>)<br/>
        <strong>AI Control Plane:</strong> <code>:4005</code> Inline Circuit Breakers &rarr; ExtremeRouter (<code>127.0.0.1:20128</code>), Pi Durable (<code>:8089</code>), Hermes <code>v1.1.1+</code> (<code>:8085</code>), Honcho (<code>:8000</code> + Redis <code>:6379</code>) + GBrain MIT (<code>:8012</code>), Eva Unified Command Center (<code>:3102</code> / <code>gate.nfp.nix</code>), OTel (<code>:4318</code>) &rarr; Langfuse MIT Core (<code>:3005</code>)<br/>
        <strong>Tags:</strong> <code>server</code>, <code>homelab</code>, <code>desktop</code>, <code>development</code>, <code>ai-agent</code>, <code>ai-server</code>, <code>pkb-node</code>, <code>gpu-compute</code>, <code>cache-server</code>, <code>media</code>, <code>network-router</code>, <code>intel-9th-gen</code>
      </p>
    </td>
    <td align="center" valign="top" width="50%">
      <img src="layers/00-cyberia/02-assets/branding/sanji-vimsmoke.jpg" width="320" alt="Sanji Vimsmoke — NFP Workstation Mascot" />
      <h3><code>sanji</code> — <code>100.64.0.6</code> Workstation &amp; GPU Leaf</h3>
      <p align="left">
        <strong>Hardware:</strong> Dell Precision 7680 (<code>i7-13850HX</code>), 16 GiB RAM, RTX 1000 Ada GPU (LAN <code>192.168.1.68</code>)<br/>
        <strong>Workstation Stack:</strong> Local CUDA <code>ollama-cuda</code> (<code>:11434</code>), unmodified <code>agy</code> (<code>1.5.29</code>) CLI/ACP isolated worktrees, thin Hermes client, <code>herdr</code> live PTY monitor, <code>voxtype-onnx</code> Parakeet v3 PTT + Starvox overlay, <code>approval-ui.py</code> &rarr; <code>luffy:3102</code><br/>
        <strong>Tags:</strong> <code>desktop</code>, <code>workstation</code>, <code>laptop</code>, <code>gaming</code>, <code>development</code>, <code>intel-13th-gen</code>, <code>gpu-compute</code>, <code>ai-agent</code>, <code>ai-router</code>, <code>ai-inference</code>, <code>agent-orchestrator</code>
      </p>
    </td>
  </tr>
</table>

* **Mobile Agent Node (`chopper` — `100.64.0.2`):** Pixel 10 Pro XL running Tailnet PWA access to `https://gate.nfp.nix`, urgent Matrix + `ntfy-sh` push receiver, and Termux/Shizuku `phone-mcp`.
* **Staged / Disabled Host (`franky`):** `layers/00-cyberia/07-clan/staged/machines/franky/` (leftover pre-upgrade `luffy` chassis: Intel i7-9700F, Gigabyte B365M, 24 GiB RAM; intentionally disabled outside `machines/` & [clan.nix](clan.nix)).
* **Archived / Retired Hosts:** `z0r0` (decommissioned 2026-12-11 — hardware merged into `luffy`, archived at `archive/machines/z0r0`); `nami` (decommissioned 2026-10-14 — archived at `archive/machines/nami`).

<details>
  <summary>Fleet Mascot Gallery (Diable Jambe Modal Strike &amp; Hi-Res Luffy)</summary>
  <br/>
  <table>
    <tr>
      <td align="center" width="50%">
        <img src="layers/00-cyberia/02-assets/branding/sanji-diable-jambe.jpg" width="340" alt="Sanji Diable Jambe Modal Strike Artwork" />
        <br/><sub><strong>Sanji — Diable Jambe Modal Strike</strong></sub>
      </td>
      <td align="center" width="50%">
        <img src="layers/00-cyberia/02-assets/branding/luffy-mascot-hires.png" width="340" alt="Luffy Control Plane Hi-Res Mascot" />
        <br/><sub><strong>Luffy — Control Plane Hi-Res Mascot</strong></sub>
      </td>
    </tr>
  </table>
</details>

---

## Dendritic Layer Architecture (v2)

Configuration logic is strictly compartmentalized across 10 numbered layers. See [layers/NUMBERING.md](layers/NUMBERING.md) for full governance specs and sub-layer numbering registries.

| Layer Band | Name | Description & Contents |
|:---|:---|:---|
| **00–09** | `00-cyberia` | Canonical docs (`01-docs`), branding & system assets (`02-assets`), secrets (`03-treasure`), templates (`04-templates`), tests (`05-tests`), scripts (`06-scripts`), Clan inventory (`07-clan`) |
| **10–19** | `10-system` | Core OS foundation, CPU/GPU drivers, users, Btrfs impermanence, kernel/OOM optimizations |
| **20–29** | `20-services` | Networking (Headscale, AdGuard, Caddy, Authentik, Portal), media (`nixarr`), storage (`syncthing`, `restic`), monitoring (`VictoriaMetrics`, `Grafana`, `OTel`, `Langfuse MIT Core`, `ntfy-sh`) |
| **30–39** | `30-environments` | Unified DE experience (`noctalia` + `quickshell-hud`, `nixarchy-rise`, greeter/theming) |
| **40–49** | `40-desktop` | Wayland compositors (`umbriel` default, `hyprland`, `niri`), file managers, launchers (`rofi`, `vicinae`) |
| **50–59** | `50-cli-tui-programs` | Shells (`zsh`, `nushell`), editors (`neovim`/`nvf`, `helix`), multiplexers (`zellij`, `tmux`), `yazi` |
| **60–69** | `60-gui-programs` | Desktop apps (`brave`, `librewolf`, `camofox`), media (`feishin`), dev IDEs, security containers |
| **70–79** | `70-agents` | 10-tier Agent Subsystem: `70-jev`, `71-harness`, `72-voice`, `73-memory`, `74-ai-infra`, `75-mcp`, `76-orchestrators`, `77-dash-desk-ui`, `78-llm-routers`, `79-skills` |
| **80–89** | `80-lib` | Functional Nix library (`mkDendriticModule`), overlays, custom derivations (`homepage-dashboard`) |
| **90–99** | `90-profiles` | Machine profile tag aggregators (`tags/`) |

---

## AI Swarm Control Plane & Agent Ecosystem

NFP operates a strict **3-Agent Non-Overlapping Architecture** structured across tiers `70-agents` (with full visual diagrams in [01-system-topology.md](layers/00-cyberia/01-docs/architecture/01-system-topology.md)):

* **1. Conversational Front Door & Voice (`71-harness/hermes`, `72-voice`)**:
  - **Hermes Agent `v1.1.1+` (`:8085`)**: Declarative `/etc/hermes/config.yaml` with bounded research subagents (`max_spawn_depth: 1`, `max_concurrent_children: 3`, `max_steps: 20`, `subagent_auto_approve: false`), official Layer 2 Honcho `MemoryProvider`, and decoupled **Starvox-64 / AsyncVoice (`:8880`)** + local GLaDOS Piper neural synthesis.
  - **Global Push-to-Talk Dictation (`voxtype-onnx`)**: `Right Alt` push-to-talk running **NVIDIA Parakeet TDT 0.6B v3 (`int8`)** on CPU AVX2 + Wayland injection (`Super + V` for `glados-ptt`).
* **2. 24/7 Durable Workflow Kernel (`71-harness/pi-durable-ts.nix`, `80-lib/83-packages/pi-durable/`)**:
  - Pure Nix `@earendil-works/pi-durable@1.12.0` (MIT TS, `:8089`) with SQLite WAL + `ExecStartPre` backups, explicit `replay: "safe"` tool audit, Memo Approval Hook, live `/v1/steer` + `/v1/read-only`, and sole watcher of `~/Notes/EverOS/todo.md`.
* **3. Surgical Coding Worker (`71-harness/antigravity.nix`, `agy_worktree_adapter.py`)**:
  - Unmodified `agy` (`1.5.29`) strictly inside isolated git worktrees (`agy -p --sandbox --mode accept-edits --effort high --output-format stream-json`) with stripped host secrets + independent Evaluator verification gate, plus IDE `agy acp` support ([agy-acp.md](layers/00-cyberia/01-docs/agy-acp.md)).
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

## Quickstart & Session Workflow

### 1. Initialize Workspace

```bash
git clone https://github.com/T0PSH31F/NFP.git
cd NFP
./init.sh
./layers/00-cyberia/06-scripts/nfp-overhaul-init.sh
```

`./init.sh` verifies dependencies, linter compliance (`nixfmt`, `deadnix`, `statix`), `feature_list.json` schema validity, and machine top-level evaluation (`nfp-check.sh eval` offloads heavy workstation evals from `sanji` to `luffy`). [`nfp-overhaul-init.sh`](layers/00-cyberia/06-scripts/nfp-overhaul-init.sh) runs the non-mutating overhaul harness cold-start check (toolchain, lock status, RAM headroom). See [ADR 0002](layers/00-cyberia/01-docs/adr/0002-agentic-layer-overhaul-audit-and-adrs.md) for the full overhaul forensic audit and ADRs.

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

## Core System Documentation

All canonical documentation, visual architecture diagrams (Mermaid + SVG), and operator guides live under `layers/00-cyberia/01-docs/`:

* **[01-system-topology.md](layers/00-cyberia/01-docs/architecture/01-system-topology.md)** — Fleet topology, 3-agent split, dual `herdr` + Command Center oversight, gateway & OTel spine (Mermaid + SVG)
* **[02-memory-and-context-lifecycle.md](layers/00-cyberia/01-docs/architecture/02-memory-and-context-lifecycle.md)** — 4-Layer Memory Plane, Honcho `tier-fast`, GBrain + 2-tier Calibre isolation (Mermaid + SVG)
* **[03-governance-and-security-boundaries.md](layers/00-cyberia/01-docs/architecture/03-governance-and-security-boundaries.md)** — Brain vs. hands isolation, `:8115` Credential Proxy, `:4005` Circuit Breakers & Memo Approval Gate (Mermaid + SVG)
* **[OPERATING_PLAYBOOK.md](layers/00-cyberia/01-docs/OPERATING_PLAYBOOK.md)** — Daily operator workflows, `herdr`, `gate.nfp.nix`, `search_library`/`deep_index_book`, and Clan cutover checklist (Mermaid + SVG)
* **[agy-acp.md](layers/00-cyberia/01-docs/agy-acp.md)** — Unmodified `agy acp` setup for JetBrains & Zed (including `AGY_ENABLE_SHARED_SERVER=1` workaround)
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

## License

Distributed under the MIT License. See `LICENSE` for details.

<p align="center">
  <img src="layers/00-cyberia/02-assets/branding/nfp-jolly-roger-flag.jpg" width="100%" alt="Nix Flake Pirates Jolly Roger Flag" />
</p>
