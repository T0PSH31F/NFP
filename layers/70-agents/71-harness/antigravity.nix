# Tier: 71-harness
# Module: antigravity.nix
# Purpose: Google Antigravity Agentic IDE & CLI suite integration.
# Provider endpoints (ExtremeRouter primary + OmniRoute + Jev):
#   extreme-router: http://z0r0.nfp.nix:20128/v1 (or http://127.0.0.1:20128/v1 on z0r0/sanji)
#   omniroute:      http://luffy.nfp.nix:20129/v1 (or http://127.0.0.1:20129/v1 on luffy)
#   jev:            http://127.0.0.1:20127/v1 (Jev tier router)
# Option Path: layers.layer-70.agent.antigravity
# Enabling Host Tags: ai-agent, workstation, desktop
# RAM Footprint: medium (300MB-1GB)
{
  config,
  pkgs,
  lib,
  ...
}:
{
  imports = [
    (lib.mkAliasOptionModule
      [ "layers" "layer-70" "agent" "antigravity" ]
      [ "layers" "layer-71" "harness" "antigravity" ]
    )
  ];

  options.layers.layer-71.harness.antigravity = {
    enable = lib.mkEnableOption "Antigravity agentic IDE & CLI";

    enableIde = lib.mkOption {
      type = lib.types.bool;
      default = false;
      description = "Install Antigravity IDE GUI application in system packages";
    };

    defaultModel = lib.mkOption {
      type = lib.types.str;
      default = "antigravity-gemini-3-flash";
      description = "Default model for Antigravity CLI (must match a provider.google.models key in opencode.nix)";
    };

    enableA2A = lib.mkOption {
      type = lib.types.bool;
      default = true;
      description = "Enable Inter-Agent (A2A) communication with Hermes, OpenCode, and ContextForge";
    };
  };

  nixos =
    let
      cfg = config.layers.layer-71.harness.antigravity;
      routerEndpoints = config.layers.layer-78.llm-routers.endpoints;
      extremeRouterEndpoint = routerEndpoints.extremeRouter;
      omniRouteEndpoint = routerEndpoints.omniRoute;
    in
    lib.mkIf cfg.enable {
      environment.systemPackages = [
        pkgs.antigravity-cli
        pkgs.antigravity-acp
      ]
      ++ lib.optional cfg.enableIde pkgs.antigravity-ide-fhs;

      environment.sessionVariables = {
        OPENAI_BASE_URL = lib.mkDefault extremeRouterEndpoint;
        ANTHROPIC_BASE_URL = lib.mkDefault extremeRouterEndpoint;
        OPENAI_BASE_URL_EXTREME_ROUTER = lib.mkDefault extremeRouterEndpoint;
        OPENAI_BASE_URL_OMNIROUTE = lib.mkDefault omniRouteEndpoint;
        OPENAI_BASE_URL_EXTREME_DIRECT = routerEndpoints.extremeRouterDirect;
      };
    };

  home =
    let
      cfg = config.layers.layer-71.harness.antigravity;
    in
    lib.mkIf cfg.enable {
      # Use nixpkgs Home Manager modules for antigravity-cli and antigravity (IDE)
      programs.antigravity-cli = {
        enable = true;
        package = pkgs.antigravity-cli;
      };

      programs.antigravity = lib.mkIf cfg.enableIde {
        enable = true;
        package = pkgs.antigravity-ide-fhs;
      };

      # Antigravity MCP & A2A Inter-Agent Gateway Configuration (routed via mcptoon when layer-75.mcp is enabled)
      xdg.configFile."antigravity/mcp_config.json".text = builtins.toJSON {
        mcpServers = lib.optionalAttrs cfg.enableA2A (
          if config.layers.layer-75.mcp.enable or false then
            config.layers.layer-75.mcp.clientConfigs
          else
            {
              brain-service = {
                command = "${pkgs.python3}/bin/python3";
                args = [ "${../73-memory/brain_remote_mcp.py}" ];
                description = "PKB Brain RAG Search & Calibre AI Books Vector Index (luffy.nfp.nix:8010)";
              };
              honcho = {
                command = "${pkgs.python3}/bin/python3";
                args = [ "${../73-memory/honcho_remote_mcp.py}" ];
                description = "Honcho Longitudinal User & Session Memory API (luffy.nfp.nix:8000)";
              };
              headroom = {
                command = "${lib.getExe pkgs.headroom-ai}";
                args = [
                  "mcp"
                  "serve"
                ];
                maxResultBytes = 524288;
                cacheTtlSeconds = 0;
                description = "Headroom Context Token Compressor";
              };
              mcp-nixos = {
                command = "${lib.getExe pkgs.mcp-nixos}";
                args = [ ];
              };
              github = {
                command = "${lib.getExe pkgs.github-mcp-server}";
                args = [ ];
              };
              beeper = {
                url = "http://127.0.0.1:23373/v0/mcp";
                description = "Beeper Desktop Universal Chat MCP Tool Suite (WhatsApp, Signal, Telegram, Discord, Google Messages, Voice, LinkedIn)";
              };
            }
        );
      };

      xdg.configFile."antigravity/config.json".text = builtins.toJSON {
        contextFiles = [
          "AGENTS.md"
          "GEMINI.md"
        ];
      };
    };
}
