# Mealie — Self-hosted Recipe Manager & Meal Planner
# Native NixOS service backed by local PostgreSQL and Caddy reverse proxy
{
  config,
  lib,
  ...
}:
with lib;
let
  cfg = config.layers.layer-20.services.config.mealie;
  tailnetDomain = config.layers.meta.tailnetDomain or "nfp.nix";
in
{
  options.layers.layer-20.services.config.mealie = {
    enable = mkEnableOption "Mealie recipe manager and meal planner";

    port = mkOption {
      type = types.port;
      default = 9001;
      description = "Port on which Mealie listens (avoids Authentik on 9000)";
    };
  };

  config = mkIf cfg.enable {
    nfp.services.mealie = {
      enable = true;
      host = config.networking.hostName;
      bind = "127.0.0.1";
      inherit (cfg) port;
      tailnetName = "mealie";
      tls = "headscale";
      healthcheck = {
        enable = true;
        path = "/api/app/about";
        expectedStatus = [ 200 ];
      };
      homepage = {
        enable = true;
        category = "sanji";
        order = 40;
        title = "Mealie";
        subtitle = "Galley Recipe Archive & Planner";
        icon = "mealie";
        metric = {
          mode = "health-only";
        };
      };
    };

    services.mealie = {
      enable = true;
      listenAddress = "127.0.0.1";
      inherit (cfg) port;
      database.createLocally = true;
      settings = {
        ALLOW_SIGNUP = "true";
        BASE_URL = "https://mealie.${tailnetDomain}";
      };
    };

    # Use a static system user instead of DynamicUser so /var/lib/mealie
    # binds cleanly under impermanence without a /var/lib/private symlink conflict.
    users.users.mealie = {
      isSystemUser = true;
      group = "mealie";
      home = "/var/lib/mealie";
      description = "Mealie recipe manager daemon";
    };
    users.groups.mealie = { };

    systemd.services.mealie.serviceConfig.DynamicUser = mkForce false;

    systemd.tmpfiles.rules = [
      "d /var/lib/mealie 0750 mealie mealie -"
    ];

    environment.persistence."/persist" =
      mkIf (config.layers.layer-10.system.config.impermanence.enable or false)
        {
          directories = [ "/var/lib/mealie" ];
        };
  };
}
