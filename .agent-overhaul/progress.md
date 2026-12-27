# NFP Agentic Overhaul — Session Progress Log

## 2026-12-27 — Phase 0 Approved with 8 Amendments -> Starting Phase 1 ONLY
- **Host:** `luffy` (`100.64.0.3`), Branch: `feat/agentic-layer-overhaul`, Base: `5a23bf56`
- **Operator Reminder (Amendment 1.4):** Plaintext LUKS and root passwords scrubbed in commit `5a23bf56` (`layers/00-cyberia/01-docs/agent-onboarding.md`) should be rotated (and Git history scrubbed with `git filter-repo`) if `NFP` history was ever pushed to a remote repository.
- **Locked Scope for This Session:**
  - Commit 8 operator amendments into `.agent-overhaul/AUDIT_AND_ADR.md` & `.agent-overhaul/feature_list.json`.
  - Execute **Phase 1A** (Day-1 Security & Secret Lockdown + Host Role Split + `:8766` decoupling) FIRST.
  - Execute **Phase 1B** (Pure MIT LiteLLM OSS + 23-Key 70/20/10 Routing, Inline Circuit Breakers + fixed `damage_control.py`, Host Credential Proxy + `bwrap`/Podman + opt-in `luffy` MicroVM scaffold, 4-Layer Memory Plane + GBrain MIT + verified Calibre migration, Fixed OTel Collector + Relocated Langfuse MIT Core + ClickHouse `langfuse-exporter`).
  - Keep legacy `brain-service`, `extreme-router`, and `honcho` staged/disabled cleanly only after replacements pass verification; save destructive file removal for Phase 2 stop gate.
  - **HARD STOP at end of Phase 1** after recording all verification evidence and committing atomically.
