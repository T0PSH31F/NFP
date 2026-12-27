{
  config,
  lib,
  ...
}:
let
  cfg = config.services.agentaflow-gateway;
in
{
  options.services.agentaflow-gateway = {
    enable = lib.mkEnableOption "AgentaFlow Metered x402 API Gateway, Pi Durable Runner, and Canary";

    port = lib.mkOption {
      type = lib.types.port;
      default = 8402;
      description = "Listen port for AgentaFlow x402 FastAPI gateway.";
    };

    host = lib.mkOption {
      type = lib.types.str;
      default = "0.0.0.0";
      description = "Listen address for AgentaFlow x402 FastAPI gateway.";
    };

    gatewayDir = lib.mkOption {
      type = lib.types.str;
      default = "/home/t0psh31f/Projects/agentaflow-gateway";
      description = "Directory containing agentaflow-gateway Python code and .venv.";
    };

    booksDir = lib.mkOption {
      type = lib.types.str;
      default = "/home/t0psh31f/Projects/Autonomous_Income/Books";
      description = "Directory containing the Syncthing-safe Books publishing factory.";
    };

    environmentFile = lib.mkOption {
      type = lib.types.str;
      default = "/var/lib/agentaflow/bootstrap.env";
      description = "Read-only (0400) environment file from sops-nix or bootstrap staging.";
    };
  };

  config = lib.mkIf cfg.enable {
    sops.secrets.etheruem_base_402x_key = {
      sopsFile = ../../../layers/00-cyberia/03-treasure/secrets/external_services.yaml;
      owner = "t0psh31f";
      group = "users";
      mode = "0400";
    };

    sops.secrets.coinbaseCDP_API_id = {
      sopsFile = ../../../layers/00-cyberia/03-treasure/secrets/external_services.yaml;
      owner = "t0psh31f";
      group = "users";
      mode = "0400";
    };

    sops.secrets.coinbaseCDP_API_secret = {
      sopsFile = ../../../layers/00-cyberia/03-treasure/secrets/external_services.yaml;
      owner = "t0psh31f";
      group = "users";
      mode = "0400";
    };

    sops.templates."agentaflow-x402.env" = {
      owner = "t0psh31f";
      group = "users";
      mode = "0400";
      content = ''
        X402_PAY_TO_ADDRESS=${config.sops.placeholder.etheruem_base_402x_key}
        X402_NETWORK=eip155:8453
        X402_FACILITATOR_URL=https://api.cdp.coinbase.com/platform/v2/x402
        CDP_API_KEY_ID=${config.sops.placeholder.coinbaseCDP_API_id}
        CDP_API_KEY_SECRET=${config.sops.placeholder.coinbaseCDP_API_secret}
      '';
    };

    systemd.tmpfiles.rules = [
      "d /var/lib/agentaflow 0750 t0psh31f users -"
      "d /var/lib/pi-durable 0750 t0psh31f users -"
    ];

    systemd.services.agentaflow-gateway = {
      description = "AgentaFlow Metered x402 API Gateway";
      after = [
        "network-online.target"
        "n8n.service"
      ];
      wants = [ "network-online.target" ];
      wantedBy = [ "multi-user.target" ];
      environment = {
        NO_PROXY = "127.0.0.1,localhost";
        AGENTAFLOW_LEDGER_PATH = "/var/lib/agentaflow/settlement_ledger.jsonl";
        AGENTAFLOW_LOCK_PATH = "/var/lib/agentaflow/MAINTENANCE_LOCK";
      };
      serviceConfig = {
        Type = "notify";
        User = "t0psh31f";
        Group = "users";
        WorkingDirectory = cfg.gatewayDir;
        EnvironmentFile = [
          config.sops.templates."agentaflow-x402.env".path
          "-${cfg.environmentFile}"
        ];
        ExecStart = "${cfg.gatewayDir}/.venv/bin/uvicorn gateway.main:app --host ${cfg.host} --port ${toString cfg.port}";
        Restart = "always";
        RestartSec = "5s";
        WatchdogSec = "60s";
      };
    };

    # Amendment 5: decoupled from Pi Durable naming while keeping :8766 FastMCP intact
    systemd.services.agentaflow-books-mcp = {
      description = "AgentaFlow Books Factory FastMCP Server (:8766)";
      after = [ "network-online.target" ];
      wants = [ "network-online.target" ];
      wantedBy = [ "multi-user.target" ];
      environment = {
        BOOKS_ROOT = cfg.booksDir;
        PI_DURABLE_STATE_DIR = "/var/lib/pi-durable";
        NO_PROXY = "127.0.0.1,localhost";
      };
      serviceConfig = {
        Type = "simple";
        User = "t0psh31f";
        Group = "users";
        WorkingDirectory = cfg.booksDir;
        EnvironmentFile = "-${cfg.environmentFile}";
        ExecStart = "${cfg.booksDir}/.venv/bin/python harness/mcp_server.py --transport streamable-http --host 127.0.0.1 --port 8766";
        Restart = "always";
        RestartSec = "5s";
        WatchdogSec = "60s";
      };
    };

    systemd.services.agentaflow-canary = {
      description = "AgentaFlow x402 Payment Canary & Ledger Verifier";
      after = [ "agentaflow-gateway.service" ];
      requires = [ "agentaflow-gateway.service" ];
      environment = {
        NO_PROXY = "127.0.0.1,localhost";
        AGENTAFLOW_GATEWAY_URL = "http://127.0.0.1:${toString cfg.port}";
        AGENTAFLOW_LEDGER_PATH = "/var/lib/agentaflow/settlement_ledger.jsonl";
        AGENTAFLOW_LOCK_PATH = "/var/lib/agentaflow/MAINTENANCE_LOCK";
      };
      serviceConfig = {
        Type = "oneshot";
        User = "t0psh31f";
        Group = "users";
        WorkingDirectory = cfg.gatewayDir;
        EnvironmentFile = [
          config.sops.templates."agentaflow-x402.env".path
          "-${cfg.environmentFile}"
        ];
        ExecStart = "${cfg.gatewayDir}/.venv/bin/python gateway/canary_verify.py";
        WatchdogSec = "60s";
      };
    };

    systemd.timers.agentaflow-canary = {
      description = "Run AgentaFlow x402 Payment Canary every 30 minutes";
      wantedBy = [ "timers.target" ];
      timerConfig = {
        OnBootSec = "2min";
        OnUnitActiveSec = "30min";
        Persistent = true;
      };
    };
  };
}
