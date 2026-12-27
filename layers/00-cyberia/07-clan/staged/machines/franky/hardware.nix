{ modulesPath, ... }:

{
  imports = [
    (modulesPath + "/installer/scan/not-detected.nix")
  ];

  # STAGED HARDWARE PROFILE: Pre-upgrade luffy chassis
  # CPU: Intel Core i7-9700F (9th Gen Coffee Lake, 8C/8T, NO iGPU)
  # Board: Gigabyte B365M | RAM: 24GB | Boot Disk: 500GB NVMe (pending migration from luffy)
  #
  # BEFORE ENABLING:
  # 1. Back up z0r0 home data to /storage, migrate luffy install to 1TB NVMe, free 500GB NVMe.
  # 2. Run `nixos-generate-config --root /mnt` on franky and replace the placeholder UUIDs below.
  boot = {
    initrd = {
      availableKernelModules = [
        "xhci_pci"
        "ahci"
        "nvme"
        "usbhid"
        "usb_storage"
        "sd_mod"
      ];
    };
    kernelModules = [ "kvm-intel" ];
    loader = {
      systemd-boot.enable = true;
      efi.canTouchEfiVariables = true;
    };
  };

  fileSystems = {
    "/" = {
      device = "/dev/disk/by-uuid/REPLACE_WITH_500GB_NVME_ROOT_UUID";
      fsType = "btrfs";
      options = [
        "subvol=@root"
        "compress=zstd"
        "noatime"
      ];
    };
    "/nix" = {
      device = "/dev/disk/by-uuid/REPLACE_WITH_500GB_NVME_ROOT_UUID";
      fsType = "btrfs";
      options = [
        "subvol=@nix"
        "compress=zstd"
        "noatime"
      ];
    };
    "/persist" = {
      device = "/dev/disk/by-uuid/REPLACE_WITH_500GB_NVME_ROOT_UUID";
      fsType = "btrfs";
      options = [
        "subvol=@persist"
        "compress=zstd"
        "noatime"
      ];
      neededForBoot = true;
    };
    "/home" = {
      device = "/dev/disk/by-uuid/REPLACE_WITH_500GB_NVME_ROOT_UUID";
      fsType = "btrfs";
      options = [
        "subvol=@home"
        "compress=zstd"
        "noatime"
      ];
      neededForBoot = true;
    };
    "/var/log" = {
      device = "/dev/disk/by-uuid/REPLACE_WITH_500GB_NVME_ROOT_UUID";
      fsType = "btrfs";
      options = [
        "subvol=@log"
        "compress=zstd"
        "noatime"
      ];
    };
    "/boot" = {
      device = "/dev/disk/by-uuid/REPLACE_WITH_500GB_NVME_BOOT_UUID";
      fsType = "vfat";
      options = [
        "defaults"
        "umask=0077"
      ];
    };
  };

  hardware.cpu.intel.updateMicrocode = true;
  nixpkgs.hostPlatform = "x86_64-linux";
}
