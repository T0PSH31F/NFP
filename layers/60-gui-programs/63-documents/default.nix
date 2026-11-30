{
  config,
  lib,
  pkgs,
  mkDendriticModule,
  ...
}:
let
  cfg = config.layers.layer-60.gui.documents;
in
{
  imports = [
    (mkDendriticModule "obsidian" ./obsidian.nix)
    (mkDendriticModule "zathura" ./zathura.nix)
  ];

  options.layers.layer-60.gui.documents = {
    enable = lib.mkEnableOption "Documents, Publishing & Desktop utilities";
  };

  nixos = lib.mkIf cfg.enable {
    layers.layer-60.gui.obsidian.enable = lib.mkDefault true;
  };

  home = lib.mkIf cfg.enable {
    home.packages = with pkgs; [
      libreoffice
      pandoc
      pdfmm
      texliveFull
      scribus
      sigil
      z-library-desktop
      webull-desktop
      hicolor-icon-theme
    ];
  };
}
