# Tier: 78-llm-routers
# Module: gateway.nix
# Purpose: Backend-agnostic LLM Gateway contract (`extremerouter` | `litellm` | `direct`).
#          ALL agents and the inline circuit-breaker middleware (:4005) target the single
#          local middleware /v1 endpoint regardless of which upstream backend is selected.
# Option Path: layers.layer-78.llm-routers.gateway
{
  config,
  lib,
  ...
}:
let
  cfg = config.layers.layer-78.llm-routers.gateway;
  isControlPlane = config.networking.hostName == "luffy";
  erPort = toString (config.layers.layer-78.llm-routers.extreme-router.port or 20128);
  litellmPort = toString (config.layers.layer-78.llm-routers.litellm.port or 4000);
  sanjiHost = config.layers.meta.fleetAddresses.sanji or "sanji.nfp.nix";

  resolvedUpstream =
    if cfg.backend == "extremerouter" then
      "http://127.0.0.1:${erPort}/v1"
    else if cfg.backend == "litellm" then
      "http://127.0.0.1:${litellmPort}/v1"
    else
      cfg.directUpstreamUrl;
in
{
  options.layers.layer-78.llm-routers.gateway = {
    backend = lib.mkOption {
      type = lib.types.enum [
        "extremerouter"
        "litellm"
        "direct"
      ];
      default = "extremerouter";
      description = "Active upstream LLM gateway backend behind the inline circuit-breaker middleware (:4005). NFP uses extremerouter; Repo 2 (agent-os-flake) uses litellm.";
    };

    directUpstreamUrl = lib.mkOption {
      type = lib.types.str;
      default = "http://${sanjiHost}:11434/v1";
      description = "Direct OpenAI-compatible upstream /v1 URL used when gateway.backend = 'direct'.";
    };

    middlewarePort = lib.mkOption {
      type = lib.types.port;
      default = 4005;
      description = "Single local inline circuit-breaker + /v1 proxy middleware port targeted by all agents.";
    };

    upstreamBaseUrl = lib.mkOption {
      type = lib.types.str;
      readOnly = true;
      default = resolvedUpstream;
      description = "Derived upstream /v1 base URL consumed exclusively by the inline middleware.";
    };
  };

  config = lib.mkIf isControlPlane {
    # Single local inline circuit-breaker & /v1 proxy middleware ALWAYS fronts the active backend
    layers.layer-78.llm-routers.guardrails = {
      enable = lib.mkDefault true;
      host = lib.mkDefault "0.0.0.0";
      port = lib.mkDefault cfg.middlewarePort;
      backendName = cfg.backend;
      inherit (cfg) upstreamBaseUrl;
    };

    # Toggle strictly ONE active upstream router backend (zero overlap)
    layers.layer-78.llm-routers.extreme-router.enable = lib.mkDefault (cfg.backend == "extremerouter");
    layers.layer-78.llm-routers.litellm.enable = lib.mkDefault (cfg.backend == "litellm");
  };
}
