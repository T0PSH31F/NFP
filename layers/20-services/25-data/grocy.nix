# Grocy — Self-hosted ERP, Pantry & Household Manager
# Native NixOS service via PHP-FPM + Nginx loopback virtualHost proxied by Caddy
{
  config,
  lib,
  pkgs,
  ...
}:
with lib;
let
  cfg = config.layers.layer-20.services.config.grocy;
in
{
  options.layers.layer-20.services.config.grocy = {
    enable = mkEnableOption "Grocy household inventory and ERP";

    port = mkOption {
      type = types.port;
      default = 8074;
      description = "Loopback HTTP port for Grocy Nginx vhost";
    };

    dataDir = mkOption {
      type = types.str;
      default = "/var/lib/grocy";
      description = "Directory for Grocy database and uploaded files";
    };

    currency = mkOption {
      type = types.str;
      default = "USD";
      description = "ISO 4217 currency code";
    };

    culture = mkOption {
      type = types.str;
      default = "en";
      description = "Grocy UI localization culture";
    };
  };

  config = mkIf cfg.enable {
    nfp.services.grocy = {
      enable = true;
      host = config.networking.hostName;
      bind = "127.0.0.1";
      inherit (cfg) port;
      tailnetName = "grocy";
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
        category = "sanji";
        order = 35;
        title = "Grocy";
        subtitle = "Galley Pantry & Household ERP";
        icon = "grocy";
        metric = {
          mode = "health-only";
        };
      };
    };

    services.grocy = {
      enable = true;
      hostName = "grocy.local";
      nginx.enableSSL = false;
      inherit (cfg) dataDir;
      settings = {
        inherit (cfg) currency culture;
      };
    };

    # When nginx is force-disabled (e.g. Caddy-only luffy), the nginx user does
    # not exist and phpfpm-grocy exits 78 ("cannot get uid for user 'nginx'").
    services.phpfpm.pools.grocy.settings."listen.owner" = mkIf (!config.services.nginx.enable) (
      mkForce (if config.services.caddy.enable then config.services.caddy.user else "grocy")
    );

    services.nginx.virtualHosts."grocy.local".listen = mkForce [
      {
        addr = "127.0.0.1";
        inherit (cfg) port;
      }
    ];

    # Caddy-only hosts (e.g. luffy) do not run nginx, so serve php-fpm directly on loopback for healthchecks & tailnet proxy
    services.caddy.virtualHosts."http://127.0.0.1:${toString cfg.port}" =
      mkIf (config.services.caddy.enable && !config.services.nginx.enable)
        {
          extraConfig = ''
            root * ${pkgs.grocy}/public
            php_fastcgi unix/${config.services.phpfpm.pools.grocy.socket}
            file_server
          '';
        };

    environment.persistence."/persist" =
      mkIf (config.layers.layer-10.system.config.impermanence.enable or false)
        {
          directories = [ cfg.dataDir ];
        };
  };
}
