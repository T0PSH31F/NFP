{
  config,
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
  # AVAILABLE PROFILES / TAGS
  # ----------------------------------------------------------------------------
  # desktop: Noctalia-Hyprland, wayland portals, pipewire, blueman, GUI packages
  # workstation: base limits, themes, networking (tailscale, ssh)
  # laptop: battery optimizations, brightnessctl, power-profiles
  # development: coding tools, VSCode, python, git
  # ai-router: ExtremeRouter proxy, Jev, OmniRoute
  # ai-inference: Ollama local LLM runtime
  # agent-orchestrator: Hermes, MCP, agent sandboxes, Mission Control, Polyfloor
  # ----------------------------------------------------------------------------
  machine.tags = [
    "desktop"
    "workstation"
    "laptop"
    "gaming"
    "development"
    "intel-13th-gen"
    "gpu-compute"
    "ai-router"
    "ai-inference"
    "agent-orchestrator"
  ];

  programs.herdr.enable = true;

  services.feishin = {
    enable = true;
    mode = "desktop";
    serverConnection = {
      url = "http://100.64.0.1:4533";
      serverType = "navidrome";
      name = "z0r0 Navidrome";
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
  # Avoid aggressive disk/zram swapping when free RAM is plentiful (sanji has /persist/swapfile beneath zram0)
  boot.kernel.sysctl."vm.swappiness" = 15;

  # ============================================================================
  # 03 - HARDWARE & GRAPHICS (Dell Precision 7680)
  # ============================================================================
  # Intel 13th Gen Raptor Lake UHD (PCI:0:2:0) + Nvidia RTX 1000 Ada (PCI:1:0:0)
  hardware.nvidia = {
    enable = true;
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
  services = {
    logind.settings.Login = {
      IdleAction = "ignore";
      LidSwitchExternalPower = "ignore";
    };

    ai-services = {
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
      host = "0.0.0.0";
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
      enable = false; # Centralized on luffy (100.64.0.3)
      port = 3005;
    };

    polyfloor.enable = true;
    wyoming-services.enable = true;

    # NFP owns nfp-jev-classifier (:20127), pi-durable-daemon (:8089), and email-triage-daemon (:20130);
    # Clan/Jarvis owns jarvis-pwa (:8096), jarvis-screenpipe, jarvis-task-watcher, jarvis-dream-cycle, jarvis-oncall-agent.
    jarvis = {
      core.enable = false;
      harness.enable = false;
      emailTriage.enable = false;
    };
  };

  layers.layer-60.gui.security.pentest-containers.enable = true;

  layers.layer-77.dash-desk-ui.jarvis-pwa.enable = true;
  services.jarvis.pwa.host = "0.0.0.0";
  networking.firewall.interfaces."tailscale0".allowedTCPPorts = [ 8096 ];

  layers.layer-76.hermes-dashboard.enable = true;
  layers.layer-76.hermes-live-voice.enable = true;

  layers.layer-78.llm-routers.jev = {
    enable = true;
    port = 20127;
    host = "127.0.0.1";
    upstreamRouterUrl = "http://100.64.0.1:20128";
    ollamaUrl = "http://127.0.0.1:11434";
    ollamaModel = "qwen3.5:9b";
  };

  layers.layer-20.services.config.netdata.enable = true;
  layers.layer-76.orchestrators = {
    paperclip = {
      enable = false;
      client.enable = true;
      remoteHost = "luffy.nfp.nix";
    };
    aionui = {
      enable = false;
      client.enable = true;
      remoteHost = "luffy.nfp.nix";
    };
    mission-control = {
      enable = false;
      client.enable = true;
      remoteHost = "luffy.nfp.nix";
    };
  };
  layers.layer-78.llm-routers.extreme-router.enable = false;

  # ============================================================================
  # 05 - SECURITY & SECRETS (SOPS)
  # ============================================================================
  sops = {
    age.keyFile = "/persist/home/t0psh31f/.config/sops/age/keys.txt";
  };
}
