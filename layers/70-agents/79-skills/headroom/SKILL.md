---
name: headroom
description: >
  Use Headroom context optimization and Compress-Cache-Retrieve (CCR) for large
  JSON payloads, tool outputs, log dumps, and repo inspection. Trigger when
  compressing heavy tool results, retrieving original compressed blocks via
  headroom_retrieve, auditing read-tool bloat, checking token savings, or using
  Headroom's bundled ast-grep (headroom sg), difftastic (headroom diff), and
  scc (headroom loc) helpers.
---

# Headroom — Context Optimization & CCR

Headroom compresses high-token tool outputs (JSON blobs, logs, search results,
large file reads) while caching the verbatim originals for on-demand retrieval
via Compress-Cache-Retrieve (CCR).

## NFP Fleet Wiring
- **Package**: `pkgs.headroom-ai` (`headroom` binary on PATH via `server-catalog.nix`).
- **MCP Server**: `headroom mcp serve` (registered in `server-catalog.nix` / `mcptoon`).
- **HTTP Compression Boundary**: ExtremeRouter (`:20128`) and OmniRoute (`:20129`) run with `ENABLE_HEADROOM=true`. Do not chain a second local HTTP proxy in front of `:20128` (double compression). Standalone `headroom-proxy` (`:8789`) is opt-in via `layers.layer-75.mcp.headroom.enable`.

## Core Workflow
1. **Retrieve compressed details**: When a tool output contains a Headroom hash/handle marker and you need exact lines or fields, call `headroom_retrieve` (via the `headroom` MCP server) instead of re-running the expensive command or re-reading the entire file.
2. **Compress heavy payloads**: Use `headroom_compress` before carrying large JSON arrays, API dumps, or multi-hundred-line logs across turns.
3. **Inspect & audit token efficiency**:
   - `headroom savings` — durable compression savings over time
   - `headroom doctor` — verify proxy/client routing health
   - `headroom audit-reads` — find Read-tool traffic wasting context tokens
   - `headroom inspect` — compare original vs compressed payloads
4. **Low-token code inspection helpers** (bundled in `headroom`):
   - `headroom sg <pattern>` — AST-aware structural search/replace (`ast-grep`)
   - `headroom diff` — structural diff (`difftastic`)
   - `headroom loc` — fast lines-of-code / repo-shape probe (`scc`)
