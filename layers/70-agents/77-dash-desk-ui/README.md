# Tier 77 — Unified Command Center & Desktop Watchers (`77-dash-desk-ui`)

## Tier Purpose

The `77-dash-desk-ui` tier hosts NFP's **single consolidated operator control plane** on `luffy` (`:3102` / `https://gate.nfp.nix` behind Tailscale + Authentik SSO), complementing `herdr` live PTY watching without duplicating terminal multiplexing.

## Module Registry

| Module | Description | Option Path | Default Port(s) | Status |
| :--- | :--- | :--- | :--- | :--- |
| `agent-oversight.nix` + `command_center.py` + `ws_lite.py` + `command_center_ui/` | **Unified Command Center** (`gate.nfp.nix`, Eva Tactical Telemetry default UI + Standard light toggle, `hello -> snapshot -> deltas` WS, SQLite WAL `requestId` idempotency, 5 WCAG AA views, 2B urgent-only push dispatcher, full `nfp-gate` CLI/MCP compat) | `layers.layer-77.agent-oversight` | `3102` | **Active (`luffy`)** |
| `approval-ui.nix` + `approval-ui.py` | Desktop notification & popup watcher retargeted to Command Center `:3102` SSE stream (legacy directory polling retired by default) | `layers.layer-77.approval-ui` | None | **Active (desktops)** |
| `nfp-gate.nix` + `nfp-gate.py` | Standalone legacy Gate daemon (superseded by `:3102`; `nfp-gate.py` CLI/MCP & `GateStore` preserved intact) | `layers.layer-77.nfp-gate` | `3103` | Disabled (`enable = false`) |
| `jarvis-contracts.nix` | Service contract definitions for retired `jarvis-pwa` (`:8096` disabled on `sanji`) | `layers.layer-77.dash-desk-ui.jarvis-pwa` | `8096` | Disabled (`enable = false`) |
| `chat-guis.nix` | Optional desktop chat GUIs | `layers.layer-77.chat-guis` | None | Disabled (`enable = false`) |
