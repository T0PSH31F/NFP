# 📚 Nix Flake Pirates (NFP) Documentation Index

Comprehensive navigational index and architecture registry for the Nix Flake Pirates infrastructure.

---

## 🗺️ Fleet Topology & Mesh Architecture

```mermaid
graph TD
    subgraph WAN [WAN / External Ingress]
        Internet[Public Internet]
        DuckDNS[lovelain.duckdns.org]
    end

    subgraph Tailnet [Tailscale Mesh Network: 100.64.0.0/10]
        chopper[chopper: 100.64.0.2<br/>Pixel 10 Pro XL Mobile Node]
        luffy[luffy: 100.64.0.3<br/>Homelab, AI Router & PKB Hub]
        ipad[Jasmine-Ipad: 100.64.0.5<br/>Tablet Client]
        sanji[sanji: 100.64.0.6<br/>Mobile Workstation & Local Inference]
    end

    subgraph ServicesLuffy [luffy Services]
        HS[Headscale :8086]
        AG[AdGuard DNS :53 / :3002]
        CC[Unified Command Center :3102]
        GR[Circuit Breakers :4005]
        XR[ExtremeRouter 127.0.0.1:20128]
        PI[Pi Durable :8089]
        MEM[Honcho :8000 / GBrain :8012]
        LF[Langfuse MIT :3005 / OTel :4318]
        CAD1[Caddy & Authentik Ingress]
    end

    subgraph ServicesSanji [sanji Services]
        HERDR[herdr Live PTY Monitor]
        AGY[AGY 1.5.29 Worktrees]
        JEV[Jev Engine :20130]
        OLLAMA[Ollama CUDA :11434]
        VOX[Voxtype ONNX Parakeet v3]
    end

    subgraph StorageMesh [Decentralized Storage & Backups]
        NAS[Buffalo NAS /mnt/NAS<br/>SMB 1.0]
        GDrive[Google Drive ~/GoogleDrive<br/>rclone]
        Vault[Syncthing Vault Mesh<br/>clan-vault + projects-vault + notes-vault]
    end

    Internet --> DuckDNS
    DuckDNS --> CAD1
    CAD1 --> HS
    luffy --- sanji
    luffy --- chopper
    luffy --- ipad

    luffy -.-> Vault
    sanji -.-> Vault

    luffy --> NAS
    sanji --> NAS
```

---

## 📑 Core Documentation Categories

### 1. Fleet & Network Infrastructure
- [Herdr Fleet Management](file:///home/t0psh31f/Clan/NFP/layers/00-cyberia/01-docs/herdr-fleet.md) — Multi-node persistent agent workspaces across `sanji`, `luffy`, and `chopper`.
- [Fleet Provisioning Guide](file:///home/t0psh31f/Clan/NFP/layers/00-cyberia/01-docs/FLEET_PROVISIONING.md) — Zero-touch live installer & bootstrapping.
- [Network Setup Guide](file:///home/t0psh31f/Clan/NFP/layers/00-cyberia/01-docs/network-setup-guide.md) — Headscale control plane, AdGuard Home DNS, and Caddy reverse proxy.
- [Fleet Port Registry](file:///home/t0psh31f/Clan/NFP/layers/00-cyberia/01-docs/ports.md) — Complete TCP/UDP port mapping authority.
- [Live Installer Deployment](file:///home/t0psh31f/Clan/NFP/layers/00-cyberia/01-docs/deploy-from-live.md) — Rescue, recovery, and offline deployment.
- [General Deployment Guide](file:///home/t0psh31f/Clan/NFP/layers/00-cyberia/01-docs/deployment.md) — Fleet rollout procedures.

### 2. Architecture & Design Patterns
- [Desktop Environments & Theming](file:///home/t0psh31f/Clan/NFP/layers/00-cyberia/01-docs/desktop-environments.md) — Unified Layer 30 environments, Layer 40 pure compositors, and Quickshell Rise live-wire effects.
- [Dendritic Coding Patterns](file:///home/t0psh31f/Clan/NFP/layers/00-cyberia/01-docs/Patterns.md) — Rules for `mkDendriticModule`, nested attribute sets, and clean layer separation.
- [Profile Tag Architecture](file:///home/t0psh31f/Clan/NFP/layers/00-cyberia/01-docs/Profile-Architecture.md) — Declarative tags (`desktop`, `server`, `ai-router`) mapping to profiles.
- [Machine Tag Matrix](file:///home/t0psh31f/Clan/NFP/layers/00-cyberia/01-docs/tag-matrix.md) — Inventory of all machines and applied tags.
- [Service Contract System](file:///home/t0psh31f/Clan/NFP/layers/00-cyberia/01-docs/services.md) — `nfp.services.*` declarative contracts.
- [NixOS Anti-Patterns](file:///home/t0psh31f/Clan/NFP/layers/00-cyberia/01-docs/nixos-anti-patterns.md) — Anti-pattern avoidance guide.

### 3. AI Agent Swarm & Visual Architecture
- [System Topology (Mermaid + SVG)](../../../docs/architecture/01-system-topology.md) — Fleet split, 3-agent architecture, dual `herdr` + Command Center oversight, gateway & OTel spine.
- [Memory & Context Lifecycle (Mermaid + SVG)](../../../docs/architecture/02-memory-and-context-lifecycle.md) — 4-Layer Memory Plane, Honcho `tier-fast`, GBrain + 2-tier Calibre isolation.
- [Governance & Security Boundaries (Mermaid + SVG)](../../../docs/architecture/03-governance-and-security-boundaries.md) — Brain vs. hands isolation, `:8115` Credential Proxy, `:4005` Circuit Breakers, Memo Approval Gate + Matrix/`ntfy-sh` push flow.
- [Daily Operating Playbook (Mermaid + SVG)](../../../docs/OPERATING_PLAYBOOK.md) — Operator runbook, `gate.nfp.nix`, `/steer`, Kill Switch, `search_library`/`deep_index_book`, and Clan cutover checklist.
- [AGY ACP IDE Setup](../../../docs/agy-acp.md) — JetBrains & Zed `agy acp` setup.
- [Agent Layer Hierarchy](agent-layers.md) — Structure of layers 70 through 79 (`70-jev` through `79-skills`).
- [AI Stack Reference](ai-stack.md) — Local inference, neural voice (GLaDOS), vision, and routing.
- [AI Agents Catalog](ai-agents.md) — Active agents, tool sets, and capabilities.
- [Hermes Agent Architecture](hermes-agent.md) — Hermes `v1.1.1+` gateway, declarative/mutable split, and Starvox-64 voice.
- [Jev System-1 Decision Engine](jev.md) — Deterministic discriminative email & triage engine (`:20130`).
- [Agent Onboarding Guide](agent-onboarding.md) — Instructions for autonomous agent initialization.
- [Agentbox Sandbox Instructions](agentbox-instructions.md) — Containerized execution boundaries.

### 4. Observability & Monitoring
- [Observability Coverage Matrix](file:///home/t0psh31f/Clan/NFP/layers/00-cyberia/01-docs/observability-coverage-matrix.md) — Prometheus metrics, Langfuse traces, and Loki logs.
- [Fleet Monitoring](file:///home/t0psh31f/Clan/NFP/layers/00-cyberia/01-docs/monitoring.md) — Netdata, Prometheus, and Grafana dash configs.

### 5. Desktop, TUI & Tools
- [Tooling, Gates & Voice Interfaces](file:///home/t0psh31f/Clan/NFP/layers/00-cyberia/01-docs/tooling-and-interfaces.md) — Canonical registry for `nfp-gate` (`:3103`), `starvox-64` (`:8880`), response channel, `agent-oversight` (`:3102`), `ntfy-sh` (`:8099`), and `For Sale$$$` (`:8110`).
- [Desktop Environments & Theming](file:///home/t0psh31f/Clan/NFP/layers/00-cyberia/01-docs/desktop-environments.md) — Layer 30 / 40 decoupling and Quickshell Rise bar customization.
- [Yazelix Terminal Suite](file:///home/t0psh31f/Clan/NFP/layers/00-cyberia/01-docs/yazelix_guide.md) — Yazi, Helix, and Zellij integrated desktop workflow.
- [Vicinae Launcher Secrets](file:///home/t0psh31f/Clan/NFP/layers/00-cyberia/01-docs/vicinae-secrets.md) — Secure key management for quick actions.
- [Post-Rebuild Setup](file:///home/t0psh31f/Clan/NFP/layers/00-cyberia/01-docs/post-rebuild-setup.md) — First boot and post-rebuild verification steps.
