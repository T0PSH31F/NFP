# Tier: 74-ai-infra
# Module: magnitude.nix
# Purpose: Magnitude local inference service (`magnitude serve` + `magnitude` CLI + bundled ICN runtime).
# Option Path: services.magnitude-inference
# Enabling Host Tags: gpu-compute, ai-server (opt-in per host)
# RAM Footprint: heavy (>1GB)
{
  config,
  lib,
  pkgs,
  ...
}:

with lib;
let
  cfg = config.services.magnitude-inference;
  primaryUser = config.layers.meta.primaryUser or "t0psh31f";
  homeDir = "/home/${primaryUser}";
in
{
  options.services.magnitude-inference = {
    enable = mkEnableOption "Magnitude local inference service";

    port = mkOption {
      type = types.port;
      default = 11436;
      description = "Port for Magnitude HTTP / OpenAI-compatible (/inference/v1) and Anthropic (/inference/anthropic) endpoints";
    };

    dataDir = mkOption {
      type = types.str;
      default = "${homeDir}/.magnitude";
      description = "State directory for Magnitude config, models, and runtime metadata";
    };

    debug = mkOption {
      type = types.bool;
      default = false;
      description = "Enable verbose debug logging on magnitude serve";
    };

    openTailscaleFirewall = mkOption {
      type = types.bool;
      default = true;
      description = "Open Magnitude port on tailscale0 and podman0 interfaces";
    };

    package = mkOption {
      type = types.package;
      default = pkgs.magnitude;
      description = "Magnitude package providing magnitude CLI, magnitude-service, desktop-host.node, and bundled ICN runtime";
    };
  };

  nixos = mkIf cfg.enable {
    environment.systemPackages = [ cfg.package ];

    # Ensure CLI invocations (`magnitude status`, `magnitude models ...`) automatically target cfg.port
    environment.sessionVariables = {
      MAGNITUDE_PORT = toString cfg.port;
    };

    users.users.${primaryUser}.linger = mkDefault true;

    systemd.services.magnitude-inference = {
      description = "Magnitude Local Inference Engine (magnitude serve)";
      wantedBy = [ "multi-user.target" ];
      after = [ "network-online.target" ];
      wants = [ "network-online.target" ];

      preStart = ''
        mkdir -p "${cfg.dataDir}"
        if [ ! -f "${cfg.dataDir}/config.json" ]; then
          cat > "${cfg.dataDir}/config.json" <<'EOF'
        {
          "network": {
            "enabled": true,
            "bind": "0.0.0.0",
            "port": ${toString cfg.port},
            "requireApiKey": false,
            "allowedHosts": [
              "localhost",
              "127.0.0.1",
              "host.containers.internal",
              "luffy.nfp.nix",
              "sanji.nfp.nix"
            ]
          }
        }
        EOF
        fi
      '';

      serviceConfig = {
        ExecStart = "${cfg.package}/bin/magnitude serve";

        User = primaryUser;
        Group = "users";
        SupplementaryGroups = [
          "video"
          "render"
        ];
        WorkingDirectory = homeDir;
        RuntimeDirectory = "magnitude";
        RuntimeDirectoryMode = "0700";
        Environment = [
          "HOME=${homeDir}"
          "XDG_RUNTIME_DIR=/run/magnitude"
          "MAGNITUDE_PORT=${toString cfg.port}"
          "NO_PROXY=127.0.0.1,localhost,luffy.nfp.nix,sanji.nfp.nix"
          "LD_LIBRARY_PATH=/run/opengl-driver/lib"
        ]
        ++ optional cfg.debug "MAGNITUDE_DEBUG=1";
        DeviceAllow = [
          "/dev/nvidia* rw"
          "/dev/nvidiactl rw"
          "/dev/nvidia-uvm rw"
          "/dev/dri/* rw"
        ];
        Restart = "on-failure";
        RestartSec = "5s";
        PrivateTmp = true;
      };
    };

    networking.firewall.interfaces = mkIf cfg.openTailscaleFirewall {
      tailscale0.allowedTCPPorts = [ cfg.port ];
      podman0.allowedTCPPorts = [ cfg.port ];
    };
  };
}
