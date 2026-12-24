# Tier: 77-dash-desk-ui
# Module: nfp-gate.nix
# Purpose: NFP Gate (:3103) — Fleet-wide Human Review, KYC & Approval Gate WebUI + SSE + CLI + MCP.
# Option Path: layers.layer-77.nfp-gate
# Enabling Host Tags: homelab, agent-orchestrator
# RAM Footprint: light (<30MB)
{
  config,
  lib,
  pkgs,
  osConfig ? config,
  ...
}:
let
  cfg = osConfig.layers.layer-77.nfp-gate or { };
  primaryUser = osConfig.layers.meta.primaryUser or "t0psh31f";
  primaryUid = osConfig.users.users.${primaryUser}.uid or null;
  ntfyPort = osConfig.layers.layer-20.services.config.ntfy-sh.port or 8099;
  port = cfg.port or 3103;
  dataDir = cfg.dataDir or "/home/${primaryUser}/.local/share/nfp-gate";
  booksRoot = cfg.booksRoot or "/home/${primaryUser}/Projects/Autonomous_Income/Books";
  alertDir = cfg.alertDir or "/home/${primaryUser}/.local/share/nfp-alerts";
  gateApp = pkgs.runCommand "nfp-gate-app" { } ''
    mkdir -p $out/nfp-gate
    cp ${./nfp-gate.py} $out/nfp-gate.py
    cp ${./nfp-gate/index.html} $out/nfp-gate/index.html
  '';
in
{
  options.layers.layer-77.nfp-gate = {
    enable = lib.mkEnableOption "NFP Gate — Fleet-wide Human Review & Approval Gate WebUI";

    port = lib.mkOption {
      type = lib.types.port;
      default = 3103;
      description = "Loopback HTTP/SSE port for NFP Gate";
    };

    dataDir = lib.mkOption {
      type = lib.types.str;
      default = "/home/${primaryUser}/.local/share/nfp-gate";
      description = "Syncthing-safe per-item atomic JSON state directory";
    };

    booksRoot = lib.mkOption {
      type = lib.types.str;
      default = "/home/${primaryUser}/Projects/Autonomous_Income/Books";
      description = "Path to Books Factory root for outbox and portfolio adapters";
    };

    alertDir = lib.mkOption {
      type = lib.types.str;
      default = "/home/${primaryUser}/.local/share/nfp-alerts";
      description = "Path to legacy A2UI pending_approvals directory";
    };
  };

  config = lib.mkMerge [
    {
      nfp.services.nfp-gate = {
        enable = cfg.enable or false;
        host = osConfig.networking.hostName or "luffy";
        bind = "127.0.0.1";
        inherit port;
        tailnetName = "gate";
        tls = "headscale";
        healthcheck = {
          enable = true;
          path = "/api/health";
          expectedStatus = 200;
        };
        homepage = {
          enable = true;
          category = "luffy";
          order = 17;
          title = "NFP Gate";
          subtitle = "Human Review, KYC & Approvals";
          icon = "authentik";
          metric = {
            mode = "health-only";
          };
        };
      };
    }

    (lib.mkIf (cfg.enable or false) {
      systemd.tmpfiles.rules = [
        "d ${dataDir} 0750 ${primaryUser} users -"
        "d ${dataDir}/actions 0750 ${primaryUser} users -"
        "d ${dataDir}/ephemeral 0700 ${primaryUser} users -"
      ];

      systemd.services.nfp-gate = {
        description = "NFP Gate — Fleet-wide Human Review & Approval Gate WebUI (:3103)";
        after = [ "network-online.target" ];
        wants = [ "network-online.target" ];
        wantedBy = [ "multi-user.target" ];
        path = [
          pkgs.xdg-utils
        ];
        environment = {
          NFP_GATE_HOST = "127.0.0.1";
          NFP_GATE_PORT = toString port;
          NFP_GATE_DATA_DIR = dataDir;
          NFP_GATE_BOOKS_ROOT = booksRoot;
          NFP_ALERT_DIR = alertDir;
          NFP_GATE_STATIC_DIR = "${gateApp}/nfp-gate";
          NFP_GATE_URL = "https://gate.${osConfig.layers.meta.tailnetDomain or "nfp.nix"}";
          NFP_GATE_NTFY_URL = "http://127.0.0.1:${toString ntfyPort}/nfp-alerts";
          NO_PROXY = "127.0.0.1,localhost,luffy.nfp.nix";
          XDG_RUNTIME_DIR = "/run/user/${if primaryUid != null then toString primaryUid else "1000"}";
          STARVOX_BIN = "/run/current-system/sw/bin/starvox-64";
          PYTHONUNBUFFERED = "1";
        };
        serviceConfig = {
          Type = "simple";
          User = primaryUser;
          Group = "users";
          ExecStart = "${pkgs.python3}/bin/python3 ${gateApp}/nfp-gate.py serve --host 127.0.0.1 --port ${toString port}";
          Restart = "on-failure";
          RestartSec = 3;
          NoNewPrivileges = true;
          PrivateTmp = true;
        };
      };
    })
  ];
}
