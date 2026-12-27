# Tier 76 — Orchestrators (`76-orchestrators`)

## Tier Purpose

Historical multi-agent orchestrator modules kept on disk under NFP's zero-deletion policy. All active 24/7 durable orchestration and `~/Notes/EverOS/todo.md` dispatching is now owned cleanly by **Pi Durable TS (`layers/70-agents/71-harness/pi-durable-ts.nix`, `:8089`)** paired with the **Unified Command Center (`layers/70-agents/77-dash-desk-ui/agent-oversight.nix`, `:3102`)**.

## Module Registry (All Superseded Modules Disabled via `enable = false`)

| Module | Legacy Port | Disposition |
| :--- | :--- | :--- |
| `hermes-ratchet.nix` | None | Disabled (`enable = false`) — absorbed into Pi Durable TS `:8089` (eliminates `todo.md` race & `sanji` local `nix eval`) |
| `polyfloor.nix` | `7777` | Disabled (`enable = false`) — superseded by Pi Durable `:8089` + Unified Command Center `:3102` |
| `paperclip.nix` | `3101` | Disabled (`enable = false`) |
| `aionui.nix` | `3006` | Disabled (`enable = false`) |
| `mission-control.nix` | `3099` | Disabled (`enable = false`) |
| `executor.nix` | `8105` | Disabled (`enable = false`) |
