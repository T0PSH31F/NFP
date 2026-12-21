# Tier: 20-services / 25-data
# Module: storage-backups.nix
# Purpose: Declarative Phase 5 Tiered Restic Backups (Buffalo NAS + Google Drive),
#          Buffalo LinkStation CIFS automount, and daily Beets music organization timer.
{
  config,
  lib,
  pkgs,
  ...
}:
with lib;
let
  cfg = config.layers.layer-20.services.data.storage-backups;

  gdriveRcloneArgs =
    "serve restic --stdio --tpslimit=8 --tpslimit-burst=1 "
    + "--drive-chunk-size=64M --drive-use-trash=false --fast-list --drive-stop-on-upload-limit";

  commonPruneOpts = [
    "--keep-daily 7"
    "--keep-weekly 4"
    "--keep-monthly 12"
  ];

  tier1Paths = [
    "/storage/Agents"
    "/storage/Notes"
    "/storage/Projects"
    "/storage/Database"
    "/storage/Programs"
    "/storage/Assets"
    "/storage/CalibreLibrary"
    "/storage/Mobile/chopper"
    "/storage/Documents"
    "/storage/.backgrounds"
    "/storage/.cursors"
    "/storage/.icons"
    "/storage/.themes"
    "/storage/.personal"
  ];

  tier1Excludes = [
    "/storage/Agents/Models"
    "**/.git/objects"
    "**/node_modules"
    "**/__pycache__"
    "**/.cache"
  ];

  tier2Paths = [
    "/storage/Games"
    "/storage/Music"
    "/storage/Videos"
    "/storage/Pictures"
    "/storage/OS"
    "/storage/Appimg_Flatpak"
    "/storage/Agents/Models"
  ];
in
{
  options.layers.layer-20.services.data.storage-backups = {
    enable = mkEnableOption "Tiered Restic backups for /storage (Buffalo NAS + Google Drive) and daily Beets music sync";

    passwordFile = mkOption {
      type = types.str;
      default = "/persist/etc/restic/storage_password";
      description = "Path to restic repository password file";
    };

    rcloneConfigFile = mkOption {
      type = types.str;
      default = "/persist/home/t0psh31f/.config/rclone/rclone.conf";
      description = "Path to rclone config file containing gdrive remote";
    };

    nas1Share = mkOption {
      type = types.str;
      default = "//192.168.1.20/Share";
      description = "Buffalo LinkStation 2TB+ SMB share";
    };

    nas1Mount = mkOption {
      type = types.str;
      default = "/mnt/nas/buffalo-2tb";
      description = "Mountpoint for Buffalo LinkStation NAS";
    };
  };

  config = mkIf cfg.enable {
    environment.systemPackages = [
      pkgs.restic
      pkgs.rclone
      pkgs.cifs-utils
    ];

    systemd.tmpfiles.rules = [
      "d ${cfg.nas1Mount} 0755 root root -"
      "d /persist/etc/restic 0700 root root -"
      "d /var/cache/restic 0700 root root -"
    ];

    # Buffalo LinkStation (192.168.1.20) hardened CIFS automount (SMB 1.0 + noserverino)
    fileSystems.${cfg.nas1Mount} = {
      device = cfg.nas1Share;
      fsType = "cifs";
      options = [
        "guest"
        "vers=1.0"
        "noserverino"
        "nofail"
        "x-systemd.automount"
        "x-systemd.idle-timeout=300"
        "x-systemd.device-timeout=5s"
        "x-systemd.mount-timeout=10s"
      ];
    };

    # Ensure restic password exists if not yet provisioned
    system.activationScripts.storage-restic-init = stringAfter [ "var" ] ''
      if [ ! -f ${escapeShellArg cfg.passwordFile} ]; then
        mkdir -p "$(dirname ${escapeShellArg cfg.passwordFile})"
        ${pkgs.openssl}/bin/openssl rand -base64 32 > ${escapeShellArg cfg.passwordFile}
        chmod 0600 ${escapeShellArg cfg.passwordFile}
      fi
    '';

    # Failure notification template unit
    systemd.services."storage-backup-notify@" = {
      description = "Notify on failed storage backup unit %i";
      serviceConfig = {
        Type = "oneshot";
        ExecStart =
          pkgs.writeShellScript "storage-backup-notify" ''
            UNIT="$1"
            echo "[storage-backup-notify] Backup unit $UNIT failed!" | ${pkgs.systemd}/bin/systemd-cat -t storage-backup -p err
            if [ -x /home/t0psh31f/.local/bin/glados-tts-cli ]; then
              /home/t0psh31f/.local/bin/glados-tts-cli "Enrichment Center alert: backup unit $UNIT failed." >/dev/null 2>&1 || true
            fi
          ''
          + " %i";
      };
    };

    services.restic.backups = {
      storage-tier1-nas = {
        repository = "${cfg.nas1Mount}/Restic/tier1";
        inherit (cfg) passwordFile;
        initialize = true;
        paths = tier1Paths;
        exclude = tier1Excludes;
        pruneOpts = commonPruneOpts;
        checkOpts = [ "--read-data-subset=5%" ];
        extraBackupArgs = [
          "--compression auto"
          "--exclude-caches"
          "--one-file-system"
        ];
        timerConfig = {
          OnCalendar = "03:00";
          Persistent = true;
        };
      };

      storage-tier1-gdrive = {
        repository = "rclone:gdrive:/Restic/tier1";
        inherit (cfg) passwordFile rcloneConfigFile;
        initialize = true;
        paths = tier1Paths;
        exclude = tier1Excludes;
        pruneOpts = commonPruneOpts;
        checkOpts = [ "--read-data-subset=5%" ];
        extraBackupArgs = [
          "--compression auto"
          "--exclude-caches"
          "-o"
          ''"rclone.args=${gdriveRcloneArgs}"''
        ];
        timerConfig = {
          OnCalendar = "03:30";
          Persistent = true;
        };
      };

      storage-tier2-gdrive = {
        repository = "rclone:gdrive:/Restic/tier2";
        inherit (cfg) passwordFile rcloneConfigFile;
        initialize = true;
        paths = tier2Paths;
        pruneOpts = commonPruneOpts;
        checkOpts = [ "--read-data-subset=5%" ];
        extraBackupArgs = [
          "--compression auto"
          "--exclude-caches"
          "-o"
          ''"rclone.args=${gdriveRcloneArgs}"''
        ];
        timerConfig = {
          OnCalendar = "Sun 04:00";
          Persistent = true;
        };
      };
    };

    # Hardening: GODEBUG=asyncpreemptoff=1 for CIFS/NAS Restic + OnFailure notifications
    systemd.services."restic-backups-storage-tier1-nas" = {
      environment.GODEBUG = "asyncpreemptoff=1";
      unitConfig.OnFailure = "storage-backup-notify@%n.service";
    };
    systemd.services."restic-backups-storage-tier1-gdrive".unitConfig.OnFailure =
      "storage-backup-notify@%n.service";
    systemd.services."restic-backups-storage-tier2-gdrive".unitConfig.OnFailure =
      "storage-backup-notify@%n.service";

    # Daily music pipeline: ingest SoulSync/slskd downloads via Beets using lowercase snake_case
    systemd.services.music-beets-sync = {
      description = "Daily Beets music import & organization for /Vegapunk_Records/Music";
      after = [ "network-online.target" ];
      wants = [ "network-online.target" ];
      serviceConfig = {
        Type = "oneshot";
        User = "t0psh31f";
        Group = "users";
        ExecStart = pkgs.writeShellScript "music-beets-sync" ''
          set -euo pipefail
          DL="/Vegapunk_Records/Music/Downloads"
          if [ -d "$DL" ] && [ -n "$(find "$DL" -type f 2>/dev/null | head -n 1)" ]; then
            ${pkgs.beets}/bin/beet -c /home/t0psh31f/.config/beets/config.yaml import -q "$DL" || true
          fi
        '';
      };
    };

    systemd.timers.music-beets-sync = {
      description = "Daily Beets music import timer";
      wantedBy = [ "timers.target" ];
      timerConfig = {
        OnCalendar = "daily";
        Persistent = true;
      };
    };
  };
}
