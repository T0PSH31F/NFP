# Tier: 74-ai-infra
# Module: magnitude.nix
# Purpose: Magnitude ACN / local inference service (`magnitude-service` + `magnitude` CLI).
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
in
{
  options.services.magnitude-inference = {
    enable = mkEnableOption "Magnitude ACN local inference service";

    port = mkOption {
      type = types.port;
      default = 11436;
      description = "Port for Magnitude ACN HTTP / OpenAI-compatible endpoint (avoids 8091 llama-cpp, 8092 EverOS, 11434 Ollama)";
    };

    dataDir = mkOption {
      type = types.str;
      default = "/var/lib/magnitude";
      description = "State directory for Magnitude models, GGUFs, and compiled Seismic kernels";
    };

    debug = mkOption {
      type = types.bool;
      default = false;
      description = "Enable verbose debug logging on magnitude-service";
    };

    openTailscaleFirewall = mkOption {
      type = types.bool;
      default = true;
      description = "Open Magnitude port on tailscale0 and podman0 interfaces";
    };

    package = mkOption {
      type = types.package;
      default = pkgs.magnitude;
      description = "Magnitude package providing magnitude-service and magnitude CLI";
    };
  };

  nixos = mkIf cfg.enable {
    environment.systemPackages = [ cfg.package ];

    systemd.services.magnitude-inference = {
      description = "Magnitude ACN Local Inference Service";
      wantedBy = [ "multi-user.target" ];
      after = [ "network-online.target" ];
      wants = [ "network-online.target" ];

      serviceConfig = {
        ExecStart =
          let
            args = [
              "--port"
              (toString cfg.port)
              "--data-dir"
              cfg.dataDir
            ]
            ++ optional cfg.debug "--debug";
          in
          "${cfg.package}/bin/magnitude-service ${escapeShellArgs args}";

        User = "magnitude";
        Group = "magnitude";
        SupplementaryGroups = [
          "video"
          "render"
        ];
        WorkingDirectory = cfg.dataDir;
        StateDirectory = "magnitude";
        Environment = [
          "HOME=${cfg.dataDir}"
          "LD_LIBRARY_PATH=/run/opengl-driver/lib"
        ];
        DeviceAllow = [
          "/dev/nvidia* rw"
          "/dev/nvidiactl rw"
          "/dev/nvidia-uvm rw"
          "/dev/dri/* rw"
        ];
        Restart = "on-failure";
        RestartSec = "5s";
        PrivateTmp = true;
        ProtectSystem = "full";
        ProtectHome = true;
      };
    };

    users.users.magnitude = {
      group = "magnitude";
      isSystemUser = true;
      description = "Magnitude Inference Service User";
      home = cfg.dataDir;
      createHome = true;
    };
    users.groups.magnitude = { };

    networking.firewall.interfaces = mkIf cfg.openTailscaleFirewall {
      tailscale0.allowedTCPPorts = [ cfg.port ];
      podman0.allowedTCPPorts = [ cfg.port ];
    };

    environment.persistence."/persist" =
      mkIf (config.layers.layer-10.system.config.impermanence.enable or false)
        {
          directories = [
            {
              directory = cfg.dataDir;
              user = "magnitude";
              group = "magnitude";
              mode = "0750";
            }
          ];
        };
  };
}
