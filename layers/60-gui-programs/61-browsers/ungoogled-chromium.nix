{
  pkgs,
  lib,
  config,
  ...
}:
{
  options.layers.layer-60.gui.browsers.ungoogled-chromium = {
    enable = lib.mkEnableOption "Ungoogled Chromium browser";
  };

  home = lib.mkIf config.layers.layer-60.gui.browsers.ungoogled-chromium.enable {
    home.packages = [ pkgs.ungoogled-chromium ];
  };
}
