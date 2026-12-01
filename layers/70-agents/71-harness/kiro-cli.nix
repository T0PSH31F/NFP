# Tier: 71-harness
# Module: kiro-cli.nix
# Purpose: Kiro autonomous agent CLI tool integration.
# Provider endpoints (ExtremeRouter primary + OmniRoute):
#   extreme-router: http://z0r0.nfp.nix:20128/v1 (or http://127.0.0.1:20128/v1 on z0r0/sanji)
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
            mcpServers = optionalAttrs cfg.enableA2A (
              if osConfig.layers.layer-75.mcp.enable or false then
                osConfig.layers.layer-75.mcp.clientConfigs
              else
                {
                  mcp-nixos = {
                    command = "${lib.getExe pkgs.mcp-nixos}";
                    args = [ ];
                  };
                }
            );
          };
        };
      };
    };
}
