# Tier: 73-memory
# Module: gbrain.nix
# Purpose: Unified 4-Layer Memory Plane (Layer 1 Frozen Prefix, Layer 2 Context Hygiene,
#          Layer 3 GBrain MIT on host Postgres+pgvector + optional Zep/Graphiti Apache-2.0,
#          Layer 4 Write-Admission Firewall & Sleep-Time Consolidation).
# Option Path: layers.layer-73.memory.gbrain
# Enabling Host: luffy (sole AI control plane per Amendment 2)
# RAM Footprint: light (<250MB)
{
  config,
  lib,
  pkgs,
  ...
}:
let
  cfg = config.layers.layer-73.memory.gbrain;
  primaryUser = config.layers.meta.primaryUser or "t0psh31f";

  gbrainSrc = pkgs.runCommand "gbrain-mit-src" { } ''
    mkdir -p $out
    cp ${./memory_plane.py} $out/memory_plane.py
    cp ${./migrate_calibre_to_gbrain.py} $out/migrate_calibre_to_gbrain.py
  '';

  gbrainCli = pkgs.writeShellScriptBin "gbrain-ctl" ''
    export GBRAIN_DB_PATH="${cfg.dataDir}/gbrain.sqlite"
    export GBRAIN_VAULT_DIR="${cfg.vaultDir}"
    exec ${pkgs.python3}/bin/python3 ${gbrainSrc}/memory_plane.py "$@"
  '';

  calibreMigrator = pkgs.writeShellScriptBin "migrate-calibre-to-gbrain" ''
    export GBRAIN_DB_PATH="${cfg.dataDir}/gbrain.sqlite"
    exec ${pkgs.python3}/bin/python3 ${gbrainSrc}/migrate_calibre_to_gbrain.py "$@"
  '';
in
{
  options.layers.layer-73.memory.gbrain = {
    enable = lib.mkEnableOption "GBrain (MIT) Unified 4-Layer Memory Plane & Write-Admission Firewall";

    host = lib.mkOption {
      type = lib.types.str;
      default = "0.0.0.0";
      description = "Listen address for GBrain HTTP API (strictly protected by tailscale0 firewall; enables sanji -> luffy:8012 access)";
    };

    port = lib.mkOption {
      type = lib.types.port;
      default = 8012;
      description = "HTTP listen port for GBrain MIT memory server";
    };

    dataDir = lib.mkOption {
      type = lib.types.str;
      default = "/var/lib/gbrain";
      description = "Persistent state directory for GBrain SQLite/FTS5 index & immutable history";
    };

    vaultDir = lib.mkOption {
      type = lib.types.str;
      default = "/home/${primaryUser}/Notes/EverOS";
      description = "Git-audited Layer 1 core memory directory (MEMORY.md, USER.md)";
    };

    sleepConsolidationSchedule = lib.mkOption {
      type = lib.types.str;
      default = "03:30:00";
      description = "Overnight sleep-time consolidation & read-only contradiction verifier schedule";
    };

    zep = {
      enable = lib.mkEnableOption "Optional Zep / Graphiti (Apache-2.0) temporal entity graph companion";
    };
  };

  config = lib.mkMerge [
    {
      nfp.services.gbrain = {
        inherit (cfg) enable port;
        host = "luffy";
        bind = cfg.host;
        tailnetName = "gbrain";
        tls = "headscale";
        healthcheck = {
          enable = true;
          path = "/healthz";
          expectedStatus = [ 200 ];
        };
        homepage = {
          enable = true;
          category = "luffy";
          order = 34;
          title = "GBrain Memory";
          subtitle = "4-Layer Memory Plane & Write Firewall (MIT)";
          icon = "database";
          metric = {
            mode = "health-only";
          };
        };
      };
    }

    (lib.mkIf cfg.enable {
      users.users.gbrain = {
        isSystemUser = true;
        group = "gbrain";
        home = cfg.dataDir;
        extraGroups = [ "users" ];
      };
      users.groups.gbrain = { };

      clan.core.vars.generators.gbrain = {
        files."pg-password" = {
          secret = true;
          owner = "postgres";
          group = "postgres";
          mode = "0400";
        };
        files."api-token" = {
          secret = true;
          owner = "gbrain";
          group = "gbrain";
          mode = "0400";
        };
        script = ''
          ${pkgs.openssl}/bin/openssl rand -hex 24 | tr -d '\n' > "$out/pg-password"
          ${pkgs.openssl}/bin/openssl rand -hex 32 | tr -d '\n' > "$out/api-token"
        '';
      };

      clan.core.postgresql = {
        enable = true;
        databases.gbrain.create.enable = true;
      };

      systemd.services.gbrain-db-init = {
        description = "Provision PostgreSQL + pgvector role and database for GBrain MIT";
        wantedBy = [ "multi-user.target" ];
        after = [ "postgresql.service" ];
        requires = [ "postgresql.service" ];
        before = [ "gbrain.service" ];
        serviceConfig = {
          Type = "oneshot";
          RemainAfterExit = true;
          ExecStart = pkgs.writeShellScript "gbrain-db-init" ''
            set -euo pipefail
            until ${config.services.postgresql.package}/bin/pg_isready -q; do
              sleep 1
            done
            PG_PW="$(cat ${
              lib.escapeShellArg config.clan.core.vars.generators.gbrain.files."pg-password".path
            })"
            ${pkgs.util-linux}/bin/runuser -u postgres -- \
              ${config.services.postgresql.package}/bin/psql -v ON_ERROR_STOP=1 -v pg_pw="$PG_PW" -d gbrain <<'SQL'
            CREATE EXTENSION IF NOT EXISTS vector;
            SELECT format('CREATE ROLE gbrain LOGIN PASSWORD %L', :'pg_pw')
            WHERE NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'gbrain') \gexec
            SELECT format('ALTER ROLE gbrain WITH PASSWORD %L', :'pg_pw') \gexec
            GRANT ALL PRIVILEGES ON DATABASE gbrain TO gbrain;
            GRANT ALL ON SCHEMA public TO gbrain;
            ALTER SCHEMA public OWNER TO gbrain;
            SQL
          '';
        };
      };

      systemd.tmpfiles.rules = [
        "d ${cfg.dataDir} 0750 gbrain gbrain -"
      ];

      systemd.services.gbrain = {
        description = "GBrain (MIT) 4-Layer Memory Server & Write-Admission Firewall";
        after = [
          "network.target"
          "gbrain-db-init.service"
        ];
        wantedBy = [ "multi-user.target" ];
        environment = {
          GBRAIN_HOST = cfg.host;
          GBRAIN_PORT = toString cfg.port;
          GBRAIN_DB_PATH = "${cfg.dataDir}/gbrain.sqlite";
          GBRAIN_VAULT_DIR = cfg.vaultDir;
        };
        serviceConfig = {
          Type = "simple";
          User = "gbrain";
          Group = "gbrain";
          ExecStart = "${pkgs.python3}/bin/python3 ${./memory_plane.py} --serve";
          Restart = "always";
          RestartSec = 3;
          NoNewPrivileges = true;
          PrivateTmp = true;
          ProtectSystem = "strict";
          ReadWritePaths = [
            cfg.dataDir
            cfg.vaultDir
          ];
        };
      };

      systemd.services.gbrain-sleep-consolidation = {
        description = "Overnight Layer 4 Sleep-Time Consolidation & Git Memory Audit";
        after = [ "gbrain.service" ];
        path = [ pkgs.git ];
        environment = {
          GBRAIN_DB_PATH = "${cfg.dataDir}/gbrain.sqlite";
          GBRAIN_VAULT_DIR = cfg.vaultDir;
        };
        serviceConfig = {
          Type = "oneshot";
          User = "gbrain";
          Group = "gbrain";
          ExecStart = "${pkgs.python3}/bin/python3 ${./memory_plane.py} --consolidate";
        };
      };

      systemd.timers.gbrain-sleep-consolidation = {
        description = "Schedule Overnight Sleep-Time Consolidation";
        wantedBy = [ "timers.target" ];
        timerConfig = {
          OnCalendar = "*-*-* ${cfg.sleepConsolidationSchedule}";
          Persistent = true;
        };
      };

      systemd.services.gbrain-contradiction-verifier = {
        description = "Read-Only Contradiction & Supersession Ratio Verifier";
        after = [ "gbrain.service" ];
        environment = {
          GBRAIN_DB_PATH = "${cfg.dataDir}/gbrain.sqlite";
        };
        serviceConfig = {
          Type = "oneshot";
          User = "gbrain";
          Group = "gbrain";
          ExecStart = "${pkgs.python3}/bin/python3 ${./memory_plane.py} --verify-contradictions";
        };
      };

      systemd.timers.gbrain-contradiction-verifier = {
        description = "Schedule Daily Read-Only Memory Contradiction Audit";
        wantedBy = [ "timers.target" ];
        timerConfig = {
          OnCalendar = "*-*-* 04:00:00";
          Persistent = true;
        };
      };

      systemd.services.gbrain-calibre-sync = {
        description = "GBrain 2-Tier Calibre Catalog Delta Sync (metadata-only into calibre_catalog)";
        after = [ "gbrain.service" ];
        wantedBy = [ "multi-user.target" ];
        unitConfig = {
          ConditionPathExists = "/Vegapunk_Records/CalibreLibrary/metadata.db";
        };
        environment = {
          GBRAIN_DB_PATH = "${cfg.dataDir}/gbrain.sqlite";
          PYTHONPATH = "${gbrainSrc}";
        };
        serviceConfig = {
          Type = "oneshot";
          User = "gbrain";
          Group = "gbrain";
          ExecStart = "${pkgs.python3}/bin/python3 ${gbrainSrc}/migrate_calibre_to_gbrain.py --live-calibre";
        };
      };

      systemd.timers.gbrain-calibre-sync = {
        description = "Schedule Daily GBrain Calibre Catalog Metadata-Only Delta Sync";
        wantedBy = [ "timers.target" ];
        timerConfig = {
          OnCalendar = "*-*-* 03:30:00";
          Persistent = true;
        };
      };

      environment.systemPackages = [
        gbrainCli
        calibreMigrator
      ];

      networking.firewall.interfaces.tailscale0.allowedTCPPorts = [ cfg.port ];

      environment.persistence."/persist" =
        lib.mkIf (config.layers.layer-10.system.config.impermanence.enable or false)
          {
            directories = [
              {
                directory = cfg.dataDir;
                user = "gbrain";
                group = "gbrain";
                mode = "0750";
              }
            ];
          };
    })
  ];
}
