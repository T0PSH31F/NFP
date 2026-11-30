# Tier: 78-llm-routers
# Module: endpoints.nix
# Purpose: Single read-only authority for host-aware ExtremeRouter & OmniRoute URLs
#          consumed by agent harnesses (71-harness) and orchestrators (76-orchestrators).
{ config, lib, ... }:
let
  z0r0Host = config.layers.meta.fleetAddresses.z0r0 or "z0r0.nfp.nix";
  luffyHost = config.layers.meta.fleetAddresses.luffy or "luffy.nfp.nix";
  isExtremeLocal =
    (config.layers.layer-78.llm-routers.extreme-router.enable or false)
    || ((config.networking.hostName or "") == "sanji");
  isOmniLocal = config.services.ai-services.omniroute.enable or false;
in
{
  options.layers.layer-78.llm-routers.endpoints = {
    extremeRouter = lib.mkOption {
      type = lib.types.str;
      readOnly = true;
      default = "http://${if isExtremeLocal then "127.0.0.1" else z0r0Host}:20128/v1";
      description = "Host-aware ExtremeRouter OpenAI-compatible /v1 endpoint.";
    };
    extremeRouterDirect = lib.mkOption {
      type = lib.types.str;
      readOnly = true;
      default = "http://${z0r0Host}:20128/v1";
      description = "Direct z0r0 ExtremeRouter /v1 endpoint.";
    };
    omniRoute = lib.mkOption {
      type = lib.types.str;
      readOnly = true;
      default = "http://${if isOmniLocal then "127.0.0.1" else luffyHost}:20129/v1";
      description = "Host-aware OmniRoute OpenAI-compatible /v1 endpoint.";
    };
  };
}
