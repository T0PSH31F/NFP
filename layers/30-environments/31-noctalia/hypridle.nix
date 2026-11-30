# hypridle — DPMS screen-off for Hyprland (replaces noctalia's buggy idle)
#
# Noctalia's native idle system triggers DPMS screen-off internally, but on
# Intel Iris Xe (Alder Lake) the Wayland compositor connection breaks when
# the display wakes, causing noctalia to crash with "Broken pipe" and kill
# all running programs. hypridle is Hyprland-native and handles DPMS
# transitions cleanly without the connection-breaking behaviour.
{
  osConfig ? config,
  config,
  lib,
  pkgs,
  ...
}:
let
  cfg = osConfig.layers.layer-40.desktop.noctalia;
  idleCfg =
    cfg.idle or {
      enable = true;
      dpmsTimeout = 900;
      lockTimeout = 840;
      dpmsIgnoreAc = false;
      lockIgnoreAc = false;
    };
  mkDpmsCmd =
    state: guardAc:
    "${pkgs.writeShellScript "hypridle-dpms-${state}" ''
      ${lib.optionalString guardAc ''
        # If AC power supply is online, do not shut display off
        if [ -d /sys/class/power_supply ] && ${pkgs.gnugrep}/bin/grep -q 1 /sys/class/power_supply/*/online 2>/dev/null; then
          exit 0
        fi
      ''}
      if ${pkgs.procps}/bin/pgrep -x umbriel >/dev/null 2>&1; then
        /run/current-system/sw/bin/umbriel msg dpms-${state}
      else
        ${pkgs.hyprland}/bin/hyprctl dispatch "hl.dsp.dpms('${state}')" 2>/dev/null || ${pkgs.hyprland}/bin/hyprctl dispatch dpms ${state}
      fi
    ''}";
  dpmsOffCmd = mkDpmsCmd "off" (idleCfg.dpmsIgnoreAc or false);
  dpmsOnCmd = mkDpmsCmd "on" false;
  lockCmd =
    if idleCfg.lockIgnoreAc or false then
      "${pkgs.writeShellScript "hypridle-lock" ''
        # If AC power supply is online, do not lock session
        if [ -d /sys/class/power_supply ] && ${pkgs.gnugrep}/bin/grep -q 1 /sys/class/power_supply/*/online 2>/dev/null; then
          exit 0
        fi
        loginctl lock-session
      ''}"
    else
      "loginctl lock-session";
in
{
  config =
    lib.mkIf
      (
        cfg.enable
        && (cfg.backend == "hyprland" || cfg.backend == "both" || cfg.backend == "all")
        && idleCfg.enable
      )
      {
        home.packages = [ pkgs.hypridle ];

        xdg.configFile."hypr/hypridle.conf" = {
          text = ''
                    # hypridle — idle management for Hyprland
                    #
                    # Replaces noctalia's built-in idle handler which caused DPMS-related
                    # Wayland crashes on Intel Iris Xe. See layers/40-desktop/43-noctalia/hypridle.nix.

                    general {
                        lock_cmd = pidof hyprlock || hyprlock
                        before_sleep_cmd = loginctl lock-session
                        after_sleep_cmd = ${dpmsOnCmd}
                    }
            ${lib.optionalString (idleCfg.dpmsTimeout != null) ''

              listener {
                  timeout = ${toString idleCfg.dpmsTimeout}
                  on-timeout = ${dpmsOffCmd}
                  on-resume = ${dpmsOnCmd}
              }
            ''}
            ${lib.optionalString (idleCfg.lockTimeout != null) ''

              listener {
                  timeout = ${toString idleCfg.lockTimeout}
                  on-timeout = ${lockCmd}
              }
            ''}
          '';
        };

        systemd.user.services.hypridle = {
          Unit = {
            Description = "Hyprland idle daemon (DPMS + lock)";
            Documentation = "https://github.com/hyprwm/hypridle";
            PartOf = [ "graphical-session.target" ];
            After = [ "graphical-session.target" ];
          };
          Service = {
            Type = "simple";
            ExecStart = "${pkgs.hypridle}/bin/hypridle";
            Restart = "on-failure";
            RestartSec = "5s";
          };
          Install = {
            WantedBy = [ "graphical-session.target" ];
          };
        };
      };
}
