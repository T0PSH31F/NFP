# Quickshell Companion HUD for Noctalia v5
# Provides a 3D gyroscope-contained plasma/will-o-wisp orb, mechanical folding
# left/right 25% drawers, PipeWire SFX feedback, and Noctalia palette sync.
{
  config,
  lib,
  pkgs,
  osConfig ? config,
  ...
}:
let
  noctaliaCfg = osConfig.layers.layer-40.desktop.noctalia;
  cfg = noctaliaCfg.hud;
  isEnabled = noctaliaCfg.enable && cfg.enable;

  ntfyEnabledLocal = osConfig.layers.layer-20.services.config.ntfy-sh.enable or false;
  ntfyPort = osConfig.layers.layer-20.services.config.ntfy-sh.port or 8099;
  tailnetDomain =
    osConfig.layers.meta.tailnetDomain or osConfig.services.headscale-server.baseDomain or "nfp.nix";
  ntfyBaseUrl =
    if ntfyEnabledLocal then
      "http://127.0.0.1:${toString ntfyPort}"
    else
      "https://ntfy.${tailnetDomain}";

  routerEndpoints = osConfig.layers.layer-78.llm-routers.endpoints or { };
  extremeRouterUrl = routerEndpoints.extremeRouter or "http://127.0.0.1:20128";
  omniRouteUrl = routerEndpoints.omniRoute or "http://127.0.0.1:20129";
  luffyHost = osConfig.layers.meta.fleetAddresses.luffy or "luffy.${tailnetDomain}";
  isBrainLocal = osConfig.services.ai-services.brain-service.enable or false;
  isWhisperLocal = osConfig.services.wyoming-services.enable or false;
  isLangfuseLocal = osConfig.layers.layer-73.langfuse.enable or (osConfig.services.langfuse.enable or false);
  brainUrl = if isBrainLocal then "http://127.0.0.1:8010" else "http://${luffyHost}:8010";
  langfuseUrl = if isLangfuseLocal then "http://127.0.0.1:3005" else "http://${luffyHost}:3005";
  wyomingHost = if isWhisperLocal then "127.0.0.1" else luffyHost;
  isMatrixLocal = osConfig.services.matrix-synapse.enable or false;
  matrixUrl = if isMatrixLocal then "http://127.0.0.1:8008" else "http://${luffyHost}:8008";
  matrixDomain =
    if isMatrixLocal then
      (osConfig.services.matrix-synapse.settings.server_name or "matrix.lovelain.lol")
    else
      "matrix.lovelain.lol";
  elementUrl = "https://element.lovelain.lol";

  hudBackend = pkgs.writeShellScriptBin "nfp-hud-state" ''
    export PATH="${
      lib.makeBinPath [
        pkgs.pipewire
        pkgs.libsecret
        pkgs.xdg-utils
        pkgs.systemd
      ]
    }:$PATH"
    export NTFY_BASE_URL="''${NTFY_BASE_URL:-${ntfyBaseUrl}}"
    export EXTREME_ROUTER_URL="''${EXTREME_ROUTER_URL:-${extremeRouterUrl}}"
    export OMNIROUTE_URL="''${OMNIROUTE_URL:-${omniRouteUrl}}"
    export BRAIN_URL="''${BRAIN_URL:-${brainUrl}}"
    export LANGFUSE_URL="''${LANGFUSE_URL:-${langfuseUrl}}"
    export WYOMING_WHISPER_HOST="''${WYOMING_WHISPER_HOST:-${wyomingHost}}"
    export MATRIX_URL="''${MATRIX_URL:-${matrixUrl}}"
    export MATRIX_DOMAIN="''${MATRIX_DOMAIN:-${matrixDomain}}"
    export ELEMENT_URL="''${ELEMENT_URL:-${elementUrl}}"
    exec ${pkgs.python3}/bin/python3 ${./quickshell-hud/hud-backend.py} "$@"
  '';

  hudAssets =
    pkgs.runCommand "nfp-quickshell-hud-assets"
      {
        nativeBuildInputs = [
          pkgs.qt6.qtshadertools
          pkgs.python3
        ];
      }
      ''
        mkdir -p $out/share/quickshell/hud/shaders $out/share/quickshell/hud/sfx
        qsb --qt6 -o $out/share/quickshell/hud/shaders/gyro_orb.frag.qsb ${./quickshell-hud/shaders/gyro_orb.frag}
        python3 ${./quickshell-hud/gen_sfx.py} $out/share/quickshell/hud/sfx
      '';

  hudQmlDir = pkgs.runCommand "nfp-quickshell-hud-qml" { } ''
    mkdir -p $out
    cp ${./quickshell-hud}/*.qml $out/
  '';

  isHyprland =
    let
      exp = osConfig.layers.desktop.experience or "none";
    in
    exp == "noctalia" || exp == "noctalia-hyprland";
in
{
  options.layers.layer-40.desktop.noctalia.hud = {
    enable = lib.mkOption {
      type = lib.types.bool;
      default = true;
      description = "Enable Quickshell 3D Gyroscope Orb & Mechanical Side Drawers HUD alongside Noctalia";
    };

    optimizeNoctaliaBars = lib.mkOption {
      type = lib.types.bool;
      default = true;
      description = ''
        Consolidate Noctalia's cramped side bars into the folding Quickshell drawers
        and leave a clean top-center cradle for the 3D gyroscope plasma orb.
      '';
    };

    liveEdit = lib.mkOption {
      type = lib.types.bool;
      default = true;
      description = ''
        Sync starter QML files into ~/.config/quickshell/hud/ as writable files so you can
        edit widgets live with automatic hot-reload while retaining Nix asset updates.
      '';
    };
  };

  nixos = lib.mkIf isEnabled {
    environment.systemPackages = [
      pkgs.quickshell
      pkgs.qt6.qtdeclarative
      hudBackend
    ];
  };

  home =
    { config, ... }:
    let
      hudDir = "${config.home.homeDirectory}/.config/quickshell/hud";
    in
    {
      config = lib.mkIf isEnabled {
        home.packages = [
          pkgs.quickshell
          pkgs.qt6.qtdeclarative
          hudBackend
        ];

        xdg.configFile = {
          "quickshell/hud/shaders/gyro_orb.frag.qsb".source =
            "${hudAssets}/share/quickshell/hud/shaders/gyro_orb.frag.qsb";
          "quickshell/hud/sfx".source = "${hudAssets}/share/quickshell/hud/sfx";
        }
        // lib.optionalAttrs (!cfg.liveEdit) {
          "quickshell/hud/shell.qml".source = "${hudQmlDir}/shell.qml";
          "quickshell/hud/ThemeState.qml".source = "${hudQmlDir}/ThemeState.qml";
          "quickshell/hud/BottomBarChassis.qml".source = "${hudQmlDir}/BottomBarChassis.qml";
          "quickshell/hud/GyroOrb.qml".source = "${hudQmlDir}/GyroOrb.qml";
          "quickshell/hud/SideDrawer.qml".source = "${hudQmlDir}/SideDrawer.qml";
          "quickshell/hud/RightAgentTabs.qml".source = "${hudQmlDir}/RightAgentTabs.qml";
          "quickshell/hud/LeftCommsMediaTabs.qml".source = "${hudQmlDir}/LeftCommsMediaTabs.qml";
        };

        home.activation.quickshellHudSync = lib.mkIf cfg.liveEdit (
          lib.hm.dag.entryAfter [ "writeBoundary" ] ''
            HUD_DIR="${hudDir}"
            REV_FILE="$HUD_DIR/.nix-rev"
            mkdir -p "$HUD_DIR"
            if [ ! -f "$REV_FILE" ] || [ "$(cat "$REV_FILE" 2>/dev/null)" != "${hudQmlDir}" ]; then
              cp -f "${hudQmlDir}"/*.qml "$HUD_DIR"/
              chmod u+w "$HUD_DIR"/*.qml
              printf '%s\n' "${hudQmlDir}" > "$REV_FILE"
            fi
          ''
        );

        # Ensure Noctalia's mutable state overlay (~/.local/state/noctalia/settings.toml)
        # does not re-apply an opaque bottom bar background/border over Quickshell's curved cutout.
        home.activation.noctaliaBottomBarCutout = lib.mkIf cfg.optimizeNoctaliaBars (
          lib.hm.dag.entryAfter [ "writeBoundary" ] ''
            STATE_TOML="${config.home.homeDirectory}/.local/state/noctalia/settings.toml"
            if [ -f "$STATE_TOML" ]; then
              ${pkgs.python3}/bin/python3 - "$STATE_TOML" <<'PYEOF'
import pathlib, re, sys, tomllib

p = pathlib.Path(sys.argv[1])
txt = p.read_text(encoding="utf-8")
header_m = re.search(r"(?m)^([ \t]*)\[bar\.bottom-bar\]\s*$", txt)
if header_m:
    indent = header_m.group(1)
    start = header_m.start()
    next_hdr = re.search(r"(?m)^[ \t]*\[", txt[header_m.end():])
    end = header_m.end() + next_hdr.start() if next_hdr else len(txt)
    blk = txt[start:end]

    desired = {
        "background_opacity": "0.0",
        "border_width": "0.0",
        "contact_shadow": "false",
        "shadow": "false",
        "compositor_blur": "false",
        "layer": '"overlay"',
        "center": "[]",
    }
    for key, val in desired.items():
        pat = rf"(?m)^([ \t]*){re.escape(key)}\s*=.*$"
        if re.search(pat, blk):
            blk = re.sub(pat, rf"\g<1>{key} = {val}", blk, count=1)
        else:
            blk = blk.rstrip("\n") + f"\n{indent}{key} = {val}\n"

    if not blk.endswith("\n\n"):
        blk = blk.rstrip("\n") + "\n\n"
    new_txt = txt[:start] + blk + txt[end:]
    if new_txt != txt:
        tomllib.loads(new_txt)
        p.write_text(new_txt, encoding="utf-8")
PYEOF
            fi
          ''
        );

        systemd.user.services.quickshell-hud = {
          Unit = {
            Description = "Quickshell 3D Gyroscope Orb & Mechanical Side Drawers HUD";
            After = [
              "graphical-session.target"
              "noctalia.service"
            ];
            PartOf = [ "graphical-session.target" ];
            Requisite = [ "graphical-session.target" ];
            ConditionEnvironment = "WAYLAND_DISPLAY";
          };
          Install = {
            WantedBy = [ "graphical-session.target" ];
          };
          Service = {
            ExecStart = "${pkgs.quickshell}/bin/quickshell -p ${hudDir}";
            Restart = "on-failure";
            RestartSec = 2;
            MemoryHigh = "512M";
            MemoryMax = "768M";
            Environment = [
              "PATH=${
                lib.makeBinPath [
                  pkgs.quickshell
                  pkgs.pipewire
                  pkgs.libsecret
                  pkgs.xdg-utils
                  pkgs.python3
                  pkgs.systemd
                  hudBackend
                ]
              }:/run/current-system/sw/bin"
              "NTFY_BASE_URL=${ntfyBaseUrl}"
              "EXTREME_ROUTER_URL=${extremeRouterUrl}"
              "OMNIROUTE_URL=${omniRouteUrl}"
              "BRAIN_URL=${brainUrl}"
              "LANGFUSE_URL=${langfuseUrl}"
              "WYOMING_WHISPER_HOST=${wyomingHost}"
              "MATRIX_URL=${matrixUrl}"
              "MATRIX_DOMAIN=${matrixDomain}"
              "ELEMENT_URL=${elementUrl}"
            ];
          };
        };

        wayland.windowManager.hyprland.settings = lib.mkIf isHyprland {
          bind = [
            "$mod, O, exec, qs -p ${hudDir} ipc call hud toggleRight"
            "$mod SHIFT, O, exec, qs -p ${hudDir} ipc call hud toggleLeft"
            "$mod ALT, O, exec, qs -p ${hudDir} ipc call hud toggleBoth"
            "$mod CTRL, O, exec, qs -p ${hudDir} ipc call hud cycleMode"
          ];
          layerrule = [
            "no_anim 1, match:namespace ^quickshell-hud-(orb|drawer|bottombar)$"
          ];
        };
      };
    };
}
