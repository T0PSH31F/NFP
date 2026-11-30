# Tier: 77-dash-desk-ui
# Module: approval-ui.nix
# Purpose: Wayland GTK4 pop-up approval gate dialogs for ~/.local/share/nfp-alerts/pending_approvals.
# Option Path: layers.layer-77.approval-ui
{
  config,
  lib,
  pkgs,
  ...
}:
with lib;
let
  cfg = config.layers.layer-77.approval-ui;
  hasDesktop =
    (config.layers.desktop.compositors.umbriel.enable or false)
    || (config.programs.hyprland.enable or false)
    || (config.services.displayManager.enable or false);
  approvalBin = pkgs.writeShellScriptBin "nfp-approval-ui" ''
    export ZENITY_BIN="${pkgs.zenity}/bin/zenity"
    exec ${pkgs.python3}/bin/python3 ${./approval-ui.py} "$@"
  '';
in
{
  options.layers.layer-77.approval-ui = {
    enable = mkOption {
      type = types.bool;
      default = hasDesktop;
      description = "Enable GTK4 pop-up approval gate watcher & reviewer (nfp-approval-ui).";
    };
  };

  config = mkIf cfg.enable {
    environment.systemPackages = [
      pkgs.zenity
      approvalBin
    ];

    systemd.user.services.nfp-approval-watcher = {
      description = "NFP Approval Gate Pop-up Watcher (zenity)";
      wantedBy = [ "graphical-session.target" ];
      after = [ "graphical-session.target" ];
      partOf = [ "graphical-session.target" ];
      serviceConfig = {
        ExecStart = "${approvalBin}/bin/nfp-approval-ui --serve";
        Restart = "on-failure";
        RestartSec = 5;
      };
    };

    networking.firewall.interfaces.tailscale0.allowedTCPPorts = [ 8108 ];

    nfp.services.approval-gate = {
      enable = true;
      host = config.networking.hostName;
      port = 8108;
      healthcheck = {
        enable = true;
        path = "/api/cards";
        expectedStatus = 200;
      };
      homepage = {
        enable = true;
        category = "luffy";
        order = 4;
        title = "Approval Gate Center";
        subtitle = "Human-in-the-Loop A2UI Sign-offs & KYC";
        icon = "mission-control";
        metric = {
          mode = "health-only";
        };
      };
    };
  };
}
