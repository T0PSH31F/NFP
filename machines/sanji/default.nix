{
  lib,
  ...
}:
{
  # ============================================================================
  # 00 - CORE IMPORTS
  # ============================================================================
  imports = [
    ./hardware.nix

    ../../layers/10-system/13-users/t0psh31f.nix
  ];

  # ============================================================================
  # 01 - MACHINE IDENTITY
  # ============================================================================
  networking.hostName = "sanji";
  system.stateVersion = "26.05";

  # Bootloader (systemd-boot with EFI)
  boot.loader = {
    systemd-boot.enable = true;
    efi.canTouchEfiVariables = true;
  };

  # ----------------------------------------------------------------------------
  # AVAILABLE PROFILES / TAGS (declared authoritatively in clan.nix)
  # ----------------------------------------------------------------------------
  # desktop, workstation, laptop, gaming, development, intel-13th-gen,
  # gpu-compute, ai-agent, ai-router, ai-inference, agent-orchestrator
  # ----------------------------------------------------------------------------

  programs.herdr.enable = true;

  services.feishin = {
    enable = true;
    mode = "desktop";
    serverConnection = {
      url = "https://navidrome.lovelain.lol";
      serverType = "navidrome";
      name = "luffy Navidrome";
    };
  };

  # ============================================================================
  # 02 - LAYERED FEATURE FLAGS (Overrides)
  # ============================================================================
  layers = {
    layer-10.system = {
      hardware.kernel = "zen";
      mobile.android.enable = true;
      config = {
        impermanence.enable = true;
        jarvis-core.enable = true;
        nas-mounts.enable = true;
        security-hardening.enable = true;
      };
      virtualization.enable = true;
      sessionResilience.enable = true;
    };
    layer-30.theming.themes.greeter = {
      type = "sddm-astronaut";
      sddm-astronaut.videoTheme = "thousand-sunny";
    };
    layer-40.desktop.noctalia.idle = {
      dpmsIgnoreAc = true; # Never shut screen off while plugged in to AC power
      lockIgnoreAc = true; # Never lock screen while plugged in to AC power
    };
    desktop = {
      experience = "noctalia-umbriel";
      noctalia.defaultCompositor = "umbriel";
    };
  };

  # Prevent display power-off / blanking when plugged in
  boot.kernelParams = [ "consoleblank=0" ];
  # Eliminate ZRAM + swapfile LRU inversion: use zswap + 1x RAM disk swapfile for hibernation
  zramSwap.enable = lib.mkForce false;
  boot.zswap = {
    enable = true;
    compressor = "zstd";
    maxPoolPercent = 20;
    shrinkerEnabled = true;
  };
  boot.kernel.sysctl = {
    "vm.swappiness" = 60;
    "vm.page-cluster" = 0;
    "vm.min_free_kbytes" = 131072;
  };

  # ============================================================================
  # 03 - HARDWARE & GRAPHICS (Dell Precision 7680)
  # ============================================================================
  # Intel 13th Gen Raptor Lake UHD (PCI:0:2:0) + Nvidia RTX 1000 Ada (PCI:1:0:0)
  hardware.nvidia = {
    enable = true;
    open = lib.mkDefault true;
    modesetting.enable = lib.mkDefault true;
    powerManagement.enable = lib.mkForce true; # Save/restore VRAM across hibernate
    powerManagement.finegrained = false; # Keep dGPU awake so physical HDMI port receives display clock
    prime = {
      offload = {
        enable = true;
        enableOffloadCmd = true;
      };
      intelBusId = "PCI:0:2:0";
      nvidiaBusId = "PCI:1:0:0";
    };
  };

  # ============================================================================
  # 04 - SERVICES & AI STACK
  # ============================================================================
  powerManagement.enable = true;

  services = {
    logind.settings.Login = {
      IdleAction = "ignore";
      HandleLidSwitch = "hibernate";
      HandleLidSwitchExternalPower = "hibernate";
      HandleLidSwitchDocked = "ignore";
    };

    ai-services = {
      # Amendment 2: PostgreSQL lives strictly on control-plane luffy (never 16 GiB leaf sanji)
      postgresql.enable = lib.mkForce false;
      ollama = {
        enable = true;
        host = "0.0.0.0";
        acceleration = "cuda";
      };
      brain-service.client = {
        enable = true;
        url = "http://luffy.nfp.nix:8010";
      };
    };

    jev-engine = {
      enable = true;
      port = 20130;
      host = "127.0.0.1";
      mode = "local";
    };

    email-triage-daemon = {
      enable = true;
      jevUrl = "http://127.0.0.1:20130";
      himalayaAccount = "wrighterik77,lovelainautomations";
      confidenceThreshold = 0.80;
      interval = "5m";
    };

    infrastructure.langfuse = {
      enable = false; # Centralized on luffy (luffy.nfp.nix)
      port = 3005;
    };

    polyfloor.enable = false; # Disabled (zero deletion): Pi Durable TS replaces overlapping orchestrator
    wyoming-services.enable = false; # Centralized on luffy (always-on 62 GiB RAM)

    # NFP owns nfp-jev-classifier (:20127), pi-durable-daemon (:8089), nfp-todo-web (:8765), and email-triage-daemon (:20130);
    # Clan/Jarvis owns jarvis-pwa (:8096), jarvis-screenpipe, jarvis-dream-cycle, jarvis-oncall-agent.
    # Keep jarvis-task-watcher (agents.enable) disabled so it cannot auto-complete todo.md checkboxes without verification.
    jarvis = {
      core.enable = false;
      harness.enable = false;
      emailTriage.enable = false;
      agents.enable = false;
    };
  };

  layers.layer-60.gui.security.pentest-containers.enable = true;

  # Phase 3: disable redundant UIs cleanly (zero deletions); Unified Command Center runs on luffy:3102 (gate.nfp.nix)
  layers.layer-77.dash-desk-ui.jarvis-pwa.enable = false;
  services.jarvis.pwa.enable = lib.mkForce false;

  layers.layer-76.hermes-dashboard.enable = false;
  layers.layer-76.hermes-live-voice.enable = true;

  # Amendment 4: retire broken nfp-jev-classifier (:20127) OpenAI chat proxy; keep jev-engine (:20130)
  layers.layer-78.llm-routers.jev = {
    enable = false;
    port = 20127;
    host = "127.0.0.1";
    upstreamRouterUrl = "http://luffy.nfp.nix:4000";
    ollamaUrl = "http://127.0.0.1:11434";
    ollamaModel = "qwen3.5:9b";
  };

  # Local OmniRoute failover peer hardened (no global firewall, no disk .env)
  services.ai-services.omniroute = {
    enable = false; # Amendment 2/4: sanji is a thin leaf using luffy LiteLLM (:4000) + local Ollama CUDA (:11434)
    port = 20128;
    environmentFile = null;
  };

  # Amendment 2: disable magnitude-inference (:11436) to protect sanji's 6 GB RTX 1000 Ada VRAM for Ollama CUDA
  services.magnitude-inference.enable = lib.mkForce false;
  layers.layer-74.ai-infra.credential-proxy.enable = true;

  layers.layer-20.services.config.netdata.enable = lib.mkForce false;
  layers.layer-76.orchestrators = {
    paperclip = {
      enable = false;
      client.enable = true;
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
  };
  layers.layer-78.llm-routers.extreme-router.enable = false;
  layers.layer-71.harness.nod = {
    enable = true;
    desktop.enable = true;
    server.enable = false;
  };

  # Trust luffy's internal Caddy root CA so sanji services/agents reach https://*.nfp.nix cleanly
  security.pki.certificateFiles = [
    ../../layers/20-services/21-networking/caddy-local-ca.crt
  ];

  # ============================================================================
  # 05 - SECURITY & SECRETS (SOPS)
  # ============================================================================
  sops = {
    age.keyFile = "/persist/var/lib/sops-nix/key.txt";
  };
}
