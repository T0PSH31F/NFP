{
  config,
  lib,
  pkgs,
  ...
}:
let
  cfg = config.layers.layer-50.cli;
in
{
  home = lib.mkIf cfg.enable {
    programs.gpg = {
      enable = true;
      homedir = "${config.users.users.${config.layers.meta.primaryUser}.home}/.local/share/gnupg";
    };
    services.gpg-agent = {
      enable = true;
      pinentry.package = pkgs.pinentry-gnome3;
      enableSshSupport = false;
    };
  };
}
