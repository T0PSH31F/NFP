{
  lib,
  ...
}:
{
  # ============================================================================
  # FRANKY — STAGED / DISABLED HEADLESS SERVER (Pre-Upgrade Luffy Hardware)
  # Hardware: Intel i7-9700F (NO iGPU), Gigabyte B365M, 24GB RAM, 500GB NVMe
  # Status: Scaffolded but NOT enabled in clan.nix until physically assembled
  #         and 500GB NVMe is freed from luffy (1TB NVMe + /storage migration).
  #
  # HEADLESS BOOT NOTES:
  # - i7-9700F has no integrated graphics; borrow a PCIe GPU during initial
  #   BIOS setup (AC Back = Always On, Wake-on-LAN) & install, then test
  #   whether Gigabyte B365M POSTs without a VGA device installed.
  # - Keep root unencrypted or configure boot.initrd.network.ssh so boots
  #   never stall on an unseen local LUKS prompt.
  # ============================================================================
  imports = [
    ./hardware.nix
    ../../layers/10-system/13-users/t0psh31f.nix
  ];

  networking.hostName = "franky";
  system.stateVersion = "25.05";

  machine.tags = [
    "server"
    "intel-9th-gen"
  ];

  nixpkgs.config.allowUnfree = true;

  boot.loader = {
    systemd-boot.enable = true;
    efi.canTouchEfiVariables = true;
    timeout = 3;
  };

  layers.layer-10.system = {
    hardware.kernel = "latest";
    config.impermanence.enable = true;
  };

  # Sysctl tuning for 24GB RAM headless compute/worker node
  zramSwap = {
    enable = true;
    algorithm = "zstd";
    memoryPercent = 50;
    priority = 100;
  };

  boot.kernel.sysctl = {
    "vm.swappiness" = 60;
    "vm.vfs_cache_pressure" = 50;
    "vm.min_free_kbytes" = 65536;
  };

  services = {
    openssh = {
      enable = true;
      settings.PermitRootLogin = "prohibit-password";
    };
    tailscale.enable = lib.mkDefault true;
    thermald.enable = true;
  };

  powerManagement.cpuFreqGovernor = lib.mkDefault "schedutil";
}
