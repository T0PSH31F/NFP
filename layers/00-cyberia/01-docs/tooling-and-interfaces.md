# Fleet Tooling, Notification Gates & Human-Agent Interfaces

Canonical reference for every operator-facing notification gate, voice bridge, approval queue, browser automation endpoint, and local portal across the NFP fleet.

> **Source of truth:** See [ports.md](file:///home/t0psh31f/Clan/NFP/layers/00-cyberia/01-docs/ports.md) for TCP port allocations and [services.md](file:///home/t0psh31f/Clan/NFP/layers/00-cyberia/01-docs/services.md) for `nfp.services.*` contracts.

---

## Quick Reference Matrix

| Tool / Interface | Port / URI | Primary Host | Source Module | Purpose |
| :--- | :--- | :--- | :--- | :--- |
| **NFP Gate** | `:3103` (`https://gate.nfp.nix`) | `luffy` | [nfp-gate.nix](file:///home/t0psh31f/Clan/NFP/layers/70-agents/77-dash-desk-ui/nfp-gate.nix) / [nfp-gate.py](file:///home/t0psh31f/Clan/NFP/layers/70-agents/77-dash-desk-ui/nfp-gate.py) | Fleet-wide human review, KYC, manual-action & approval gate (WebUI + SSE + CLI + MCP) |
| **Starvox-64 Voice Bridge** | `:8880` | Both | [starvox-64-mcp.py](file:///home/t0psh31f/Clan/NFP/layers/70-agents/75-mcp/starvox-64-mcp.py) / [hermes-live-voice.nix](file:///home/t0psh31f/Clan/NFP/layers/70-agents/71-harness/hermes/hermes-live-voice.nix) | Unified TTS + persona switcher (11 personas) over Kokoro-82M / Piper / espeak-ng |
| **Starvox Response Channel** | Local Wayland / PipeWire | `sanji` | [starvox-response-channel.py](file:///home/t0psh31f/Clan/NFP/layers/70-agents/72-voice/starvox-response-channel.py) + [shell.qml](file:///home/t0psh31f/Clan/NFP/layers/70-agents/72-voice/response-popup/shell.qml) | 2-way voice reply window (~10s VAD) with Quickshell popup + Wyoming Whisper `:10300` |
| **Agent Oversight** | `:3102` | `luffy` | [agent-oversight.nix](file:///home/t0psh31f/Clan/NFP/layers/70-agents/77-dash-desk-ui/agent-oversight.nix) / [agent_oversight.py](file:///home/t0psh31f/Clan/NFP/layers/70-agents/77-dash-desk-ui/agent_oversight.py) | Live agent tasks, evals, token spend & quick action box |
| **Legacy Approval UI** | CLI / Web | Both | [approval-ui.nix](file:///home/t0psh31f/Clan/NFP/layers/70-agents/77-dash-desk-ui/approval-ui.nix) / [approval-ui.py](file:///home/t0psh31f/Clan/NFP/layers/70-agents/77-dash-desk-ui/approval-ui.py) | Earlier A2UI pending approval card interface (`~/.local/share/nfp-alerts`) |
| **ntfy-sh Push Relay** | `:8099` | Both | `layers/20-services/26-monitoring/ntfy-sh.nix` | Local push alerts to `chopper` (topics: `nfp-alerts`, `forsale-alerts`) |
| **GLaDOS Alert Helper** | CLI / MCP | Both | [glados-alert.py](file:///home/t0psh31f/Clan/NFP/layers/70-agents/75-mcp/glados-alert.py) | Convenience wrapper combining TTS alerts & notifications |
| **NFP Todo Blackboard** | `:8765` + MCP | Both | [nfp-todo-mcp.py](file:///home/t0psh31f/Clan/NFP/layers/70-agents/75-mcp/nfp-todo-mcp.py) | Shared `flock`-locked task board (`~/Notes/EverOS/todo.md`) |
| **Camofox Browser** | `:9377` | Both | `layers/20-services/24-communication/camofox-browser.nix` | Anti-detection CDP browser for authenticated platform sessions |
| **SearXNG** | `:8888` | `luffy` | `layers/20-services/27-automation/` | Self-hosted meta-search JSON API (used for resale price comps, research) |
| **For Sale$$$ Studio** | `:8110` | Both | `/home/t0psh31f/Projects/For_Sale$$$` | 5-tab resale upload, AI ID, price comps, CRM, listings & 4×6 thermal label printer portal |

---

## 1. NFP Gate (`:3103` — Human Review & Approval Gate)

Centralized "human hands required" gate used by every agent (Hermes, Pi, OpenCode, Antigravity, For Sale$$$ Studio) so sensitive actions, approvals, KYC steps, and listing sign-offs never happen silently.

- **Health Check:** `GET http://127.0.0.1:3103/api/health`
- **State Storage:** Atomic, Syncthing-safe JSON files in `~/.local/share/nfp-gate/` (`actions/`, `ephemeral/`). Ephemeral secrets are deleted immediately on first pickup (`gate_pickup_secret`).
- **Action Types:** `manual`, `kyc`, `registration`, `captcha`, `capital`, `approval`, `input`, `command`, `artifact`.
- **Urgency Levels:** `immediate`, `critical`, `high`, `normal`, `low`.
- **Auto-Escalation:** High/immediate gates pop up the WebUI on the desktop, push to `ntfy-sh` (`http://127.0.0.1:8099/nfp-alerts`), and speak via `starvox-64`.
- **Key HTTP Routes:**
  - `GET /api/health` — status & counts (`open_actions`, `urgent_actions`, `pending_outbox`, `pending_cards`)
  - `GET /api/actions` / `POST /api/actions` — list or stage a new gate action
  - `GET /api/actions/{id}` / `POST /api/actions/{id}/cancel`
  - `GET /api/outbox` / `GET /api/pending` — Books Factory & legacy A2UI adapters
  - `POST /api/open` — ask desktop watcher to raise/focus the gate UI
- **CLI & MCP:**
  - CLI: `nfp-gate status | list | request | wait | open | cancel | pickup`
  - MCP stdio (`nfp-gate --mcp`): `gui_status`, `gate_status`, `gate_list`, `gate_request`, `gate_wait`, `gate_open`, `gate_cancel`, `gate_pickup_secret`

---

## 2. Starvox-64 (`:8880` — Unified Fleet Voice & Persona Bridge)

Routes every agent through a single active persona/voice profile and local TTS engine so there are no overlapping voice daemons or mismatched voices.

- **Persona List:** `GET http://127.0.0.1:8880/v1/personas` (11 personas configured — e.g. `jarvis`, `adjutant`, GLaDOS)
- **Synthesize Audio:** `POST http://127.0.0.1:8880/v1/tts/synthesize` with `{"text": "...", "persona": "<optional>"}` → returns `audio/wav` + headers (`X-TTS-Engine`, `X-Persona-Id`, `X-Elapsed-Ms`)
- **CLI Wrappers:**
  - `starvox-64 list | active | switch <persona> | reload | speak <text>`
  - `/home/t0psh31f/.local/bin/glados-tts-cli "<text>"`
  - `glados-speak "<text>"`
- **MCP stdio:** `starvox-64-mcp.py --mcp`
- **Proxy Safety:** Always bypass `HTTP_PROXY` for loopback/tailnet voice calls (`trust_env=False` / `ProxyHandler({})`).

---

## 3. Starvox Interactive Response Channel

Automatically opens a ~10-second listening window immediately after a Starvox-64 / GLaDOS voice notification finishes playing:
- Floating Wayland overlay via Quickshell (`response-popup/shell.qml`, Zenity fallback) with mic meter, countdown, and Cancel button.
- Captures 16 kHz mono PCM from PipeWire with adaptive noise-floor VAD + pre-roll buffer.
- Transcribes speech via **Wyoming faster-whisper (`:10300`)**, forwards turn + context to **hermes-live-gateway (`:8880`)**, speaks the reply, and logs conversations to `~/Notes/EverOS/scratch/starvox-conversations.jsonl`.
- Exit phrases: `"cancel"`, `"nevermind"`, `"that's all"`, `"done"`, `"goodbye"`.

---

## 4. For Sale$$$ Resale Automation Studio (`:8110`)

Moved from `:8099` → **`:8110`** to eliminate collision with `ntfy-sh` (and avoid an active service on `:8105`).
- **Full Documentation & Video Demo Script:** [ARCHITECTURE_AND_DEMO.md](file:///home/t0psh31f/Projects/For_Sale$$$/docs/ARCHITECTURE_AND_DEMO.md)
- **n8n Auto-Label Blueprint:** [forsale-auto-label-n8n.json](file:///home/t0psh31f/Projects/For_Sale$$$/automations/forsale-auto-label-n8n.json)
- **Integrations:**
  - Auto-stages listing approvals in **NFP Gate (`:3103`)**
  - Announces new items & sales via **Starvox-64 (`:8880`)**
  - Pushes mobile alerts via **ntfy-sh (`:8099/forsale-alerts`)**
  - Researches live resale price comps via **SearXNG (`:8888`)**
  - Exposes `POST /api/webhooks/sale` to auto-generate & print 4×6 thermal shipping labels (Browser Print, Raw ZPL TCP `:9100`, or CUPS `lp -d`).

---

## 5. Keeping This Document Current

Whenever you add a new local portal, MCP server, notification bridge, or change a port:
1. Update [ports.md](file:///home/t0psh31f/Clan/NFP/layers/00-cyberia/01-docs/ports.md) first (prevent collisions like the old `:8099` overlap).
2. Add or update its row and section here.
3. Verify live health endpoints before claiming a service is active.
