# Tier: 71-harness
# Module: codex.nix
# Purpose: OpenAI Codex CLI terminal harness tool.
# Provider endpoints (ExtremeRouter primary + Jev):
#   extreme-router: http://z0r0.nfp.nix:20128/v1 (or http://127.0.0.1:20128/v1 on z0r0/sanji, /v1/responses profile)
#   jev:            http://127.0.0.1:20127/v1 (Jev tier router)
#   omniroute:      http://luffy.nfp.nix:20129/v1 (or http://127.0.0.1:20129/v1 on luffy)
# Option Path: layers.layer-70.agent.codex
# Enabling Host Tags: ai-agent, development
# RAM Footprint: light (<300MB)
{
  config,
  lib,
  pkgs,
  ...
}:
{
  imports = [
    (lib.mkAliasOptionModule
      [ "layers" "layer-70" "agent" "codex" ]
      [ "layers" "layer-71" "harness" "codex" ]
    )
  ];

  options.layers.layer-71.harness.codex = {
    enable = lib.mkEnableOption "OpenAI Codex coding agent";
  };

  nixos =
    let
      cfg = config.layers.layer-71.harness.codex;
      routerEndpoints = config.layers.layer-78.llm-routers.endpoints;
    in
    lib.mkIf cfg.enable {
      environment.systemPackages = lib.optional (pkgs ? codex) pkgs.codex;
      environment.sessionVariables = {
        OPENAI_BASE_URL = lib.mkDefault routerEndpoints.extremeRouter;
        OPENAI_BASE_URL_EXTREME_DIRECT = lib.mkDefault routerEndpoints.extremeRouterDirect;
      };
    };

  home =
    { osConfig, ... }:
    let
      cfg = osConfig.layers.layer-71.harness.codex;
      routerEndpoints = osConfig.layers.layer-78.llm-routers.endpoints;
      codexConfigToml = ''
        model_provider = "extreme-router"
        model = "cascade/agent"

        [profiles.responses]
        model_provider = "extreme-router"
        model = "cascade/agent"

        [model_providers.extreme-router]
        name = "ExtremeRouter"
        base_url = "${routerEndpoints.extremeRouter}"
        env_key = "EXTREMEROUTER_API_KEY"
        wire_api = "responses"

        [model_providers.jev]
        name = "Jev Tier Router"
        base_url = "http://127.0.0.1:20127/v1"
        env_key = "EXTREMEROUTER_API_KEY"
        wire_api = "responses"

        [model_providers.extreme-direct]
        name = "ExtremeRouter Direct"
        base_url = "${routerEndpoints.extremeRouterDirect}"
        env_key = "EXTREMEROUTER_API_KEY"
        wire_api = "responses"
      ''
      +
        lib.optionalString
          (
            (osConfig.layers.layer-75.mcp.enable or false)
            && (osConfig.layers.layer-75.mcp.mcptoon.enable or false)
          )
          ''

            [mcp_servers.mcptoon]
            command = "${lib.getExe osConfig.layers.layer-75.mcp.mcptoon.package}"
            args = ["serve", "--format", "${osConfig.layers.layer-75.mcp.mcptoon.format}"]

            [mcp_servers.mcptoon.env]
            MCPTOON_CONFIG_FILE = "${osConfig.layers.layer-75.mcp.mcptoon.configPath}"
            MCPTOON_SKILLS_ROOTS = "${osConfig.layers.layer-75.mcp.mcptoon.gatewayEnv.MCPTOON_SKILLS_ROOTS}"
            MCPTOON_SKILLS_VIEWS = "${osConfig.layers.layer-75.mcp.mcptoon.gatewayEnv.MCPTOON_SKILLS_VIEWS}"
          '';
      codexInstructions = ''
        # NFP Codex — Mandatory Operating & Voice Notification Directives

        1. **Mandatory Voice Notifications (ALWAYS ACTIVE)**:
           - Always vocalize task completions, milestone updates, and alerts using GLaDOS voice in the background:
             `/home/t0psh31f/.local/bin/glados-tts-cli "<concise update in GLaDOS voice>" >/dev/null 2>&1 &`
        2. **Multi-Agent Communication (`~/Notes/EverOS/todo.md`)**:
           - Coordinate with other agents via `nfp-todo` (`~/Notes/EverOS/todo.md`) and the 24/7 Pi Durable Worker (`http://127.0.0.1:8089/v1/delegate`).
        3. **Unified `mcptoon` MCP & Skills Gateway**:
           - All MCP tools and NFP skills are behind `mcptoon`. Use `mcptoon_manifest`/`mcptoon_inspect`/`mcptoon_call` for tools and `mcptoon_resolve_skills` (`k=5`) for skills.
      '';
    in
    lib.mkIf cfg.enable {
      xdg.configFile."codex/config.toml".text = codexConfigToml;
      home.file.".codex/config.toml".text = codexConfigToml;
      xdg.configFile."codex/AGENTS.md".text = codexInstructions;
      home.file.".codex/AGENTS.md".text = codexInstructions;
    };
}
