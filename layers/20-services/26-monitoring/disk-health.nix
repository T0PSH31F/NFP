# Periodic SMART + Btrfs disk health monitoring with ntfy, desktop, and Prometheus alerts
{
  config,
  lib,
  pkgs,
  ...
}:
with lib;
let
  cfg = config.layers.layer-20.services.config.disk-health;
  ntfyEnabledLocal = config.layers.layer-20.services.config.ntfy-sh.enable or false;
  ntfyPort = config.layers.layer-20.services.config.ntfy-sh.port or 8099;
  baseDomain =
    config.layers.meta.tailnetDomain or config.services.headscale-server.baseDomain or "nfp.nix";
  defaultNtfyUrl =
    if ntfyEnabledLocal then "http://127.0.0.1:${toString ntfyPort}" else "https://ntfy.${baseDomain}";

  checkScript = pkgs.writeShellScriptBin "nfp-disk-health-check" ''
    export LSBLK_BIN="''${LSBLK_BIN:-${pkgs.util-linux}/bin/lsblk}"
    export SMARTCTL_BIN="''${SMARTCTL_BIN:-${pkgs.smartmontools}/bin/smartctl}"
    export BTRFS_BIN="''${BTRFS_BIN:-${pkgs.btrfs-progs}/bin/btrfs}"
    export NOTIFY_SEND_BIN="''${NOTIFY_SEND_BIN:-${pkgs.libnotify}/bin/notify-send}"
    export NTFY_URL="''${NTFY_URL:-${cfg.ntfyUrl}/${cfg.ntfyTopic}}"
    export STATE_FILE="''${STATE_FILE:-/var/lib/disk-health/state.json}"
    export PROM_FILE="''${PROM_FILE:-/var/lib/node-exporter-textfile/disk-health.prom}"
    export TEMP_WARN_C="''${TEMP_WARN_C:-${toString cfg.tempWarnC}}"
    export TEMP_CRIT_C="''${TEMP_CRIT_C:-${toString cfg.tempCritC}}"
    export NVME_WEAR_WARN_PCT="''${NVME_WEAR_WARN_PCT:-${toString cfg.nvmeWearWarnPct}}"
    export COOLDOWN_HOURS="''${COOLDOWN_HOURS:-${toString cfg.cooldownHours}}"
    export DESKTOP_NOTIFY="''${DESKTOP_NOTIFY:-${if cfg.desktopNotify then "1" else "0"}}"
    exec ${pkgs.python3}/bin/python3 ${./disk-health-check.py} "$@"
  '';
in
{
  options.layers.layer-20.services.config.disk-health = {
    enable = mkEnableOption "Periodic SMART and Btrfs disk-health monitor";

    interval = mkOption {
      type = types.str;
      default = "6h";
      description = "Systemd timer interval between periodic disk-health checks";
    };

    ntfyTopic = mkOption {
      type = types.str;
      default = "disk-health";
      description = "ntfy topic for disk-health warnings and failure alerts";
    };

    ntfyUrl = mkOption {
      type = types.str;
      default = defaultNtfyUrl;
      description = "Base ntfy URL for disk-health alerts";
    };

    tempWarnC = mkOption {
      type = types.int;
      default = 50;
      description = "Warning threshold in Celsius for drive temperature";
    };

    tempCritC = mkOption {
      type = types.int;
      default = 55;
      description = "Critical threshold in Celsius for drive temperature";
    };

    nvmeWearWarnPct = mkOption {
      type = types.int;
      default = 90;
      description = "Warning threshold for NVMe percentage used";
    };

    cooldownHours = mkOption {
      type = types.int;
      default = 24;
      description = "Hours between repeat reminders for unchanged ongoing disk warnings";
    };

    desktopNotify = mkOption {
      type = types.bool;
      default = true;
      description = "Also send desktop notifications via notify-send to active user sessions";
    };
  };

  config = mkIf cfg.enable {
    environment.systemPackages = [ checkScript ];

    systemd = {
      services.disk-health = {
        description = "Periodic SMART and Btrfs Disk Health Check";
        after = [ "local-fs.target" ];
        wants = [ "network-online.target" ];
        serviceConfig = {
          Type = "oneshot";
          ExecStart = "${checkScript}/bin/nfp-disk-health-check";
          StateDirectory = "disk-health";
          StandardOutput = "journal";
          StandardError = "journal";
          SyslogIdentifier = "disk-health";
        };
      };

      timers.disk-health = {
        description = "Periodic SMART and Btrfs Disk Health Timer";
        wantedBy = [ "timers.target" ];
        timerConfig = {
          OnBootSec = "3m";
          OnUnitActiveSec = cfg.interval;
          RandomizedDelaySec = "5m";
          Persistent = true;
        };
      };
    };
  };
}
