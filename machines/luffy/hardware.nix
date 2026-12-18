{ lib, modulesPath, ... }:

{
  imports = [
    (modulesPath + "/installer/scan/not-detected.nix")
  ];

  # Modules for Intel i9-9980XE / X299 HEDT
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
      luks.devices."crypted" = {
        device = "/dev/disk/by-uuid/c62695ca-f48c-4296-8e27-62f27a32c7e1";
        allowDiscards = true;
        bypassWorkqueues = true;
      };
    };
    kernelModules = [ "kvm-intel" ];
    kernel.sysctl = {
      "kernel.unprivileged_userns_clone" = 1;
    };
    loader = {
      systemd-boot.enable = true;
      efi.canTouchEfiVariables = true;
    };
  };

  # Upgraded X299 HEDT CPU (i9-9980XE, 18C/36T) microcode update
  hardware.cpu.intel.updateMicrocode = lib.mkDefault true;

  # Stage 2 LUKS decryption for non-essential partitions using keyfiles
  environment.etc.crypttab = {
    mode = "0600";
    text = ''
      swap_crypted UUID=b0a3e560-5af1-4311-abd0-12e5e463812b /persist/secrets/swap.key discard,nofail
      luffy_storage_hitachi UUID=d22d06e4-efa1-4a52-a0df-48465052ac1f /persist/secrets/hitachi.key discard,nofail
      luffy_storage_nate UUID=a938a1b7-78ee-4207-903b-551daadeff28 /persist/secrets/nate_drive.key discard,nofail
      luffy_storage_samsung UUID=15adcfa6-3f6a-4054-9485-052fe1252cd7 /persist/secrets/samsung_1tb.key discard,nofail
      luffy_storage_hitachi_1tb UUID=0f398215-729c-4e56-bacd-33d01e0fdaf1 /persist/secrets/hitachi_1tb.key discard,nofail
    '';
  };

  # Filesystems (btrfs subvolumes)
  fileSystems = {
    "/" = {
      device = "/dev/mapper/crypted";
      fsType = "btrfs";
      options = [
        "subvol=@root"
        "compress=zstd"
        "noatime"
      ];
    };
    "/var/log" = {
      device = "/dev/mapper/crypted";
      fsType = "btrfs";
      options = [
        "subvol=@log"
        "compress=zstd"
        "noatime"
      ];
    };
    "/nix" = {
      device = "/dev/mapper/crypted";
      fsType = "btrfs";
      options = [
        "subvol=@nix"
        "compress=zstd"
        "noatime"
      ];
    };
    "/persist" = {
      device = "/dev/mapper/crypted";
      fsType = "btrfs";
      options = [
        "subvol=@persist"
        "compress=zstd"
        "noatime"
      ];
      neededForBoot = true;
    };
    "/backup" = {
      device = "/dev/mapper/crypted";
      fsType = "btrfs";
      options = [
        "subvol=@backup"
        "compress=zstd"
        "noatime"
      ];
    };
    "/home" = {
      device = "/dev/mapper/crypted";
      fsType = "btrfs";
      options = [
        "subvol=@home"
        "compress=zstd"
        "noatime"
      ];
      neededForBoot = true;
    };
    "/boot" = {
      device = "/dev/disk/by-uuid/8F18-74D6";
      fsType = "vfat";
      options = [
        "defaults"
        "umask=0077"
      ];
    };
    # Multi-drive Btrfs Storage Pool (/storage + /Vegapunk_Records bind mount)
    "/storage" = {
      device = "/dev/disk/by-uuid/148a4e0d-0293-416e-83ee-5258cfc1d45e";
      fsType = "btrfs";
      options = [
        "compress=zstd:3"
        "noatime"
        "nofail"
        "x-systemd.device-timeout=30s"
        "x-systemd.requires=systemd-cryptsetup@luffy_storage_hitachi.service"
        "x-systemd.requires=systemd-cryptsetup@luffy_storage_nate.service"
        "x-systemd.requires=systemd-cryptsetup@luffy_storage_samsung.service"
        "x-systemd.requires=systemd-cryptsetup@luffy_storage_hitachi_1tb.service"
      ];
    };
    "/Vegapunk_Records" = {
      device = "/storage";
      fsType = "none";
      options = [
        "bind"
        "nofail"
      ];
      depends = [ "/storage" ];
    };
    # External USB 932GB Btrfs Drive (Backup_1) — hosts Media, Torrents, and Consolidated Calibre Library non-destructively alongside bkups/Games/Pictures
    "/mnt/drives/backup-1" = {
      device = "/dev/disk/by-uuid/d917e1ff-6eb8-46c8-aedd-24d160b0df09";
      fsType = "btrfs";
      options = [
        "compress=zstd"
        "noatime"
        "nofail"
        "x-systemd.device-timeout=5s"
      ];
    };
    # TODO: Uncomment after swapping the 250GB Samsung EVO onto USB and formatting as ext4 (-L scratch-ssd)
    # "/mnt/scratch" = {
    #   device = "/dev/disk/by-label/scratch-ssd";
    #   fsType = "ext4";
    #   options = [
    #     "noatime"
    #     "nofail"
    #     "x-systemd.automount"
    #     "x-systemd.device-timeout=5s"
    #   ];
    # };
    # Internal Samsung 860 EVO 250GB SSD (Windows NTFS partition) — mounted read-only to preserve data cleanly
    "/mnt/drives/ssd-win" = {
      device = "/dev/disk/by-uuid/62CCE32ECCE2FB65";
      fsType = "ntfs3";
      options = [
        "ro"
        "nofail"
        "noauto"
        "x-systemd.automount"
        "uid=1000"
        "gid=100"
        "x-systemd.device-timeout=3s"
      ];
    };
    # NOTE: /dev/sdc (1.8TB Hitachi HDS723020BLA642) & /dev/sde1 (NATE DRIVE F7E6-2205) are intentionally
    # omitted from static fstab while active photorec recovery writes /dev/sdc -> NATE DRIVE/Recovered_Hitachi_2TB.
  };

  # Swap Configuration
  swapDevices = [
    {
      device = "/dev/mapper/swap_crypted";
      discardPolicy = "both";
      options = [ "nofail" ];
    }
  ];

  # Scrub both NVMe root pool and the multi-drive /storage pool weekly
  services.btrfs.autoScrub.fileSystems = [
    "/persist"
    "/storage"
  ];

  # Hide luffy-storage multi-device Btrfs members from udisks2/udiskie so desktop
  # automounters do not repeatedly mount them under /run/media/t0psh31f/luffy-storage*.
  services.udev.extraRules = ''
    ENV{DM_NAME}=="luffy_storage*", ENV{UDISKS_IGNORE}="1"
    ENV{ID_FS_UUID}=="148a4e0d-0293-416e-83ee-5258cfc1d45e", ENV{UDISKS_IGNORE}="1"
  '';

  # Plain assignment (not lib.mkDefault) so hostPlatform cannot be lost during merge.
  # fine; with mkDefault the option was losing the merge and NixOS then failed
  # with "Neither nixpkgs.hostPlatform nor the legacy option nixpkgs.system has
  # been set" while evaluating bluetooth.nix.
  nixpkgs.hostPlatform = "x86_64-linux";
}
