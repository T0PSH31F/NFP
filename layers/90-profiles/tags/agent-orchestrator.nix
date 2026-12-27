# agent-orchestrator — runtime/orchestration for AI agents
# Deployed on always-on machines that host the agent control plane.
# Does NOT run LLM backends (that's ai-router) or vector RAG (that's pkb-node).
{ config, lib, ... }:
{
  config = lib.mkIf (lib.elem "agent-orchestrator" config.machine.tags) {
    layers = {
      # Sandbox for agent code execution
      layer-74.ai-infra.agent-sandbox.enable = lib.mkDefault true;
      # MCP framework
      layer-75.mcp.enable = lib.mkDefault true;
      layer-76 = {
        # Hermes server daemon
        hermes.enable = lib.mkDefault true;
        # Agent control-plane services (competing daemons disabled, zero deletions)
        orchestrators = {
          executor.enable = lib.mkDefault false;
          mission-control = {
            enable = lib.mkDefault false;
            client.enable = lib.mkDefault false;
          };
          aionui = {
            enable = lib.mkDefault false;
            client.enable = lib.mkDefault false;
          };
          paperclip = {
            enable = lib.mkDefault false;
            client.enable = lib.mkDefault false;
          };
          polyfloor.enable = lib.mkDefault false;
          # Phase 2: Pi Durable TS (:8089) is sole todo.md watcher; hermes-ratchet disabled
          hermes-ratchet.enable = lib.mkDefault false;
        };
      };
    };
  };
}
