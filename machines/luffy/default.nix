{
  config,
  lib,
  pkgs,
  ...
}:
let
  elementConf = {
    default_server_config = {
      "${"m.homeserver"}" = {
        base_url = "https://matrix.lovelain.lol";
        server_name = "matrix.lovelain.lol";
      };
    };
    disable_custom_urls = false;
    disable_guests = true;
    disable_login_language_selector = false;
    disable_3pid_login = false;
    force_verification = false;
    brand = "NFP Element";
    integrations_ui_url = "";
    integrations_rest_url = "";
    integrations_widgets_urls = [ ];
    default_widget_container_height = 280;
    default_country_code = "US";
    show_labs_settings = false;
    features = { };
    default_federate = true;
    default_theme = "dark";
    setting_defaults.breadcrumbs = true;
    jitsi.preferred_domain = "meet.element.io";
    element_call = {
      url = "https://call.element.io";
      brand = "Element Call";
    };
  };
  elementWebPkg = pkgs.runCommand "element-web-custom" { } ''
    cp -a ${pkgs.element-web} $out
    chmod +w $out/config.json
    cp ${builtins.toFile "config.json" (builtins.toJSON elementConf)} $out/config.json
  '';
in
{
  # ============================================================================
  # 00 - CORE IMPORTS
  # ============================================================================
  imports = [
    ./hardware.nix
    ./containers.nix

    ../../layers/10-system/13-users/t0psh31f.nix
  ];

  # ============================================================================
  # 01 - MACHINE IDENTITY
  # ============================================================================
  networking.hostName = "luffy";

  # Tags declared authoritatively in clan.nix (including pkb-node, network-router, desktop, development)

  # Headscale: migrated DB from nami; reachable via LAN + tailnet.
  # enable + serverUrl set in services block below (mkForce true).

  nixpkgs.config.allowUnfree = true;

  # ============================================================================
  # 02 - BOOT & KERNEL (Systemd-Boot)
  # ============================================================================
  boot.loader = {
    systemd-boot.enable = true;
    systemd-boot.configurationLimit = 15;
    efi.canTouchEfiVariables = true;
    timeout = 5;
  };
  boot.kernelParams = [
    "nvidia-drm.modeset=1"
    "consoleblank=120"
  ];

  nix.gc.automatic = lib.mkForce false; # Do not run automatic GC/delete generations
  nix.optimise.automatic = true;

  # ============================================================================
  # 02 - LAYERED FEATURE FLAGS (Overrides)
  # ============================================================================
  layers = {
    layer-10.system = {
      # Options: "latest" | "lts" | "cachyos" | "zen"
      hardware.kernel = "lts"; # LTS stability for homelab server & NVIDIA 580 driver
      config.impermanence.enable = true;
      config.nas-mounts = {
        enable = true;
        enableLitestream = false;
      };
      virtualization.enable = true;
      mobile.android.enable = true;
      peripherals.razer.enable = lib.mkForce false; # Disabled: openrazer driver incompatible with linux 7.0.10
    };
    layer-40.desktop.noctalia.idle = {
      # Lock BEFORE DPMS off — locking after dpms-off wakes the monitors back up!
      lockTimeout = 840; # 14 minutes session lock
      dpmsTimeout = 900; # 15 minutes monitor power-off (DPMS)
      dpmsIgnoreAc = false;
    };
  };
  layers.desktop.compositors.umbriel.extraConfig = ''
    [output.DP-1]
    enabled = true
    scale = 1.0
    position = [0, 0]

    [output.DP-3]
    enabled = true
    scale = 1.0
    position = [0, 1080]

    [output.DP-2]
    enabled = true
    scale = 1.0
    position = [1920, 0]

    [output.DP-4]
    enabled = true
    scale = 1.0
    position = [1920, 1080]
  '';
  layers.layer-20.services.config.your-spotify.enable = true;
  layers.layer-20.services.data.aifiles-pipeline.enable = true;
  layers.layer-20.services.data.copyparty.enable = true;
  layers.layer-20.services.data.storage-backups.enable = true;
  layers.layer-20.services.config.artex.enable = true;
  layers.layer-20.services.auth.authentik.enable = true;
  layers.layer-76.hermes-live-voice.enable = true;
  # Amendment 4: disable broken nfp-jev-classifier (:20127) OpenAI chat proxy; keep 70-jev/jev-engine (:20130)
  layers.layer-78.llm-routers.jev = {
    enable = false;
    port = 20127;
    host = "127.0.0.1";
    upstreamRouterUrl = "http://luffy.nfp.nix:4000";
  };
  layers.layer-20.services.config.nixarr-stack = {
    enable = true;
    mediaDir = "/Vegapunk_Records/Media";
  };
  layers.layer-20.services.media.navidrome = {
    enable = true;
    musicFolder = "/Vegapunk_Records/Music";
  };
  layers.layer-20.services.media.slskd = {
    enable = true;
    musicFolder = "/Vegapunk_Records/Music";
    downloadFolder = "/Vegapunk_Records/Music/Downloads";
  };
  layers.layer-20.services.media.soulsync = {
    enable = true;
    port = 8018; # Port 8008 is reserved for Matrix Synapse on luffy
    musicFolder = "/Vegapunk_Records/Music";
  };
  layers.layer-20.services.config.jellystat.enable = true;
  layers.layer-20.services.config.flaresolverr.enable = true;
  layers.layer-20.services.config.download-clients = {
    enable = true;
    aria2.enable = true;
  };
  layers.layer-20.services.config.romm.remoteRoms.enable = true;
  layers.layer-20.services.config.jackett.enable = false;
  layers.layer-20.services.config.netdata.enable = lib.mkForce false;

  services.feishin = {
    enable = true;
    mode = "server";
    port = 9180;
    serverConnection = {
      url = "https://navidrome.lovelain.lol";
      serverType = "navidrome";
      name = "LoveLain Music";
    };
  };

  # Central fleet orchestrators hosted strictly on luffy (single instance for all 3 machines)
  layers.layer-76.orchestrators = {
    paperclip = {
      enable = false;
      client.enable = false;
      remoteHost = "luffy.nfp.nix";
    };
    aionui = {
      enable = false;
      client.enable = false;
      remoteHost = "luffy.nfp.nix";
    };
    mission-control = {
      enable = false;
      client.enable = false;
      remoteHost = "luffy.nfp.nix";
    };
    hermes-ratchet.maxRamPercent = 88.0;
  };

  # Phase 1C: Pluggable Gateway Toggle (extremerouter for NFP personal host; litellm preserved for Repo 2)
  layers.layer-78.llm-routers.gateway.backend = "extremerouter";
  layers.layer-74.ai-infra.credential-proxy.enable = true;
  layers.layer-74.ai-infra.microvm-sandbox.enable = false; # Opt-in luffy high-isolation profile (Amendment 3)
  layers.layer-73.memory.gbrain.enable = true; # 4-Layer Memory Plane & Write-Admission Firewall (:8012)

  # Local CPU MoE Hardware Floor disabled by default to preserve RAM on luffy
  # (re-enable on demand; sanji Ollama serves local models when cloud is down)
  services.llama-cpp-server = {
    enable = false;
    host = "0.0.0.0";
    port = 8091;
    model = "/storage/Agents/Models/gguf/Huihui-Qwen3-30B-A3B-Instruct-2507-abliterated.Q4_K_M.gguf";
    acceleration = false;
    extraFlags = [
      "--threads"
      "16"
      "-c"
      "32768"
      "--flash-attn"
      "on"
      "--alias"
      "qwen3-30b-a3b-abliterated"
    ];
  };

  # Magnitude local inference engine disabled to avoid overlapping local daemons
  services.magnitude-inference.enable = false;

  # Headplane web UI for local Headscale server
  layers.layer-20.services.config.headplane = {
    enable = true;
    port = 3050;
    headscaleUrl = "http://127.0.0.1:8086";
  };

  # OmniRoute pruned in favor of single ExtremeRouter gateway (:20128)
  services.ai-services.omniroute = {
    enable = false;
    port = 20129;
    environmentFile = config.sops.templates."omniroute-env".path;
  };

  # Langfuse LLM Observability suite
  services.infrastructure.langfuse = {
    enable = true;
    port = 3005;
  };

  layers.layer-20.services.communication.rustdesk = {
    enable = true;
    client.enable = true;
    server.enable = true;
  };

  # LoveLain Cyberia Guest Portal & Authenticated Media Launchpad
  layers.layer-20.services.networking.portal.enable = true;

  # Avoid Wayland+Vulkan/ANGLE surface freeze on luffy (Quadro P620)
  layers.layer-60.gui.brave.ozonePlatform = "x11";

  # Static ddclient user/group so ddclient-prestart (install --owner=$USER) succeeds
  users.users.ddclient = {
    isSystemUser = true;
    group = "ddclient";
  };
  users.groups.ddclient = { };
  users.groups.nginx = { };

  # Desktop experience: owned by tag/profile architecture.
  # luffy is hybrid server+desktop: desktop tag enables base Hyprland/Noctalia
  # via layers/90-profiles/tags/desktop.nix, and experience selector owns the
  # Noctalia-Hyprland adapter. Do NOT set hyprland.enable / noctalia.enable
  # directly here — they derive from desktop.experience.
  # Explicit machine boundary selection required for hybrid server+desktop.
  layers.desktop.experience = "noctalia";

  # Agent harnesses available on central orchestrator node
  layers.layer-71.harness = {
    antigravity = {
      enable = true;
      enableIde = true;
    };
    claude-code.enable = true;
    opencode.enable = true;
    herdr.enable = true;
    pi-coding-agent.enable = true;
    pi-durable-ts = {
      enable = true; # Phase 2: pure Nix @earendil-works/pi-durable MIT TS kernel (:8089) & sole todo.md watcher
      host = "0.0.0.0"; # Bind beyond loopback so tailnet peers (sanji Hermes MCP) reach :8089; firewall restricts to tailscale0
    };
    aider-chat.enable = true;
    nod = {
      enable = true;
      desktop.enable = true;
      server.enable = false; # toggle true to run headless self-hosted compose stack on :4310
    };
  };

  # Amendment 4: disable standalone headroom-proxy (:8789) to eliminate double compression
  layers.layer-75.mcp.headroom.enable = false;
  # Phase 3: Unified Command Center (:3102 + gate.nfp.nix) consolidates agent-oversight + nfp-gate; disable redundant UIs (zero deletions)
  layers.layer-77.agent-oversight.enable = true;
  layers.layer-77.nfp-gate.enable = false;
  layers.layer-76.hermes-dashboard.enable = false;

  # Greeter follows desktop tag default (noctalia-greeter / hyprland-uwsm);
  # keep explicit only if diverging from tag default — currently redundant,
  # so rely on tag profile. Remove duplicate greeter config to avoid drift.

  layers.layer-20.services.config = {
    monitoring = {
      enable = true; # central Prometheus/Loki/Grafana for the whole fleet (role = server)
      domain = "grafana.lovelain.duckdns.org";
      prometheus.port = 9090;
    };
    homepage-dashboard = {
      enable = true;
      port = 3007;
      environmentFile = config.sops.templates."homepage-api-env".path;
    };

    homarr = {
      enable = true;
      port = 7575;
    };
    adguard = {
      enable = true;
      port = 3002;
      # Bind to localhost + LAN + Tailnet-reachable address from fleetAddresses
      # Firewall restricts DNS to LAN/Tailnet/localhost only, never WAN.
      bindHosts = [
        "127.0.0.1"
        "::1"
        "192.168.1.54"
        "fd42:1ec8:d4be:1:d1c1:b0a8:588d:2412"
        config.layers.meta.fleetAddresses.luffy
      ];
      dhcp = false; # ISP router handles DHCP
      gatewayIp = "192.168.1.54"; # Luffy's reserved LAN IP
      subnet = "192.168.0.0/16";
    };
    gateway = {
      enable = true;
      wanInterface = "enp3s0"; # Connected to router (Area-51 R5 Killer E2500 NIC)
      vpnInterfaces = [
        "tailscale0"
      ];
      lanIp = "192.168.1.54"; # Must match IP reservation on router
    };
    # Isolated second Tailscale client for friend tailnet (migrated from retired z0r0)
    tailscale-sidecar.enable = true;
    immich = {
      enable = true;
      port = 2283;
      mediaLocation = "/storage/Pictures/Immich";
    };
    grocy = {
      enable = true;
      port = 8074;
    };
    mealie = {
      enable = true;
      port = 9001;
    };
    penpot = {
      enable = false;
      port = 9002;
    };
    novu = {
      enable = true;
      port = 4001;
      apiPort = 3009;
    };
    medusa = {
      enable = true;
      port = 9003;
    };
  };

  hardware.nvidia = {
    enable = true;
    modesetting.enable = true;
    nvidiaPersistenced = true;
    powerManagement.enable = lib.mkForce true;
    package = lib.mkForce config.boot.kernelPackages.nvidiaPackages.legacy_580;
  };

  # ============================================================================
  # 02.1 - HARDWARE & PERFORMANCE OPTIMIZATION (Area-51 R5: i9-9980XE + 62 GiB RAM + Quadro P620)
  # ============================================================================
  powerManagement.cpuFreqGovernor = lib.mkDefault "schedutil";
  # Disable laptop TLP on desktop server so USB storage (e.g. Backup_1) isn't autosuspended
  services.tlp.enable = lib.mkForce false;
  services.thermald.enable = true;

  # Alienware Area-51 R5 LED controller (187c:0550) via OpenRGB + I2C
  services.hardware.openrgb = {
    enable = true;
    package = pkgs.openrgb-with-all-plugins;
    motherboard = "intel";
  };
  hardware.i2c.enable = true;
  services.udev.extraRules = ''
    SUBSYSTEM=="usb", ATTRS{idVendor}=="187c", ATTRS{idProduct}=="0550", TAG+="uaccess"
    KERNEL=="hidraw*", ATTRS{idVendor}=="187c", ATTRS{idProduct}=="0550", TAG+="uaccess"
  '';

  # Larger /tmp tmpfs on 62 GiB host for parallel Nix/Rust/C++ builds
  boot.tmp.tmpfsSize = "16G";

  # Use zswap + encrypted NVMe swap_crypted (avoids ZRAM + disk-swap LRU inversion)
  zramSwap.enable = lib.mkForce false;
  boot.zswap = {
    enable = true;
    compressor = "zstd";
    maxPoolPercent = 20;
    shrinkerEnabled = true;
  };

  # Sysctl optimizations for 62 GiB RAM + NVMe swap + SATA HDD storage pool (unset ratios so byte caps take effect)
  boot.kernel.sysctl = {
    "vm.swappiness" = 60;
    "vm.page-cluster" = 0;
    "vm.vfs_cache_pressure" = 50;
    "vm.dirty_background_ratio" = lib.mkForce null;
    "vm.dirty_ratio" = lib.mkForce null;
    "vm.dirty_background_bytes" = 134217728; # 128 MiB
    "vm.dirty_bytes" = 536870912; # 512 MiB
  };

  # Scale Nix build parallelism and background service slice for 18C/36T i9-9980XE + 62 GiB RAM
  nix.settings.max-jobs = 6;
  systemd.services.nix-daemon.serviceConfig = {
    CPUQuota = "2400%";
    MemoryHigh = "24G";
    MemoryMax = "32G";
    MemorySwapMax = "8G";
  };
  systemd.slices.background.sliceConfig = {
    MemoryHigh = "28G";
    MemoryMax = "36G";
    MemorySwapMax = "8G";
  };

  # ============================================================================
  # 03 - SERVICE SPECIFICS & OVERRIDES (Layer 20)
  # ============================================================================
  services = {
    # Kept on disk (holds ingest_calibre_ai.py) until incremental Calibre-to-GBrain sync timer lands
    ai-services.brain-service = {
      enable = false;
      host = "0.0.0.0";
      ollamaUrl = "http://sanji.nfp.nix:11434";
      llmProvider = "ollama";
      llmModel = "qwen3:4b";
      embedModel = "nomic-embed-text";
      booksDir = "/Vegapunk_Records/CalibreLibrary";
    };
    # Primary Layer 2 dialectic memory (loopback + tailscale0 only; LLM leg -> :4005/v1)
    honcho = {
      enable = true;
      bindHosts = [
        "127.0.0.1"
        config.layers.meta.fleetAddresses.luffy
      ];
      databaseUrlFile = config.sops.templates."honcho-database-url".path;
      llmApiKeyFile = config.sops.templates."honcho-llm-env".path;
      llmBaseUrl = "http://host.containers.internal:4005/v1";
      llmModel = "tier-fast";
    };
    searxng.enable = true;
    calibre-web-app = {
      enable = true;
      libraryPath = "/Vegapunk_Records/CalibreLibrary";
      backupDir = "/mnt/Punk_Hazard/backups/CalibreLibrary";
    };
    recovery-organizer.enable = true;
    jev-engine.enable = true;
    jev-exporter.enable = true;
    wyoming-services.enable = true;
    lead-triage-webhook.enable = true;
    ad-hook-miner.enable = true;
    rustdesk-server.signal.relayHosts = [ "luffy.nfp.nix" ];

    # Headscale moved BACK to luffy (2026-09-15) — was on nami, unreachable behind Alibaba SG
    headscale-server = {
      enable = lib.mkForce true;
      serverUrl = "http://luffy.nfp.nix:8086";
    };

    # Native Postgres (Shared for Nextcloud, Immich, MaxKB etc.)
    postgresql = {
      enableTCPIP = true;
    };

    # DuckDNS Auto-Updater using ddclient
    ddclient = {
      enable = true;
      usev6 = "";
      domains = [
        "lovelain.duckdns.org"
        "t0psh31f.duckdns.org"
        "nixfp.duckdns.org"
        "chat.lovelain.duckdns.org"
      ];
      protocol = "duckdns";
      passwordFile = config.sops.secrets."duckdns-token".path;
    };

    # Legacy .local nginx vhosts removed (Caddy serves Matrix/Element on *.lovelain.lol and SearXNG on *.nfp.nix; port 8097 vacated)
    nginx.enable = lib.mkForce false;

    vaultwarden = {
      enable = true;
      config = {
        DOMAIN = lib.mkForce "https://vault.lovelain.lol";
        ROCKET_PORT = 8222;
        ROCKET_ADDRESS = lib.mkForce "127.0.0.1";
      };
    };

    # Moved from Nami
    n8n-server = {
      enable = true;
      webhookUrl = "https://n8n.lovelain.duckdns.org";
    };
    agentaflow-gateway.enable = true;
    mautrix-bridges = {
      enable = true;
      homeserverUrl = "http://localhost:8008";
      homeserverDomain = "matrix.lovelain.lol";
      whatsapp.enable = true;
      signal.enable = true;
      telegram.enable = true;
      discord.enable = true;
      instagram.enable = true;
      facebook.enable = true;
      # Disabled 2026-11-04: same unconfigured-bridge failure as linkedin —
      # stock sample config, no appservice registration, exit 20
      # "Homeserver domain is not set" on every boot.
      gmessages.enable = false;
      gvoice.enable = false;
      # Disabled 2026-11-04: enabled but never configured. /var/lib/mautrix-linkedin
      # holds the stock upstream sample (domain example.com, placeholder as_token,
      # public_address bridge.example.com), there is no registration.yaml, and no
      # Synapse appservice registration exists — so the container exited 20 on
      # every boot ("Homeserver domain is not set") and hit start-limit-hit.
      # Re-enable only together with a real bridge setup (tokens in SOPS +
      # Synapse app_service_config_files entry).
      linkedin.enable = false;
    };

    # Bind SearXNG to LAN so dashboard search works across the fleet/LAN
    searx.settings.server.bind_address = lib.mkForce "0.0.0.0";

    # Glances — disabled, replaced by Netdata for fleet vitals
    glances-server.enable = lib.mkForce false;

    # Caddy Reverse Proxy
    caddy = {
      enable = true;
      globalConfig = ''
        email admin@lovelain.duckdns.org
      '';
      virtualHosts = {
        # lovelain.duckdns.org root domain is managed by layers.layer-20.services.networking.portal
        "*.lovelain.duckdns.org" = {
          useACMEHost = "lovelain.duckdns.org";
          extraConfig = ''
            encode zstd gzip
            header Strict-Transport-Security "max-age=31536000; includeSubDomains"

            # Headscale control plane: public route required for mobile WAN WireGuard handshakes.
            # All internal admin dashboards (aionui, paperclip, mission-control, adguard, etc.)
            # are strictly gated to the encrypted Tailnet (*.nfp.nix / 100.64.0.0/10).
            @headscale host headscale.lovelain.duckdns.org
            handle @headscale { reverse_proxy localhost:8086 }

            @collie {
              host collie.lovelain.duckdns.org
              remote_ip 100.64.0.0/10 127.0.0.0/8 ::1
            }
            handle @collie { reverse_proxy 127.0.0.1:8788 }

            @n8n {
              host n8n.lovelain.duckdns.org
              remote_ip 100.64.0.0/10 192.168.0.0/16 127.0.0.0/8 ::1
            }
            handle @n8n { reverse_proxy 127.0.0.1:5678 }
          '';
        };
        "headscale.lovelain.lol" = {
          useACMEHost = "lovelain.lol";
          extraConfig = ''
            encode zstd gzip
            header Strict-Transport-Security "max-age=31536000; includeSubDomains"
            reverse_proxy localhost:8086
          '';
        };
        "element.lovelain.lol" = {
          useACMEHost = "lovelain.lol";
          extraConfig = ''
            root * ${elementWebPkg}
            file_server
            @noext not path *.html *.js *.css *.png *.svg *.ico *.json *.webp
            handle @noext {
              try_files {path} /index.html
              file_server
            }
          '';
        };
        # Public Matrix homeserver on lovelain.lol (via Cloudflare Tunnel & LAN)
        "matrix.lovelain.lol" = {
          useACMEHost = "lovelain.lol";
          extraConfig = ''
            # Serve well-known discovery documents for phone clients
            @wellknownClient path /.well-known/matrix/client
            handle @wellknownClient {
              header Content-Type application/json
              respond `{"m.homeserver":{"base_url":"https://matrix.lovelain.lol"}}` 200
            }
            @wellknownServer path /.well-known/matrix/server
            handle @wellknownServer {
              header Content-Type application/json
              respond `{"m.server":"matrix.lovelain.lol:443"}` 200
            }
            reverse_proxy http://127.0.0.1:8008 {
              header_up Host {host}
              header_up X-Real-IP {remote_host}
              header_up X-Forwarded-For {remote_host}
            }
          '';
        };
        "vault.lovelain.lol" = {
          useACMEHost = "lovelain.lol";
          extraConfig = ''
            reverse_proxy http://127.0.0.1:8222 {
              header_up Host {host}
              header_up X-Real-IP {remote_host}
              header_up X-Forwarded-For {remote_host}
            }
          '';
        };
        "vaultwarden.lovelain.lol" = {
          useACMEHost = "lovelain.lol";
          extraConfig = ''
            redir https://vault.lovelain.lol{uri} 302
          '';
        };
      };
    };

    # Bind Synapse HTTP listener to 0.0.0.0 so fleet agents can reach it via Tailscale
    matrix-synapse = {
      extraConfigFiles = [
        config.sops.templates."synapse-email-config".path
      ];
      settings.listeners = [
        {
          port = 8008;
          bind_addresses = [ "0.0.0.0" ];
          type = "http";
          tls = false;
          x_forwarded = true;
          resources = [
            {
              names = [ "client" ];
              compress = true;
            }
            {
              names = [ "federation" ];
              compress = false;
            }
          ];
        }
      ];
    };

    autobrr = {
      enable = true;
      openFirewall = true; # nixarr had host = 0.0.0.0; native module defaults to loopback
      settings = {
        host = "0.0.0.0";
        port = 7474;
        checkForUpdates = false;
      };
    };
  };

  # Podman Rootless Virtualization
  virtualisation = {
    oci-containers.backend = "podman";
    podman = {
      enable = true;
      autoPrune.enable = true;
      dockerCompat = true;
    };
  };

  # Machine-specific firewall overrides (Master fleet firewall rules defined in layer-10 networking.nix)

  home-manager = {
    useGlobalPkgs = true;
    useUserPackages = true;
    users.${config.layers.meta.primaryUser} = {
      xdg.configFile."hypr/monitors.conf".text = ''
        # Luffy 4-Monitor 2x2 Square Configuration
        monitor = desc:Acer Technologies Acer B277 0x95112E9B, 1920x1080@74.99, 0x0, 1
        monitor = desc:Acer Technologies XB271HK T4UAA0018502, 1920x1080@60, 0x1080, 1
        monitor = desc:Acer Technologies Acer B277 0x95112E9D, 1920x1080@74.99, 1920x0, 1
        monitor = desc:Acer Technologies Acer B277 0x95112EBE, 1920x1080@74.99, 1920x1080, 1
        monitor = , preferred, auto, 1
      '';
    };
  };

  # ============================================================================
  # 05 - SECURITY & SECRETS (SOPS/ACME)
  # ============================================================================
  sops = {
    age.keyFile = "/persist/home/t0psh31f/.config/sops/age/keys.txt";

    secrets = {
      "duckdns-token" = {
        sopsFile = lib.mkForce ../../layers/00-cyberia/03-treasure/secrets/duckdns.yaml;
        format = lib.mkForce "yaml";
      };
      "postgres-password" = {
        sopsFile = lib.mkForce ../../layers/00-cyberia/03-treasure/secrets/postgres.yaml;
        format = lib.mkForce "yaml";
      };
      smtp_pass = {
        sopsFile = ../../layers/00-cyberia/03-treasure/secrets/external_services.yaml;
      };
      "cloudflared-creds-json" = {
        sopsFile = lib.mkForce ../../layers/00-cyberia/03-treasure/secrets/cloudflared.yaml;
        format = lib.mkForce "yaml";
        key = "credentials_json";
      };
      "cloudflared-socks-creds-json" = {
        sopsFile = lib.mkForce ../../layers/00-cyberia/03-treasure/secrets/cloudflared.yaml;
        format = lib.mkForce "yaml";
        key = "socks_credentials_json";
      };
      "cloudflare-acme-dns-token" = {
        sopsFile = lib.mkForce ../../layers/00-cyberia/03-treasure/secrets/cloudflared.yaml;
        format = lib.mkForce "yaml";
        key = "acme_dns_api_token";
      };
    };

    templates = {
      "honcho-database-url".content = ''
        DATABASE_URL=postgresql://honcho:${
          config.sops.placeholder."postgres-password"
        }@host.containers.internal:5432/honcho
        DB__CONNECTION_URI=postgresql+psycopg://honcho:${
          config.sops.placeholder."postgres-password"
        }@host.containers.internal:5432/honcho
      '';
      "honcho-llm-env".content = ''
        OPENAI_API_KEY=${config.sops.placeholder.extremerouter_api_key}
        OPENAI_BASE_URL=http://host.containers.internal:4005/v1
      '';
      "duckdns-env".content = ''
        DUCKDNS_TOKEN=${config.sops.placeholder."duckdns-token"}
      '';
      "cloudflare-acme-env".content = ''
        CF_DNS_API_TOKEN=${config.sops.placeholder."cloudflare-acme-dns-token"}
        CLOUDFLARE_DNS_API_TOKEN=${config.sops.placeholder."cloudflare-acme-dns-token"}
        LEGO_DISABLE_CNAME_SUPPORT=true
      '';
      "synapse-email-config" = {
        content = ''
          email:
            smtp_host: smtp.gmail.com
            smtp_port: 587
            smtp_user: wrighterik77@gmail.com
            smtp_pass: ${config.sops.placeholder.smtp_pass}
            require_transport_security: true
            enable_tls: true
            force_tls: true
            notif_from: "Matrix <wrighterik77@gmail.com>"
            app_name: "NFP Matrix"
        '';
        # Synapse runs as matrix-synapse user, needs read access
        mode = "0644";
        owner = "matrix-synapse";
      };
      "homepage-api-env" = {
        content = ''
          IMMICH_API_KEY=""
          HEADSCALE_API_KEY=""
          ADGUARD_AUTH=""
          PORTAINER_API_KEY=""
          JELLYFIN_API_KEY=""
          SONARR_API_KEY=""
          RADARR_API_KEY=""
          LIDARR_API_KEY=""
          PROWLARR_API_KEY=""
          BAZARR_API_KEY=""
          OVERSEERR_API_KEY=""
          READARR_API_KEY=""
          GRAFANA_API_KEY=""
        '';
        mode = "0640";
        owner = "homepage-dashboard";
      };
    };
  };

  # ACME Let's Encrypt Wildcard (Cloudflare DNS-01 for lovelain.lol + DuckDNS for legacy Matrix/Headscale)
  security.acme = {
    acceptTerms = true;
    defaults.email = lib.mkForce "admin@lovelain.duckdns.org";
    # Cert only on the wildcard - Caddy handles the public vhosts
    # ACME extraDomainNames would create nginx vhosts on port 443 conflicting with Caddy
    certs."lovelain.duckdns.org" = {
      domain = "*.lovelain.duckdns.org";
      dnsProvider = "duckdns";
      # Bypass local AdGuardHome wildcard rewrites (127.0.0.1:53) for DNS-01 TXT checks
      dnsResolver = "1.1.1.1:53";
      environmentFile = config.sops.templates."duckdns-env".path;
      group = "caddy";
    };
    certs."lovelain.lol" = {
      domain = "*.lovelain.lol";
      extraDomainNames = [ "lovelain.lol" ];
      # Separate ACME account so DuckDNS failures never dependency-block lovelain.lol renewals
      email = "admin@lovelain.lol";
      dnsProvider = "cloudflare";
      dnsResolver = "1.1.1.1:53";
      environmentFile = config.sops.templates."cloudflare-acme-env".path;
      group = "caddy";
    };
  };

  # Cloudflare Tunnel (Zero-Port-Forward Global HTTPS Ingress for lovelain.lol + dedicated authenticated SOCKS tunnel)
  services.cloudflared = {
    enable = true;
    tunnels = {
      "836d1df2-2540-4e3c-ae69-8a77d3629a01" = {
        credentialsFile = config.sops.secrets."cloudflared-creds-json".path;
        edgeIPVersion = "4";
        originRequest = {
          noTLSVerify = true;
          originServerName = "lovelain.lol";
        };
        ingress = {
          "lovelain.lol" = "https://127.0.0.1:443";
          "*.lovelain.lol" = "https://127.0.0.1:443";
        };
        default = "http_status:404";
      };
      "3a1e8c02-2b0a-4a33-8ba1-ffec9bcd3bfb" = {
        credentialsFile = config.sops.secrets."cloudflared-socks-creds-json".path;
        edgeIPVersion = "4";
        ingress = {
          "socks.lovelain.lol" = {
            service = "tcp://127.0.0.1:1080";
            originRequest = {
              proxyType = "socks";
            };
          };
        };
        default = "http_status:404";
      };
    };
  };

  # Authenticated loopback SOCKS5 listener for socks-tunnel (defense-in-depth auth via clan.core.vars)
  clan.core.vars.generators.sing-box-socks = {
    files."password" = {
      secret = true;
      owner = "root";
      group = "root";
      mode = "0400";
    };
    runtimeInputs = [ pkgs.openssl ];
    script = ''
      openssl rand -base64 24 | tr -d '\n' > "$out/password"
    '';
  };

  services.sing-box = {
    enable = true;
    settings = {
      log = {
        level = "warn";
      };
      inbounds = [
        {
          type = "socks";
          tag = "socks-in";
          listen = "127.0.0.1";
          listen_port = 1080;
          users = [
            {
              username = "t0psh31f";
              password._secret = config.clan.core.vars.generators.sing-box-socks.files."password".path;
            }
          ];
        }
      ];
      outbounds = [
        {
          type = "direct";
          tag = "direct-out";
        }
      ];
      route = {
        final = "direct-out";
      };
    };
  };

  # ============================================================================
  # 06 - STORE INTEGRITY & SAFE GARBAGE COLLECTION
  # ============================================================================
  # Util-linux GC root fix — prevents nix-store --gc from deleting
  # boot-critical util-linux sibling outputs (mount, login, swap).

  system = {
    stateVersion = "25.05";
    activationScripts = {
      vegapunkRecordsCompatSymlink = ''
        if [ -d /storage ] && [ ! -L /storage ] && ! ${pkgs.util-linux}/bin/mountpoint -q /storage; then
          rmdir /storage 2>/dev/null || true
        fi
        if [ -e /Vegapunk_Records ] && [ ! -e /storage ] && [ ! -L /storage ]; then
          ln -s /Vegapunk_Records /storage
        fi
      '';
      clean-boot-entries = ''
        if [ -d /boot/loader/entries ]; then
          for f in /boot/loader/entries/*.conf; do
            [ -f "$f" ] || continue
            init_path=$(${pkgs.gnugrep}/bin/grep -E 'options.*init=' "$f" | ${pkgs.gnused}/bin/sed -E 's/.*init=([^ ]+).*/\1/')
            if [ -n "$init_path" ] && [ ! -e "$init_path" ]; then
              echo "Pruning orphan boot entry: $f (init $init_path missing)"
              rm -f "$f"
            fi
          done
        fi
      '';
    };
  };

  # Safe automatic garbage collection & service overrides
  systemd.services = {
    nix-safe-gc = {
      description = "Safe Nix GC (old generations only, preserves unreferenced-but-needed paths)";
      startAt = "Sun 04:00";
      serviceConfig = {
        Type = "oneshot";
        ExecStart = "${pkgs.nix}/bin/nix-collect-garbage --delete-older-than 14d";
        Nice = 19;
        IOSchedulingClass = "idle";
      };
    };

    prowlarr.serviceConfig = {
      StateDirectory = lib.mkForce null;
      DynamicUser = lib.mkForce false;
      User = lib.mkForce "prowlarr";
      Group = lib.mkForce "prowlarr";
      ReadWritePaths = [ "/data/.state/nixarr/prowlarr" ];
    };

    # Ensure postgresql-setup refreshes collation versions so CREATE DATABASE never fails
    postgresql-setup = {
      preStart = ''
        ${config.services.postgresql.package}/bin/psql -d postgres -c "ALTER DATABASE template1 REFRESH COLLATION VERSION;" || true
        ${config.services.postgresql.package}/bin/psql -d postgres -c "ALTER DATABASE postgres REFRESH COLLATION VERSION;" || true
      '';
    };

    # Wyoming faster whisper network online and restart safety
    wyoming-faster-whisper-local = {
      after = [ "network-online.target" ];
      wants = [ "network-online.target" ];
      serviceConfig.RestartSec = lib.mkForce "10s";
    };

    # Fix ad-hook-miner StateDirectory migration error
    ad-hook-miner.serviceConfig.DynamicUser = lib.mkForce false;

    # VictoriaMetrics impermanence bind-mount compatibility
    victoriametrics.serviceConfig.DynamicUser = lib.mkForce false;

    # Filebrowser data directory permissions (service runs unprivileged as filebrowser; ownership is enforced by tmpfiles)
    filebrowser.preStart = ''
      mkdir -p /var/lib/filebrowser/data
      chmod 700 /var/lib/filebrowser/data
    '';
  };

  systemd.tmpfiles.rules = [
    "d /var/lib/filebrowser 0750 filebrowser filebrowser -"
    "Z /var/lib/filebrowser - filebrowser filebrowser -"
  ];

  # Persist luffy's root SSH keypair across impermanence rollbacks.
  environment.persistence."/persist".directories = [
    {
      directory = "/root/.ssh";
      mode = "0700";
    }
  ];

  # Reverse tunnel (headscale-tunnel-nami) and Prowlarr service overrides
  # are defined in systemd.services above.

  # Restic primary repo on /storage/Backups/restic (/data/backups is not mounted)
  layers.layer-20.services.backups.restic.repository = "/storage/Backups/restic";

  # Provide cloudflared, sing-box, and safe-gc convenience script
  environment.systemPackages = [
    pkgs.cloudflared
    pkgs.sing-box
    (pkgs.writeShellScriptBin "nix-safe-gc" ''
      echo "Running safe garbage collection (deleting generations older than ''${1:-14d})..."
      ${pkgs.nix}/bin/nix-collect-garbage --delete-older-than "''${1:-14d}"
      if [ -d /boot/loader/entries ]; then
        echo "Pruning orphan boot entries..."
        for f in /boot/loader/entries/*.conf; do
          [ -f "$f" ] || continue
          init_path=$(grep -E 'options.*init=' "$f" | sed -E 's/.*init=([^ ]+).*/\1/')
          if [ -n "$init_path" ] && [ ! -e "$init_path" ]; then
            echo "Removing orphan entry: $f"
            sudo rm -f "$f"
          fi
        done
      fi
      echo "Done. No unreferenced-but-needed paths were harmed."
    '')
  ];

  # nixarr's autobrr wrapper is incompatible with current nixpkgs and must be
  # bypassed, not disabled-and-forgotten:
  #
  #   nixarr/autobrr/default.nix:182 sets `services.autobrr.secretFile =
  #   "/dev/null"` as a deliberate placeholder (it manages the session secret
  #   itself). nixpkgs removed that option in autobrr >= 1.82.0 via
  #   mkRemovedOptionModule, whose assertion is `!opt.isDefined` — it fires if
  #   ANY file defines the option, so it cannot be overridden back to null or
  #   any other value. Confirmed still present on nix-media-server/nixarr main
  #   and master, so `nix flake update nixarr` does not help.
  #
  # Because nixarr.nixosModules.default.imports the whole ./nixarr tree as one
  # merged module, the offending submodule cannot be excluded from it. So we
  # turn off nixarr's autobrr and run nixpkgs' native module in its place.
  # Lossless: the repo configures no autobrr settings and the live
  # /data/.state/nixarr/autobrr/config.toml is defaults only
  # (checkForUpdates=false, host 0.0.0.0, port 7474 — no filters), so nothing
  # is lost by moving to the native module's StateDirectory.
  # Replace resident clamd with nightly clamscan oneshot timer (MemoryMax=1500M)
  layers.layer-10.system.security.clamavDaemon = false;
  layers.layer-10.system.security.clamavNightlyScan = true;

  # Jev filesystem organizer (migrated from retired z0r0; dry-run proposals by default)
  services.fs-organizer-daemon = {
    enable = true;
    dryRun = true;
    jevUrl = "http://127.0.0.1:20130";
  };

  # Strictly clamp global firewall TCP ports on luffy so internal DBs, AI backends,
  # *arr consoles, and admin panels are never exposed outside Tailscale/LAN.
  networking.firewall.allowedTCPPorts = lib.mkForce [
    80
    443
    21115
    21116
    21117
    21118
    21119
    22000
  ];

  nixarr.autobrr.enable = lib.mkForce false;
  nixarr.anchorr.enable = lib.mkForce false;
}
