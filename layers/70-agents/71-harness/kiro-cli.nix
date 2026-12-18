# Tier: 71-harness
# Module: kiro-cli.nix
# Purpose: Kiro autonomous agent CLI tool integration.
# Provider endpoints (ExtremeRouter primary + OmniRoute):
#   extreme-router: http://luffy.nfp.nix:20128/v1 (or http://127.0.0.1:20128/v1 on luffy)
#   omniroute:      http://luffy.nfp.nix:20129/v1 (or http://127.0.0.1:20129/v1 on luffy)
# Option Path: layers.layer-70.agent.kiro-cli
# Enabling Host Tags: ai-agent, development
# RAM Footprint: light (<300MB)
{
  config,
  lib,
  pkgs,
  osConfig ? config,
  ...
}:

with lib;

{
  imports = [
    (lib.mkAliasOptionModule
      [ "layers" "layer-70" "agent" "kiro-cli" ]
      [ "layers" "layer-71" "harness" "kiro-cli" ]
    )
  ];

  options.layers.layer-71.harness.kiro-cli = {
    enable = mkEnableOption "Kiro CLI — command-line interface for Kiro agentic IDE";
    enableA2A = mkOption {
      type = types.bool;
      default = true;
      description = "Enable Inter-Agent (A2A) communication with Hermes, OpenCode, and ContextForge";
    };
  };

  config =
    let
      cfg = config.layers.layer-71.harness.kiro-cli;
      user = osConfig.layers.meta.primaryUser or "t0psh31f";
      routerEndpoints = osConfig.layers.layer-78.llm-routers.endpoints;
      extremeRouterEndpoint = routerEndpoints.extremeRouter;
      omniRouteEndpoint = routerEndpoints.omniRoute;
    in
    mkIf cfg.enable {
      environment.systemPackages = with pkgs; [
        kiro-cli
      ];

      environment.sessionVariables = {
        OPENAI_BASE_URL_EXTREME_ROUTER = lib.mkDefault extremeRouterEndpoint;
        OPENAI_BASE_URL_OMNIROUTE = lib.mkDefault omniRouteEndpoint;
        OPENAI_BASE_URL_EXTREME_DIRECT = routerEndpoints.extremeRouterDirect;
      };

      home-manager.users.${user} = { pkgs, ... }: {
        config = {
          # Kiro CLI MCP & A2A Inter-Agent Gateway Configuration (routed via mcptoon when enabled)
          xdg.configFile."kiro/mcp.json".text = builtins.toJSON {
            mcpServers = optionalAttrs cfg.enableA2A osConfig.layers.layer-75.mcp.clientConfigs;
          };

          # NFP operating directives for Kiro — voice notifications, todo board, A2A delegation
          xdg.configFile."kiro/AGENTS.md".text = ''
            # NFP Kiro — Mandatory Operating & Voice Notification Directives

            1. **Mandatory Voice Notifications (ALWAYS ACTIVE)**:
               - For every task completion, milestone update, or advisory, trigger a concise 1-2 sentence GLaDOS voice notification in the background:
                 `/home/t0psh31f/.local/bin/glados-tts-cli "<concise update in GLaDOS voice>" >/dev/null 2>&1 &`
            2. **Multi-Agent Communication & Shared Todo (`~/Notes/EverOS/todo.md`)**:
               - Use the `nfp-todo` MCP tools (`todo_list`, `todo_add`, `todo_complete`, `todo_claim`) to read the shared board and update your fenced `## Claude` section.
               - Delegate background coding tasks to the durable Pi worker (`http://127.0.0.1:8089/v1/delegate`) or tag `@pi` / `@hermes`.
            3. **Unified `mcptoon` MCP & Skills Gateway**:
               - All MCP tools and NFP skills are behind `mcptoon`. Use `mcptoon_manifest`/`mcptoon_inspect`/`mcptoon_call` for tools and `mcptoon_resolve_skills` (`k=5`) for skills.
          '';

          home.activation.initKiroSkills = lib.hm.dag.entryAfter [ "writeBoundary" ] ''
            SKILLS_DIR="/persist/home/t0psh31f/.kiro/skills"
            if [ ! -d "$SKILLS_DIR" ]; then
              $DRY_RUN_CMD mkdir -p "$SKILLS_DIR"
            fi
          '';
        };
      };
    };
}
