# Tier: 71-harness
# Module: pi-durable-ts.nix
# Purpose: Pure Nix @earendil-works/pi-durable (MIT TypeScript) 24/7 durable execution kernel.
#          Replaces the legacy Python pi-durable-daemon.py and hermes-ratchet.service.
#          Wired exclusively to Phase 1 inline circuit-breaker /v1 endpoint (:4005),
#          GBrain MIT (:8012), and fixed OTel Collector (:4318).
# Option Path: layers.layer-71.harness.pi-durable-ts
{
  config,
  lib,
  pkgs,
  ...
}:
let
  cfg = config.layers.layer-71.harness.pi-durable-ts;
  primaryUser = config.layers.meta.primaryUser or "t0psh31f";
  routerEndpoints = config.layers.layer-78.llm-routers.endpoints;
  gatewayUrl = routerEndpoints.llmGateway;
  gbrainUrl =
    if config.layers.layer-73.memory.gbrain.enable or false then
      "http://127.0.0.1:${toString (config.layers.layer-73.memory.gbrain.port or 8012)}"
    else
      "http://${config.layers.meta.fleetAddresses.luffy or "luffy.nfp.nix"}:8012";
  commandCenterUrl = "http://${
    if config.networking.hostName == "luffy" then
      "127.0.0.1"
    else
      (config.layers.meta.fleetAddresses.luffy or "luffy.nfp.nix")
  }:3102";
  otelEndpoint = "http://127.0.0.1:4318";

  piDurablePkg = pkgs.callPackage ../../80-lib/83-packages/pi-durable/default.nix {
    nodejs_22 = pkgs.nodejs_22 or pkgs.nodejs;
  };
  sqliteBackupScript = pkgs.writeShellScript "pi-durable-sqlite-backup" ''
    set -euo pipefail
    DB="${cfg.dataDir}/pi-durable.sqlite"
    BACKUP_DIR="${cfg.dataDir}/backups"
    mkdir -p "$BACKUP_DIR"
    if [ -f "$DB" ]; then
      STAMP="$(date -u +%Y%m%dT%H%M%SZ)"
      ${pkgs.sqlite}/bin/sqlite3 "$DB" ".backup '$BACKUP_DIR/pi-durable-$STAMP.sqlite'"
      # Keep newest 14 pre-start backups
      ls -1t "$BACKUP_DIR"/pi-durable-*.sqlite 2>/dev/null | tail -n +15 | xargs -r rm -f
    fi
  '';
in
{
  options.layers.layer-71.harness.pi-durable-ts = {
    enable = lib.mkEnableOption "Pure Nix @earendil-works/pi-durable (MIT TS) 24/7 execution kernel";

    package = lib.mkOption {
      type = lib.types.package;
      default = piDurablePkg;
      description = "Declarative buildNpmPackage derivation for @earendil-works/pi-durable kernel.";
    };

    host = lib.mkOption {
      type = lib.types.str;
      default = "127.0.0.1";
      description = "Listen address for HTTP/WS/MCP server (tailscale0 firewall opened if non-loopback).";
    };

    port = lib.mkOption {
      type = lib.types.port;
      default = 8089;
      description = "Port for Pi Durable HTTP/WS/MCP kernel.";
    };

    dataDir = lib.mkOption {
      type = lib.types.str;
      default = "/var/lib/pi-durable";
      description = "Persistent SQLite WAL storage and pre-upgrade backup directory.";
    };

    defaultModel = lib.mkOption {
      type = lib.types.str;
      default = "tier-ops";
      description = "Default gateway model/tier group routed through Phase 1 inline circuit breaker (:4005).";
    };

    todoFile = lib.mkOption {
      type = lib.types.str;
      default = "/home/${primaryUser}/Notes/EverOS/todo.md";
      description = "Canonical shared blackboard watched solely by Pi Durable.";
    };

    workspaceRoot = lib.mkOption {
      type = lib.types.str;
      default = "/home/${primaryUser}/Clan/NFP";
      description = "Allowed workspace root for scoped file/shell tools.";
    };

    maskOlderThanTurns = lib.mkOption {
      type = lib.types.int;
      default = 10;
      description = "Layer 2 Observation Masking turn threshold (8-12 recommended).";
    };

    maskClearAtLeastChars = lib.mkOption {
      type = lib.types.int;
      default = 1200;
      description = "Minimum reclaimable chars before Observation Masking rewrites old tool outputs.";
    };
  };

  config = lib.mkIf cfg.enable {
    nfp.services.pi-durable = lib.mkIf (config.networking.hostName == "luffy") {
      enable = true;
      host = "luffy";
      bind = "127.0.0.1";
      inherit (cfg) port;
      tailnetName = "pi";
      tls = "headscale";
      healthcheck = {
        enable = true;
        path = "/healthz";
        expectedStatus = [ 200 ];
      };
      homepage = {
        enable = true;
        category = "luffy";
        order = 2;
        title = "Pi Durable Kernel";
        subtitle = "24/7 TS Durable Workflows, Memos & todo.md Watcher";
        icon = "robot";
        metric = {
          mode = "health-only";
        };
      };
    };

    systemd.tmpfiles.rules = [
      "d ${cfg.dataDir} 0750 ${primaryUser} users -"
      "d ${cfg.dataDir}/backups 0750 ${primaryUser} users -"
    ];

    # Guarantee zero conflict with legacy Python pi-durable-daemon on :8089
    layers.layer-71.harness.pi-coding-agent.enableDaemon = lib.mkForce false;
    # Sole todo.md watcher: disable competing hermes-ratchet poller
    layers.layer-76.orchestrators.hermes-ratchet.enable = lib.mkForce false;

    systemd.services.pi-durable-ts = {
      description = "NFP Pi Durable (@earendil-works/pi-durable MIT TS) 24/7 Kernel";
      after = [
        "network-online.target"
        "gbrain.service"
      ];
      wants = [ "network-online.target" ];
      wantedBy = [ "multi-user.target" ];

      path = [
        pkgs.bash
        pkgs.coreutils
        pkgs.git
        pkgs.python3
        pkgs.sqlite
      ];

      environment = {
        PI_DURABLE_HOST = cfg.host;
        PI_DURABLE_PORT = toString cfg.port;
        PI_DURABLE_STATE_DIR = cfg.dataDir;
        PI_DURABLE_DB_PATH = "${cfg.dataDir}/pi-durable.sqlite";
        # Wired strictly to Phase 1 inline circuit-breaker /v1, GBrain MIT, OTel Collector
        PI_GATEWAY_URL = gatewayUrl;
        OPENAI_BASE_URL = gatewayUrl;
        GBRAIN_URL = gbrainUrl;
        COMMAND_CENTER_URL = commandCenterUrl;
        OTEL_EXPORTER_OTLP_ENDPOINT = otelEndpoint;
        PI_DEFAULT_MODEL = cfg.defaultModel;
        PI_WORKSPACE_ROOT = cfg.workspaceRoot;
        NFP_TODO_FILE = cfg.todoFile;
        PI_MASK_OLDER_THAN_TURNS = toString cfg.maskOlderThanTurns;
        PI_MASK_EXCLUDE_TOOLS = "todo_list,list_tasks,gbrain_search";
        PI_MASK_CLEAR_AT_LEAST = toString cfg.maskClearAtLeastChars;
        AGY_WORKTREE_ADAPTER = "${./agy_worktree_adapter.py}";
      };

      serviceConfig = {
        Type = "simple";
        User = primaryUser;
        Group = "users";
        WorkingDirectory = cfg.dataDir;
        ExecStartPre = "${sqliteBackupScript}";
        ExecStart = "${lib.getExe cfg.package}";
        Restart = "always";
        RestartSec = 5;
        NoNewPrivileges = true;
        PrivateTmp = true;
      };
    };

    networking.firewall.interfaces.tailscale0.allowedTCPPorts = lib.mkIf (
      cfg.host != "127.0.0.1" && cfg.host != "localhost"
    ) [ cfg.port ];

    environment.persistence."/persist" =
      lib.mkIf (config.layers.layer-10.system.config.impermanence.enable or false)
        {
          directories = [
            {
              directory = cfg.dataDir;
              user = primaryUser;
              group = "users";
              mode = "0750";
            }
          ];
        };
  };
}
