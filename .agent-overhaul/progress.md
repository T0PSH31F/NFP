# NFP Agentic Overhaul — Session Progress Log

## 2026-12-27 — PHASE 1 COMPLETE (1A + 1B + 1C) — MANDATORY STOP GATE
- **Host:** `luffy` (`100.64.0.3`), Branch: `feat/agentic-layer-overhaul`
- **Operator Security Reminder (Amendment 1.4):** Rotate the LUKS and root passwords scrubbed in `5a23bf56` (`layers/00-cyberia/01-docs/agent-onboarding.md`) and rewrite remote Git history (`git filter-repo`) if `NFP` was ever pushed remotely.

### Verified Atomic Commits on `feat/agentic-layer-overhaul`
1. `5a23bf5` — Phase 0 audit, ADRs, backlog & plaintext password scrub
2. `39d9181` — Locked 8 operator amendments into `AUDIT_AND_ADR.md` & `feature_list.json`
3. `a1bf353` — **Phase 1A** Day-1 security/firewall lockdown, secret hygiene, `luffy`/`sanji` host split & `agentaflow-books-mcp` (`:8766`) decoupling
4. `3cba0c9` — **Phase 1B** Pure MIT LiteLLM OSS (`:4000`), Inline Circuit Breakers (`:4005`) + fixed `damage_control.py`, Host Credential Injection Proxy (`:8115`) + hardened `bwrap`/Podman + opt-in `luffy` MicroVM scaffold, Unified 4-Layer Memory Plane + GBrain MIT (`:8012`) + verified 9,489-book Calibre migration (5/5 queries), Relocated Langfuse MIT Core (`26-monitoring/langfuse.nix`, `full | lightweight`), fixed OTel Collector (`:4318` / `:8889`, HTTP Basic auth, PII redaction), ClickHouse `langfuse-exporter` (`:9898`)
5. *(HEAD)* — **Phase 1C** Pluggable gateway contract (`gateway.backend = "extremerouter" | "litellm" | "direct"`), `luffy` set to `"extremerouter"` behind `:4005` inline `/v1` middleware, hardened `extreme-router.nix` (loopback bind, zero live SQLite mutation units, `ExecStartPre` SQLite backups + declarative API sync, OTel `:4318` Basic auth, Ponytail/Caveman/Headroom prompt injectors disabled), LiteLLM preserved buildable/evaluated for Repo 2

### Verification Evidence Summary
- **`tests/overhaul/` (all 6 suites):** **33 / 33 PASSED** (`1.164s`) — covers Phase 1A firewall/auth/Postgres/host-split, LiteLLM 70/20/10 & 23-key parity, 3-retry semantic loop circuit breaker, $3/$15 spend caps, 2.5x/5x velocity guardrails, fixed `damage_control.py` `active_overrides`, live Credential Injection Proxy allowlist/egress-deny/scope-violation sockets, Layer 1-4 Memory Plane & prompt-injection firewall, OTel Basic Auth + PII redaction + ClickHouse exporter, and live `Inline Middleware (:4005) -> ExtremeRouter (:20128) -> OTel` request smoke.
- **Live Calibre -> GBrain Migration (`--live-calibre`):** **9,489 / 9,489 books migrated**, **5 / 5 representative queries verified (`verified_5_of_5: true`)**.
- **Live Service Probes on `luffy`:** ExtremeRouter `:20128/api/health` -> `{"ok":true}`; Langfuse `:3005/api/public/health` -> `{"status":"OK","version":"4.101.0"}`.
- **Nix Fleet Evaluation (`./layers/00-cyberia/06-scripts/nfp-check.sh eval all`):** **PASSED** for both `luffy` and `sanji` (both Phase 1B `litellm` and Phase 1C `extremerouter` topologies evaluated cleanly).
- **Formatting & Lints:** All modified/new `.nix` files passed `nix fmt` + `deadnix --fail` and `./layers/00-cyberia/06-scripts/check-ports-drift.sh` passed. *(Note: repo-wide `nfp-check.sh static` hits a pre-existing `nixfmt` `setOwnerAndGroup` EPERM on untouched `t0psh31f:syncthing`-grouped files like `flake/checks.nix` because `t0psh31f` is not in the `syncthing` group; all touched files were chgrp'd to `users` and formatted cleanly.)*

### Next Gate
**STOPPED AT END OF PHASE 1.** Awaiting operator review of Phase 1 verification receipt and authorization to begin **Phase 2** (Pure Nix `@earendil-works/pi-durable` TS kernel, Hermes `v1.1.1+` declarative/mutable split, unmodified `agy` isolated worktree worker + Evaluator gate, and destructive removal stop gate).

## 2026-12-27 — Phase 2 Complete (3-Agent Execution Layer) — STOPPED at Destructive-Removal Gate
- **1. Books MCP (`:8766`) & Catalog:** Confirmed `agentaflow-books-mcp.service` rename from Phase 1A (`agentaflow-gateway.nix:114`, zero remaining `pi-durable-runner` refs) and registered `agentaflow-books-mcp`, `gbrain`, `pi-durable-mcp`, and `childAllowlists` in `layers/70-agents/75-mcp/server-catalog.nix`.
- **2. Pure Nix `@earendil-works/pi-durable@1.12.0` (MIT TS):** Packaged declaratively via `buildNpmPackage` (`services/pi-durable/default.nix`, real `npmDepsHash = sha256-McLGpzx3nqvxDA/46uxokGte2oKQLyvGRoeDvaasycU=`). Built `/nix/store/2ygn4rh9br5n9gyg5zk1day4b3cmwr6r-nfp-pi-durable-2.0.0` (Node `v22.24.0` native `node:sqlite`) and smoke-tested live `/healthz` + `/v1/audit` on `:18089`. Includes `ExecStartPre` SQLite `.backup`, explicit `TOOL_REPLAY_AUDIT` (5 safe / 5 unsafe), Memo Approval Hook, Layer 2 Observation Masking (`excludeTools` + `clearAtLeastChars`), `hello -> snapshot -> deltas` WS + `requestId` idempotency + `409 Conflict` shared state, `/mcp` endpoint (`pi-durable-mcp.py`), and sole `todo.md` watcher (disabling `hermes-ratchet` & legacy `pi-durable-daemon`).
- **3. Hermes Agent `v1.1.1+`:** Confirmed `flake.lock` rev `e23e0ffe03e968a68600b19f42a57f2217a4f048` is 699 commits ahead of `v1.1.1` (`behind_by: 0`). Removed `hermes-migrate` override clash; enforced declarative `/etc/hermes/config.yaml` vs mutable `/persist/var/lib/hermes`; added `subagents.{model: tier-fast, max_steps: 20, max_spawn_depth: 1, max_concurrent_children: 3, child_timeout_seconds: 600, subagent_auto_approve: false, on_failure: surface, allowed_mcp_servers}`, `memory.write_approval: true`, `observability.read_only_observer: true`; wired exclusively to `:4005/v1`, GBrain `:8012`, Pi Durable `:8089`, OTel `:4318`. Decoupled AsyncVoice/Starvox-64 (`0.0.0.0:8880` behind `tailscale0` firewall, configurable `STARVOX_MODELS_DIR`).
- **4. AGY Isolated Git-Worktree Adapter:** Added `layers/70-agents/71-harness/agy_worktree_adapter.py` + `agy-worktree` wrapper invoking unmodified `agy -p --sandbox --mode accept-edits --effort high --output-format stream-json`, stripping proxy env vars, emitting OTel `AGENT`/`TOOL` spans + Command Center deltas, enforcing independent Evaluator verification gate, and documented `agy acp` (JetBrains + Zed `AGY_ENABLE_SHARED_SERVER=1` workaround) in `docs/agy-acp.md` (note: `docs/*` is gitignored).
- **5. Verification Receipts:**
  - `npm --prefix services/pi-durable test` -> **6/6 pass** (425ms)
  - `test_pi_durable_crash_resume.py` -> **2/2 pass** (0.597s; live `SIGKILL` `rc=-9`, `executionCount=1`, `interrupted` diagnostic)
  - `test_hermes_config_guardrails.py` -> **3/3 pass** (0.002s)
  - `test_agy_worktree_adapter.py` -> **3/3 pass** (0.687s)
  - `nix build` `services/pi-durable/default.nix` -> `/nix/store/2ygn4rh9br5n9gyg5zk1day4b3cmwr6r-nfp-pi-durable-2.0.0`
  - `./layers/00-cyberia/06-scripts/nfp-check.sh eval all` -> **`Evaluation succeeded.` (both `luffy` and `sanji`)**
- **Next Gate:** **STOPPED at Destructive-Removal Gate** (`p2-legacy-harness-router-cleanup`). Zero legacy files deleted pending explicit operator sign-off.

## 2026-12-27 — Phase 1C Remaining Changes Committed (Zero Deletions Policy Active)
- Committed remaining pre-existing Phase 1C/working-tree updates (`extreme-router-combos.py`, `fleet-eval-optimizer.py`, `AGENTS.md`, `.agents/memory/user_profile.md`, `portal/{app.js,index.html}`, SOPS-encrypted `cloudflared.yaml` — verified zero plaintext secrets).
- **(a) Gateway Network Boundary:** Inline circuit-breaker middleware (`:4005`) is exposed strictly on `tailscale0` (`100.64.0.3:4005`) so `sanji` reaches the middleware, while ExtremeRouter (`:20128`) stays bound strictly to loopback (`127.0.0.1:20128`).
- **(b) AGY Worktree Secret Isolation:** `agy_worktree_adapter.py` excludes proxy overrides and raw host secrets from the isolated git-worktree subprocess environment.
