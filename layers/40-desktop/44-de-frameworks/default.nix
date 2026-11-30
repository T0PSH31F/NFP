{ lib, ... }:
{
  options.layers.layer-40.desktop.frameworks = {
    enable = lib.mkOption {
      type = lib.types.bool;
      default = true;
      description = "Enable desktop frameworks";
    };

    portals = {
      enable = lib.mkEnableOption "Desktop portals for Wayland compositors";
      extraPortals = lib.mkOption {
        type = lib.types.listOf lib.types.package;
        default = [ ];
        description = "Additional XDG desktop portals to enable";
      };
    };

    vicinae = {
      enable = lib.mkEnableOption "Vicinae launcher";
    };

    which-key = {
      enable = lib.mkEnableOption "wlr-which-key visual keybinding popup (Vimjoyer vid74)";
    };

    xdg-defaults = {
      enable = lib.mkEnableOption "Declarative XDG user directories and MIME defaults";
    };
  };

  imports = [
    ./portals.nix
  ];

  home = {
    imports = [
      ./vicinae.nix
      ./which-key.nix
      ./xdg-defaults.nix
    ];
  };
}
