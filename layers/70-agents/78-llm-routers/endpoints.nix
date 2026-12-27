# Tier: 78-llm-routers
# Module: endpoints.nix
# Purpose: Single read-only authority for host-aware LiteLLM Gateway (and legacy compat) URLs
#          consumed by agent harnesses (71-harness) and orchestrators (76-orchestrators).
{ config, lib, ... }:
let
  luffyHost = config.layers.meta.fleetAddresses.luffy or "luffy.nfp.nix";
  sanjiHost = config.layers.meta.fleetAddresses.sanji or "sanji.nfp.nix";
  hostName = config.networking.hostName or "";
  litellmPort = toString (config.layers.layer-78.llm-routers.litellm.port or 4000);
  isLiteLlmLocal =
    (config.layers.layer-78.llm-routers.litellm.enable or false) || (hostName == "luffy");
  isExtremeLocal =
    (config.layers.layer-78.llm-routers.extreme-router.enable or false) || (hostName == "luffy");
  isOmniLocal = config.services.ai-services.omniroute.enable or false;
  omniPort = toString (config.services.ai-services.omniroute.port or 20129);
  magPort = toString (config.services.magnitude-inference.port or 11436);
in
{
  options.layers.layer-78.llm-routers.endpoints = {
    llmGateway = lib.mkOption {
      type = lib.types.str;
      readOnly = true;
      default = "http://${if isLiteLlmLocal then "127.0.0.1" else luffyHost}:${litellmPort}/v1";
      description = "Canonical Unified LiteLLM OSS /v1 endpoint (loopback on luffy, Tailscale on sanji).";
    };
    llmGatewayDirect = lib.mkOption {
      type = lib.types.str;
      readOnly = true;
      default = "http://${luffyHost}:${litellmPort}/v1";
      description = "Direct luffy LiteLLM OSS /v1 endpoint.";
    };
    guardrails = lib.mkOption {
      type = lib.types.str;
      readOnly = true;
      default = "http://${if hostName == "luffy" then "127.0.0.1" else luffyHost}:${
        toString (config.layers.layer-78.llm-routers.guardrails.port or 4005)
      }";
      description = "Inline deterministic runtime circuit-breaker & policy guard endpoint.";
    };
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
      description = "Legacy ExtremeRouter /v1 compatibility endpoint (staged until Phase 2 cutover).";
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
    magnitudeLuffy = lib.mkOption {
      type = lib.types.str;
      readOnly = true;
      default = "http://${
        if hostName == "luffy" then "127.0.0.1" else luffyHost
      }:${magPort}/inference/v1";
      description = "Host-aware Magnitude inference /inference/v1 endpoint on luffy.";
    };
    magnitudeSanji = lib.mkOption {
      type = lib.types.str;
      readOnly = true;
      default = "http://${
        if hostName == "sanji" then "127.0.0.1" else sanjiHost
      }:${magPort}/inference/v1";
      description = "Host-aware Magnitude inference /inference/v1 endpoint on sanji.";
    };
  };
}
