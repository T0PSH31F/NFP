# Immich — Self-hosted Photo & Video Management
# Native NixOS service backed by PostgreSQL (pgvector + vectorchord), Redis, and /storage media library
{
  config,
  lib,
  pkgs,
  ...
}:
with lib;
let
  cfg = config.layers.layer-20.services.config.immich;
  storesOnStoragePool = hasPrefix "/storage" cfg.mediaLocation;
in
{
  options.layers.layer-20.services.config.immich = {
    enable = mkEnableOption "Immich photo and video management server";

    port = mkOption {
      type = types.port;
      default = 2283;
      description = "Port on which Immich listens";
    };

    mediaLocation = mkOption {
      type = types.str;
      default = "/storage/Pictures/Immich";
      description = "Directory where Immich stores uploaded photos and videos";
    };
  };

  config = mkIf cfg.enable {
    nfp.services.immich = {
      enable = true;
      host = config.networking.hostName;
      bind = "127.0.0.1";
      inherit (cfg) port;
      tailnetName = "immich";
      tls = "headscale";
      healthcheck = {
        enable = true;
        path = "/api/server/ping";
        expectedStatus = [ 200 ];
      };
      homepage = {
        enable = true;
        category = "luffy";
        order = 25;
        title = "Immich";
        subtitle = "Sanctuary Photo & Video Vault";
        icon = "immich";
        metric = {
          mode = "health-only";
        };
      };
    };

    services.immich = {
      enable = true;
      host = "127.0.0.1";
      inherit (cfg) port mediaLocation;
      accelerationDevices = null;
      openFirewall = false;
      database = {
        enable = true;
        createDB = true;
        host = "/run/postgresql";
      };
      redis.enable = true;
    };

    systemd.services.immich-server = {
      unitConfig.RequiresMountsFor = mkIf storesOnStoragePool [ cfg.mediaLocation ];
      after = mkIf storesOnStoragePool [ "storage.mount" ];
      preStart = ''
        for sub in backups encoded-video library profile thumbs upload; do
          ${pkgs.coreutils}/bin/install -d -m 0750 ${escapeShellArg cfg.mediaLocation}/"$sub"
          [ -e ${escapeShellArg cfg.mediaLocation}/"$sub"/.immich ] || ${pkgs.coreutils}/bin/touch ${escapeShellArg cfg.mediaLocation}/"$sub"/.immich
        done
      '';
    };

    systemd.services.immich-machine-learning = mkIf storesOnStoragePool {
      unitConfig.RequiresMountsFor = [ cfg.mediaLocation ];
      after = [ "storage.mount" ];
    };

    systemd.tmpfiles.rules = [
      "d ${cfg.mediaLocation} 0750 immich immich -"
      "d /var/lib/immich 0750 immich immich -"
      "d /var/cache/immich 0750 immich immich -"
    ];

    environment.persistence."/persist" =
      mkIf (config.layers.layer-10.system.config.impermanence.enable or false)
        {
          directories = [
            "/var/lib/immich"
            "/var/lib/redis-immich"
          ];
        };
  };
}
