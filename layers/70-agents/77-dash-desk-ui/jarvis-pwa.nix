# Tier: 77-dash-desk-ui
# Module: jarvis-pwa.nix
# Purpose: Jarvis Web PWA Shell & Split-Workspace Command Center (:8096).
{
  config,
  lib,
  pkgs,
  ...
}:
let
  cfg = config.jarvis;
  enabled = cfg.enable && cfg.pwa.enable;
  pwaBin = pkgs.writeShellScriptBin "jarvis-pwa" ''
    export JARVIS_PWA_PORT="${toString cfg.pwa.port}"
    export JARVIS_PRODUCT_NAME=${lib.escapeShellArg cfg.branding.productName}
    export JARVIS_PRIMARY_COLOR=${lib.escapeShellArg cfg.branding.primaryColor}
    export JARVIS_SUPPORT_CONTACT=${lib.escapeShellArg cfg.branding.supportContact}
    exec ${pkgs.python3}/bin/python3 ${./jarvis-pwa.py} "$@"
  '';
in
{
  config = lib.mkIf enabled {
    environment.systemPackages = [ pwaBin ];
    networking.firewall.interfaces.tailscale0.allowedTCPPorts = [ cfg.pwa.port ];

    systemd.user.services.jarvis-pwa = {
      description = "Jarvis Web PWA Command Center";
      wantedBy = [ "graphical-session.target" ];
      after = [ "graphical-session.target" ];
      serviceConfig = {
        ExecStart = "${pwaBin}/bin/jarvis-pwa";
        Restart = "on-failure";
        RestartSec = 5;
      };
    };
  };
}
