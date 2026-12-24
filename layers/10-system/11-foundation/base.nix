{
  pkgs,
  lib,
  config,
  inputs,
  ...
}:
{
  # ============================================================================
  # GLOBAL SETTINGS
  # ============================================================================
  users.mutableUsers = false;

  # Workaround for nixpkgs unstable broken symlinks in util-linux.bin
  security.wrappers = {
    mount.source = lib.mkForce "${pkgs.util-linuxMinimal}/bin/mount";
    umount.source = lib.mkForce "${pkgs.util-linuxMinimal}/bin/umount";
  };

  # Nix configuration
  nix.settings = {
    experimental-features = [
      "nix-command"
      "flakes"
    ];
    use-xdg-base-directories = true;
    # Local cache nami.nfp.nix:5000 is unreliable (frequent timeouts). Without
    # fallback=true, substituter failures abort builds fatally (attempt 5/5);
    # with it, nix falls back to building locally after retries.
    fallback = true;
  };

  sops.secrets.nix_github_access_token = {
    sopsFile = ../../00-cyberia/03-treasure/secrets/external_services.yaml;
    key = "nix_github_access_token";
  };
  sops.templates."nix-access-tokens.conf" = {
    mode = "0440";
    owner = "root";
    group = "wheel";
    content = ''
      access-tokens = github.com=${config.sops.placeholder.nix_github_access_token}
    '';
  };
  nix.extraOptions = ''
    !include ${config.sops.templates."nix-access-tokens.conf".path}
  '';

  # Ensure user local bin (~/.local/bin) is available in system environment PATH
  environment.localBinInPath = true;

  # Fix Realtek RTS5260 PCIe card reader I/O timeouts by disabling MSI
  boot.extraModprobeConfig = ''
    options rtsx_pci msi_en=0
  '';

  imports = [
    inputs.home-manager.nixosModules.home-manager
    inputs.sops-nix.nixosModules.sops
  ];

  sops.age.sshKeyPaths = lib.mkDefault [ "/etc/ssh/ssh_host_ed25519_key" ];

  _module.args = {
    osConfig = config;
    lib = lib.extend (
      _final: _prev: {
        hm = inputs.home-manager.lib.hm;
      }
    );
  };

  home-manager = {
    useGlobalPkgs = true;
    useUserPackages = true;
    extraSpecialArgs = {
      inherit inputs;
    };
  };

  # ============================================================================
  # SYSTEM CORE CONFIGURATION
  # ============================================================================
  nixpkgs.config.allowUnfree = true;
  # Insecure-but-required pins. Prune entries when the dependent package moves
  # to a supported version.
  nixpkgs.config.permittedInsecurePackages = [
    "beekeeper-studio-6.1.4" # layers/60-gui-programs/64-development/dev-tools.nix
    "olm-3.2.16" # matrix-synapse / mautrix bridges / element-web
    "webull-desktop-9.15.0" # layers/60-gui-programs/63-documents/default.nix
    "qutebrowser-3.7.0" # layers/60-gui-programs/61-browsers/qutebrowser.nix (eMudhra TLS advisory)
    "electron-40.10.5" # active EOL electron_40 consumer in sanji closure
    "electron-41.10.7" # hermes-desktop / hermes-one / paseo-desktop
    "pnpm-10.29.2" # layers/50-cli-tui-programs/packages-dev.nix
  ];

  # Bootloader & Boot Animation
  layers.layer-30.theming.themes.plymouth-onepiece.enable = lib.mkDefault true;

  boot = {
    loader = {
      systemd-boot = {
        enable = true;
        configurationLimit = 15; # Increased from 10 for more rollback room
      };
      efi.canTouchEfiVariables = true;
    };

    blacklistedKernelModules = [
      "8250"
      "8250_pci"
      "serial_core"
    ];
    initrd = {
      compressor = "zstd";
    };
  };

  # Locale & Time
  time.timeZone = "America/Los_Angeles";
  i18n.defaultLocale = "en_US.UTF-8";
  i18n.extraLocaleSettings = {
    LC_ADDRESS = "en_US.UTF-8";
    LC_IDENTIFICATION = "en_US.UTF-8";
    LC_MEASUREMENT = "en_US.UTF-8";
    LC_MONETARY = "en_US.UTF-8";
    LC_NAME = "en_US.UTF-8";
    LC_NUMERIC = "en_US.UTF-8";
    LC_PAPER = "en_US.UTF-8";
    LC_TELEPHONE = "en_US.UTF-8";
    LC_TIME = "en_US.UTF-8";
  };

  documentation = {
    enable = true; # Re-enabled: was disabled entirely, now provides docs
    nixos.enable = true; # Re-enabled: NixOS manual
    man.enable = true; # Re-enabled: man pages are essential for CLI work
    info.enable = false; # Keep disabled: rarely used
    doc.enable = false; # Keep disabled: rarely used
  };

  # ============================================================================
  # PACKAGES & TOOLS (Minimal System-level)
  # ============================================================================
  environment.systemPackages = with pkgs; [
    # Boot/System essentials
    curl
    git
    sqlite
    vim
    wget
    ghostty.terminfo
    grafana
    (writeShellScriptBin "grafana-cli" ''
      exec ${grafana}/bin/grafana cli "$@"
    '')
  ];

  programs.zsh.enable = true;

  # system.checks: Re-enabled. The previous lib.mkForce [] silenced ALL NixOS
  # config validation (broken symlinks, config errors, etc). The original issue
  # was a broken check-sshd-config.drv / sandbox PAM link error which should be
  # fixed at the source, not by disabling all checks. If a specific check fails,
  # scope the override to that single check instead of nuking everything.
  # system.checks = lib.mkForce [ ];  # REMOVED: see above

  # Root password: managed by Clan core users module
  users.users.root = {
    openssh.authorizedKeys.keys = [
      "ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIJrQr8qxQTw45PNpsDNahVE23tpV3Zap+IKr6eVkL75Z t0psh31f@grandlix.gang"
      "ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIDg4e32XqA2CyYsHyl+urGN1Soiz00DLgc+dkDw/uFCw luffy@agentaflow.com"
      "ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIPpWmwkiOcnicpKOcE3kiJ4bYgiawDBQpcnmm1Ljics7 t0psh31f@sanji"
    ];
  };
}
