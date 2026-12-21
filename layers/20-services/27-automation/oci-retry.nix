# Oracle Cloud Always Free VM.Standard.A1.Flex retry provisioner
{
  config,
  lib,
  pkgs,
  ...
}:

with lib;
let
  cfg = config.layers.layer-20.services.config.ociRetry;
  retryScript = ./oci-retry.py;
in
{
  options.layers.layer-20.services.config.ociRetry = {
    enable = mkEnableOption "periodic OCI Always Free VM.Standard.A1.Flex provisioning retries";

    compartmentId = mkOption {
      type = types.str;
      default = "";
      description = "OCI compartment OCID (can also be supplied via OCI_COMPARTMENT_ID in envFile)";
    };

    subnetId = mkOption {
      type = types.str;
      default = "";
      description = "OCI public subnet OCID (can also be supplied via OCI_SUBNET_ID in envFile)";
    };

    availabilityDomains = mkOption {
      type = types.listOf types.str;
      default = [ ];
      description = "Availability domains to cycle through (empty = auto-discover all ADs in compartment)";
    };

    sshAuthorizedKeysFile = mkOption {
      type = types.str;
      default = "";
      description = "Path to SSH public key file passed to oci compute instance launch";
    };

    ociConfigFile = mkOption {
      type = types.str;
      default = "/persist/var/lib/oci-retry/config";
      description = "Path to oci-cli config file (keep private key outside the Nix store)";
    };

    displayName = mkOption {
      type = types.str;
      default = "nfp-arm-free";
      description = "OCI instance display name";
    };

    shape = mkOption {
      type = types.str;
      default = "VM.Standard.A1.Flex";
      description = "OCI compute shape";
    };

    ocpus = mkOption {
      type = types.int;
      default = 1;
      description = "Number of OCPUs";
    };

    memoryInGBs = mkOption {
      type = types.int;
      default = 6;
      description = "Memory in GB";
    };

    bootVolumeSizeInGBs = mkOption {
      type = types.int;
      default = 50;
      description = "Boot volume size in GB";
    };

    operatingSystem = mkOption {
      type = types.str;
      default = "Canonical Ubuntu";
      description = "OS name passed to oci compute image list";
    };

    operatingSystemVersion = mkOption {
      type = types.str;
      default = "24.04";
      description = "OS version passed to oci compute image list";
    };

    assignPublicIp = mkOption {
      type = types.bool;
      default = true;
      description = "Assign an ephemeral public IPv4 address";
    };

    interval = mkOption {
      type = types.str;
      default = "5m";
      description = "systemd timer interval (OnUnitActiveSec)";
    };

    maxBackoffSeconds = mkOption {
      type = types.int;
      default = 3600;
      description = "Maximum exponential backoff duration in seconds on capacity/rate-limit errors";
    };

    stateDir = mkOption {
      type = types.str;
      default = "/var/lib/oci-retry";
      description = "State directory for backoff tracking and provisioned.json sentinel";
    };

    matrixHomeserver = mkOption {
      type = types.str;
      default = "http://127.0.0.1:8008";
      description = "Local Matrix Synapse base URL for success notifications";
    };

    matrixRoomId = mkOption {
      type = types.str;
      default = "";
      description = "Matrix room ID (e.g. !roomid:matrix.lovelain.lol) for success notifications";
    };

    matrixTokenFile = mkOption {
      type = types.nullOr types.str;
      default = null;
      description = "Path to a SOPS/clan.core.vars secret file containing the Matrix access token";
    };

    envFile = mkOption {
      type = types.nullOr types.str;
      default = null;
      description = "Optional EnvironmentFile (SOPS/clan.core.vars) supplying OCI_* and MATRIX_* secrets";
    };
  };

  config = mkIf cfg.enable {
    users.groups.oci-retry = { };
    users.users.oci-retry = {
      isSystemUser = true;
      group = "oci-retry";
      home = cfg.stateDir;
      description = "OCI Always Free ARM retry provisioner";
    };

    systemd.services.oci-retry = {
      description = "Retry provisioning OCI Always Free VM.Standard.A1.Flex instance";
      after = [ "network-online.target" ];
      wants = [ "network-online.target" ];
      path = [
        pkgs.oci-cli
        pkgs.python3
      ];
      unitConfig = {
        ConditionPathExists = "!${cfg.stateDir}/provisioned.json";
      };
      environment = {
        OCI_STATE_DIR = cfg.stateDir;
        OCI_COMPARTMENT_ID = cfg.compartmentId;
        OCI_SUBNET_ID = cfg.subnetId;
        OCI_AVAILABILITY_DOMAINS = concatStringsSep "," cfg.availabilityDomains;
        OCI_SSH_AUTHORIZED_KEYS_FILE = cfg.sshAuthorizedKeysFile;
        OCI_CONFIG_FILE = cfg.ociConfigFile;
        OCI_DISPLAY_NAME = cfg.displayName;
        OCI_SHAPE = cfg.shape;
        OCI_OCPUS = toString cfg.ocpus;
        OCI_MEMORY_GB = toString cfg.memoryInGBs;
        OCI_BOOT_VOLUME_GB = toString cfg.bootVolumeSizeInGBs;
        OCI_OS = cfg.operatingSystem;
        OCI_OS_VERSION = cfg.operatingSystemVersion;
        OCI_ASSIGN_PUBLIC_IP = boolToString cfg.assignPublicIp;
        OCI_MAX_BACKOFF_SECONDS = toString cfg.maxBackoffSeconds;
        MATRIX_HOMESERVER = cfg.matrixHomeserver;
        MATRIX_ROOM_ID = cfg.matrixRoomId;
        OCI_DISABLE_TIMER_ON_SUCCESS = "false";
      }
      // optionalAttrs (cfg.matrixTokenFile != null) {
        MATRIX_TOKEN_FILE = cfg.matrixTokenFile;
      };
      serviceConfig = {
        Type = "oneshot";
        User = "oci-retry";
        Group = "oci-retry";
        StateDirectory = "oci-retry";
        StateDirectoryMode = "0700";
        EnvironmentFile = optional (cfg.envFile != null) cfg.envFile;
        ExecStart = "${pkgs.python3}/bin/python3 ${retryScript}";
        # Run only the timer-disable step as root once provisioned.json exists.
        ExecStartPost = "+${pkgs.bash}/bin/bash -c 'test -f ${escapeShellArg "${cfg.stateDir}/provisioned.json"} && ${pkgs.systemd}/bin/systemctl disable --now oci-retry.timer || true'";
        NoNewPrivileges = true;
        PrivateTmp = true;
        ProtectSystem = "strict";
        ProtectHome = true;
        ReadWritePaths = [ cfg.stateDir ];
      };
    };

    systemd.timers.oci-retry = {
      description = "Run OCI Always Free ARM retry provisioner every ${cfg.interval}";
      wantedBy = [ "timers.target" ];
      timerConfig = {
        OnBootSec = "2m";
        OnUnitActiveSec = cfg.interval;
        Persistent = true;
        Unit = "oci-retry.service";
      };
    };
  };
}
