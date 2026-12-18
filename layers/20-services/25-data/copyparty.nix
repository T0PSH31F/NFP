# Tier: 20-services / 25-data
# Module: copyparty.nix
# Purpose: Copyparty HTTP + WebDAV file server exposing /Vegapunk_Records (/storage) over Tailnet.
{
  config,
  lib,
  pkgs,
  ...
}:
with lib;
let
  cfg = config.layers.layer-20.services.data.copyparty;
in
{
  options.layers.layer-20.services.data.copyparty = {
    enable = mkEnableOption "Copyparty HTTP + WebDAV file server";

    port = mkOption {
      type = types.port;
      default = 3923;
      description = "Port for Copyparty HTTP/WebDAV server";
    };

    rootDir = mkOption {
      type = types.str;
      default = "/Vegapunk_Records";
      description = "Root directory served by Copyparty";
    };
  };

  config = mkIf cfg.enable {
    nfp.services.copyparty = {
      enable = true;
      host = config.networking.hostName;
      bind = "127.0.0.1";
      inherit (cfg) port;
      tailnetName = "files";
      tls = "headscale";
      healthcheck = {
        enable = true;
        path = "/";
        expectedStatus = [
          200
          302
        ];
      };
      homepage = {
        enable = true;
        category = "luffy";
        order = 34;
        title = "Copyparty";
        subtitle = "Storage & WebDAV Hub";
        icon = "copyparty";
      };
    };

    systemd.tmpfiles.rules = [
      "d /var/lib/copyparty 0750 t0psh31f users -"
    ];

    systemd.services.copyparty = {
      description = "Copyparty HTTP/WebDAV file server";
      after = [ "network-online.target" ];
      wants = [ "network-online.target" ];
      wantedBy = [ "multi-user.target" ];
      serviceConfig = {
        User = "t0psh31f";
        Group = "users";
        WorkingDirectory = "/var/lib/copyparty";
        ExecStart = "${pkgs.copyparty}/bin/copyparty -i 127.0.0.1 -p ${toString cfg.port} -v ${cfg.rootDir}:storage:rw --hist /var/lib/copyparty --no-reload";
        Restart = "on-failure";
        RestartSec = "5s";
      };
    };
  };
}
