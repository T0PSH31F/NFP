# 03. Governance & Security Trust Boundaries

> **Canonical Ground Truth (Phase 4)** — Enforces strict separation between privileged host credentials ("brain") and untrusted agent execution ("hands"), backed by deterministic inline circuit breakers (`:4005`), Pi Durable Memos (`:8089`), Authentik SSO (`gate.nfp.nix`), and urgent-only push alerts.

![NFP Governance and Security Trust Boundaries](./diagrams/03-governance-and-security-boundaries.svg)

---

## 1. Brain vs. Hands Security Boundary

| Boundary | Mechanism | Enforcement Guarantee |
| :--- | :--- | :--- |
| **Secrets Isolation** | `clan.core.vars` + `sops-nix` (`/run/secrets` tmpfs only) | Zero plaintext secrets in Git, Nix store, or `/var/lib/omniroute/.env`. `agy_worktree_adapter.py` strips `*_API_KEY`, `*_TOKEN`, `*_SECRET`, `*_PASSWORD`, `AWS_*`, `SOPS_*`, and proxy overrides before spawning `agy`. |
| **Credential Injection & Egress** | Host-Side Credential Injection Proxy (`:8115`) | Sandboxes receive `__CRED_*__` placeholders only. Outbound HTTPS swaps placeholders **only** when destination matches an explicit per-tool egress allowlist; all other destinations receive **HTTP 403 default-deny**. |
| **Execution Sandboxing** | Hardened `bwrap` + Rootless Podman (default on `luffy` & `sanji`) + opt-in `microvm.nix` (`luffy` / Repo 2 flagship) | Disposable worktree execution with Landlock/seccomp-ready isolation; Firecracker/Cloud Hypervisor microVM shares `/nix/store` read-only over `virtio-fs` with ephemeral overlayfs root. |
| **Network & Ingress** | `tailscale0` + loopback-only firewall; Caddy + Authentik `forward_auth` on `https://gate.nfp.nix` | Zero global firewall openings on `honcho :8000`, `ntfy-sh :8099`, `jev-exporter :20132`, `lead-triage-webhook :20131` (constant-time Bearer/HMAC auth), `guardrails :4005`, `gbrain :8012`, `pi-durable :8089`, or `command-center :3102`. |
| **Browser vs. Local CLI Auth** | Authentik `forward_auth` on `https://gate.nfp.nix` (and `wss://gate.nfp.nix/ws`) + CSRF double-submit cookie | Browsers/PWAs authenticate via Authentik SSO (including WebSocket upgrade). Local/tailnet CLI & alert clients (`approval-ui.py`, `glados-alert.py`, `nfp-gate` CLI/MCP) hit `:3102` directly without Authentik HTML redirects; agent attempts to self-approve `/api/memos/*/decide` or `/api/actions/*/complete` return **HTTP 403**. |

---

## 2. Deterministic Inline Circuit Breakers (`:4005`, Outside LLM Control)

Every LLM request and gated tool call passes synchronously through `layers/70-agents/78-llm-routers/guardrails.py`:

1. **Problem-Level Loop Detection:** Hashes `(tool_name, normalized_target, normalized_error_signature)` (stripping UUIDs, timestamps, line numbers, PIDs) and halts with `RETRY_LOOP_TRIPPED` after **3 consecutive semantically equivalent failures**.
2. **Hard Per-Session Spend Caps:** `$3.00` routine default / `$15.00` deep multi-step default (up to `$50.00` only via explicit Memo override). Checked synchronously before forwarding to ExtremeRouter/LiteLLM.
3. **Daily Spend Velocity Guardrails:** Compares rolling 24h spend against 7-day baseline; warns at **2.5x** and halts with `VELOCITY_HALT_5X` + urgent push alert at **5.0x**.
4. **Wall-Clock, Step & Tool Timeouts:** `30s` default tool timeout (`600s` for builds), `15m` run wall-clock ceiling, `100` step ceiling.
5. **Per-Session Read-Only Tool Kill Switch & Global Pause:** `POST /api/sessions/<id>/read-only` arms read-only enforcement across **both** `:4005` (`READ_ONLY_KILL_SWITCH`) and Pi Durable `:8089` between tool requests **without daemon restart**; `POST /api/governance/pause` activates `GLOBAL_PAUSED` across the fleet immediately.
6. **Fixed `damage_control.py`:** Destructive shell commands are blocked unless backed by a valid, non-expired Memo entry in `active_overrides`.

---

## 3. Maintainable Mermaid Source

```mermaid
sequenceDiagram
  autonumber
  participant Agent as Pi Durable (:8089) / Hands
  participant Guard as Inline Breakers (:4005)
  participant CC as Command Center (:3102)
  participant Push as 2B Urgent Dispatcher
  participant Op as Operator (gate.nfp.nix / Authentik)

  Agent->>Guard: pre_llm_call / pre_tool_call (synchronous)
  alt Breaker Tripped (3-retry / $3-$15 cap / 5x velocity / Global Pause)
    Guard-->>Agent: HTTP 429 / 403 HALT
    Guard->>CC: POST /api/alerts/breaker
    CC->>Push: breaker_tripped (300s dedup)
    Push->>Op: Urgent Ping (Matrix :8008 + ntfy-sh :8099) -> gate.nfp.nix/?view=governance
  else High-Impact Tool Call
    Agent->>Agent: beforeTool parks on api.memo (first-committed-wins)
    Agent->>CC: WS delta + POST /api/memos (sanitized args)
    CC->>Push: needs_approval (300s dedup)
    Push->>Op: Urgent Ping -> gate.nfp.nix/?view=approvals
    Op->>CC: Authentik SSO + CSRF + requestId (Approve | Reject | Approve Read-Only)
    CC->>Agent: POST /v1/memos/:taskId/decide -> harness.signal(ApprovalDecision)
    opt Approve Read-Only
      CC->>Guard: POST /v1/read-only (enabled=true, zero restart)
    end
    Agent->>Agent: Resumes cleanly or blocks mutating tools
  end
```

---

## Related Docs

- [01. Fleet System Topology](./01-system-topology.md)
- [02. Memory & Context Lifecycle](./02-memory-and-context-lifecycle.md)
- [Daily Operating Playbook](../OPERATING_PLAYBOOK.md)
- [AGY ACP Integration (JetBrains & Zed)](../agy-acp.md)
