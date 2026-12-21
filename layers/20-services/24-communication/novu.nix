# Novu — Open-Source Notification Infrastructure
# Containerized via Podman (api + worker + web + mongo + redis)
{
  config,
  lib,
  pkgs,
  ...
}:
with lib;
let
  cfg = config.layers.layer-20.services.config.novu;
  tailnetDomain = config.layers.meta.tailnetDomain or "nfp.nix";
in
{
  options.layers.layer-20.services.config.novu = {
    enable = mkEnableOption "Novu notification infrastructure";

    port = mkOption {
      type = types.port;
      default = 4001;
      description = "Loopback HTTP port for Novu web dashboard";
    };

    apiPort = mkOption {
      type = types.port;
      default = 3009;
      description = "Loopback HTTP port for Novu API";
    };

    dataDir = mkOption {
      type = types.str;
      default = "/var/lib/novu";
      description = "Directory for Novu MongoDB, Redis, and runtime secrets";
    };
  };

  config = mkIf cfg.enable {
    nfp.services.novu = {
      enable = true;
      host = config.networking.hostName;
      bind = "127.0.0.1";
      inherit (cfg) port;
      tailnetName = "novu";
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
        category = "brook";
        order = 45;
        title = "Novu";
        subtitle = "Fleet Notification Infrastructure";
        icon = "novu";
        metric = {
          mode = "health-only";
        };
      };
    };

    nfp.services.novu-api = {
      enable = true;
      host = config.networking.hostName;
      bind = "127.0.0.1";
      port = cfg.apiPort;
      tailnetName = "novu-api";
      tls = "headscale";
      healthcheck = {
        enable = true;
        path = "/v1/health-check";
        expectedStatus = [ 200 ];
      };
      homepage.enable = false;
    };

    systemd.services.novu-init = {
      description = "Provision Novu network and runtime secrets";
      after = [ "network.target" ];
      wantedBy = [ "multi-user.target" ];
      path = [
        pkgs.coreutils
        pkgs.openssl
        pkgs.podman
      ];
      serviceConfig = {
        Type = "oneshot";
        RemainAfterExit = true;
      };
      script = ''
                install -d -m 0750 ${escapeShellArg cfg.dataDir}
                install -d -m 0755 ${escapeShellArg "${cfg.dataDir}/mongodb"} ${escapeShellArg "${cfg.dataDir}/redis"}
                ENV_FILE="${cfg.dataDir}/novu.env"
                if [ ! -s "$ENV_FILE" ]; then
                  MONGO_PW="$(openssl rand -hex 24)"
                  JWT_SEC="$(openssl rand -hex 32)"
                  ENC_KEY="$(openssl rand -hex 16)"
                  NOVU_SEC="$(openssl rand -hex 32)"
                  umask 077
                  cat > "$ENV_FILE" <<EOF
        MONGO_INITDB_ROOT_USERNAME=novu
        MONGO_INITDB_ROOT_PASSWORD=$MONGO_PW
        MONGO_URL=mongodb://novu:$MONGO_PW@novu-mongo:27017/novu-db?authSource=admin
        JWT_SECRET=$JWT_SEC
        STORE_ENCRYPTION_KEY=$ENC_KEY
        NOVU_SECRET_KEY=$NOVU_SEC
        EOF
                fi
                podman network exists novu || podman network create novu
      '';
    };

    virtualisation.oci-containers.containers = {
      novu-mongo = {
        image = "docker.io/library/mongo:8.0";
        autoStart = true;
        environmentFiles = [ "${cfg.dataDir}/novu.env" ];
        volumes = [ "${cfg.dataDir}/mongodb:/data/db" ];
        extraOptions = [ "--network=novu" ];
      };

      novu-redis = {
        image = "docker.io/library/redis:7-alpine";
        autoStart = true;
        cmd = [
          "redis-server"
          "--appendonly"
          "yes"
        ];
        volumes = [ "${cfg.dataDir}/redis:/data" ];
        extraOptions = [ "--network=novu" ];
      };

      novu-api = {
        image = "ghcr.io/novuhq/novu/api:latest";
        autoStart = true;
        dependsOn = [
          "novu-mongo"
          "novu-redis"
        ];
        ports = [ "127.0.0.1:${toString cfg.apiPort}:3000" ];
        environmentFiles = [ "${cfg.dataDir}/novu.env" ];
        environment = {
          NODE_ENV = "production";
          PORT = "3000";
          REDIS_HOST = "novu-redis";
          REDIS_PORT = "6379";
          API_ROOT_URL = "https://novu-api.${tailnetDomain}";
          FRONT_BASE_URL = "https://novu.${tailnetDomain}";
        };
        extraOptions = [ "--network=novu" ];
      };

      novu-worker = {
        image = "ghcr.io/novuhq/novu/worker:latest";
        autoStart = true;
        dependsOn = [
          "novu-mongo"
          "novu-redis"
        ];
        environmentFiles = [ "${cfg.dataDir}/novu.env" ];
        environment = {
          NODE_ENV = "production";
          REDIS_HOST = "novu-redis";
          REDIS_PORT = "6379";
          API_ROOT_URL = "https://novu-api.${tailnetDomain}";
          SUBSCRIBER_WIDGET_JWT_EXPIRATION_TIME = "15d";
        };
        extraOptions = [ "--network=novu" ];
      };

      novu-web = {
        image = "ghcr.io/novuhq/novu/web:latest";
        autoStart = true;
        dependsOn = [ "novu-api" ];
        ports = [ "127.0.0.1:${toString cfg.port}:4200" ];
        environment = {
          REACT_APP_API_URL = "https://novu-api.${tailnetDomain}";
        };
        extraOptions = [ "--network=novu" ];
      };
    };

    systemd.services.podman-novu-mongo = {
      after = [ "novu-init.service" ];
      requires = [ "novu-init.service" ];
      preStart = "${pkgs.podman}/bin/podman network exists novu || ${pkgs.podman}/bin/podman network create novu";
    };
    systemd.services.podman-novu-redis = {
      after = [ "novu-init.service" ];
      requires = [ "novu-init.service" ];
      preStart = "${pkgs.podman}/bin/podman network exists novu || ${pkgs.podman}/bin/podman network create novu";
    };
    systemd.services.podman-novu-api = {
      after = [
        "novu-init.service"
        "podman-novu-mongo.service"
        "podman-novu-redis.service"
      ];
      requires = [ "novu-init.service" ];
    };
    systemd.services.podman-novu-worker = {
      after = [
        "novu-init.service"
        "podman-novu-mongo.service"
        "podman-novu-redis.service"
      ];
      requires = [ "novu-init.service" ];
    };
    systemd.services.podman-novu-web = {
      after = [
        "novu-init.service"
        "podman-novu-api.service"
      ];
      requires = [ "novu-init.service" ];
    };

    environment.persistence."/persist" =
      mkIf (config.layers.layer-10.system.config.impermanence.enable or false)
        {
          directories = [ cfg.dataDir ];
        };
  };
}
