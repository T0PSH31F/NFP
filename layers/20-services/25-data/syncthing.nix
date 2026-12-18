{
  config,
  lib,
  ...
}:
with lib;
let
  cfg = config.layers.layer-20.services.config.syncthing;
in
{
  options.layers.layer-20.services.config.syncthing = {
    enable = mkEnableOption "Syncthing peer-to-peer directory synchronization";
    user = mkOption {
      type = types.str;
      default = "t0psh31f";
      description = "User account running Syncthing daemon";
    };
    dataDir = mkOption {
      type = types.str;
      default = "/home/t0psh31f";
      description = "Base data directory for Syncthing sync folders";
    };
    guiAddress = mkOption {
      type = types.str;
      default = "0.0.0.0:8384";
      description = "Address for local Syncthing Web UI";
    };
  };

  config = mkIf cfg.enable {
    nfp.services.syncthing = {
      enable = true;
      host = config.networking.hostName;
      bind = "0.0.0.0";
      port = 8384;
      tailnetName = "syncthing";
      tls = "headscale";
      healthcheck = {
        enable = true;
        path = "/rest/noauth/health";
        expectedStatus = [
          200
          401
          403
        ];
      };
      homepage = {
        enable = true;
        category = "luffy";
        order = 40;
        title = "Syncthing";
        subtitle = "P2P Treasure Mirror";
        icon = "syncthing";
        metric = {
          mode = "health-only";
        };
      };
    };

    services.syncthing = {
      enable = true;
      inherit (cfg) user;
      inherit (cfg) dataDir;
      configDir = "${cfg.dataDir}/.config/syncthing";
      inherit (cfg) guiAddress;
      overrideDevices = true;
      overrideFolders = true;
      settings = {
        devices = {
          luffy = {
            id = "CT4EUD2-FDYRUL4-REEEGPF-NK7VXO5-PWBWKXJ-7KBUVHD-GM4GG2Q-G7DK5AZ";
            addresses = [
              "tcp://luffy.nfp.nix:22000"
              "tcp://192.168.1.54:22000"
              "dynamic"
            ];
          };
          sanji = {
            id = "QFRJHM5-D4VKGXN-KRMUSUB-X7ZWSQW-D2APEGB-XCM2BKK-RYATWYI-ROF2MA3";
            addresses = [
              "tcp://sanji.nfp.nix:22000"
              "tcp://192.168.1.68:22000"
              "dynamic"
            ];
          };
        };
        folders = {
          "clan-vault" = {
            path = "${cfg.dataDir}/Clan";
            devices = [
              "luffy"
              "sanji"
            ];
            label = "Clan Vault";
            ignorePerms = false;
            rescanIntervalS = 3600;
          };
          "projects-vault" = {
            path = "${cfg.dataDir}/Projects";
            devices = [
              "luffy"
              "sanji"
            ];
            label = "Projects Vault";
            ignorePerms = false;
            rescanIntervalS = 3600;
          };
          "notes-vault" = {
            path = "${cfg.dataDir}/Notes";
            devices = [
              "luffy"
              "sanji"
            ];
            label = "Notes Vault";
            ignorePerms = false;
            rescanIntervalS = 3600;
          };
          "icons-vault" = {
            path = "${cfg.dataDir}/.icons";
            devices = [
              "luffy"
              "sanji"
            ];
            label = "Icons Vault";
            ignorePerms = false;
            rescanIntervalS = 3600;
          };
          "cursors-vault" = {
            path = "${cfg.dataDir}/.cursors";
            devices = [
              "luffy"
              "sanji"
            ];
            label = "Cursors Vault";
            ignorePerms = false;
            rescanIntervalS = 3600;
          };
          "background-vault" = {
            path = "${cfg.dataDir}/.background";
            devices = [
              "luffy"
              "sanji"
            ];
            label = "Background Vault";
            ignorePerms = false;
            rescanIntervalS = 3600;
          };
        };
      };
    };

    # Prevent syncthing-init (Type=oneshot) from stalling NixOS switch/activation indefinitely
    # if syncthing.service is unreachable or paused on port 8384.
    systemd.services.syncthing-init.serviceConfig.TimeoutStartSec = "60s";

    # Firewall - open Syncthing listening ports for Tailscale mesh
    networking.firewall.allowedTCPPorts = [ 22000 ];
    networking.firewall.interfaces."tailscale0".allowedTCPPorts = [ 8384 ];
    networking.firewall.allowedUDPPorts = [
      22000
      21027
    ];

    # Impermanence persistence
    environment.persistence."/persist" =
      mkIf (config.layers.layer-10.system.config.impermanence.enable or false)
        {
          directories = optional (cfg.user == "syncthing") "/var/lib/syncthing";
          users.${cfg.user}.directories = [
            ".config/syncthing"
          ];
        };
  };
}
