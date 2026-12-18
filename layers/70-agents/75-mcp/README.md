# Tier 75 — Model Context Protocol (`75-mcp`)

## Tier Purpose

The `75-mcp` tier is responsible for Model Context Protocol (MCP) server integration, tool server discovery, MCP catalog declarations, and MCP middleware proxies (such as Headroom and Mistral MCP). It allows AI agents and harnesses to securely invoke external tools, filesystem operations, and database adapters. Direct agent CLI binaries (71-harness) and raw LLM inference endpoints (74-ai-infra) do NOT belong here.

## Module Registry

| Module | Description | Option Path | Default Port(s) | Service Type | Enabling Tag(s) |
| :--- | :--- | :--- | :--- | :--- | :--- |
| `server-catalog.nix` | Declarative MCP server catalog, registering filesystem, GitHub, Postgres, and web search servers. | `layers.layer-75.mcp` | None | Declarative config generator | `ai-agent`, `workstation`, `desktop` |
| `mcp.nix` | Legacy options bridge forwarding older `layers.layer-70.agent.mcp` settings to `layer-75`. | `layers.layer-70.agent.mcp` | None | Configuration bridge | `ai-agent` |
| `headroom.nix` | Headroom opt-in context compression proxy (disabled by default; ExtremeRouter `:20128` owns HTTP compression, `server-catalog.nix` provides `headroom mcp serve`). | `services.ai-services.headroom` | 8789 (disabled) | Opt-in systemd service | `ai-agent` (disabled by default) |
| `mistral-mcp.nix` | Mistral MCP service daemon exposing Mistral model capabilities via MCP tool definitions. | `services.ai-services.mistral-mcp` | 8096 | Always-on systemd service | `ai-agent`, `homelab` |

## Tier Relationships

- **Consumed by Harnesses**: MCP server definitions from `server-catalog.nix` (including `serena` LSP symbol editing, `context7` library docs, `codegraph`, `mcp-nixos`, `brain-service`, `honcho`, `nfp-todo`) are unified behind `mcptoon` and exposed to agent harnesses in `71-harness` (OpenCode, Hermes, Antigravity).
- **Connects to Services & Memory**: MCP tool adapters interface with databases in `25-data` and memory services in `73-memory` (`brain-service`, `honcho`).
- **Browser Layer Routing**:
  - `CamoFox` (`:9377`): Reserved for anti-bot / multi-account browser sessions.
  - `Crawl4AI` (`:32775`): Static / bulk web scraping.
  - `Skyvern` (`:32776`): Flagged redundant and retired from `machines/luffy/containers.nix`.
