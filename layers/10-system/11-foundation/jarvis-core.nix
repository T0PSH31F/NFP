# Tier: 11-foundation
# Module: jarvis-core.nix
# Purpose: Enterprise Jarvis OS core schema (options.jarvis.*), white-label branding, progressive trust, and bwrap sandbox.
{
  config,
  lib,
  pkgs,
  ...
}:
let
  cfg = config.jarvis;
  bwrapWrapper = pkgs.writeShellScriptBin "jarvis-bwrap" ''
    set -euo pipefail
    WORKSPACE="${cfg.sandbox.workspaceDir}"
    mkdir -p "$WORKSPACE"
    exec ${pkgs.bubblewrap}/bin/bwrap \
      --ro-bind /nix/store /nix/store \
      --ro-bind /etc /etc \
      --bind "$WORKSPACE" /workspace \
      --tmpfs /tmp \
      --proc /proc \
      --dev /dev \
      --unshare-pid \
      --die-with-parent \
      --chdir /workspace \
      /bin/sh -c "$*"
  '';
in
{
  options.jarvis = {
    enable = lib.mkEnableOption "Enterprise Jarvis Operating System core";

    customerName = lib.mkOption {
      type = lib.types.str;
      default = "NFP Fleet";
      description = "Customer or organization name for this Jarvis deployment.";
    };

    deploymentTarget = lib.mkOption {
      type = lib.types.enum [
        "bare-metal"
        "proxmox-vm"
        "container"
      ];
      default = "bare-metal";
      description = "Deployment target profile for this Jarvis node.";
    };

    agentUser = lib.mkOption {
      type = lib.types.str;
      default = "jarvis-agent";
      description = "Unprivileged system user for Jarvis operational daemons.";
    };

    stateDir = lib.mkOption {
      type = lib.types.str;
      default = "/var/lib/jarvis";
      description = "Persistent state directory for Jarvis SQLite WAL and provisioning marker.";
    };

    branding = {
      enable = lib.mkOption {
        type = lib.types.bool;
        default = true;
        description = "Enable declarative white-label branding.";
      };
      productName = lib.mkOption {
        type = lib.types.str;
        default = "Jarvis Enterprise";
        description = "Product display name across PWA, TUI, and A2UI cards.";
      };
      logoPath = lib.mkOption {
        type = lib.types.nullOr lib.types.path;
        default = null;
        description = "Optional custom logo path for dashboard and PWA headers.";
      };
      primaryColor = lib.mkOption {
        type = lib.types.str;
        default = "#58a6ff";
        description = "Primary accent hex color for PWA and A2UI cards.";
      };
      supportContact = lib.mkOption {
        type = lib.types.str;
        default = "ops@nfp.internal";
        description = "Support contact rendered in footers and diagnostics.";
      };
      personaName = lib.mkOption {
        type = lib.types.str;
        default = "GLaDOS";
        description = "System voice persona name.";
      };
    };

    pwa = {
      enable = lib.mkOption {
        type = lib.types.bool;
        default = true;
        description = "Enable Jarvis Web PWA Command Center.";
      };
      port = lib.mkOption {
        type = lib.types.port;
        default = 8096;
        description = "HTTP port for Jarvis Web PWA Command Center.";
      };
    };

    core = {
      enable = lib.mkOption {
        type = lib.types.bool;
        default = true;
        description = "Enable Jev System-1 pre-flight proxy contract.";
      };
      port = lib.mkOption {
        type = lib.types.port;
        default = 20127;
        description = "Port for Jev System-1 pre-flight proxy.";
      };
    };

    harness = {
      enable = lib.mkOption {
        type = lib.types.bool;
        default = true;
        description = "Enable Pi Durable Daemon contract.";
      };
      port = lib.mkOption {
        type = lib.types.port;
        default = 8089;
        description = "Port for Pi Durable Daemon.";
      };
    };

    sandbox = {
      enable = lib.mkOption {
        type = lib.types.bool;
        default = true;
        description = "Provide jarvis-bwrap bubblewrap sandbox wrapper for sub-agent commands.";
      };
      workspaceDir = lib.mkOption {
        type = lib.types.str;
        default = "/workspace/scratch";
        description = "Writable scratch directory exposed inside jarvis-bwrap.";
      };
    };

    litestream = {
      enable = lib.mkEnableOption "Litestream continuous SQLite WAL replication";
      replicaUrl = lib.mkOption {
        type = lib.types.str;
        default = "";
        description = "Target S3 or local NAS path for Litestream SQLite WAL backups.";
      };
    };
  };

  config = lib.mkIf cfg.enable {
    users.groups.${cfg.agentUser} = { };
    users.users.${cfg.agentUser} = {
      isSystemUser = true;
      group = cfg.agentUser;
      home = cfg.stateDir;
      createHome = true;
      description = "Unprivileged Jarvis Operational Agent";
    };

    systemd.tmpfiles.rules = [
      "d ${cfg.stateDir} 0750 ${cfg.agentUser} ${cfg.agentUser} -"
      "d ${cfg.sandbox.workspaceDir} 0770 ${cfg.agentUser} users -"
    ];

    environment.systemPackages = lib.optionals cfg.sandbox.enable [
      pkgs.bubblewrap
      bwrapWrapper
    ];

    # One-shot progressive-trust provisioning guard (self-skips after .provisioned is created)
    systemd.services.jarvis-installer = {
      description = "Jarvis One-Shot Progressive Trust Bootstrap";
      wantedBy = [ "multi-user.target" ];
      after = [ "local-fs.target" ];
      unitConfig.ConditionPathExists = "!${cfg.stateDir}/.provisioned";
      serviceConfig = {
        Type = "oneshot";
        RemainAfterExit = true;
      };
      script = ''
        install -d -m 0750 -o ${cfg.agentUser} -g ${cfg.agentUser} ${cfg.stateDir}
        install -d -m 0770 -o ${cfg.agentUser} -g users ${cfg.sandbox.workspaceDir}
        printf '{"customer":%s,"product":%s,"target":%s}\n' \
          "$(${pkgs.jq}/bin/jq -Rn --arg v "${cfg.customerName}" '$v')" \
          "$(${pkgs.jq}/bin/jq -Rn --arg v "${cfg.branding.productName}" '$v')" \
          "$(${pkgs.jq}/bin/jq -Rn --arg v "${cfg.deploymentTarget}" '$v')" \
          > ${cfg.stateDir}/branding.json
        chown ${cfg.agentUser}:${cfg.agentUser} ${cfg.stateDir}/branding.json
        touch ${cfg.stateDir}/.provisioned
      '';
    };

    systemd.services.jarvis-litestream =
      lib.mkIf (cfg.litestream.enable && cfg.litestream.replicaUrl != "")
        {
          description = "Jarvis Litestream Continuous SQLite WAL Backup";
          wantedBy = [ "multi-user.target" ];
          after = [
            "network-online.target"
            "jarvis-installer.service"
          ];
          wants = [ "network-online.target" ];
          serviceConfig = {
            User = cfg.agentUser;
            Group = cfg.agentUser;
            ExecStart = "${pkgs.litestream}/bin/litestream replicate ${cfg.stateDir}/state.sqlite ${cfg.litestream.replicaUrl}";
            Restart = "on-failure";
            RestartSec = 10;
          };
        };
  };
}
