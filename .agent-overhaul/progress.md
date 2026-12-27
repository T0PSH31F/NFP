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

## 2026-12-27 — Phase 3 Complete (Unified Command Center + GBrain 2-Tier Calibre Isolation) — STOPPED FOR REVIEW
- **Zero File Deletions Enforced:** Zero files deleted (`git diff --diff-filter=D` empty). Superseded UIs cleanly disabled via `enable = false`: `nfp-gate.nix` (`:3103`), `hermes/dashboard.nix` (`:9119` on `luffy`, `sanji`, and `ai-agent` tag default), `jarvis-pwa` (`:8096` on `sanji`), and standalone `nfp-todo-web` (`:8765`, `enableWebUi = false`).
- **1. Unified Command Center (`luffy:3102` + `gate.nfp.nix` behind Tailscale/Authentik):**
  - Added zero-dependency RFC 6455 WS module (`layers/70-agents/77-dash-desk-ui/ws_lite.py`), backend (`command_center.py`), and 5 responsive WCAG AA / anti-slop views (`command_center_ui/{index.html,app.css,app.js}`).
  - Connected upstream to Pi Durable (`:8089/ws`) `hello -> snapshot -> deltas` and served downstream `/ws` + SSE `/api/events` with SQLite WAL `requestId` idempotency across all mutations (`decide_memo`, `steer`, `set_read_only`, `global_pause`, `decide_memory`, `gate` approvals).
  - Wired `sso.enable = true` + `tailnetName = "gate"` in `agent-oversight.nix` and Authentik `forward_auth` in `layers/20-services/21-networking/nfp-services.nix` (keeping `/health` and `/api/health` reachable for monitoring probes).
  - Preserved 100% of `nfp-gate` CLI/MCP API routes (KYC checklists, CSRF human-only guard, one-time ephemeral secret pickup, Books outbox) and `/api/file-preview` + `/api/worktree-diff`; retargeted `approval-ui.py`, `approval-ui.nix`, `server-catalog.nix` (`nfp-gate` MCP), and `glados-alert.py` to `:3102`.
  - Upgraded Pi Durable (`services/pi-durable/src/{hooks,server,index}.ts`) with live `ApprovalDecision` `mode` (`allow`/`deny`/`approve_read_only`), `POST /v1/steer`, `POST /v1/read-only` (without daemon restart), and strict optional-property schema omission fix; upgraded Guardrails (`:4005`, `guardrails.py`) with `POST /v1/global-pause` and session/policy reporting.
  - Complements `herdr` by surfacing active `herdr`/`tmux` session IDs & copyable attach commands without duplicating live PTY multiplexing.
- **2. GBrain (`:8012`) 2-Tier Calibre Isolation (Option A — Catalog-Only + On-Demand Deep Read):**
  - **Footprint Audit (9,489 Calibre Books):**
    - Source Calibre DB (`/Vegapunk_Records/CalibreLibrary/metadata.db`): `8,433,664` bytes (`8.04 MiB`), `9,489` books.
    - GBrain staged SQLite DB (`/tmp/gbrain-calibre-staging.sqlite`, migrated from `calibre_books` -> `calibre_catalog`): `9,489` rows, avg `232.2` chars/row, max `3,713` chars, total text `2,202,975` bytes (`2.10 MiB`) — confirmed strictly lightweight metadata-only (zero full-text book dumps).
    - Exact SQLite table + FTS5 index sizes (`dbstat`): `memories` = `4.91 MiB` (`5,144,576` B), `memories_fts_content` = `3.40 MiB` (`3,567,616` B), `memories_fts_data` = `1.59 MiB` (`1,662,976` B), `sqlite_autoindex_memories_1` = `0.25 MiB` (`258,048` B), `memories_fts_docsize` = `0.13 MiB` (`139,264` B), `memories_fts_idx` = `0.01 MiB` (`12,288` B); total post-migration DB `12,820,480` B (`12.23 MiB`).
    - Postgres `gbrain` HNSW vector footprint: `0 B` (catalog metadata stays strictly in lightweight SQLite FTS5; `gbrain-db-init` provisions host Postgres `gbrain` DB on first `clan machines update luffy`, and on-demand `calibre_deep` is strictly capped at `200` books LRU).
  - **Strict Namespace & Dream-Cycle Isolation:** Default `GBrainStore.search` and `SleepConsolidator.run_consolidation` strictly exclude `calibre_catalog`, `calibre_deep`, and `calibre_books`. Added `search_library` (`POST /v1/library/search`) and `deep_index_book(book_id)` (`POST /v1/library/deep-index`, `200`-book LRU cap) to `memory_plane.py` & `gbrain-mcp.py`, plus delta-only `metadata_hash` diff sync in `migrate_calibre_to_gbrain.py`.
- **3. Phase 3 Verification Receipts:**
  - `npm --prefix services/pi-durable test` -> **6 / 6 PASS** (`537ms`)
  - `python3 -m unittest discover -s tests/overhaul -v` -> **57 / 57 PASSED** (`13.438s`, covering WS `hello -> snapshot -> deltas`, `requestId` idempotency, live Pi Durable Memo pause/resume, `/steer`, per-session Read-Only Kill Switch, Global Pause/Resume, KYC ephemeral secret pickup, WCAG AA contrast >= 4.5:1 light/dark, zero em-dash/emoji anti-slop checks, and all 4 GBrain Calibre isolation proofs)
  - `python3 layers/70-agents/73-memory/migrate_calibre_to_gbrain.py --verify-only --test-fixture` -> **`verified_5_of_5: true` (`calibre_catalog`)**
  - `python3 layers/70-agents/77-dash-desk-ui/nfp-gate.py --self-test` -> **`SELF_TEST_OK`**
  - `./layers/00-cyberia/06-scripts/check-ports-drift.sh` -> **`PASS: ports.md and Nix module defaults are aligned.`**
  - `deadnix --fail` on all modified `.nix` files -> **PASS**
  - `./layers/00-cyberia/06-scripts/nfp-check.sh eval all` (`luffy` + `sanji`) -> **`==> Evaluation succeeded.`**
- **Next Gate:** **STOPPED AT END OF PHASE 3.** Awaiting operator review and approval before Phase 4 (stale doc purge + visual Mermaid/SVG architecture suite).

## 2026-12-27 — Phase 2 Gate Update Complete: Zero Deletions, `herdr` Preserved, Honcho (Layer 2) Optimized
- **Zero Deletions Enforced:** Every file in `71-harness/`, `72-voice/`, `73-memory/`, `74-ai-infra/`, `75-mcp/`, `79-skills/`, `06-scripts/`, and `01-docs/Clan-Docs/` preserved on disk.
- **`herdr` Preserved First-Class:** `herdr.nix` remains enabled (`luffy` + desktop hosts) with zero port/service collisions; documented in `AUDIT_AND_ADR.md` as primary live-terminal agent watcher (Command Center `:3102` owns async Memo approvals, governance, `/steer`, and memory diffs).
- **Honcho Optimized as Primary Layer 2 Memory (`luffy:8000`):**
  - Bound `honcho-api` strictly to `["127.0.0.1", config.layers.meta.fleetAddresses.luffy]` (zero `0.0.0.0`); `honcho-redis` stays `127.0.0.1:6379`.
  - Wired `OPENAI_BASE_URL` + deriver/dialectic/summary overrides to `http://host.containers.internal:4005/v1` (`tier-fast`) via sops template `honcho-llm-env` (plus optional `authTokenFile` and `OTEL_EXPORTER_OTLP_ENDPOINT=http://host.containers.internal:4318`).
  - Added Layer 4 Write-Admission Firewall (`check_write_firewall`) + optional Bearer header to `honcho_remote_mcp.py`.
  - Configured Hermes official `MemoryProvider` slot (`memory.provider: honcho`, `memory.world_vault: gbrain`, `memory.write_approval: true`) alongside `honcho` + `gbrain` MCPs; excluded `desktop-customization` & `ui_replicator` via `disabled_skills`.
  - Updated `AUDIT_AND_ADR.md` ADR-004 to **L1 Frozen Prefix → L2 Honcho Dialectic User Model → L3 GBrain World/Book Vault (9,489 Calibre books) → L4 Firewall + Sleep Consolidation**.
- **Conflict-Only Isolation (`enable = false`):** Disabled `hermes-workspace`, `executor`, `polyfloor` (incl. `sanji`), `paperclip` (server+client), `jev` `:20127` chat proxy (`70-jev/jev-engine :20130` stays active; added missing `import subprocess` in `jev_classifier.py`), `brain-service` (kept on disk for `ingest_calibre_ai.py`), and `services.hyprwhspr-rs` in `ai-packages.nix` (resolving `voxtype-onnx` clash). Verified `hermes-ratchet`, legacy `pi-durable-daemon`, `omniroute`, `headroom :8789`, `aionui`, `mission-control`, `magnitude` (`sanji`), `gno`, and `voice.nix` remain disabled with zero live SQLite mutation timers.
- **AGY Worktree Env Hardening:** `agy_worktree_adapter.py` now strips proxy overrides AND raw host secrets (`_API_KEY`, `_TOKEN`, `_SECRET`, `_PASSWORD`, `_PRIVATE_KEY`, `AWS_*`, `AZURE_*`, `GCP_*`, `SOPS_*`, `DATABASE_URL`).
- **Verification Receipts:**
  - `python3 -m unittest discover -s tests/overhaul -v` → **45/45 pass** (3.082s)
  - `./layers/00-cyberia/06-scripts/check-ports-drift.sh` → **PASS**
  - `./layers/00-cyberia/06-scripts/nfp-check.sh eval all` → **`Evaluation succeeded.` (`luffy` + `sanji`)**
- **READY FOR PHASE 3** in a fresh session (Unified Command Center `:3102` + `gate.nfp.nix`).

## 2026-12-27 — Phase 4 Complete (1B Eva Theme + 2B Urgent Push Alerts + Cohesive Visual Architecture & Stale Doc Purge) — STOPPED FOR REVIEW
- **Zero Personal Asset Deletions Enforced:** Zero files deleted (`git diff --diff-filter=D` empty). All 57 PDFs under `layers/00-cyberia/01-docs/Clan-Docs/`, all personal scripts under `layers/00-cyberia/06-scripts/`, and all disabled-by-default Nix modules remain untouched on disk. Live `clan machines update` intentionally deferred until after Phase 5.
- **1. Commit 1 (`3d980b9d`) — `feat(command-center): add Eva telemetry skin, urgent push alerts & verify WS auth`:**
  - **Eva Tactical Telemetry Skin (`1B`):** Updated `layers/70-agents/77-dash-desk-ui/command_center_ui/{index.html,app.css,app.js}` with `data-theme="eva"` default (`#07080A` / `#0D1014`, `#FF9E1B` tactical amber, `#2EE59D` phosphor emerald, `#FF4D5E`/`#FF7A85` crimson alerts, chamfered corner brackets, `tabular-nums`, `prefers-reduced-motion`, clean light theme toggle preserved). All Eva foreground/background & badge pairs verified **>= 6.49:1 WCAG AA** (`6.92:1`–`18.51:1`).
  - **Urgent Push Alert Dispatcher (`2B`):** Added deduplicated `UrgentAlertDispatcher` in `command_center.py` + `urgentAlertChannels` (`ntfy`, `matrix`, `telegram`) in `agent-oversight.nix`, firing strictly on `Needs Approval` and `Breaker Tripped` with direct `https://gate.nfp.nix` deep link (zero pings on `Active` / `Completed Digest`).
  - **Auth & WS Path Verified:** `wss://gate.nfp.nix/ws` passes Authentik `forward_auth` cleanly for browser/PWA sessions while local/tailnet CLI & alert clients (`approval-ui.py`, `glados-alert.py`, `nfp-gate` CLI/MCP) hit `:3102` directly without Authentik HTML redirects.
  - **Memory Store Ground Truth Audited:** Confirmed GBrain (`:8012`) runs SQLite WAL + FTS5 (`12.23 MiB` `calibre_catalog` + 200-book LRU `calibre_deep`), Honcho (`:8000`) runs Postgres 16 + loopback Redis `:6379` routed to `:4005/v1` on `tier-fast`, and PostgreSQL 16 (`luffy:5432`) backs Langfuse/Honcho/Authentik/homelab services.
- **2. Commit 2 — Cohesive Visual Architecture Suite & Stale Documentation Cleanup:**
  - Removed `docs/*` from `.gitignore` so `docs/` is version-controlled cleanly.
  - Authored 4 visual architecture & operator docs embedding both maintainable Mermaid sources and rendered, XML-verified Eva SVGs under `docs/architecture/diagrams/`:
    - `docs/architecture/01-system-topology.md` + `01-system-topology.svg` (`1280x760`, 127 elements)
    - `docs/architecture/02-memory-and-context-lifecycle.md` + `02-memory-and-context-lifecycle.svg` (`1280x720`, 78 elements)
    - `docs/architecture/03-governance-and-security-boundaries.md` + `03-governance-and-security-boundaries.svg` (`1280x740`, 67 elements)
    - `docs/OPERATING_PLAYBOOK.md` + `04-daily-operator-workflow.svg` (`1280x420`, 51 elements), cross-linked with `docs/agy-acp.md`
  - **Deduplicated `.agents/memory/playbook.md`:** Reduced from `805 lines` (`128,389 bytes`, `734` raw rows) to **`98 lines` (`8,414 bytes`, `27` unique aggregated rows — 93.4% reduction)** while preserving all core architectural laws, weakness categories, and summed incident counts.
  - **Updated Stale Prose & Registries:** Refreshed `README.md`, `AGENTS.md`, `layers/NUMBERING.md`, `layers/00-cyberia/01-docs/{ports,services,agent-layers,observability-coverage-matrix}.md`, and `layers/70-agents/{73-memory,74-ai-infra,76-orchestrators,77-dash-desk-ui,78-llm-routers}/README.md` (zero retired `nami`/`z0r0` active rows, zero port conflicts, `docs/agy-acp.md` linked from `README.md` and `docs/OPERATING_PLAYBOOK.md`).
  - Added `scripts/verify_docs_and_svgs.py` to enforce link integrity, SVG XML/dimension/Mermaid parity, secret hygiene, stale host/port checks, and personal-asset preservation.
- **3. Phase 4 Verification Receipts:**
  - `python3 scripts/verify_docs_and_svgs.py` -> **`ok: true` (`17` docs checked, `44` relative links verified, `4/4` SVGs verified with Mermaid parity, `57` Clan-Docs PDFs preserved, `0` errors)**
  - `python3 -m unittest discover -s tests/overhaul -v` -> **`60 / 60 PASSED`** (`14.197s`)
  - `./layers/00-cyberia/06-scripts/check-ports-drift.sh` -> **`PASS: ports.md and Nix module defaults are aligned.`**
  - `./.agent-overhaul/init.sh` -> **`Overhaul cold-start check complete.` (`15 verified / 4 pending` after Phase 4 update)**
  - `./layers/00-cyberia/06-scripts/nfp-check.sh eval all` (`luffy` + `sanji`) -> **`==> Evaluation succeeded.`**
  - `git diff --diff-filter=D --name-only` -> **empty (0 files deleted)**
- **Next Gate:** **STOPPED AT END OF PHASE 4.** Awaiting operator review and approval before Phase 5 (`../agent-os-flake` commercial extraction).

## 2026-12-27 — Phase 5 Complete (Commercial Repo 2 `../agent-os-flake` + Final 5-Mandate E2E Smoke) — ALL 19/19 FEATURES VERIFIED
- **Step 0 Housekeeping (`4d78707a`):** Set `urgentAlertChannels = [ "matrix" "ntfy" ]` default with sops/clan secret-file auth enforcement in `agent-oversight.nix`/`ntfy-sh.nix`/`command_center.py`; added `SYS-01/02/03` & `MEM` Eva headers; purged 17 MB `Clan-Docs/*.pdf` + stale root/01-docs bloat (zero deletions in `70-agents/` or `06-scripts/`); synced `AUDIT_AND_ADR.md` & `feature_list.json` for Repo 2's 10th module (`agent-os.billing`) and 3 deployment presets.
- **Step 1 Standalone Commercial Repo 2 (`/home/t0psh31f/Clan/agent-os-flake`):**
  - **100% Permissive MIT/Apache-2.0 Base:** Zero NFP/personal leakage, zero closed-source `agy` bundling, zero OAuth pooling, zero Langfuse `/ee` commercial modules, zero Pi Roam alpha.
  - **10 Composable `nixosModules` (`services.agent-os.*`):** `core`, `gateway` (`litellm` | `direct` + inline circuit breakers + Credential Proxy), `billing` (`retainer-allowance` | `prepaid-wallet` | `cost-plus` | `byok` + HMAC signed top-up webhook + `agent-os-billing export`), `memory` (4-layer GBrain MIT + Write Firewall + sleep timer), `pi-durable` (`buildNpmPackage` `@earendil-works/pi-durable@1.12.0`), `hermes` (declarative shell + strict subagent bounds), `coding-worker` (pluggable BYOK ACP + `extraAcpAdapters` + Evaluator), `command-center` (neutral `corporate-dark` default theme + Billing panel + urgent alerts), `observability` (OTel `:4318`/`:8889` + `profile = lightweight | full` Langfuse MIT Core), `sandboxes` (`microvm.nix` + `bwrap` fallback).
  - **3 Turnkey Deployment Presets:** `smb-vps`, `smb-appliance`, `enterprise`, plus `examples/customer-deployment/` (`flake.nix` with ISO & QCOW2 image targets, `configuration.nix`, `.sops.yaml`), `LICENSES.md` + `sbom/cyclonedx.json`, and 4 visual docs + verified SVGs (`DEPLOYMENT_GUIDE`, `SECURITY_MODEL`, `BILLING_OPERATIONS`, `OPERATOR_WORKFLOW`).
- **Step 2 Verification Receipts:**
  - `cd ../agent-os-flake && ./scripts/verify-licenses-sbom.sh` -> **`PASS: Verified 102 components with 0 license violations; wrote LICENSES.md & sbom/cyclonedx.json.`**
  - `cd ../agent-os-flake && nix flake show` -> exports all 12 `nixosModules` (`default`, `presets`, and all 10 service modules), `packages.{default,pi-durable,billing-cli}`, `templates.default`, and `checks.{presets-and-docs-check,vm-integration}`.
  - `cd ../agent-os-flake && nix flake check -L` -> **`all checks passed!`** (evaluated all 3 presets `smb-vps`/`smb-appliance`/`enterprise`, verified 5 docs/14 links/4 SVGs, and passed real hermetic QEMU `nixosTest` VM suite booting `prepaid` + `retainer` VMs in `19.70s` verifying: all 8 service health endpoints, `corporate-dark` theme, secret isolation + `403` egress deny, 3-retry circuit breaker, Pi Durable `SIGKILL` crash-resume + Memo preservation, Layer 4 prompt-injection firewall `403`, `prepaid-wallet` `$0.00` `402` block + signed top-up unlock + `stripe-meter` export, and `retainer-allowance` `throttle-to-fast` downgrade).
  - `cd /home/t0psh31f/Clan/NFP && python3 -m unittest discover -s tests/overhaul -v` -> **`65 / 65 OK`** (`14.396s`, covering all 5 final E2E mandate proofs in `test_e2e_live_smoke.py`).
  - `python3 scripts/verify_docs_and_svgs.py` -> **`ok: true`** (`19` docs, `57` links, `4/4` SVGs, `clan_docs_purged: true`, `22` scripts preserved).
  - `./layers/00-cyberia/06-scripts/check-ports-drift.sh` -> **`PASS`**.
  - `./.agent-overhaul/init.sh` -> **`Overhaul cold-start check complete.` (`verified: 19, pending: 0`)**.
- **Final Gate:** **STOPPED FOR FINAL SIGN-OFF.** Both repositories are clean and committed. Live `clan machines update` awaits explicit operator confirmation.

## 2026-12-27 — Post-Phase-5 Dendritic Hygiene: Relocated `docs/` -> `layers/00-cyberia/01-docs/` & Added Option A README Branding
- Relocated all tracked Phase 2/4 docs (`architecture/`, `OPERATING_PLAYBOOK.md`, `agy-acp.md`) into `layers/00-cyberia/01-docs/` and restored `docs/*` in `.gitignore` (`git ls-files docs/` empty).
- Staged & optimized all 6 NFP fleet branding images (< 2 MiB each, 4.5 MiB total; `luffy-mascot.gif` preserved verbatim) under canonical `layers/00-cyberia/02-assets/branding/` (matching `layers/NUMBERING.md`).
- Updated `README.md` with Option A artwork layout (hero banner, 2-column `luffy`/`sanji` mascot table, collapsible Diable Jambe & hi-res Luffy gallery, Jolly Roger footer) and synced all references in `AGENTS.md`, `layers/NUMBERING.md`, `01-docs/`, `tests/overhaul/test_agy_worktree_adapter.py`, and `scripts/verify_docs_and_svgs.py`.
