# desktop — graphical hardware features, bluetooth, automount, portals
# Tags-as-data: all config gated by tag membership.
{ config, lib, ... }:
{
  config = lib.mkIf (builtins.elem "desktop" config.machine.tags) {
    hardware.audio.pipewire.enable = lib.mkDefault true;
    layers = {
      layer-10.system = {
        flatpak.enable = lib.mkDefault true;
        appimage.enable = lib.mkDefault true;
        peripherals = {
          automount.enable = lib.mkDefault true;
          bluetooth.enable = lib.mkDefault true;
        };
      };
      layer-72.voice.hyprwhspr.enable = lib.mkDefault true;
      layer-30.theming = {
        cursor.enable = lib.mkDefault true;
        gtk.enable = lib.mkDefault true;
        qt.enable = lib.mkDefault true;
        sfx.enable = lib.mkDefault true;
      };
      layer-40.desktop = {
        frameworks = {
          portals.enable = lib.mkDefault true;
          which-key.enable = lib.mkDefault true;
          vicinae.enable = lib.mkDefault true;
          xdg-defaults.enable = lib.mkDefault true;
        };
      };
      desktop.experience = lib.mkDefault "noctalia";
      layer-50 = {
        cli = {
          terminal-toys.enable = lib.mkDefault true;
          yazelix-nova.enable = lib.mkDefault true;
        };
        home.cli.services.rclone.enable = lib.mkDefault true;
      };
      layer-60.gui = {
        gedit.enable = lib.mkDefault true;
        communication.enable = lib.mkDefault true;
        documents.enable = lib.mkDefault true;
        feh.enable = lib.mkDefault true;
        kodi.enable = lib.mkDefault true;
        librewolf.enable = lib.mkDefault true;
        mopidy.enable = lib.mkOptionDefault false;
        spicetify.enable = lib.mkDefault true;
        media-packages.enable = lib.mkDefault true;
        vlc.enable = lib.mkDefault true;
        wl_shimeji.enable = lib.mkDefault false;
        xplorer.enable = lib.mkDefault true;
        lmms.enable = lib.mkDefault true;
        browsers.thunderbird.enable = lib.mkDefault true;
      };
    };
  };
}
