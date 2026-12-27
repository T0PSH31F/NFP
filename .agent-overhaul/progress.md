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
