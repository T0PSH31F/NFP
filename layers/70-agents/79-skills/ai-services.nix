# Tier: 79-skills
# Module: ai-services.nix
# Purpose: Master top-level option namespace defining default services.ai-services.* flags.
# Option Path: services.ai-services
# Enabling Host Tags: ai-agent, ai-router, ai-server
# RAM Footprint: light (<300MB)
{
  config,
  lib,
  ...
}:
with lib;
{
  options.services.ai-services = {
    enable = mkEnableOption "AI-related services (master switch for all sub-services)";
  };

  config =
    let
      cfg = config.services.ai-services;
    in
    mkIf cfg.enable {
      services.ai-services = {
        postgresql.enable = mkDefault true;
        qdrant.enable = mkDefault false; # Deactivated fleet-wide — memory moved to Honcho + brain-service (PostgreSQL/pgvector)
        chromadb.enable = mkDefault false; # Deactivated fleet-wide — see qdrant note
        localai.enable = mkDefault true;
        ollama.enable = mkDefault true;
      };
    };
}
