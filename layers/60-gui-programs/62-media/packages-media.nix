{
  config,
  lib,
  pkgs,
  inputs,
  ...
}:
let
  system = pkgs.stdenv.hostPlatform.system;
in
{
  options.layers.layer-60.gui.media-packages = {
    enable = lib.mkEnableOption "Media server packages";
  };

  config = lib.mkIf config.layers.layer-60.gui.media-packages.enable {
    environment.systemPackages = [
      pkgs.davinci-resolve
      # pkgs.deluge
      pkgs.ffmpeg
      pkgs.jellyfin-desktop
      pkgs.megabasterd
      pkgs.motrix
      pkgs.orca
      pkgs.qbittorrent
      pkgs.stremio-linux-shell
      pkgs.stremio-service # Local Stremio streaming backend service
      pkgs.galaxy-buds-client # Desktop client for Samsung Galaxy Buds configuration & telemetry
      pkgs.webtorrent_desktop
      pkgs.torrentstream
      pkgs.vlc-bittorrent
      pkgs.pirate-get
      pkgs.peerflix-server
      pkgs.spotdl
      pkgs.transmission_4
      pkgs.yt-dlp
      # Terminal media tools (not in nixpkgs — sourced from flake inputs)
      inputs.jerry.packages.${system}.default
      inputs.lobster.packages.${system}.default
      inputs.luffy.packages.${system}.default
    ];
  };
}
