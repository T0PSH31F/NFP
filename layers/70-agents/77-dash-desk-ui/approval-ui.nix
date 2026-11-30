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
    (config.layers.layer-40.desktop.umbriel.enable or false)
    || (config.layers.layer-40.desktop.hyprland.enable or false)
    || (config.layers.layer-40.desktop.niri.enable or false);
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
        ExecStart = "${approvalBin}/bin/nfp-approval-ui";
        Restart = "on-failure";
        RestartSec = 5;
      };
    };
  };
}
