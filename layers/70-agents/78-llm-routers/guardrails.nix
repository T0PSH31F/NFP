# Tier: 78-llm-routers
# Module: guardrails.nix
# Purpose: Deterministic Inline Runtime Circuit Breakers & Policy Guard daemon
#          (3-retry loop halt, hard session USD caps, 2.5x/5x daily velocity guardrails,
#          time/step ceilings, and DamageControlGuard with active Memo overrides).
# Option Path: layers.layer-78.llm-routers.guardrails
# Enabling Host: luffy (control plane)
# RAM Footprint: minimal (<50MB)
{
  config,
  lib,
  pkgs,
  ...
}:
let
  cfg = config.layers.layer-78.llm-routers.guardrails;
  guardrailsBin = pkgs.writeShellScriptBin "nfp-guardrails" ''
    exec ${pkgs.python3}/bin/python3 ${./guardrails.py} "$@"
  '';
  guardrailsSrc = pkgs.runCommand "agent-guardrails-src" { } ''
    mkdir -p $out
    cp ${./guardrails.py} $out/guardrails.py
    cp ${./damage_control.py} $out/damage_control.py
  '';
in
{
  options.layers.layer-78.llm-routers.guardrails = {
    enable = lib.mkEnableOption "Deterministic Inline Runtime Circuit Breakers & Policy Guard";

    host = lib.mkOption {
      type = lib.types.str;
      default = "127.0.0.1";
      description = "Listen host (loopback by default; tailscale0 firewall if bound wider)";
    };

    port = lib.mkOption {
      type = lib.types.port;
      default = 4005;
      description = "HTTP listen port for synchronous inline circuit-breaker checks";
    };

    dataDir = lib.mkOption {
      type = lib.types.str;
      default = "/var/lib/agent-guardrails";
      description = "Persistent SQLite WAL state directory for spend ledger and circuit breakers";
    };

    backendName = lib.mkOption {
      type = lib.types.str;
      default = "extremerouter";
      description = "Active upstream gateway backend label (extremerouter | litellm | direct)";
    };

    upstreamBaseUrl = lib.mkOption {
      type = lib.types.str;
      default = "http://127.0.0.1:20128/v1";
      description = "Upstream OpenAI-compatible /v1 endpoint fronted by this inline middleware";
    };

    otelTracesEndpoint = lib.mkOption {
      type = lib.types.str;
      default = "http://127.0.0.1:4318/v1/traces";
      description = "Host OTel Collector OTLP/HTTP traces endpoint";
    };
  };

  config = lib.mkIf cfg.enable {
    users.users.agent-guardrails = {
      isSystemUser = true;
      group = "agent-guardrails";
      home = cfg.dataDir;
    };
    users.groups.agent-guardrails = { };

    environment.systemPackages = [ guardrailsBin ];

    nfp.services.agent-guardrails = lib.mkIf (config.networking.hostName == "luffy") {
      enable = true;
      host = "luffy";
      bind = "127.0.0.1";
      inherit (cfg) port;
      tailnetName = "guardrails";
      tls = "headscale";
      homepage = {
        enable = true;
        category = "luffy";
        order = 3;
        title = "Inline Circuit Breakers";
        subtitle = ":4005 Spend Caps, Loop & Velocity Guard";
        icon = "shield";
        metric = {
          mode = "health-only";
        };
      };
      healthcheck = {
        enable = true;
        path = "/health";
        expectedStatus = 200;
      };
    };

    systemd.tmpfiles.rules = [
      "d ${cfg.dataDir} 0750 agent-guardrails agent-guardrails -"
    ];

    systemd.services.agent-guardrails = {
      description = "NFP Deterministic Inline Runtime Circuit Breakers & Backend-Agnostic /v1 Middleware";
      after = [
        "network.target"
        "opentelemetry-collector.service"
      ];
      wantedBy = [ "multi-user.target" ];
      environment = {
        PYTHONPATH = "${guardrailsSrc}";
        GUARDRAILS_HOST = cfg.host;
        GUARDRAILS_PORT = toString cfg.port;
        GUARDRAILS_BACKEND = cfg.backendName;
        UPSTREAM_LLM_BASE_URL = cfg.upstreamBaseUrl;
        OTEL_TRACES_ENDPOINT = cfg.otelTracesEndpoint;
        AGENT_GUARDRAILS_DB = "${cfg.dataDir}/state.sqlite";
        DAMAGE_CONTROL_DB = "${cfg.dataDir}/command_audit.sqlite";
      };
      serviceConfig = {
        Type = "simple";
        User = "agent-guardrails";
        Group = "agent-guardrails";
        ExecStart = "${pkgs.python3}/bin/python3 ${guardrailsSrc}/guardrails.py --serve";
        Restart = "always";
        RestartSec = 3;
        NoNewPrivileges = true;
        PrivateTmp = true;
        ProtectSystem = "strict";
        ProtectHome = true;
        ReadWritePaths = [ cfg.dataDir ];
      };
    };

    networking.firewall.interfaces.tailscale0.allowedTCPPorts = [ cfg.port ];

    environment.persistence."/persist" =
      lib.mkIf (config.layers.layer-10.system.config.impermanence.enable or false)
        {
          directories = [
            {
              directory = cfg.dataDir;
              user = "agent-guardrails";
              group = "agent-guardrails";
              mode = "0750";
            }
          ];
        };
  };
}
