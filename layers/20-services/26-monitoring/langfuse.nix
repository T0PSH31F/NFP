# Tier: 26-monitoring (relocated from 73-memory per Amendment 8)
# Module: langfuse.nix
# Purpose: Self-hosted Langfuse MIT Core LLM observability & OTel trace platform
#          strictly excluding /ee commercial modules, with full | lightweight profile toggle.
# Option Path: services.infrastructure.langfuse
# Enabling Host: luffy (sole AI control plane)
# RAM Footprint: heavy in full profile (~4-6GB), minimal in lightweight profile
{
  config,
  lib,
  pkgs,
  ...
}:
{
  options.services.infrastructure.langfuse = {
    enable = lib.mkEnableOption "Langfuse MIT Core Observability Platform via OCI Containers";

    profile = lib.mkOption {
      type = lib.types.enum [
        "full"
        "lightweight"
      ];
      default = "full";
      description = "Observability profile: 'full' runs Langfuse MIT Core + ClickHouse + Valkey + MinIO; 'lightweight' relies on OTel Collector + VictoriaMetrics/Loki only.";
    };

    port = lib.mkOption {
      type = lib.types.port;
      default = 3005;
      description = "Port for Langfuse web UI and OTLP HTTP ingestion";
    };

    dataDir = lib.mkOption {
      type = lib.types.str;
      default = "/storage/Services/langfuse";
      description = "Persistent storage directory on /storage BTRFS pool for ClickHouse, MinIO, and Valkey";
    };

    databaseUrl = lib.mkOption {
      type = lib.types.nullOr lib.types.str;
      default = null;
      description = "Optional PostgreSQL DB connection string override (defaults to DATABASE_URL from langfuse.env)";
    };

    allowSignUp = lib.mkOption {
      type = lib.types.bool;
      default = false;
      description = "Allow self-service user sign-up in Langfuse UI (disabled by default for security)";
    };
  };

  config =
    let
      cfg = config.services.infrastructure.langfuse;
      runFull = cfg.enable && cfg.profile == "full";
      envFile = config.clan.core.vars.generators.langfuse-v4.files."langfuse.env".path;
      pgPasswordFile = config.clan.core.vars.generators.langfuse-v4.files."pg_password".path;
      tailnetDomain = config.layers.meta.tailnetDomain or "nfp.nix";
      s3Env = {
        LANGFUSE_S3_EVENT_UPLOAD_BUCKET = "langfuse";
        LANGFUSE_S3_EVENT_UPLOAD_REGION = "auto";
        LANGFUSE_S3_EVENT_UPLOAD_ENDPOINT = "http://langfuse-minio:9000";
        LANGFUSE_S3_EVENT_UPLOAD_FORCE_PATH_STYLE = "true";
        LANGFUSE_S3_MEDIA_UPLOAD_BUCKET = "langfuse";
        LANGFUSE_S3_MEDIA_UPLOAD_REGION = "auto";
        LANGFUSE_S3_MEDIA_UPLOAD_ENDPOINT = "http://langfuse-minio:9000";
        LANGFUSE_S3_MEDIA_UPLOAD_FORCE_PATH_STYLE = "true";
        LANGFUSE_S3_BATCH_EXPORT_ENABLED = "true";
        LANGFUSE_S3_BATCH_EXPORT_BUCKET = "langfuse";
        LANGFUSE_S3_BATCH_EXPORT_REGION = "auto";
        LANGFUSE_S3_BATCH_EXPORT_ENDPOINT = "http://langfuse-minio:9000";
        LANGFUSE_S3_BATCH_EXPORT_FORCE_PATH_STYLE = "true";
      };
      # Amendment 8: Strictly MIT Core only — zero EE license key, zero /ee commercial features,
      # telemetry disabled.
      commonLangfuseEnv =
        s3Env
        // {
          TZ = "UTC";
          NODE_ENV = "production";
          CLICKHOUSE_CLUSTER_ENABLED = "false";
          TELEMETRY_ENABLED = "false";
          LANGFUSE_ENABLE_EXPERIMENTAL_FEATURES = "false";
        }
        // lib.optionalAttrs (cfg.databaseUrl != null) {
          DATABASE_URL = cfg.databaseUrl;
        };
    in
    lib.mkMerge [
      {
        nfp.services.langfuse = {
          enable = runFull;
          host = "luffy";
          bind = "0.0.0.0";
          inherit (cfg) port;
          tailnetName = "langfuse";
          tls = "headscale";
          healthcheck = {
            enable = true;
            path = "/api/public/health";
            expectedStatus = [ 200 ];
          };
          homepage = {
            enable = true;
            category = "luffy";
            order = 35;
            title = "Langfuse";
            subtitle = "LLM Observability & OTel Traces (MIT Core)";
            icon = "langfuse";
            metric = {
              mode = "native-api";
              adapter = "langfuse";
              fields = [
                "traces"
                "tokens"
              ];
            };
          };
        };
      }
      (lib.mkIf runFull {
        assertions = [
          {
            assertion = !(commonLangfuseEnv ? LANGFUSE_EE_LICENSE_KEY);
            message = "Amendment 8 violation: LANGFUSE_EE_LICENSE_KEY must NEVER be set (Langfuse MIT Core only)";
          }
        ];

        clan.core.vars.generators.langfuse-v4 = {
          files."langfuse.env" = {
            secret = true;
          };
          files."pg_password" = {
            secret = true;
          };
          script = ''
            NEXTAUTH=$(${pkgs.openssl}/bin/openssl rand -base64 32)
            SALT=$(${pkgs.openssl}/bin/openssl rand -hex 16)
            ENC_KEY=$(${pkgs.openssl}/bin/openssl rand -hex 32)
            CH_PW=$(${pkgs.openssl}/bin/openssl rand -hex 24)
            MINIO_PW=$(${pkgs.openssl}/bin/openssl rand -hex 24)
            REDIS_PW=$(${pkgs.openssl}/bin/openssl rand -hex 24)
            PG_PW=$(${pkgs.openssl}/bin/openssl rand -hex 24)
            printf '%s' "$PG_PW" > "$out/pg_password"
            cat > "$out/langfuse.env" <<EOF
            NEXTAUTH_SECRET=$NEXTAUTH
            SALT=$SALT
            ENCRYPTION_KEY=$ENC_KEY
            DATABASE_URL=postgresql://langfuse:$PG_PW@host.containers.internal:5432/langfuse
            CLICKHOUSE_USER=clickhouse
            CLICKHOUSE_PASSWORD=$CH_PW
            CLICKHOUSE_URL=http://langfuse-clickhouse:8123
            CLICKHOUSE_MIGRATION_URL=clickhouse://langfuse-clickhouse:9000
            MINIO_ROOT_USER=minio
            MINIO_ROOT_PASSWORD=$MINIO_PW
            LANGFUSE_S3_EVENT_UPLOAD_ACCESS_KEY_ID=minio
            LANGFUSE_S3_EVENT_UPLOAD_SECRET_ACCESS_KEY=$MINIO_PW
            LANGFUSE_S3_MEDIA_UPLOAD_ACCESS_KEY_ID=minio
            LANGFUSE_S3_MEDIA_UPLOAD_SECRET_ACCESS_KEY=$MINIO_PW
            LANGFUSE_S3_BATCH_EXPORT_ACCESS_KEY_ID=minio
            LANGFUSE_S3_BATCH_EXPORT_SECRET_ACCESS_KEY=$MINIO_PW
            REDIS_AUTH=$REDIS_PW
            REDIS_CONNECTION_STRING=redis://default:$REDIS_PW@langfuse-redis:6379
            EOF
          '';
        };

        clan.core.postgresql = {
          enable = true;
          databases.langfuse.create.enable = true;
        };

        systemd.services.langfuse-init = {
          description = "Ensure Postgres permissions, /storage dirs, and podman network for Langfuse MIT Core";
          wantedBy = [ "multi-user.target" ];
          before = [
            "podman-langfuse-clickhouse.service"
            "podman-langfuse-redis.service"
            "podman-langfuse-minio.service"
            "podman-langfuse-worker.service"
            "podman-langfuse.service"
          ];
          after = [ "postgresql.service" ];
          requires = [ "postgresql.service" ];
          unitConfig.RequiresMountsFor = [ "/storage" ];
          path = [ pkgs.podman ];
          serviceConfig = {
            Type = "oneshot";
            RemainAfterExit = true;
            ExecStart = pkgs.writeShellScript "init-langfuse-mit" ''
              set -euo pipefail
              install -d -m 0750 ${lib.escapeShellArg cfg.dataDir}
              install -d -m 0755 \
                ${lib.escapeShellArg "${cfg.dataDir}/clickhouse/data"} \
                ${lib.escapeShellArg "${cfg.dataDir}/clickhouse/logs"} \
                ${lib.escapeShellArg "${cfg.dataDir}/minio/langfuse"} \
                ${lib.escapeShellArg "${cfg.dataDir}/redis"}
              until ${config.services.postgresql.package}/bin/pg_isready -q; do
                sleep 1
              done
              PG_PW="$(cat ${lib.escapeShellArg pgPasswordFile})"
              ${pkgs.util-linux}/bin/runuser -u postgres -- \
                ${config.services.postgresql.package}/bin/psql -v ON_ERROR_STOP=1 -v pg_pw="$PG_PW" -d langfuse <<'SQL'
              SELECT format('CREATE ROLE langfuse LOGIN PASSWORD %L', :'pg_pw')
              WHERE NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'langfuse') \gexec
              SELECT format('ALTER ROLE langfuse WITH PASSWORD %L', :'pg_pw') \gexec
              GRANT ALL PRIVILEGES ON DATABASE langfuse TO langfuse;
              GRANT ALL ON SCHEMA public TO langfuse;
              ALTER SCHEMA public OWNER TO langfuse;
              SQL
              podman network exists langfuse || podman network create --subnet 10.90.0.0/24 --interface-name podman-langfuse langfuse
            '';
          };
        };

        systemd.tmpfiles.rules = [
          "d ${cfg.dataDir} 0750 root root -"
          "d ${cfg.dataDir}/clickhouse 0755 root root -"
          "h ${cfg.dataDir}/clickhouse/data - - - - +C"
          "h ${cfg.dataDir}/redis - - - - +C"
        ];

        networking.firewall.interfaces."podman-langfuse".allowedTCPPorts = [ 5432 ];

        virtualisation.oci-containers.containers = {
          langfuse-clickhouse = {
            image = "docker.io/clickhouse/clickhouse-server:25.12-alpine@sha256:7d93fb39bb2bfc8509bd621241db974e41041ac0ae626a5b06e172431fc709f7";
            autoStart = true;
            ports = [ "127.0.0.1:8124:8123" ];
            environmentFiles = [ envFile ];
            environment = {
              TZ = "UTC";
              CLICKHOUSE_DB = "default";
            };
            volumes = [
              "${cfg.dataDir}/clickhouse/data:/var/lib/clickhouse"
              "${cfg.dataDir}/clickhouse/logs:/var/log/clickhouse-server"
            ];
            extraOptions = [
              "--network=langfuse"
              "--memory=4g"
              "--health-cmd=wget --no-verbose --tries=1 --spider http://127.0.0.1:8123/ping || exit 1"
              "--health-interval=10s"
              "--health-timeout=5s"
              "--health-retries=5"
            ];
          };

          langfuse-redis = {
            image = "docker.io/valkey/valkey:8-alpine@sha256:bed06242130285d540e3ab29a3a4128b72a05aeef0753d89320d5c1bd9a3998f";
            autoStart = true;
            cmd = [
              "sh"
              "-c"
              "exec valkey-server --appendonly yes --requirepass \"$REDIS_AUTH\""
            ];
            environmentFiles = [ envFile ];
            volumes = [
              "${cfg.dataDir}/redis:/data"
            ];
            extraOptions = [
              "--network=langfuse"
              "--memory=512m"
              "--health-cmd=valkey-cli -a \"$REDIS_AUTH\" ping | grep -q PONG"
              "--health-interval=10s"
              "--health-timeout=5s"
              "--health-retries=5"
            ];
          };

          langfuse-minio = {
            image = "cgr.dev/chainguard/minio@sha256:a9e0dbb756a51d4fdbf529f1b8918ef497578517cb964d9a1c57ab7978dacd4a";
            autoStart = true;
            cmd = [
              "server"
              "/data"
              "--console-address"
              ":9001"
            ];
            environmentFiles = [ envFile ];
            volumes = [
              "${cfg.dataDir}/minio:/data"
            ];
            extraOptions = [
              "--network=langfuse"
              "--user=0:0"
              "--memory=512m"
            ];
          };

          langfuse-worker = {
            image = "ghcr.io/langfuse/langfuse-worker:4@sha256:870d9eda1a14f7667a13c2078a966a5968e932ac156f23651737d488a7729a85";
            autoStart = true;
            dependsOn = [
              "langfuse-clickhouse"
              "langfuse-redis"
              "langfuse-minio"
            ];
            environmentFiles = [ envFile ];
            environment = commonLangfuseEnv // {
              PORT = "3030";
              HOSTNAME = "0.0.0.0";
            };
            extraOptions = [
              "--network=langfuse"
              "--memory=2g"
              "--add-host=host.containers.internal:host-gateway"
            ];
          };

          langfuse = {
            image = "ghcr.io/langfuse/langfuse:4@sha256:4992628a2ba61e49224819c66a7de2aac7a0c7255ee51e1023ee492480ca0a47";
            autoStart = true;
            dependsOn = [
              "langfuse-clickhouse"
              "langfuse-redis"
              "langfuse-minio"
            ];
            ports = [ "${toString cfg.port}:3000" ];
            environmentFiles = [ envFile ];
            environment = commonLangfuseEnv // {
              PORT = "3000";
              HOSTNAME = "0.0.0.0";
              NEXTAUTH_URL = "http://${config.networking.hostName}.${tailnetDomain}:${toString cfg.port}";
              NEXT_PUBLIC_SIGN_UP_DISABLED = lib.boolToString (!cfg.allowSignUp);
            };
            extraOptions = [
              "--network=langfuse"
              "--memory=2g"
              "--add-host=host.containers.internal:host-gateway"
            ];
          };
        };

        networking.firewall.interfaces."tailscale0".allowedTCPPorts = [ cfg.port ];
      })
    ];
}
