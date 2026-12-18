# Tier: 78-llm-routers
# Module: endpoints.nix
# Purpose: Single read-only authority for host-aware ExtremeRouter & OmniRoute URLs
#          consumed by agent harnesses (71-harness) and orchestrators (76-orchestrators).
{ config, lib, ... }:
let
  luffyHost = config.layers.meta.fleetAddresses.luffy or "luffy.nfp.nix";
  isExtremeLocal =
    (config.layers.layer-78.llm-routers.extreme-router.enable or false)
    || ((config.networking.hostName or "") == "luffy");
  isOmniLocal = config.services.ai-services.omniroute.enable or false;
  omniPort = toString (config.services.ai-services.omniroute.port or 20129);
in
{
  options.layers.layer-78.llm-routers.endpoints = {
    extremeRouter = lib.mkOption {
      type = lib.types.str;
      readOnly = true;
      default =
        if isExtremeLocal then
          "http://127.0.0.1:20128/v1"
        else if isOmniLocal then
          "http://127.0.0.1:${omniPort}/v1"
        else
          "http://${luffyHost}:20128/v1";
      description = "Single-hop local LLM gateway /v1 endpoint (ExtremeRouter on luffy, OmniRoute failover peer on sanji).";
    };
    extremeRouterDirect = lib.mkOption {
      type = lib.types.str;
      readOnly = true;
      default = "http://${luffyHost}:20128/v1";
      description = "Direct luffy ExtremeRouter /v1 endpoint.";
    };
    omniRoute = lib.mkOption {
      type = lib.types.str;
      readOnly = true;
      default = "http://${if isOmniLocal then "127.0.0.1:${omniPort}" else "${luffyHost}:20129"}/v1";
      description = "Host-aware OmniRoute OpenAI-compatible /v1 endpoint.";
    };
  };
}
