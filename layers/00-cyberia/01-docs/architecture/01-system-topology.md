# 01. NFP Fleet System Topology

> **Canonical Ground Truth (Phase 4)** — Reflects live runtime topology across `luffy`, `sanji`, and `chopper` on the Tailscale/Headscale mesh (`*.nfp.nix`).

![NFP Fleet System Topology](./diagrams/01-system-topology.svg)

---

## 1. Fleet Host Role Split

| Host | Tailnet IP | Hardware | Active Role | Disabled / Offloaded |
| :--- | :--- | :--- | :--- | :--- |
| **`luffy`** | `100.64.0.3` (`192.168.1.54`) | X299 i9-9980XE (18c/36t), 62 GiB RAM, Quadro P620, 6 TB `/Vegapunk_Records` | **Sole AI Control Plane**: Unified Command Center (`:3102` / `gate.nfp.nix`), Hermes (`:8085`), Pi Durable TS (`:8089`), Inline Circuit Breakers (`:4005/v1`), ExtremeRouter (`127.0.0.1:20128`), Honcho (`:8000` + Redis `:6379`), GBrain MIT (`:8012`), PostgreSQL 16 (`:5432`, `max_connections=250`, `shared_buffers=4GB`), OTel Collector (`:4318`, metrics `:8889`), Langfuse MIT Core (`:3005` + ClickHouse `:8124` + exporter `:9898`), VictoriaMetrics (`:8428`), Loki (`:3100`), Grafana (`:3008`), Headscale (`:8086`), Authentik (`:9000`) | `nfp-gate` (`:3103`), `hermes-dashboard` (`:9119`), `hermes-workspace` (`:3000`), `headroom-proxy` (`:8789`), `nfp-jev-classifier` (`:20127`), `executor` (`:8105`), `polyfloor` (`:7777`), `hermes-ratchet`, `brain-service` (`:8010`), `nfp-todo-web` (`:8765`) |
| **`sanji`** | `100.64.0.6` (`192.168.1.68`) | Dell Precision 7680, i7-13850HX, 16 GiB RAM, RTX 1000 Ada (6 GB VRAM) | **Thin Workstation Leaf + Local GPU Inference**: `pkgs.ollama-cuda` (`:11434`, upstream leg for `luffy` gateway), `herdr` live PTY watcher, local `agy` (`1.5.29`), thin Hermes shell pointed at `luffy`, `voxtype-onnx` PTT, `starvox-response-channel.py`, `approval-ui.py` -> `luffy:3102`, `jev-engine` (`:20130`), `email-triage-daemon` (5m), Rofi `nfp-todo` (`Super+.`) | PostgreSQL, `magnitude-inference` (`:11436`), `jarvis-pwa` (`:8096`), `hermes-dashboard` (`:9119`), `omniroute` (`:20128`), `nfp-jev-classifier` (`:20127`), `polyfloor` (`:7777`), `nfp-todo-web` (`:8765`) |
| **`chopper`** | `100.64.0.2` | Pixel 10 Pro XL | **Mobile Operator & Bridge**: Authentik-authenticated PWA access to `https://gate.nfp.nix`, urgent push receiver (**Matrix `:8008` + hardened `ntfy-sh :8099`** default; Telegram optional), Termux/Shizuku `phone-mcp` | N/A |

*Retired hosts: `z0r0` (decommissioned 2026-12-11, archived in `archive/machines/z0r0`) and `nami` (decommissioned 2026-10-14, archived in `archive/machines/nami`). Staged host: `franky` (`layers/00-cyberia/07-clan/staged/machines/franky`).*

---

## 2. Strict 3-Agent Non-Overlap & Dual Oversight

1. **Hermes Agent `v1.1.1+` (`:8085`, MIT, Python):** Sole conversational front door, `SKILL.md` procedural learning loop, bounded parallel research subagents (`max_spawn_depth: 1`, `max_concurrent_children: 3`, `child_timeout_seconds: 600`, `max_steps: 20`, `subagent_auto_approve: false`), official Layer 2 Honcho `MemoryProvider`, and decoupled AsyncVoice / Starvox-64 (`:8880`).
2. **Pi Durable TS Kernel (`@earendil-works/pi-durable@1.12.0`, `:8089`, MIT):** Pure Nix `buildNpmPackage` 24/7 durable workflow engine backed by SQLite WAL + `ExecStartPre` `.backup`, explicit `replay: "safe"` vs. unmarked tool audit, Memo Approval Hook (`allow` / `deny` / `approve_read_only`), live `/v1/steer` + `/v1/read-only`, `hello -> snapshot -> deltas` WS, and sole watcher of `~/Notes/EverOS/todo.md`.
3. **Unmodified AGY (`1.5.29`):** Sole surgical coding worker invoked via `agy-worktree` (`agy -p "<spec>" --sandbox --mode accept-edits --effort high --output-format stream-json`) inside isolated git worktrees with stripped host secrets + independent Evaluator gate, or interactively via `agy acp` (see [AGY ACP Guide](../agy-acp.md)).
4. **Dual Oversight Surfaces:**
   - **`herdr`:** Primary daily live PTY/terminal multiplexer for active Hermes/Pi/AGY sessions (zero port collisions with `:3102`).
   - **Unified Command Center (`luffy:3102` / `https://gate.nfp.nix`):** Evangelion Tactical Telemetry (`data-theme="eva"`) control plane behind Caddy + Authentik `forward_auth` (with direct `:3102` path for local/tailnet CLI, `nfp-gate` MCP, `approval-ui.py`, and `glados-alert.py`), plus urgent-only push alerts (`2B`) on `Needs Approval` and `Breaker Tripped`.

---

## 3. Pluggable Gateway & Observability Spine

- **Pluggable Gateway (`layers.layer-78.llm-routers.gateway.backend`):** All agents route through the single backend-agnostic inline circuit-breaker `/v1` middleware (`luffy:4005`, bound to `127.0.0.1` + `100.64.0.3`):
  - **NFP (`backend = "extremerouter"`):** Forwards to hardened ExtremeRouter (`127.0.0.1:20128`) running verified SOPS provider keys + `sanji:11434` Ollama CUDA across `tier-fast` (~70%), `tier-ops` (~20%), and `tier-frontier` (~10%). Prompt injectors (`Ponytail`/`Caveman`/`Headroom`) are disabled so Layer 1 cache prefixes stay byte-identical.
  - **Repo 2 (`backend = "litellm"`):** Pure MIT LiteLLM OSS (`:4000`, Postgres spend ledger) preserved buildable and evaluated.
- **Observability Spine:** OTel Collector (`:4318`, internal metrics moved to `:8889` off SearXNG `:8888`) applies PII/secret redaction and exports via HTTP `Basic base64(pk:sk)` to **Langfuse MIT Core (`:3005`, zero `/ee`)** backed by ClickHouse (`:8124`), with `langfuse-exporter` (`:9898`) scraping ClickHouse into VictoriaMetrics (`:8428`), Loki (`:3100`), and Grafana (`:3008`).

---

## 4. Maintainable Mermaid Source

```mermaid
flowchart LR
  subgraph CHOPPER["chopper (100.64.0.2) — Mobile"]
    PWA["Browser / PWA\nhttps://gate.nfp.nix"]
    PUSH["Urgent Push Receiver\nMatrix :8008 + ntfy-sh :8099"]
    PMCP["Termux phone-mcp"]
  end

  subgraph SANJI["sanji (100.64.0.6) — Thin Leaf (16 GiB)"]
    HERDR["herdr Live PTY Watcher"]
    VOX["voxtype-onnx PTT +\napproval-ui.py -> :3102"]
    AGY_S["Unmodified AGY 1.5.29\n(agy acp + worktree)"]
    OLLAMA["Ollama CUDA :11434\n(RTX 1000 Ada)"]
    JEV_S["jev-engine :20130 +\nemail-triage 5m"]
  end

  subgraph LUFFY["luffy (100.64.0.3) — Control Plane (62 GiB)"]
    CC["Unified Command Center\n:3102 / gate.nfp.nix\n(Eva UI + Authentik SSO)"]
    ALERT["2B Urgent Dispatcher\n(Needs Approval / Breaker ONLY)"]
    HERMES["Hermes v1.1.1+ :8085\n+ Starvox-64 :8880"]
    PI["Pi Durable TS :8089\n(SQLite WAL + Memos + todo.md)"]
    AGY_L["AGY Worktree Worker\n+ Evaluator Gate"]
    GW["Inline Circuit Breakers\n:4005/v1 (tailscale0)"]
    ER["ExtremeRouter 127.0.0.1:20128\n(Repo 2: LiteLLM MIT :4000)"]
    MEM["4-Layer Memory\nHoncho :8000 + Redis :6379\nGBrain :8012 (SQLite+FTS5)"]
    OBS["OTel :4318/:8889 ->\nLangfuse MIT :3005 + CH :8124\nVM :8428 + Loki :3100 + Grafana :3008"]
  end

  PWA <-->|"WSS hello->snapshot->deltas"| CC
  CC -->|"Needs Approval / Breaker"| ALERT --> PUSH
  VOX --> HERMES
  HERMES -->|"MCP work order"| PI
  PI -->|"isolated worktree"| AGY_L
  PI <-->|"WS :8089/ws"| CC
  HERMES & PI & MEM --> GW --> ER
  OLLAMA --> ER
  GW & HERMES & PI & AGY_L --> OBS
```

---

## Related Docs

- [02. Memory & Context Lifecycle](./02-memory-and-context-lifecycle.md)
- [03. Governance & Security Boundaries](./03-governance-and-security-boundaries.md)
- [Daily Operating Playbook](../OPERATING_PLAYBOOK.md)
- [AGY ACP Integration (JetBrains & Zed)](../agy-acp.md)
