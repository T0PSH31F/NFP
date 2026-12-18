# Global Custom Instructions for OpenCode

## Agent Roles and Delegation
When you receive a request, evaluate the intent and delegate to the appropriate custom agent if one fits perfectly:
- **Upwork Tasks**: Use the `upwork-scraper` agent for any upwork job searching, proposals, or client communication.
- **Email/Communications Tasks**: Use the `personal-assistant` agent for reading emails, drafting responses, or Telegram summaries.
- **Filesystem Organization Tasks**: Use the `fs-organizer` agent for cleaning, sorting, or renaming files in a directory.

## MCP Server Interaction
You have access to a rich fleet of Model Context Protocol (MCP) servers (like `browser-use`, `file-manager`, `github`, `ha-mcp`, etc.). 
- ALWAYS utilize these servers implicitly before asking the user for manual data gathering. 
- For instance, use `browser-use` or python scripting when scraping.
- Use `file-manager` when querying local drives.

## Project Context
- **Nix Flake**: `~/Clan/NFP` — home-manager + NixOS config across `sanji` and `luffy`. Update opencode via `nix flake update llm-agents` in that directory.
- **Camofox & Browser Routing**: `jo-camofox-browser` (`127.0.0.1:9377`, VNC `:6080`) is reserved for anti-bot and multi-account sessions; use `Crawl4AI` (`:32775`) for static scraping (`Skyvern` is retired/redundant).
- **Opencode version**: Currently 1.15.7 from Nix pin. Latest npm is 1.17.8. To update: `nix flake update llm-agents` in `~/Clan/NFP` then rebuild.

## Output Formatting
- When drafting proposals or architectures, include full `mermaid` diagrams visualizing the solution layout or the task flow.
- Ensure all output is concise, markdown-formatted, and visually appealing.

## Harness Session Protocol
Before planning any work in this repo, load the harness-session-protocol skill. feature_list.json is the scope of record; never mark work done without running its verification commands.

