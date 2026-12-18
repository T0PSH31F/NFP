{
  config,
  lib,
  pkgs,
  ...
}:
let
  cfg = config.layers.layer-60.gui.xplorer;
in
{
  options.layers.layer-60.gui.xplorer = {
    enable = lib.mkEnableOption "Xplorer modern file manager";

    package = lib.mkOption {
      type = lib.types.package;
      default = pkgs.xplorer;
      description = "Xplorer package to install";
    };
  };

  nixos = lib.mkIf cfg.enable {
    environment.systemPackages = [ cfg.package ];
  };
}
