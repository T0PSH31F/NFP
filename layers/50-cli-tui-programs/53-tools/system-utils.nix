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
    home.packages = with pkgs; [
      bottom
      btop
      countryfetch
      cyberpunk-neon
      fastfetch
      ffmpeg
      gping
      gum
      htop
      hue-plus
      hueadm
      iftop
      iotop
      neohtop
      neowall
      openhue-cli
      razer-cli
      tailscale
      tmuxai
      # Added CLI utilities (with descriptions)
      kaggle # Kaggle API CLI for datasets, notebooks, and competitions
      firecrawl-cli # Firecrawl CLI for scraping and crawling web pages to Markdown
      rich-cli # Terminal renderer for Markdown, JSON, CSV, and syntax-highlighted files
      qbittorrent-cli # CLI client for managing qBittorrent torrents and settings
      notify-client # CLI notification client for sending notifications
      oci-cli # Oracle Cloud Infrastructure command-line interface
      magika-cli # Google Magika AI-powered file type detection CLI
      immich-cli # CLI for uploading and managing assets in Immich
      globe-cli # Interactive ASCII globe renderer in the terminal
      mov-cli # Terminal movie/media streaming CLI
      thunderbird-cli # Command-line interface for Thunderbird
      (lib.hiPrio (
        python3.withPackages (ps: [
          ps.dspy
          ps.rich
        ])
      )) # DSPy declarative LLM pipelines & Rich terminal formatting library
    ];
    programs = {
      rbw.enable = true;
      aria2.enable = true;
      aria2p.enable = true;
      pistol.enable = true;
    };
  };
}
