# Penpot — Open-Source Design & Prototyping Platform
# Containerized via Podman (frontend + backend + exporter + redis) backed by host PostgreSQL
{
  config,
  lib,
  pkgs,
  ...
}:
with lib;
let
  cfg = config.layers.layer-20.services.config.penpot;
  tailnetDomain = config.layers.meta.tailnetDomain or "nfp.nix";
  penpotFlags = "enable-registration enable-login-with-password disable-email-verification disable-secure-session-cookies disable-admin-console";
in
{
  options.layers.layer-20.services.config.penpot = {
    enable = mkEnableOption "Penpot design and prototyping suite";

    port = mkOption {
      type = types.port;
      default = 9002;
      description = "Loopback HTTP port for Penpot frontend";
    };

    dataDir = mkOption {
      type = types.str;
      default = "/var/lib/penpot";
      description = "Directory for Penpot assets, Redis data, and runtime secrets";
    };
  };

  config = mkIf cfg.enable {
    nfp.services.penpot = {
      enable = true;
      host = config.networking.hostName;
      bind = "127.0.0.1";
      inherit (cfg) port;
      tailnetName = "penpot";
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
        category = "usopp";
        order = 30;
        title = "Penpot";
        subtitle = "Shipwright Design & Prototyping";
        icon = "penpot";
        metric = {
          mode = "health-only";
        };
      };
    };

    services.postgresql = {
      enable = true;
      ensureDatabases = [ "penpot" ];
      ensureUsers = [
        {
          name = "penpot";
          ensureDBOwnership = true;
        }
      ];
    };

    systemd.services.penpot-init = {
      description = "Provision Penpot network, PostgreSQL password, and runtime secrets";
      after = [ "postgresql.service" ];
      requires = [ "postgresql.service" ];
      wantedBy = [ "multi-user.target" ];
      path = [
        pkgs.coreutils
        pkgs.openssl
        pkgs.podman
        pkgs.util-linux
        config.services.postgresql.package
      ];
      serviceConfig = {
        Type = "oneshot";
        RemainAfterExit = true;
      };
      script = ''
                install -d -m 0750 ${escapeShellArg cfg.dataDir}
                install -d -m 0755 ${escapeShellArg "${cfg.dataDir}/assets"} ${escapeShellArg "${cfg.dataDir}/redis"}
                ENV_FILE="${cfg.dataDir}/penpot.env"
                if [ ! -s "$ENV_FILE" ]; then
                  DB_PW="$(openssl rand -hex 24)"
                  SECRET_KEY="$(openssl rand -hex 32)"
                  umask 077
                  cat > "$ENV_FILE" <<EOF
        PENPOT_DATABASE_PASSWORD=$DB_PW
        PENPOT_SECRET_KEY=$SECRET_KEY
        EOF
                fi
                set -a
                . "$ENV_FILE"
                set +a
                runuser -u postgres -- psql -v ON_ERROR_STOP=1 -c "ALTER USER penpot WITH PASSWORD '$PENPOT_DATABASE_PASSWORD';"
                podman network exists penpot || podman network create --interface-name podman-penpot penpot
      '';
    };

    networking.firewall.interfaces."podman-penpot".allowedTCPPorts = [ 5432 ];

    virtualisation.oci-containers.containers = {
      penpot-redis = {
        image = "docker.io/library/redis:7-alpine";
        autoStart = true;
        volumes = [ "${cfg.dataDir}/redis:/data" ];
        extraOptions = [ "--network=penpot" ];
      };

      penpot-backend = {
        image = "docker.io/penpotapp/backend:latest";
        autoStart = true;
        dependsOn = [ "penpot-redis" ];
        environmentFiles = [ "${cfg.dataDir}/penpot.env" ];
        environment = {
          PENPOT_FLAGS = penpotFlags;
          PENPOT_PUBLIC_URI = "https://penpot.${tailnetDomain}";
          PENPOT_DATABASE_URI = "postgresql://host.containers.internal:5432/penpot";
          PENPOT_DATABASE_USERNAME = "penpot";
          PENPOT_REDIS_URI = "redis://penpot-redis:6379/0";
          PENPOT_ASSETS_STORAGE_BACKEND = "assets-fs";
          PENPOT_STORAGE_ASSETS_FS_DIRECTORY = "/opt/data/assets";
          PENPOT_TELEMETRY_ENABLED = "false";
        };
        volumes = [ "${cfg.dataDir}/assets:/opt/data/assets" ];
        extraOptions = [
          "--network=penpot"
          "--add-host=host.containers.internal:host-gateway"
        ];
      };

      penpot-exporter = {
        image = "docker.io/penpotapp/exporter:latest";
        autoStart = true;
        dependsOn = [ "penpot-redis" ];
        environmentFiles = [ "${cfg.dataDir}/penpot.env" ];
        environment = {
          PENPOT_PUBLIC_URI = "http://penpot-frontend:8080";
          PENPOT_REDIS_URI = "redis://penpot-redis:6379/0";
        };
        extraOptions = [ "--network=penpot" ];
      };

      penpot-frontend = {
        image = "docker.io/penpotapp/frontend:latest";
        autoStart = true;
        dependsOn = [
          "penpot-backend"
          "penpot-exporter"
        ];
        ports = [ "127.0.0.1:${toString cfg.port}:8080" ];
        environment = {
          PENPOT_FLAGS = penpotFlags;
          PENPOT_BACKEND_URI = "http://penpot-backend:6060";
          PENPOT_EXPORTER_URI = "http://penpot-exporter:6061";
        };
        volumes = [ "${cfg.dataDir}/assets:/opt/data/assets" ];
        extraOptions = [ "--network=penpot" ];
      };
    };

    systemd.services.podman-penpot-redis = {
      after = [ "penpot-init.service" ];
      requires = [ "penpot-init.service" ];
      preStart = "${pkgs.podman}/bin/podman network exists penpot || ${pkgs.podman}/bin/podman network create --interface-name podman-penpot penpot";
    };
    systemd.services.podman-penpot-backend = {
      after = [
        "penpot-init.service"
        "podman-penpot-redis.service"
      ];
      requires = [ "penpot-init.service" ];
    };
    systemd.services.podman-penpot-exporter = {
      after = [
        "penpot-init.service"
        "podman-penpot-redis.service"
      ];
      requires = [ "penpot-init.service" ];
    };
    systemd.services.podman-penpot-frontend = {
      after = [
        "penpot-init.service"
        "podman-penpot-backend.service"
      ];
      requires = [ "penpot-init.service" ];
    };

    environment.persistence."/persist" =
      mkIf (config.layers.layer-10.system.config.impermanence.enable or false)
        {
          directories = [ cfg.dataDir ];
        };
  };
}
