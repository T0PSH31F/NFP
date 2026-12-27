---
name: artex-pilot
description: Operate BaaRai/ARTEX (>=v0.7.2) safely via its native Streamable HTTP /mcp endpoint (top-level Hermes only). Inspect projects, Asset/Exploration graphs, active tasks, and traffic-backed verified findings; enforce human approval via gate.nfp.nix / Pi Durable Memo before launching tasks or changing scope.
---

# ARTEX Pentest Pilot (`artex` MCP — Top-Level Hermes Only)

## Security & Scope Guardrails
1. **Top-Level Only:** Never delegate `artex` calls to child subagents (`artex` is intentionally excluded from `subagents.allowed_mcp_servers`).
2. **Human Approval Gate Mandatory Before Active Scans:**
   - **Read-only inspection** (listing projects, viewing Asset/Exploration graphs, checking active task status, reading traffic-backed verified findings) may run without blocking.
   - **Mutating / active actions** (launching new pentest tasks, modifying target scope, adding credentials, triggering exploit replay) MUST FIRST obtain explicit human approval via `nfp-gate` (`https://gate.nfp.nix` / `:3102`) or a Pi Durable Memo gate (`pi_submit_work_order`) with exact target host, scope, and authorization proof.
3. **LLM & Network Isolation:** ARTEX (`v0.7.2+`) routes all LLM calls through `:4005/v1` (Inline Circuit Breakers -> ExtremeRouter -> Langfuse `:3005`), serves WebUI/`/mcp` on tailnet/loopback (`luffy:8790` -> container `:8787`), and keeps its unauthenticated recording proxy strictly on loopback (`127.0.0.1:8791` -> container `:8788`).

## Standard Operator Workflows

### 1. Project & Graph Triage (Read-Only)
1. Call `artex` MCP to list active projects and enumerate the current Asset Graph and Exploration Graph.
2. Summarize uncovered attack surfaces, active tasks, and traffic-backed verified findings (strictly citing request/response evidence, never unverified speculation).

### 2. Scoped Task Launch (Human-Gated)
1. Draft a concise task proposal (project ID, target scope, task type, estimated spend).
2. Submit an approval gate via `nfp-gate` (`gate_request`) or Pi Durable Memo pointing to `https://gate.nfp.nix/?view=approvals`.
3. Only after receiving explicit `allow` decision, invoke the `artex` MCP task-launch tool.

### 3. Findings Receipt -> Ambient Inbox
- Post a concise summary of verified findings (severity, affected endpoint, traffic evidence ID, remediation) to the Unified Command Center Ambient Inbox (`POST http://127.0.0.1:3102/api/projects/receipt-append` or `nfp-todo`).
- Never dump raw HTTP captures or credentials into Layer 1/Layer 3 memory.
