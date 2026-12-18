# MedusaJS — Open-Source Headless E-Commerce Backend & Admin
# Containerized Node 22 runtime backed by host PostgreSQL and dedicated Redis
{
  config,
  lib,
  pkgs,
  ...
}:
with lib;
let
  cfg = config.layers.layer-20.services.config.medusa;
  tailnetDomain = config.layers.meta.tailnetDomain or "nfp.nix";
in
{
  options.layers.layer-20.services.config.medusa = {
    enable = mkEnableOption "MedusaJS headless commerce backend and admin";

    port = mkOption {
      type = types.port;
      default = 9003;
      description = "Loopback HTTP port for MedusaJS server and admin UI";
    };

    redisPort = mkOption {
      type = types.port;
      default = 6382;
      description = "Loopback Redis port for MedusaJS event bus and cache";
    };

    dataDir = mkOption {
      type = types.str;
      default = "/var/lib/medusa";
      description = "Base directory for MedusaJS runtime env and bootstrapped project";
    };

    projectDir = mkOption {
      type = types.str;
      default = "/var/lib/medusa/app";
      description = "Path to MedusaJS project directory containing package.json";
    };
  };

  config = mkIf cfg.enable {
    nfp.services.medusa = {
      enable = true;
      host = config.networking.hostName;
      bind = "127.0.0.1";
      inherit (cfg) port;
      tailnetName = "medusa";
      tls = "headscale";
      healthcheck = {
        enable = true;
        path = "/health";
        expectedStatus = [
          200
          302
        ];
      };
      homepage = {
        enable = true;
        category = "usopp";
        order = 55;
        title = "Medusa";
        subtitle = "Headless E-Commerce Engine";
        icon = "medusa";
        metric = {
          mode = "health-only";
        };
      };
    };

    services.postgresql = {
      enable = true;
      ensureDatabases = [ "medusa" ];
      ensureUsers = [
        {
          name = "medusa";
          ensureDBOwnership = true;
        }
      ];
    };

    services.redis.servers.medusa = {
      enable = true;
      port = cfg.redisPort;
      bind = "127.0.0.1";
    };

    systemd.services.medusa-init = {
      description = "Provision MedusaJS PostgreSQL password and runtime secrets";
      after = [
        "postgresql.service"
        "redis-medusa.service"
      ];
      requires = [ "postgresql.service" ];
      wantedBy = [ "multi-user.target" ];
      path = [
        pkgs.coreutils
        pkgs.openssl
        pkgs.util-linux
        config.services.postgresql.package
      ];
      serviceConfig = {
        Type = "oneshot";
        RemainAfterExit = true;
      };
      script = ''
                install -d -m 0750 ${escapeShellArg cfg.dataDir}
                install -d -m 0755 ${escapeShellArg cfg.projectDir}
                ENV_FILE="${cfg.dataDir}/medusa.env"
                if [ ! -s "$ENV_FILE" ]; then
                  DB_PW="$(openssl rand -hex 24)"
                  JWT_SEC="$(openssl rand -hex 32)"
                  COOKIE_SEC="$(openssl rand -hex 32)"
                  umask 077
                  cat > "$ENV_FILE" <<EOF
        DATABASE_URL=postgres://medusa:$DB_PW@127.0.0.1:5432/medusa
        REDIS_URL=redis://127.0.0.1:${toString cfg.redisPort}
        JWT_SECRET=$JWT_SEC
        COOKIE_SECRET=$COOKIE_SEC
        PORT=${toString cfg.port}
        HOST=127.0.0.1
        STORE_CORS=https://medusa.${tailnetDomain},http://127.0.0.1:${toString cfg.port}
        ADMIN_CORS=https://medusa.${tailnetDomain},http://127.0.0.1:${toString cfg.port}
        AUTH_CORS=https://medusa.${tailnetDomain},http://127.0.0.1:${toString cfg.port}
        NODE_ENV=production
        EOF
                fi
                set -a
                . "$ENV_FILE"
                set +a
                DB_PASS_ONLY="''${DATABASE_URL#*://medusa:}"
                DB_PASS_ONLY="''${DB_PASS_ONLY%%@*}"
                runuser -u postgres -- psql -v ON_ERROR_STOP=1 -c "ALTER USER medusa WITH PASSWORD '$DB_PASS_ONLY';"
      '';
    };

    virtualisation.oci-containers.containers.medusa = {
      image = "docker.io/library/node:22-alpine";
      autoStart = true;
      workdir = "/app";
      environmentFiles = [ "${cfg.dataDir}/medusa.env" ];
      volumes = [ "${cfg.projectDir}:/app" ];
      extraOptions = [ "--network=host" ];
      cmd = [
        "sh"
        "-c"
        ''
          set -e
          if [ ! -f /app/package.json ]; then
            echo "[medusa] Bootstrapping MedusaJS v2 starter into /app..."
            apk add --no-cache git python3 make g++ >/dev/null 2>&1 || true
            cd /tmp
            printf 'n\n' | NODE_ENV=development npx --yes create-medusa-app@latest medusa-init --skip-db --no-browser
            cp -a /tmp/medusa-init/. /app/
            rm -rf /tmp/medusa-init
          fi
          APP_DIR="/app"
          if [ -d /app/apps/backend ]; then
            APP_DIR="/app/apps/backend"
          fi
          export PATH="/app/node_modules/.bin:$APP_DIR/node_modules/.bin:$PATH"
          if [ ! -x /app/node_modules/.bin/tsc ] && [ ! -f "$APP_DIR/.medusa/server/public/admin/index.html" ]; then
            cd /app
            NODE_ENV=development npm install --include=dev --no-audit --no-fund
          fi
          cd "$APP_DIR"
          if [ ! -f "$APP_DIR/.medusa/server/public/admin/index.html" ]; then
            npx medusa build
          fi
          if [ ! -e "$APP_DIR/public" ] && [ -d "$APP_DIR/.medusa/server/public" ]; then
            ln -sfn "$APP_DIR/.medusa/server/public" "$APP_DIR/public"
          fi
          npx medusa db:migrate
          exec npx medusa start -H 127.0.0.1 -p ${toString cfg.port}
        ''
      ];
    };

    systemd.services.podman-medusa = {
      after = [
        "medusa-init.service"
        "postgresql.service"
        "redis-medusa.service"
      ];
      requires = [ "medusa-init.service" ];
    };

    environment.persistence."/persist" =
      mkIf (config.layers.layer-10.system.config.impermanence.enable or false)
        {
          directories = [
            cfg.dataDir
            "/var/lib/redis-medusa"
          ];
        };
  };
}
