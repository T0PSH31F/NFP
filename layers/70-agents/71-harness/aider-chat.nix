# Tier: 71-harness
# Module: aider-chat.nix
# Purpose: Aider AI pair programming terminal harness wrapper with NFP router & auto-commit options.
# Provider endpoints (ExtremeRouter primary + OmniRoute):
#   extreme-router: http://luffy.nfp.nix:20128/v1 (or http://127.0.0.1:20128/v1 on luffy)
#   omniroute:      http://luffy.nfp.nix:20129/v1 (or http://127.0.0.1:20129/v1 on luffy)
# Note: Single-endpoint harness; endpoint switchable via routerEndpoint or OPENAI_API_BASE env aliases.
# Option Path: programs.aider-chat (and layers.layer-71.harness.aider-chat)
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
  cfg = config.layers.layer-71.harness.aider-chat;
  user = osConfig.layers.meta.primaryUser or "t0psh31f";
  routerEndpoints = osConfig.layers.layer-78.llm-routers.endpoints;
  extremeRouterEndpoint = routerEndpoints.extremeRouter;
  omniRouteEndpoint = routerEndpoints.omniRoute;
in
{
  imports = [
    (lib.mkAliasOptionModule [ "programs" "aider-chat" ] [ "layers" "layer-71" "harness" "aider-chat" ])
    (lib.mkAliasOptionModule
      [ "layers" "layer-70" "agent" "aider-chat" ]
      [ "layers" "layer-71" "harness" "aider-chat" ]
    )
  ];

  options.layers.layer-71.harness.aider-chat = {
    enable = mkEnableOption "Aider AI pair programming terminal tool";

    package = mkOption {
      type = types.nullOr types.package;
      default = pkgs.aider-chat or null;
      description = "Package to use for Aider chat tool";
    };

    defaultModel = mkOption {
      type = types.str;
      default = "openai/mimo-v2.5-pro";
      description = "Default model specifier for Aider";
    };

    routerEndpoint = mkOption {
      type = types.str;
      default = extremeRouterEndpoint;
      description = "NFP LLM router OpenAI-compatible gateway endpoint (ExtremeRouter)";
    };

    autoCommits = mkOption {
      type = types.bool;
      default = true;
      description = "Auto-commit git changes with conventional commit messages";
    };

    architect = mkOption {
      type = types.bool;
      default = true;
      description = "Enable Architect mode (duo reasoning/editor model strategy)";
    };

    darkTheme = mkOption {
      type = types.bool;
      default = true;
      description = "Use dark terminal color theme";
    };

    lintCmd = mkOption {
      type = types.nullOr types.str;
      default = "nix fmt";
      description = "Lint / auto-formatting command executed after AI edits";
    };

    gui = mkOption {
      type = types.bool;
      default = false;
      description = "Launch browser-based GUI interface for Aider";
    };
  };

  config = mkIf cfg.enable {
    environment.systemPackages = optional (cfg.package != null) cfg.package;

    environment.sessionVariables = {
      OPENAI_API_BASE = cfg.routerEndpoint;
      OPENAI_BASE_URL_EXTREME_ROUTER = lib.mkDefault cfg.routerEndpoint;
      OPENAI_BASE_URL_OMNIROUTE = lib.mkDefault omniRouteEndpoint;
      OPENAI_BASE_URL_EXTREME_DIRECT = routerEndpoints.extremeRouterDirect;
      OPENAI_BASE_URL_MAGNITUDE_LUFFY = lib.mkDefault routerEndpoints.magnitudeLuffy;
      OPENAI_BASE_URL_MAGNITUDE_SANJI = lib.mkDefault routerEndpoints.magnitudeSanji;
      AIDER_MODEL = cfg.defaultModel;
    };

    home-manager.users.${user} = _: {
      config = {
        xdg.configFile."aider/aider.conf.yml".text = ''
          model: ${cfg.defaultModel}
          openai-api-base: ${cfg.routerEndpoint}
          model-metadata-file: /home/${user}/.config/aider/aider.model.metadata.json
          auto-commits: ${if cfg.autoCommits then "true" else "false"}
          architect: ${if cfg.architect then "true" else "false"}
          dark-mode: ${if cfg.darkTheme then "true" else "false"}
          ${optionalString (cfg.lintCmd != null) "auto-lint: true\nlint-cmd: ${cfg.lintCmd}"}
          gui: ${if cfg.gui then "true" else "false"}
        '';
        xdg.configFile."aider/aider.model.metadata.json".text = builtins.toJSON {
          "openai/magnitude-qwen4-35b" = {
            max_tokens = 32768;
            max_input_tokens = 1048576;
            max_output_tokens = 32768;
            input_cost_per_token = 0;
            output_cost_per_token = 0;
            litellm_provider = "openai";
            mode = "chat";
            supports_function_calling = true;
          };
          "openai/magnitude-lfm25-8b" = {
            max_tokens = 32000;
            max_input_tokens = 128000;
            max_output_tokens = 32000;
            input_cost_per_token = 0;
            output_cost_per_token = 0;
            litellm_provider = "openai";
            mode = "chat";
            supports_function_calling = true;
          };
          "openai/magnitude-qwen35-2b" = {
            max_tokens = 32768;
            max_input_tokens = 262144;
            max_output_tokens = 32768;
            input_cost_per_token = 0;
            output_cost_per_token = 0;
            litellm_provider = "openai";
            mode = "chat";
            supports_function_calling = true;
          };
          "openai/fleet-local-moe" = {
            max_tokens = 32000;
            max_input_tokens = 128000;
            max_output_tokens = 32000;
            input_cost_per_token = 0;
            output_cost_per_token = 0;
            litellm_provider = "openai";
            mode = "chat";
            supports_function_calling = true;
          };
        };
      };
    };
  };
}
