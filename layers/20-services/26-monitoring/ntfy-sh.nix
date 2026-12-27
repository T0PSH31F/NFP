# ntfy.sh — Send push notifications to your phone or desktop
# https://ntfy.sh
#
# Lightweight notification service. Can be used with Grafana, Prometheus,
# Hermes Agent, and other services for alerts.
{
  config,
  lib,
  pkgs,
  ...
}:
with lib;
let
  cfg = config.layers.layer-20.services.config.ntfy-sh;
in
{
  options.layers.layer-20.services.config.ntfy-sh = {
    enable = mkEnableOption "ntfy.sh — push notification service";

    port = mkOption {
      type = types.port;
      default = 8099;
      description = "Port for ntfy HTTP server";
    };

    baseUrl = mkOption {
      type = types.str;
      default = "https://ntfy.sh";
      description = "Base URL for ntfy (use self-hosted URL if applicable)";
    };

    dataDir = mkOption {
      type = types.str;
      default = "/var/lib/ntfy";
      description = "Data directory for ntfy";
    };
  };

  config = mkIf cfg.enable {
    nfp.services.ntfy = {
      enable = true;
      host = config.networking.hostName;
      bind = "127.0.0.1";
      inherit (cfg) port;
      tailnetName = "ntfy";
      tls = "headscale";
      healthcheck = {
        enable = true;
        path = "/v1/health";
        expectedStatus = [ 200 ];
      };
      homepage = {
        enable = true;
        category = "usopp";
        order = 30;
        title = "ntfy";
        subtitle = "Tactical Alert Relay";
        icon = "ntfy";
        metric = {
          mode = "health-only";
        };
      };
    };

    # Phase 1A Security Lockdown: generate publisher token via clan.core.vars
    clan.core.vars.generators.ntfy-sh = {
      files."publisher-token" = {
        secret = true;
        owner = "root";
        group = "users";
        mode = "0440";
      };
      script = ''
        printf 'tk_%s' "$(${pkgs.openssl}/bin/openssl rand -hex 24)" > "$out/publisher-token"
      '';
    };

    # ntfy systemd service
    systemd.services.ntfy-sh = {
      description = "ntfy.sh push notification service";
      after = [ "network.target" ];
      wantedBy = [ "multi-user.target" ];

      serviceConfig = {
        ExecStart = "${pkgs.ntfy-sh}/bin/ntfy serve --config ${pkgs.writeText "ntfy.yml" ''
          base-url: ${cfg.baseUrl}
          listen-http: "127.0.0.1:${toString cfg.port}"
          cache-file: "${cfg.dataDir}/cache.db"
          cache-duration: "24h"
          auth-file: "${cfg.dataDir}/user.db"
          auth-default-access: "deny-all"
          enable-login: true
          behind-proxy: true
        ''}";
        Restart = "always";
        RestartSec = 5;
        StateDirectory = "ntfy";
      };
    };

    # Data directory
    systemd.tmpfiles.rules = [
      "d ${cfg.dataDir} 0750 root root -"
    ];

    # Phase 1A Security Lockdown: Tailnet-only firewall (bound to 127.0.0.1, proxied via Caddy)
    networking.firewall.interfaces.tailscale0.allowedTCPPorts = [ cfg.port ];
  };
}
