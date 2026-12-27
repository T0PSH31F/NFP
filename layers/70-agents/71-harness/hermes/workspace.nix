{
  config,
  lib,
  pkgs,
  inputs,
  ...
}:
{
  options.layers.layer-76.hermes-workspace = {
    enable = lib.mkEnableOption "Hermes WebUI (nesquena/hermes-webui)";

    workspaceDir = lib.mkOption {
      type = lib.types.str;
      default = toString inputs.hermes-webui;
      description = "Path to the hermes-webui source tree.";
    };

    port = lib.mkOption {
      type = lib.types.port;
      default = 3000;
      description = "Port for the web UI.";
    };

    host = lib.mkOption {
      type = lib.types.str;
      default = "127.0.0.1";
      description = "Bind address (loopback by default; never expose unauthenticated on WAN/LAN).";
    };
  };

  config =
    let
      cfg = config.layers.layer-76.hermes-workspace;
      hermesState = "${config.services.hermes-agent.stateDir}/.hermes";
      webuiPython = pkgs.python3.withPackages (ps: [
        ps.pyyaml
        ps.cryptography
      ]);
    in
    lib.mkIf cfg.enable {
      systemd.services.hermes-workspace = {
        description = "Hermes WebUI — nesquena/hermes-webui";
        wantedBy = [ "multi-user.target" ];
        after = [
          "network.target"
          "hermes-agent.service"
        ];

        environment = {
          HERMES_WEBUI_PORT = toString cfg.port;
          HERMES_WEBUI_HOST = cfg.host;
          HERMES_WEBUI_AGENT_DIR = config.services.hermes-agent.stateDir;
          HERMES_WEBUI_PYTHON = "${webuiPython}/bin/python";
          HERMES_HOME = hermesState;
          PYTHONDONTWRITEBYTECODE = "1";
        };

        serviceConfig = {
          Type = "simple";
          User = "t0psh31f";
          Group = "users";
          WorkingDirectory = cfg.workspaceDir;
          ExecStart = "${webuiPython}/bin/python ${cfg.workspaceDir}/server.py";
          EnvironmentFile = "${hermesState}/.env";
          Restart = "on-failure";
          RestartSec = "5s";
        };
      };

      # Phase 1A Security Lockdown: Tailnet-only firewall (bound to 127.0.0.1 by default)
      networking.firewall.interfaces.tailscale0.allowedTCPPorts = [ cfg.port ];
    };
}
