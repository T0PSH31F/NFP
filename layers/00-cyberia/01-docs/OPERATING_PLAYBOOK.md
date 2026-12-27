# NFP Daily Operating Playbook

> Step-by-step operator guide for running the 3-agent NFP fleet (`luffy`, `sanji`, `chopper`) using `herdr`, the Unified Command Center (`https://gate.nfp.nix`), GBrain 2-tier Calibre search, and Clan deployments.

![NFP Daily Operator Workflow](./architecture/diagrams/04-daily-operator-workflow.svg)

---

## 1. Daily Talking, Dictation & Delegation (Hermes Front Door)

- **Voice dictation (`sanji` / `luffy` desktops):** Hold `Right Alt` (`voxtype-onnx` Parakeet TDT 0.6B v3) to dictate directly into any prompt, or press `Super + V` (`glados-ptt`) for two-way voice via decoupled Starvox-64 (`:8880`).
- **Interactive CLI / Chat:** Run `hermes` in terminal (or via Matrix/Discord/Signal). Hermes uses declarative `/etc/hermes/config.yaml` (`max_spawn_depth: 1`, `max_concurrent_children: 3`, `max_steps: 20`, `subagent_auto_approve: false`) and reads Layer 2 dialectic user memory from Honcho (`:8000` on `tier-fast`).
- **Delegating durable multi-step work:** Ask Hermes to hand off a long-running mission, or add an item to `~/Notes/EverOS/todo.md` (`Super + .` Rofi shortcut). **Pi Durable (`:8089`)** is the sole `todo.md` watcher and dispatches work idempotently with SQLite WAL crash recovery.
- **Interactive IDE coding:** Connect JetBrains or Zed to unmodified `agy acp` (see [AGY ACP Integration Guide](./agy-acp.md), including the `AGY_ENABLE_SHARED_SERVER=1` Zed `SIGKILL` workaround).

---

## 2. Watching Live Sessions in `herdr`

`herdr` owns daily live PTY/terminal multiplexing; the Unified Command Center intentionally does **not** duplicate PTY streaming.

```bash
# Initialize or attach to agent workspaces
herdr-setup-workspaces
herdr workspace list
herdr workspace focus hermes
herdr workspace focus antigravity-cli
```

From the **Ambient Inbox** in `https://gate.nfp.nix`, click any **Copy: `herdr workspace focus <id>`** button in the top `HERDR` strip to jump directly into the live terminal.

---

## 3. Handling Urgent Push Pings & Memo Verification Gates

Routine `Active` and `Completed Digest` events stay quiet in the Ambient Inbox (zero push spam). You receive an authenticated push ping (**default: Matrix Synapse `:8008` + hardened `ntfy-sh :8099`**, with optional Hermes Telegram off by default) **only** when:

1. **Needs Approval:** A Pi Durable high-impact tool call (`shell_exec`, `delegate_agy_worktree`, sensitive file write) parked on a Memo gate, or an agent staged a `nfp-gate` KYC / ephemeral-secret request.
2. **Breaker Tripped:** `:4005` halted a session (3-retry semantic loop, `$3/$15` cap, `5x` daily velocity) or Global Pause was engaged.

**Clearing a Gate (`https://gate.nfp.nix/?view=approvals`):**
1. Authenticate via Authentik SSO (default Evangelion Tactical Telemetry skin; toggle **Standard light** in the header anytime).
2. Inspect the exact tool name, redacted arguments, **Diff Preview**, or **Browse Files** modal (`Esc` closes any `<dialog>`).
3. Choose **Approve**, **Approve Read-Only** (resumes while arming the session's Read-Only Tool Kill Switch), or **Reject with Feedback**. Every decision carries a `requestId` for replay-safe idempotency.
4. For KYC/manual gates, click **Complete / Enter Secret** — masked secrets are deleted immediately on the agent's first `gate_pickup_secret` call.

---

## 4. Mid-Flight `/steer`, Read-Only Kill Switch & Global Pause

- **Non-blocking `/steer` (`https://gate.nfp.nix/?view=orchestration`):** Enter a target session ID (or leave blank for the active Pi Durable root conversation) and submit a steering instruction. Pi Durable injects it with `whenBusy: "steer"` without restarting or losing task state.
- **Per-Session Read-Only Tool Kill Switch:** Click **Arm Read-Only Kill Switch** on any active session (or enter a session ID manually). Both `:4005` Guardrails and `:8089` Pi Durable immediately block mutating tools between requests while still allowing read-only inspection (`read_file_safe`, `todo_list`, `gbrain_search`) — **zero daemon restart required**.
- **Global Pause / Resume (`https://gate.nfp.nix/?view=governance`):** Click **Pause All Agents** -> confirm in the modal `<dialog>`. `:4005` immediately returns `GLOBAL_PAUSED` for all LLM calls and mutating tools. Inspect deep traces in **Langfuse (`https://langfuse.nfp.nix`)** and metrics in **Grafana (`https://grafana.nfp.nix`)** before resuming.

---

## 5. Using 2-Tier Calibre Search & Weekly Memory/Skill Audits

- **Searching books without polluting project memory:**
  - Default `gbrain_search` returns project/world knowledge only (`calibre_*` excluded).
  - Call **`search_library`** (`POST :8012/v1/library/search`) for fast metadata/author/tag/synopsis search across all 9,489 Calibre books (`calibre_catalog`, `12.23 MiB`).
  - When you need deep passages from one specific book, call **`deep_index_book(book_id)`** (`POST :8012/v1/library/deep-index`). GBrain lazily chunks that single book into `calibre_deep` under a strict **200-book LRU cap**.
- **Weekly Memory & Skill Diff Audit (`https://gate.nfp.nix/?view=memory`):**
  1. Check Layer 1 prefix budgets (`MEMORY.md <= 2,200` chars, `USER.md <= 1,375` chars) and review recent `MEMORY.md`, `USER.md`, and `SKILL.md` Git diffs.
  2. Review any firewall-blocked writes in the **Layer 2 Honcho** and **Layer 4 GBrain** approval queues; approve clean facts or reject prompt-injection payloads.
  3. Inspect the overnight `03:30` Sleep Consolidation report (verifying `supersession_ratio <= 0.35` and zero Calibre leakage).

---

## 6. Post-Phase-5 Live `clan machines update` Cutover Checklist

> **Reminder:** Live `clan machines update` executes **after Phase 5** completes. Never run raw `nixos-rebuild` or `nix-store --gc`.

```bash
# 1. Pre-flight verification (run on luffy, or offloaded from sanji)
./.agent-overhaul/init.sh
python3 -m unittest discover -s layers/00-cyberia/05-tests/overhaul -v
./layers/00-cyberia/06-scripts/check-ports-drift.sh
./layers/00-cyberia/06-scripts/nfp-check.sh eval all

# 2. Pre-cutover ExtremeRouter SQLite backup & provider login audit (on luffy)
sudo sqlite3 /var/lib/extreme-router/db.sqlite \
  ".backup /var/lib/extreme-router/pre-cutover-$(date -u +%Y%m%dT%H%M%SZ).sqlite"
curl -fsS http://127.0.0.1:20128/api/health

# 3. Deploy control plane first, then thin workstation leaf
clan machines update luffy
clan machines update sanji

# 4. Post-cutover live verification
curl -fsS http://127.0.0.1:4005/healthz
curl -fsS http://127.0.0.1:8089/healthz
curl -fsS http://127.0.0.1:8012/healthz
curl -fsS http://127.0.0.1:3102/health
curl -fsS http://127.0.0.1:3005/api/public/health
systemctl --failed
```

---

## Maintainable Mermaid Source

```mermaid
flowchart LR
  S1["1. Intake\nDictate / Chat Hermes\n(voxtype-onnx / Starvox-64)"] --> S2["2. Watch Live PTYs\nherdr workspace focus\n(Routine stays quiet)"]
  S2 --> S3["3. Urgent Push Ping\nNeeds Approval or Breaker\nMatrix :8008 + ntfy :8099"]
  S3 --> S4["4. Control in gate.nfp.nix\nApprove Memo / /steer /\nRead-Only Kill Switch / Pause"]
  S4 --> S5["5. Weekly Hygiene\nsearch_library / deep_index_book\nAudit MEMORY.md & SKILL.md diffs"]
  S5 --> S6["6. Post-Phase-5 Cutover\nBackup ExtremeRouter SQLite\nclan machines update luffy & sanji"]
```

---

## Related Docs

- [01. Fleet System Topology](./architecture/01-system-topology.md)
- [02. Memory & Context Lifecycle](./architecture/02-memory-and-context-lifecycle.md)
- [03. Governance & Security Boundaries](./architecture/03-governance-and-security-boundaries.md)
- [AGY ACP Integration (JetBrains & Zed)](./agy-acp.md)
