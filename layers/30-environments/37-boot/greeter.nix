{
  config,
  lib,
  pkgs,
  inputs,
  ...
}:
with lib;
let

  # Experience-coupled greeter auto-derivation:
  #   - noctalia-*         → noctalia-greeter   (native Noctalia login screen)
  #   - nixarchy-rise      → nixarchy-greeter   (Omarchy's own DM)
  #   - headless-console   → tuigreet
  #   - none               → tuigreet
  #   - everything else    → sddm-astronaut     (eye-candy Qt6 fallback)
  derivedType = config.layers.desktop.derivedGreeter or "sddm-astronaut";
in
{
  imports = [
    inputs.noctalia-greeter.nixosModules.default
  ];

  options.layers.layer-30.theming.themes.greeter = {
    # Greeter selection — mutually exclusive. Defaults to experience-derived value.
    type = lib.mkOption {
      type = lib.types.enum [
        "noctalia-greeter"
        "nixarchy-greeter"
        "sddm-astronaut"
        "sddm" # legacy alias for plain SDDM without astronaut theme
        "greetd" # regreet-in-cage
        "regreet-wayland" # ReGreet Wayland greeter
        "tuigreet"
      ];
      default = derivedType;
      description = ''
        Which login greeter to use. Defaults to the value auto-derived from
        layers.desktop.experience so each desktop environment gets its own
        native login screen:
          noctalia-*       → noctalia-greeter
          nixarchy-rise    → nixarchy-greeter
          micro-smol-ai    → tuigreet
          headless-console → tuigreet
          everything else  → sddm-astronaut
        Override here only to decouple from the experience default.
      '';
    };

    greetd = {
      background = lib.mkOption {
        type = lib.types.path;
        default = ../../00-cyberia/02-assets/sddm_background/thousand-sunny-poster.png;
        description = "Path to the background image for ReGreet (greetd only)";
      };
    };

    noctalia-greeter = {
      session = lib.mkOption {
        type = lib.types.str;
        default =
          let
            comp = config.layers.desktop.noctalia.defaultCompositor or "hyprland";
          in
          if comp == "hyprland" then
            "hyprland-uwsm"
          else if comp == "niri" then
            "niri-uwsm"
          else
            "umbriel-uwsm";
        description = "Default session to launch (hyprland-uwsm, niri-uwsm, umbriel-uwsm, etc.)";
      };
    };

    sddm-astronaut = {
      videoTheme = lib.mkOption {
        type = lib.types.enum [
          "thousand-sunny"
          "one-piece-skull"
          "zoro-swords"
          "custom"
        ];
        default = "thousand-sunny";
        description = "Curated video loop presets (thousand-sunny, one-piece-skull, zoro-swords, custom)";
      };
      videoBackground = lib.mkOption {
        type = lib.types.nullOr lib.types.path;
        default = null;
        description = ''
          Path to a custom video file for the SDDM Astronaut background loop.
          Supports .mp4 / .webm. Used when videoTheme is "custom".
        '';
      };
      staticBackground = lib.mkOption {
        type = lib.types.path;
        default = ../../00-cyberia/02-assets/sddm_background/thousand-sunny-poster.png;
        description = "Static image fallback when videoBackground is null.";
      };
    };
  };

  config =
    let
      cfg = config.layers.layer-30.theming.themes.greeter;
      resolvedVideoBackground =
        if cfg.sddm-astronaut.videoTheme == "one-piece-skull" then
          ../../00-cyberia/02-assets/sddm_background/one-piece-skull.1920x1080.mp4
        else if cfg.sddm-astronaut.videoTheme == "zoro-swords" then
          ../../00-cyberia/02-assets/sddm_background/zoro-swords.mp4
        else if cfg.sddm-astronaut.videoTheme == "thousand-sunny" then
          ../../00-cyberia/02-assets/sddm_background/thousand-sunny.mp4
        else
          cfg.sddm-astronaut.videoBackground;
      # SDDM's upstream wayland-session ends with unquoted `exec $@`, which
      # word-splits desktop Exec= args containing spaces (e.g. uwsm -C "...").
      sddmWaylandSession = pkgs.runCommand "sddm-wayland-session" { } ''
        sed 's|^exec \$@$|if [ "$#" -eq 1 ]; then eval "exec $1"; else exec "$@"; fi|' \
          ${pkgs.kdePackages.sddm}/share/sddm/scripts/wayland-session > $out
        chmod +x $out
      '';
    in
    lib.mkMerge [
      # ── Noctalia Greeter ──────────────────────────────────────────────
      (mkIf (cfg.type == "noctalia-greeter") {
        users = {
          users.greeter = {
            isSystemUser = true;
            group = "greeter";
            extraGroups = [
              "video"
              "render"
              "input"
              "tty"
              "seat"
            ];
          };
          groups.greeter = { };
        };

        services = {
          seatd = {
            enable = true;
            group = "video";
          };

          greetd.settings.default_session.user = "greeter";

          displayManager.noctalia-greeter = {
            enable = true;
            package = (pkgs.callPackage "${inputs.noctalia-greeter}/nix/package.nix" { }).overrideAttrs (old: {
              nativeBuildInputs = (old.nativeBuildInputs or [ ]) ++ [ pkgs.linuxHeaders ];
              buildInputs = (old.buildInputs or [ ]) ++ [
                pkgs.linuxHeaders
                pkgs.util-linux.lib
                (lib.getLib pkgs.libselinux)
              ];
            });
            greeter-args = "--session ${cfg.noctalia-greeter.session}";
            settings = {
              cursor = {
                theme = config.layers.layer-30.theming.cursor.theme or "Bibata-Rainbow-Modern";
                size = config.layers.layer-30.theming.cursor.size or 24;
                path = "/run/current-system/sw/share/icons";
              };
              keyboard = {
                layout = "us";
              };
              appearance = {
                password_style = "random";
                wallpaper = {
                  path = "${../../00-cyberia/02-assets/sddm_background/thousand-sunny-poster.png}";
                };
              };
            };
          };
        };

        security.polkit.extraConfig = ''
          polkit.addRule(function(action, subject) {
            if (
              action.id === "org.noctalia.greeter.sync-appearance" &&
              subject.local &&
              subject.active &&
              subject.isInGroup("wheel")
            ) {
              return polkit.Result.YES;
            }
          });
        '';

        environment.systemPackages = [
          pkgs.bibata-cursors
        ];
      })

      # ── Nixarchy Greeter ──────────────────────────────────────────────
      # Omarchy 4.x ships its own greetd wrapper; we invoke it via tuigreet
      # on the Omarchy session path as a fallback until nixarchy exposes its
      # own NixOS greeter module.
      (mkIf (cfg.type == "nixarchy-greeter") {
        services.greetd = {
          enable = true;
          settings = {
            default_session = {
              command = "${pkgs.tuigreet}/bin/tuigreet -u t0psh31f --time --remember --remember-session --asterisks --sessions /run/current-system/sw/share/wayland-sessions --session-wrapper 'uwsm start'";
              user = "greeter";
            };
          };
        };
        users.users.greeter = {
          isSystemUser = true;
          group = "greeter";
          extraGroups = [
            "video"
            "render"
            "input"
            "tty"
          ];
        };
        users.groups.greeter = { };
      })

      # ── SDDM Astronaut (Eye-Candy Qt6 — default for non-native DEs) ───
      (mkIf (cfg.type == "sddm-astronaut") {
        services.displayManager.sddm = {
          enable = true;
          enableHidpi = true;
          wayland = {
            enable = true;
            compositor = "weston";
          };
          package = pkgs.kdePackages.sddm;
          extraPackages = with pkgs; [
            kdePackages.qtmultimedia
            gst_all_1.gstreamer
            gst_all_1.gst-plugins-base
            gst_all_1.gst-plugins-good
            gst_all_1.gst-plugins-bad
            gst_all_1.gst-libav
          ];
          settings = {
            General.GreeterEnvironment = "QT_ENABLE_HIGHDPI_SCALING=1,QT_SCALE_FACTOR_ROUNDING_POLICY=PassThrough";
            Wayland.SessionCommand = "${sddmWaylandSession}";
          };
          theme = "sddm-astronaut-theme";
        };

        environment.systemPackages = [
          (
            (pkgs.sddm-astronaut.override {
              themeConfig = {
                ScreenWidth = "";
                ScreenHeight = "";
                FontSize = "";
                CropBackground = "true";
                BackgroundPlaceholder = "Backgrounds/nfp-poster.png";
                Background =
                  if resolvedVideoBackground != null then
                    "Backgrounds/nfp-video.mp4"
                  else
                    "Backgrounds/nfp-poster.png";
              };
            }).overrideAttrs
              (old: {
                postInstall =
                  (old.postInstall or "")
                  + ''
                    mkdir -p "$out/share/sddm/themes/sddm-astronaut-theme/Backgrounds"
                    chmod u+w "$out/share/sddm/themes/sddm-astronaut-theme/Backgrounds"
                    ln -sf ${cfg.sddm-astronaut.staticBackground} "$out/share/sddm/themes/sddm-astronaut-theme/Backgrounds/nfp-poster.png"
                  ''
                  + lib.optionalString (resolvedVideoBackground != null) ''
                    ln -sf ${resolvedVideoBackground} "$out/share/sddm/themes/sddm-astronaut-theme/Backgrounds/nfp-video.mp4"
                  '';
              })
          )
        ];
      })

      # ── SDDM (legacy plain, no astronaut theme) ───────────────────────
      (mkIf (cfg.type == "sddm") {
        services.xserver.enable = true;
        services.displayManager.sddm = {
          enable = true;
          wayland.enable = true;
          settings.Wayland.SessionCommand = "${sddmWaylandSession}";
        };
      })

      # ── Greetd + ReGreet in cage (regreet-wayland) ─────────────────────
      (mkIf (cfg.type == "greetd" || cfg.type == "regreet-wayland") {
        users.users.greeter = {
          isSystemUser = true;
          group = "greeter";
          extraGroups = [
            "video"
            "render"
            "input"
            "tty"
          ];
        };
        users.groups.greeter = { };

        services.displayManager.regreet = {
          enable = true;
          cageArgs = [ "-s" ];
          settings = {
            background = {
              path = toString cfg.greetd.background;
              fit = "Cover";
            };
            GTK = lib.mkDefault {
              icon_theme_name = "candy-icons";
              theme_name = "adw-gtk3-dark";
            };
          };
        };
      })

      # ── Tuigreet (TTY console — micro-host / headless) ────────────────
      (mkIf (cfg.type == "tuigreet") {
        services.greetd = {
          enable = true;
          settings = {
            default_session = {
              command = "${pkgs.tuigreet}/bin/tuigreet -u t0psh31f --time --remember --remember-session --asterisks --sessions /run/current-system/sw/share/wayland-sessions";
              user = "greeter";
            };
          };
        };
      })
    ];
}
