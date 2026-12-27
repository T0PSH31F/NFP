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
  primaryUser = config.layers.meta.primaryUser or "t0psh31f";
  commandCenterPort = config.layers.layer-77.agent-oversight.port or 3102;
  gateUrl =
    if (config.layers.layer-77.agent-oversight.enable or false) then
      "http://127.0.0.1:${toString commandCenterPort}"
    else
      "http://${config.layers.meta.fleetAddresses.luffy or "luffy.nfp.nix"}:${toString commandCenterPort}";
  approvalBin = pkgs.writeShellScriptBin "nfp-approval-ui" ''
    export ZENITY_BIN="${pkgs.zenity}/bin/zenity"
    export NOTIFY_SEND_BIN="${pkgs.libnotify}/bin/notify-send"
    export COMMAND_CENTER_URL="''${COMMAND_CENTER_URL:-${gateUrl}}"
    export NFP_GATE_URL="''${NFP_GATE_URL:-${gateUrl}}"
    export PATH="/etc/profiles/per-user/${primaryUser}/bin:/run/current-system/sw/bin:${
      lib.makeBinPath [
        pkgs.libnotify
        pkgs.xdg-utils
        pkgs.zenity
      ]
    }:$PATH"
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
