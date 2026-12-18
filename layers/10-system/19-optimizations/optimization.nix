# flake-parts/system/optimization.nix
# System optimization, stability, and performance tuning
{
  lib,
  pkgs,
  ...
}:
{
  # ============================================================================
  # MEMORY MANAGEMENT
  # ============================================================================

  # Zram - compressed swap in RAM (crucial for 16GB systems)
  zramSwap = {
    enable = lib.mkDefault true;
    algorithm = lib.mkDefault "zstd";
    memoryPercent = lib.mkDefault 50;
    priority = lib.mkDefault 100; # Higher priority than disk swap
  };

  # ============================================================================
  # BOOT & KERNEL TUNING
  # ============================================================================

  boot = {
    kernel.sysctl = {
      # Memory behavior (Optimized for desktop/zram)
      "vm.swappiness" = lib.mkDefault 100; # Proactive swapping for zram
      "vm.vfs_cache_pressure" = lib.mkDefault 50;
      "vm.dirty_ratio" = lib.mkDefault 10;
      "vm.dirty_background_ratio" = lib.mkDefault 5;
      # Score processes via oom_score instead of killing whichever process
      # hits an order>=3 page fault (which previously killed the compositor).
      "vm.oom_kill_allocating_task" = lib.mkDefault 0;
      # Keep kswapd/compaction proactive so GPU UMA + zram maintain order>=3 pages.
      "vm.watermark_scale_factor" = lib.mkDefault 100;
      "fs.inotify.max_user_watches" = lib.mkForce 524288;

      # Network buffers (Performance tuning for LAN & WAN)
      "net.core.default_qdisc" = lib.mkDefault "fq";
      "net.ipv4.tcp_congestion_control" = lib.mkDefault "bbr";
      "net.ipv4.tcp_mtu_probing" = lib.mkDefault 1;
      "net.core.rmem_max" = lib.mkDefault 134217728;
      "net.core.wmem_max" = lib.mkDefault 134217728;
      "net.ipv4.tcp_rmem" = lib.mkDefault "4096 87380 67108864";
      "net.ipv4.tcp_wmem" = lib.mkDefault "4096 65536 67108864";
      "net.ipv4.tcp_window_scaling" = lib.mkDefault 1;
      "net.ipv4.tcp_timestamps" = lib.mkDefault 1;
    };

    initrd = {
      compressor = lib.mkDefault "zstd";
    };

    # TMPFS for /tmp (fast, auto-cleaning in RAM)
    tmp = {
      useTmpfs = lib.mkDefault true;
      tmpfsSize = lib.mkDefault "4G";
      cleanOnBoot = lib.mkDefault true;
    };
  };

  # Proactive swap-overflow guard (systemd-oomd acts when swap crosses 85%
  # independently of RAM availability; earlyoom only triggers when BOTH RAM and swap are low)
  systemd = {
    oomd = {
      enable = lib.mkDefault true;
      enableRootSlice = lib.mkDefault true;
      enableSystemSlice = lib.mkDefault true;
      enableUserSlices = lib.mkDefault true;
      settings.OOM = {
        SwapUsedLimit = lib.mkDefault "85%";
        DefaultMemoryPressureDurationSec = lib.mkDefault "20s";
      };
    };

    # Shield Wayland compositor & desktop session slice from oomd swap kills
    # so runaway browser/Electron app scopes in app.slice are reaped first
    user.slices.session.sliceConfig = {
      ManagedOOMPreference = lib.mkDefault "omit";
    };

    # Protect critical remote access & mesh daemons from oomd
    services.sshd.serviceConfig.ManagedOOMPreference = lib.mkDefault "avoid";
    services.tailscaled.serviceConfig.ManagedOOMPreference = lib.mkDefault "avoid";

    # Faster boot: do not block on udev settle or network
    services.systemd-udev-settle.enable = lib.mkDefault false;
    network.wait-online.enable = lib.mkDefault false;
  };

  # ============================================================================
  # SYSTEM SERVICES & MAINTENANCE
  # ============================================================================

  services = {
    # Earlyoom - proactive OOM killer preventing total kernel page-thrashing lockups
    earlyoom = {
      enable = lib.mkDefault true;
      freeMemThreshold = lib.mkDefault 5;
      freeSwapThreshold = lib.mkDefault 5;
      enableNotifications = true;
      extraArgs = [
        "--prefer"
        "^(Web Content|Isolated Web Co|QtWebEngineProc|electron|chromium|firefox|brave|voxtype|llama-server)$"
        "--avoid"
        "^(Hyprland|hyprland|umbriel|Umbriel|noctalia|Noctalia|sshd|systemd|greetd|extreme-router|omniroute|brain-service|caddy|calibre-web|nix-daemon|nix|nix-build|clan|nixos-rebuild|glados.*|jarvis.*|agy|ghostty|neovim|nvim)$"
        "--ignore"
        "^(nix-daemon|nix|nix-build|clan|nixos-rebuild|systemd)$"
      ];
    };

    # Modern performance-oriented dbus implementation
    dbus.implementation = "broker";

    # Conflict resolution: keep systembus-notify enabled for smartd / desktop alerts
    systembus-notify.enable = lib.mkForce true;

    # Allow per-host/hardware layers to enable thermald/auto-cpufreq without mkForce conflicts
    thermald.enable = lib.mkDefault false;
    auto-cpufreq.enable = lib.mkDefault false;

    # SSD TRIM support
    fstrim = {
      enable = lib.mkDefault true;
      interval = lib.mkDefault "weekly";
    };

    # SMART monitoring for disk health & scheduled self-tests
    smartd = {
      enable = lib.mkDefault true;
      autodetect = true;
      notifications.systembus-notify.enable = lib.mkDefault true;
      defaults.monitored = lib.mkDefault "-a -o on -S on -n standby,q -s (S/../.././02|L/../../7/04) -W 4,45,55";
    };

    # Fail2ban for basic SSH/auth security
    fail2ban = {
      enable = lib.mkDefault true;
      maxretry = lib.mkDefault 3;
      bantime = lib.mkDefault "1h";
      bantime-increment.enable = true;
      ignoreIP = [
        "127.0.0.1/8"
        "::1"
        "100.64.0.0/10"
        "192.168.0.0/16"
      ];
    };
  };

  environment.systemPackages = [ pkgs.smartmontools ];
}
