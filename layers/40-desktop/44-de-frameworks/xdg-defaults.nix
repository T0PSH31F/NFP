# XDG Defaults — Declarative user directories, MIME associations, and AppImage desktop entry
# Desktop-gated replacement for legacy 50-entry/core.nix.
{
  config,
  lib,
  pkgs,
  osConfig ? config,
  ...
}:
let
  cfg =
    osConfig.layers.layer-40.desktop.frameworks.xdg-defaults
      or config.layers.layer-40.desktop.frameworks.xdg-defaults or { };
  hasDesktopTag = builtins.elem "desktop" (osConfig.machine.tags or config.machine.tags or [ ]);
  enabled = cfg.enable or hasDesktopTag;

  guiCfg = osConfig.layers.layer-60.gui or { };
  sysCfg = osConfig.layers.layer-10.system or { };

  hasBrave = guiCfg.brave.enable or false;
  hasMpv = guiCfg.mpv.enable or false;
  hasGaming = guiCfg.gaming.enable or false;
  hasAppImage = sysCfg.appimage.enable or false;

  browserDesktop = if hasBrave then "brave-browser.desktop" else "librewolf.desktop";
  mediaDesktop = if hasMpv then "mpv.desktop" else "vlc.desktop";
  imageDesktop = if hasMpv then "mvi.desktop" else "feh.desktop";
  homeDir = config.home.homeDirectory;
  mapMime = target: types: lib.genAttrs types (_: target);
in
{
  config = lib.mkIf enabled {
    xdg = {
      enable = true;
      configFile."mimeapps.list".force = true;

      userDirs = {
        enable = true;
        setSessionVariables = true;
        createDirectories = true;
        desktop = "${homeDir}/Desktop";
        documents = "${homeDir}/Documents";
        download = "${homeDir}/Downloads";
        music = "${homeDir}/Music";
        pictures = "${homeDir}/Pictures";
        projects = "${homeDir}/Projects";
        publicShare = null;
        templates = null;
        videos = "${homeDir}/Videos";
        extraConfig = {
          GAMES = "${homeDir}/Games";
          FLATPAKS = "${homeDir}/Flatpaks";
          APPIMAGES = "${homeDir}/Appimages";
          CLAN = "${homeDir}/Clan";
          ICONS = "${homeDir}/.icons";
          CURSORS = "${homeDir}/.cursors";
          THEMES = "${homeDir}/.themes";
          AGENTS = "${homeDir}/Agents";
        };
      };

      desktopEntries = lib.optionalAttrs hasAppImage {
        appimage-run = {
          name = "AppImage Runner";
          comment = "Run AppImage files natively on NixOS";
          exec = "${pkgs.appimage-run}/bin/appimage-run %u";
          terminal = false;
          categories = [ "Utility" ];
          mimeType = [
            "application/x-iso9660-appimage"
            "application/x-appimage"
            "application/x-executable-appimage"
          ];
        };
      };

      mimeApps = {
        enable = true;
        defaultApplications =
          mapMime mediaDesktop [
            "audio/mpeg"
            "audio/mp3"
            "audio/x-mp3"
            "audio/flac"
            "audio/x-flac"
            "audio/wav"
            "audio/x-wav"
            "audio/ogg"
            "audio/opus"
            "audio/aac"
            "audio/m4a"
            "audio/x-m4a"
            "audio/mp4"
            "audio/x-matroska"
            "video/mp4"
            "video/x-matroska"
            "video/webm"
            "video/avi"
            "video/quicktime"
          ]
          // mapMime imageDesktop [
            "image/jpeg"
            "image/png"
            "image/gif"
            "image/webp"
            "image/svg+xml"
          ]
          // mapMime "org.gnome.FileRoller.desktop" [
            "application/zip"
            "application/x-zip-compressed"
            "application/x-rar"
            "application/vnd.rar"
            "application/x-tar"
            "application/x-compressed-tar"
            "application/gzip"
            "application/x-gnutar"
            "application/x-7z-compressed"
            "application/x-xz"
            "application/x-xz-compressed-tar"
            "application/x-bzip2"
            "application/x-bzip-compressed-tar"
          ]
          // mapMime "org.pwmt.zathura.desktop" [
            "application/pdf"
            "application/epub+zip"
            "application/x-mobipocket-ebook"
            "application/x-mobi8-ebook"
            "application/vnd.amazon.mobi8-ebook"
            "application/x-azw"
            "application/x-azw3"
            "application/x-cbz"
            "application/x-cbr"
            "application/x-fictionbook+xml"
          ]
          // mapMime "org.gnome.gedit.desktop" [
            "text/plain"
            "text/markdown"
          ]
          // mapMime browserDesktop [
            "text/html"
            "application/xhtml+xml"
            "x-scheme-handler/http"
            "x-scheme-handler/https"
          ]
          // {
            "inode/directory" = "org.kde.dolphin.desktop";
          }
          // lib.optionalAttrs hasAppImage (
            mapMime "appimage-run.desktop" [
              "application/x-iso9660-appimage"
              "application/x-appimage"
              "application/x-executable-appimage"
            ]
          )
          // lib.optionalAttrs hasGaming (
            mapMime "com.usebottles.bottles.desktop" [
              "application/x-ms-dos-executable"
              "application/x-msi"
              "application/x-msdownload"
              "application/x-wine-extension-exe"
              "application/x-dosexec"
              "application/vnd.microsoft.portable-executable"
            ]
          );

        associations.added = {
          "application/pdf" = [
            "org.pwmt.zathura.desktop"
            "rocks.koreader.koreader.desktop"
          ];
          "application/epub+zip" = [
            "org.pwmt.zathura.desktop"
            "rocks.koreader.koreader.desktop"
          ];
          "text/html" = lib.optionals hasBrave [ "brave-browser.desktop" ] ++ [ "librewolf.desktop" ];
        }
        // lib.optionalAttrs hasMpv (
          mapMime
            [ "mvi.desktop" ]
            [
              "image/jpeg"
              "image/png"
            ]
        );
      };
    };
  };
}
