# Tier: 71-harness
# Module: kilocode.nix
# Purpose: Kilo Code terminal AI agent & IDE extension harness integration (Roo/Cline lineage).
# Provider endpoints (ExtremeRouter primary + OmniRoute + Jev):
#   extreme-router: http://z0r0.nfp.nix:20128/v1 (or http://127.0.0.1:20128/v1 on z0r0/sanji)
#   omniroute:      http://luffy.nfp.nix:20129/v1 (or http://127.0.0.1:20129/v1 on luffy)
#   jev:            http://127.0.0.1:20127/v1 (Jev tier router)
# Option Path: layers.layer-71.harness.kilocode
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

let
  cfg = osConfig.layers.layer-71.harness.kilocode or { };
  user = osConfig.layers.meta.primaryUser or "t0psh31f";
  kiloPkg = pkgs.kilocode or pkgs.kilo or null;
  routerEndpoints = osConfig.layers.layer-78.llm-routers.endpoints;
  extremeRouterEndpoint = routerEndpoints.extremeRouter;
  omniRouteEndpoint = routerEndpoints.omniRoute;
in
{
  imports = [
    (lib.mkAliasOptionModule [ "programs" "kilocode" ] [ "layers" "layer-71" "harness" "kilocode" ])
    (lib.mkAliasOptionModule
      [ "layers" "layer-70" "agent" "kilocode" ]
      [ "layers" "layer-71" "harness" "kilocode" ]
    )
  ];

  options.layers.layer-71.harness.kilocode = {
    enable = mkEnableOption "Kilo Code AI agent CLI";

    package = mkOption {
      type = types.nullOr types.package;
      default = kiloPkg;
      description = "Package to use for Kilo Code CLI";
    };

    defaultModel = mkOption {
      type = types.str;
      default = "mimo-v2.5-pro";
      description = "Default model for Kilo Code";
    };

    routerEndpoint = mkOption {
      type = types.str;
      default = extremeRouterEndpoint;
      description = "NFP LLM router OpenAI-compatible gateway endpoint (ExtremeRouter)";
    };
  };

  config = mkIf cfg.enable {
    environment.systemPackages = optional (cfg.package != null) cfg.package;

    environment.sessionVariables = {
      KILO_MODEL = cfg.defaultModel;
      KILO_ROUTER_ENDPOINT = cfg.routerEndpoint;
      OPENAI_BASE_URL = cfg.routerEndpoint;
      OPENAI_BASE_URL_EXTREME_ROUTER = lib.mkDefault cfg.routerEndpoint;
      OPENAI_BASE_URL_OMNIROUTE = lib.mkDefault omniRouteEndpoint;
      OPENAI_BASE_URL_EXTREME_DIRECT = routerEndpoints.extremeRouterDirect;
    };

    home-manager.users.${user} = _: {
      config = {
        # Declarative ~/.config/kilo configuration (OpenCode-compatible structure)
        xdg.configFile."kilo/config.json".text = builtins.toJSON {
          model = cfg.defaultModel;
          apiBase = cfg.routerEndpoint;
          providers = {
            extreme-router = {
              baseUrl = cfg.routerEndpoint;
              name = "ExtremeRouter";
            };
            omniroute = {
              baseUrl = omniRouteEndpoint;
              name = "OmniRoute";
            };
            jev = {
              baseUrl = "http://127.0.0.1:20127/v1";
              name = "Jev Tier Router";
            };
            extreme-direct = {
              baseUrl = routerEndpoints.extremeRouterDirect;
              name = "ExtremeRouter Direct";
            };
          };
          mcpServers = { };
        };
      };
    };
  };
}
