{
  pkgs,
  lib,
  config,
  ...
}:
let
  cfg = config.layers.layer-60.gui.brave;
  inherit (cfg) dashboardUrl;
in
{
  options.layers.layer-60.gui.brave = {
    enable = lib.mkEnableOption "Brave Browser";

    dashboardUrl = lib.mkOption {
      type = lib.types.str;
      default = "http://luffy.nfp.nix:3007/";
      description = "Default homepage and new tab page URL for Brave";
    };
  };

  nixos = lib.mkIf cfg.enable {
    # System-wide Chromium / Brave enterprise policies
    environment.etc."brave/policies/managed/homepage.json".text = builtins.toJSON {
      HomepageLocation = dashboardUrl;
      HomepageIsNewTabPage = false;
      NewTabPageLocation = dashboardUrl;
      ShowHomeButton = true;
      RestoreOnStartup = 4;
      RestoreOnStartupURLs = [ dashboardUrl ];
    };

    environment.etc."chromium/policies/managed/homepage.json".text = builtins.toJSON {
      HomepageLocation = dashboardUrl;
      HomepageIsNewTabPage = false;
      NewTabPageLocation = dashboardUrl;
      ShowHomeButton = true;
      RestoreOnStartup = 4;
      RestoreOnStartupURLs = [ dashboardUrl ];
    };
  };

  home = lib.mkIf cfg.enable {
    programs.chromium = {
      enable = true;
      package = pkgs.brave;
      # Port 9223 avoids colliding with Spotify/Spicetify on 9222;
      # explicit user-data-dir keeps remote debugging active on Chromium 136+.
      commandLineArgs = [
        "--remote-debugging-port=9223"
        "--user-data-dir=/home/t0psh31f/.config/BraveSoftware/Brave-Browser"
      ];
      extensions =
        let
          ids = [
            "ficfmibkjjnpogdcfhfokmihanoldbfe" # File Icons for GitHub and GitLab
          ];
        in
        map (id: { inherit id; }) ids;
    };

    # User-level managed policy for Brave
    xdg.configFile."BraveSoftware/Brave-Browser/policies/managed/homepage.json".text = builtins.toJSON {
      HomepageLocation = dashboardUrl;
      HomepageIsNewTabPage = false;
      NewTabPageLocation = dashboardUrl;
      ShowHomeButton = true;
      RestoreOnStartup = 4;
      RestoreOnStartupURLs = [ dashboardUrl ];
    };

    xdg.configFile."chromium/policies/managed/homepage.json".text = builtins.toJSON {
      HomepageLocation = dashboardUrl;
      HomepageIsNewTabPage = false;
      NewTabPageLocation = dashboardUrl;
      ShowHomeButton = true;
      RestoreOnStartup = 4;
      RestoreOnStartupURLs = [ dashboardUrl ];
    };

    # Auto-sync Brave's DevTools websocket path into ~/.config/google-chrome/DevToolsActivePort
    # whenever Brave starts, so Antigravity /browser (--autoConnect) attaches seamlessly.
    systemd.user.services.brave-devtools-sync = {
      Unit = {
        Description = "Sync Brave DevToolsActivePort for chrome-devtools-mcp";
      };
      Service = {
        Type = "oneshot";
        ExecStart = "${pkgs.writeShellScript "brave-devtools-sync" ''
          for _ in 1 2 3 4 5; do
            WS_PATH=$(${pkgs.curl}/bin/curl -fsS --max-time 2 http://127.0.0.1:9223/json/version 2>/dev/null \
              | ${pkgs.jq}/bin/jq -r '.webSocketDebuggerUrl | sub("^ws://[^/]+"; "")' 2>/dev/null)
            if [ -n "$WS_PATH" ] && [ "$WS_PATH" != "null" ]; then
              mkdir -p "$HOME/.config/google-chrome"
              printf "9223\n%s\n" "$WS_PATH" > "$HOME/.config/google-chrome/DevToolsActivePort"
              exit 0
            fi
            sleep 1
          done
        ''}";
      };
    };

    systemd.user.paths.brave-devtools-sync = {
      Unit = {
        Description = "Watch Brave profile lock to refresh DevToolsActivePort";
      };
      Path = {
        PathChanged = "%h/.config/BraveSoftware/Brave-Browser/SingletonCookie";
        Unit = "brave-devtools-sync.service";
      };
      Install = {
        WantedBy = [ "graphical-session.target" ];
      };
    };
  };
}
