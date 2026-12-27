# pkb-node — personal knowledge base / RAG / vector memory node
# Deployed on homelab machines with private corpus storage.
# Runs GBrain (MIT, :8012) + Honcho (Layer 2 dialectic memory, :8000); brain-service disabled on disk.
{ config, lib, ... }:
{
  config = lib.mkIf (lib.elem "pkb-node" config.machine.tags) {
    services = {
      ai-services.postgresql.enable = lib.mkDefault true;
      ai-services.brain-service.enable = lib.mkDefault false;
      honcho.enable = lib.mkDefault true;
      infrastructure.langfuse.enable = lib.mkDefault true;
    };
    # Monitoring (temp-intensive RAG workloads)
    layers.layer-20.services = {
      config = {
        monitoring.enable = lib.mkDefault true;
        syncthing.enable = lib.mkDefault true;
      };
      backups.restic.enable = lib.mkDefault true;
    };
  };
}
