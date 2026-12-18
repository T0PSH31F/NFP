{
  config,
  lib,
  pkgs,
  inputs,
  ...
}:
with lib;
{
  options.layers.layer-10.system.hardware = {
    # Kernel selection
    kernel = mkOption {
      type = types.enum [
        "latest"
        "lts"
        "cachyos"
        "zen"
      ];
      default = "latest";
      description = ''
        Select which kernel to use:
        - latest: Latest stable kernel from nixpkgs
        - lts: Long-term support kernel for server stability
        - cachyos: CachyOS optimized kernel for performance
        - zen: Zen kernel for desktop responsiveness
      '';
    };
  };

  config = {
    # ============================================================================
    # KERNEL CONFIGURATION
    # ============================================================================

    # Use upstream legacyPackages directly (rather than overlays.default on root nixpkgs)
    # so CachyOS kernels hit https://cache.lantian.pub/lantian instead of compiling from source.
    boot.kernelPackages = mkMerge [
      # Latest stable kernel (default)
      (mkIf (config.layers.layer-10.system.hardware.kernel == "latest") pkgs.linuxPackages_latest)

      # LTS kernel - stability for homelab/server and legacy NVIDIA drivers
      (mkIf (config.layers.layer-10.system.hardware.kernel == "lts") pkgs.linuxPackages_lts)

      # CachyOS kernel - prebuilt & cached against nix-cachyos-kernel's pinned nixpkgs
      (mkIf (config.layers.layer-10.system.hardware.kernel == "cachyos")
        inputs.nix-cachyos-kernel.legacyPackages.${pkgs.stdenv.hostPlatform.system}.linuxPackages-cachyos-latest
      )

      # Zen kernel - optimized for desktop/responsiveness
      (mkIf (config.layers.layer-10.system.hardware.kernel == "zen") pkgs.linuxPackages_zen)
    ];

    # Automounting extracted to 18-peripherals/automount.nix

    # RGB and Logitech extracted to 18-peripherals/

    # ============================================================================
    # GENERAL HARDWARE SUPPORT
    # ============================================================================

    # Enable firmware updates
    services.fwupd.enable = true;

    # Hardware support
    hardware = {
      # Enable CPU microcode updates
      cpu = {
        intel.updateMicrocode = lib.mkDefault true;
        amd.updateMicrocode = lib.mkDefault true;
      };

      # Enable redistributable firmware (doesn't require allowUnfree)
      enableRedistributableFirmware = true;
      firmware = [
        pkgs.linux-firmware
        pkgs.sof-firmware
      ];

      # Graphics support
      graphics = {
        enable = true;
        enable32Bit = true; # For 32-bit applications and games
      };
    };
  };
}
