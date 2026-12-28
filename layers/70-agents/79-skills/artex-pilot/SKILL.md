---
name: artex-pilot
description: Operate BaaRai/ARTEX (>=v0.7.2) safely via its stdio MCP bridge (artex-mcp.py, top-level Hermes only). Inspect tasks, exploration coverage/frontier, egress allowlists, and traffic-backed verified findings; enforce human approval via gate.nfp.nix / Pi Durable Memo before launching tasks or retests.
---

# ARTEX Pentest Pilot (`artex` MCP — Top-Level Hermes Only)

## Available `v0.7.2` Tools
- **Read-only (no approval required):** `artex_health`, `artex_list_tasks`, `artex_get_task`, `artex_list_findings`, `artex_get_task_coverage`, `artex_get_task_frontier`, `artex_get_task_egress`, `artex_get_task_report`.
- **Mutating (HUMAN APPROVAL REQUIRED FIRST):** `artex_create_task`, `artex_start_finding_retest`.

## Security & Scope Guardrails
1. **Top-Level Only:** Never delegate `artex` calls to child subagents (`artex` is intentionally excluded from `subagents.allowed_mcp_servers`).
2. **Human Approval Gate Mandatory Before Active Scans:**
   - **Read-only inspection** may run without blocking.
   - **Mutating / active actions** (`artex_create_task`, `artex_start_finding_retest`) MUST FIRST obtain explicit human approval via `nfp-gate` (`https://gate.nfp.nix` / `:3102`) or a Pi Durable Memo gate (`pi_submit_work_order`) with exact target host, scope, and authorization proof.
3. **LLM & Network Isolation:** ARTEX (`v0.7.2+`) routes all LLM calls through `:4005/v1` (Inline Circuit Breakers -> ExtremeRouter -> Langfuse `:3005`), serves WebUI/API on tailnet/loopback (`luffy:8790` -> container `:8787`), and keeps its unauthenticated recording proxy strictly on loopback (`127.0.0.1:8791` -> container `:8788`).

## Standard Operator Workflows

### 1. Project & Graph Triage (Read-Only)
1. Call `artex_list_tasks`, `artex_get_task_coverage`, `artex_get_task_frontier`, and `artex_list_findings`.
2. Summarize uncovered attack surfaces, active tasks, egress allowlists, and traffic-backed verified findings (citing request/response evidence, never speculation).

### 2. Scoped Task Launch / Retest (Human-Gated)
1. Draft a concise proposal (target, scope, task/finding ID, estimated spend).
2. Submit an approval gate via `nfp-gate` (`gate_request`) or Pi Durable Memo pointing to `https://gate.nfp.nix/?view=approvals`.
3. Only after receiving explicit `allow` decision, invoke `artex_create_task` or `artex_start_finding_retest`.

### 3. Findings Receipt -> Ambient Inbox
- Post a concise summary of verified findings (severity, affected endpoint, evidence ID, remediation) to the Unified Command Center Ambient Inbox (`POST http://127.0.0.1:3102/api/projects/receipt-append` or `nfp-todo`).
- Never dump raw HTTP captures or credentials into Layer 1/Layer 3 memory.
