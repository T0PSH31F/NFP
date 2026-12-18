{ config, lib, ... }:
let
  cfg = config.layers.layer-50.cli;
  # This module is evaluated against the NixOS-level config (dendritic),
  # so xdg.* home paths are built from the primary user's home directory.
  homeDir = config.users.users.${config.layers.meta.primaryUser}.home;
  xdgConfig = "${homeDir}/.config";
  xdgData = "${homeDir}/.local/share";
  xdgState = "${homeDir}/.local/state";
  xdgCache = "${homeDir}/.cache";
in
{
  home = lib.mkIf cfg.enable {
    home.sessionVariables = {
      EDITOR = "hx";
      VISUAL = "hx";
      PAGER = "bat";
      MANPAGER = "sh -c 'col -bx | bat -l man -p'";
      STARSHIP_CONFIG = lib.mkForce "$HOME/.cache/starship/starship.toml";

      # ── XDG Base Directory migration (xdg-ninja) ──────────────────────
      HISTFILE = "${xdgState}/bash/history";
      GOPATH = "${xdgData}/go";
      CODEX_HOME = "${xdgConfig}/codex";
      CLAUDE_CONFIG_DIR = "${xdgConfig}/claude";
      DOTNET_CLI_HOME = "${xdgData}/dotnet";
      CUDA_CACHE_PATH = "${xdgCache}/nv";
      PYTHON_HISTORY = "${xdgState}/python_history";
      GTK2_RC_FILES = "${xdgConfig}/gtk-2.0/gtkrc";
      ANDROID_USER_HOME = "${xdgData}/android";
      ANDROID_AVD_HOME = "${xdgData}/android/avd";
      KODI_DATA = "${xdgData}/kodi";
      PI_CODING_AGENT_DIR = "${homeDir}/.pi/agent";
      WINEPREFIX = "${xdgData}/wine";
      GNUPGHOME = lib.mkForce "${xdgData}/gnupg";
      NPM_CONFIG_CACHE = "${xdgCache}/npm";
      NPM_CONFIG_USERCONFIG = "${xdgConfig}/npm/npmrc";
      NPM_CONFIG_INIT_MODULE = "${xdgConfig}/npm/config/npm-init.js";
      # Ensure X cursor themes remain resolvable after leaving ~/.icons
      XCURSOR_PATH = "/run/current-system/sw/share/icons:${xdgData}/icons";

      # Required for Noctalia v5 (native C++/OpenGL ES) to find the EGL display.
      # Without this, noctalia.service crashes with "fatal: eglGetDisplay failed"
      # because the systemd user environment does not inherit it from the compositor.
      EGL_PLATFORM = "wayland";
    };

    home.shellAliases = {
      ".." = "cd ..";
      "..." = "cd ../..";
      "...." = "cd ../../..";
      "....." = "cd ../../../..";
      cat = "bat";
      cbuild = "clan machines build";
      clan-watch = "~/Clan/NFP/layers/00-cyberia/06-scripts/clan-update-watch.sh";
      cupdate = "clan machines update";
      cuw = "~/Clan/NFP/layers/00-cyberia/06-scripts/clan-update-watch.sh";
      diff = "delta";
      e = "hx";
      edit = "hx";
      f = "yazi";
      fm = "yazi";
      gg = "lazygit";
      GLaDOS = "nix-shell -p portaudio --run \"export LD_LIBRARY_PATH=\\\$(echo \\\$NIX_LDFLAGS | grep -oP '/nix/store/[^ ]+portaudio[^ ]+/lib' | head -n 1); cd ~/Projects/GlaDos/GLaDOS && uv run glados start --input-mode audio\"";
      htop = "btop";
      l = "eza -lh";
      ll = "eza -lah";
      ls = "eza";
      myip = "curl ifconfig.me";
      nfc = "nix flake check";
      nfp = "clan";
      nfpg = "clan vars generate";
      nfps = "clan secrets";
      nfu = "nix flake update";
      nrepl = "nix repl --option experimental-features \"flakes pipe-operators\" --expr \"rec { pkgs = import <nixpkgs>{}; lib = pkgs.lib; }\"";
      nrs = "sudo nixos-rebuild switch --flake ~/Clan/NFP";
      nrt = "sudo nixos-rebuild test --flake ~/Clan/NFP";
      nfpus = "clan machines update sanji";
      nfpul = "clan machines update luffy";
      nfpu = "clan machines update";
      # NH shortcuts
      nos = "nh os switch";
      nob = "nh os boot";
      not = "nh os test";
      noc = "nh clean all";
      # Nom shortcuts
      nb = "nom build";
      ndev = "nom develop";
      # Nix helpers
      nwc = "nix-weather --cache cache.nixos.org .#nixosConfigurations.$(hostname).config.system.build.toplevel";
      ndiff = "nvd diff /run/current-system result";
      ntree = "nix-tree";
      mvi = "mpv --config-dir=$HOME/.config/mvi";
      # XDG-compliant config locations for tools that hardcode $HOME
      mitmproxy = "mitmproxy --set confdir=${xdgConfig}/mitmproxy";
      mitmdump = "mitmdump --set confdir=${xdgConfig}/mitmproxy";
      mitmweb = "mitmweb --set confdir=${xdgConfig}/mitmproxy";
      svn = "svn --config-dir ${xdgConfig}/subversion";
      lmms = "lmms -c ${xdgConfig}/lmms/lmmsrc.xml";
      adb = "HOME=${xdgData}/android adb";
      ports = "ss -tulanp";
      ps = "procs";
      serve = "miniserve";
      set-ai = "uv run python ~/.local/bin/set-ai";
      sysaudit = "sysaudit";
      sysinfo = "fastfetch";
      top = "btop";
      tree = "eza --tree";
      v = "hx";
      vi = "hx";
      vim = "nvim";
      weather = "curl wttr.in";
      # sex = "xxh root@93.188.162.110";
      zshh = "xxh root@";
      # vpsu = "ssh t0psh31f@93.188.162.110 '. /etc/profile.d/nix.sh && cd ~/Clan/NFP && git pull && nix run home-manager -- switch --flake .#t0psh31f@vps'";
    };

    programs.zsh.initContent = lib.mkIf cfg.shells.zsh.enable ''
      proj() { local project_dir="$HOME/projects"; if [[ -d "$project_dir" ]]; then cd "$project_dir/$1" 2>/dev/null || cd "$project_dir"; fi; }
      clandir() { local clan_dir="$HOME/Clan"; if [[ -d "$clan_dir" ]]; then cd "$clan_dir/$1" 2>/dev/null || cd "$clan_dir"; fi; }
      ns() { nix-search-tv print | fzf --preview 'nix-search-tv preview {}' --scheme history; }
      sshks() { ssh-keyscan -t ed25519 192.168.1.0/24 >> ~/.ssh/known_hosts; }
    '';
  };
}
