# Tier: 75-mcp
# Module: headroom.nix
# Purpose: Headroom MCP server wrapper & opt-in context compression proxy.
# Note: Standalone headroom-proxy (:8789) is disabled by default; ExtremeRouter (:20128)
#       owns the single HTTP compression boundary to prevent double compression.
# Option Path: services.ai-services.headroom
# Enabling Host Tags: ai-agent, homelab (opt-in only)
# RAM Footprint: medium (300MB-1GB)
{
  config,
  lib,
  pkgs,
  ...
}:
{
  imports = [
    (lib.mkRenamedOptionModule
      [ "services" "ai-services" "headroom" ]
      [ "layers" "layer-75" "mcp" "headroom" ]
    )
  ];

  options.layers.layer-75.mcp.headroom = {
    enable = lib.mkEnableOption "Headroom — context compression proxy for AI agents";

    port = lib.mkOption {
      type = lib.types.port;
      default = 8789;
      description = "Port for Headroom proxy";
    };

    package = lib.mkOption {
      type = lib.types.package;
      default = pkgs.headroom-ai;
      description = "Headroom package";
    };

    maxResultBytes = lib.mkOption {
      type = lib.types.int;
      default = 1048576; # 1MB limit
      description = "Maximum response size cap in bytes for context compression proxy";
    };

    cacheTtlSeconds = lib.mkOption {
      type = lib.types.int;
      default = 300; # 5 minutes default
      description = "Cache TTL in seconds for compressed context responses";
    };
  };

  config =
    let
      cfg = config.layers.layer-75.mcp.headroom;
      routerUrl = config.layers.layer-78.llm-routers.endpoints.extremeRouter;
    in
    lib.mkIf cfg.enable {
      # Install headroom globally
      environment.systemPackages = [ cfg.package ];

      # Run headroom proxy as a systemd service
      systemd.services.headroom-proxy = {
        description = "Headroom context compression proxy";
        after = [ "network.target" ];
        wantedBy = [ "multi-user.target" ];

        serviceConfig = {
          ExecStart = "${lib.getExe cfg.package} proxy --port ${toString cfg.port}";
          Restart = "always";
          RestartSec = 5;
          Environment = [
            "HEADROOM_PORT=${toString cfg.port}"
            "HEADROOM_HOST=127.0.0.1"
            "HEADROOM_MAX_RESULT_BYTES=${toString cfg.maxResultBytes}"
            "HEADROOM_CACHE_TTL=${toString cfg.cacheTtlSeconds}"
            "OPENAI_BASE_URL=${routerUrl}"
            "EXTREMEROUTER_BASE_URL=${routerUrl}"
          ];
        };
      };

      # Loopback-only proxy when explicitly enabled; do not open :8789 on firewall.
    };
}
