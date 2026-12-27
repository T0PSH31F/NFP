# ai-router — LLM routing and gateway services
# Deployed on always-on control-plane machines that route agent LLM requests.
# Primary router: ExtremeRouter (+ Jev Tier Router pre-flight).
# Standalone FreeLLMAPI/FreeLLMPool are DEPRECATED; free providers consolidated in ExtremeRouter.
# Kong Gateway is REMOVED from LLM request path (SSE buffering caused agent stalls).
# Unused routers (OmniRoute, Manifest, LiteLLM) are disabled by default.
{ config, lib, ... }:
{
  config = lib.mkIf (lib.elem "ai-router" config.machine.tags) {
    services.ai-services = {
      omniroute.enable = lib.mkDefault false;
      # Amendment 2: PostgreSQL lives strictly on control-plane luffy (pkb-node), never leaf hosts
      postgresql.enable = lib.mkDefault false;
    };

    layers.layer-78.llm-routers = {
      extreme-router.enable = lib.mkDefault false;
      # Amendment 4: retire broken nfp-jev-classifier (:20127) OpenAI chat proxy
      jev.enable = lib.mkDefault false;
    };
  };
}
