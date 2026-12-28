# Tier: 77-dash-desk-ui
# Module: agent-oversight.nix
# Purpose: NFP Agent Oversight & Token Economy Console (:3102) — unified live view of
#          ExtremeRouter token spend, Hermes & Pi sessions, efficiency guardrails,
#          task/book boards, and on-demand fleet evaluations.
# Option Path: layers.layer-77.agent-oversight
# Enabling Host Tags: homelab, ai-router, agent-orchestrator
# RAM Footprint: light (<40MB)
{
  config,
  lib,
  pkgs,
  osConfig ? config,
  ...
}:
let
  cfg = osConfig.layers.layer-77.agent-oversight or { };
  primaryUser = osConfig.layers.meta.primaryUser or "t0psh31f";
  port = cfg.port or 3102;
  dataDir = cfg.dataDir or "/var/lib/agent-oversight";
  tailnetDomain = osConfig.layers.meta.tailnetDomain or "nfp.nix";
  ntfyPort = osConfig.layers.layer-20.services.config.ntfy-sh.port or 8099;
  gateDataDir = "/home/${primaryUser}/.local/share/nfp-gate";
  booksRoot = "/home/${primaryUser}/Projects/Autonomous_Income/Books";
  alertDir = "/home/${primaryUser}/.local/share/nfp-alerts";
  urgentChannelList = cfg.urgentAlertChannels or [ "matrix" "ntfy" ];
  urgentCfg = cfg.urgentAlertConfig or { };
  defaultNtfyTokenFile =
    osConfig.clan.core.vars.generators.ntfy-sh.files."publisher-token".path
      or "/run/secrets/ntfy_publisher_token";
  defaultMatrixTokenFile =
    osConfig.sops.secrets.matrix_access_token.path
      or "/run/secrets/matrix_access_token";
  urgentChannelsJson = builtins.toJSON {
    ntfy = {
      enable = builtins.elem "ntfy" urgentChannelList;
      url = urgentCfg.ntfy.url or "http://127.0.0.1:${toString ntfyPort}/nfp-alerts";
      tokenFile = urgentCfg.ntfy.tokenFile or defaultNtfyTokenFile;
    };
    matrix = {
      enable = builtins.elem "matrix" urgentChannelList;
      homeserverUrl = urgentCfg.matrix.homeserverUrl or "http://127.0.0.1:8008";
      roomId = urgentCfg.matrix.roomId or "";
      accessTokenFile = urgentCfg.matrix.accessTokenFile or defaultMatrixTokenFile;
    };
    telegram = {
      enable = builtins.elem "telegram" urgentChannelList;
      endpointUrl = urgentCfg.telegram.endpointUrl or "";
      chatId = urgentCfg.telegram.chatId or "";
      tokenFile = urgentCfg.telegram.tokenFile or "";
    };
  };
  oversightApp = pkgs.runCommand "agent-oversight-app" { } ''
    mkdir -p $out/command_center_ui
    cp ${./command_center.py} $out/command_center.py
    cp ${./ws_lite.py} $out/ws_lite.py
    cp ${./command_center_ui/index.html} $out/command_center_ui/index.html
    cp ${./command_center_ui/app.css} $out/command_center_ui/app.css
    cp ${./command_center_ui/app.js} $out/command_center_ui/app.js
    cp ${./nfp-gate.py} $out/nfp-gate.py
    cp ${./agent_oversight.py} $out/agent_oversight.py
    cp ${./oversight_summary.py} $out/oversight_summary.py
  '';
in
{
  options.layers.layer-77.agent-oversight = {
    enable = lib.mkEnableOption "NFP Agent Oversight & Token Economy Web Console";

    port = lib.mkOption {
      type = lib.types.port;
      default = 3102;
      description = "Listen port for Agent Oversight web console";
    };

    dataDir = lib.mkOption {
      type = lib.types.str;
      default = "/var/lib/agent-oversight";
      description = "Persistent state directory for budget guardrails and eval history";
    };

    urgentAlertChannels = lib.mkOption {
      type = lib.types.listOf (
        lib.types.enum [
          "matrix"
          "ntfy"
          "telegram"
        ]
      );
      default = [
        "matrix"
        "ntfy"
      ];
      description = "Enabled outbound channels for urgent-only alerts (Needs Approval / Breaker Tripped).";
    };

    urgentAlertConfig = {
      ntfy = {
        url = lib.mkOption {
          type = lib.types.str;
          default = "http://127.0.0.1:${toString ntfyPort}/nfp-alerts";
          description = "Hardened ntfy-sh topic URL on loopback.";
        };
        tokenFile = lib.mkOption {
          type = lib.types.str;
          default = defaultNtfyTokenFile;
          description = "Runtime sops/clan secret file containing authenticated ntfy Bearer token (never anonymous).";
        };
      };

      matrix = {
        homeserverUrl = lib.mkOption {
          type = lib.types.str;
          default = "http://127.0.0.1:8008";
          description = "Matrix Synapse loopback base URL.";
        };
        roomId = lib.mkOption {
          type = lib.types.str;
          default = "";
          description = "Target Matrix room ID for urgent approval/breaker alerts.";
        };
        accessTokenFile = lib.mkOption {
          type = lib.types.str;
          default = defaultMatrixTokenFile;
          description = "Runtime sops-nix secret file containing Matrix bot access token.";
        };
      };

      telegram = {
        endpointUrl = lib.mkOption {
          type = lib.types.str;
          default = "";
          description = "Optional Hermes Telegram bridge or Telegram Bot API sendMessage URL.";
        };
        chatId = lib.mkOption {
          type = lib.types.str;
          default = "";
          description = "Target Telegram chat ID.";
        };
        tokenFile = lib.mkOption {
          type = lib.types.str;
          default = "";
          description = "Optional runtime secret file containing bridge/bot auth token.";
        };
      };
    };
  };

  config = lib.mkMerge [
    {
      nfp.services.agent-oversight = {
        enable = cfg.enable or false;
        host = "luffy";
        bind = "127.0.0.1";
        inherit port;
        tailnetName = "gate";
        tls = "headscale";
        sso.enable = true;
        homepage = {
          enable = true;
          category = "luffy";
          order = 1;
          title = "Unified Command Center (EVA)";
          subtitle = "EVA Telemetry · Inbox, Memos, /steer, Spend & Memory";
          icon = "terminal";
          dashboardUrl = "https://gate.${tailnetDomain}";
          metric = {
            mode = "health-only";
          };
        };
        healthcheck = {
          enable = true;
          path = "/health";
          expectedStatus = 200;
        };
      };
    }

    (lib.mkIf (cfg.enable or false) {
      # Ensure agent-oversight (User = t0psh31f, Group = users) can read the Matrix urgent-alert bot token
      sops.secrets.matrix_access_token = lib.mkIf (builtins.elem "matrix" urgentChannelList) {
        group = lib.mkForce "users";
        mode = lib.mkForce "0440";
      };

      systemd.tmpfiles.rules = [
        "d ${dataDir} 0750 ${primaryUser} users -"
        "d ${gateDataDir} 0750 ${primaryUser} users -"
        "d ${gateDataDir}/actions 0750 ${primaryUser} users -"
        "d ${gateDataDir}/ephemeral 0700 ${primaryUser} users -"
      ];

      systemd.services.agent-oversight = {
        description = "NFP Unified Command Center (:3102 + gate.nfp.nix)";
        after = [
          "network-online.target"
          "pi-durable-ts.service"
          "agent-guardrails.service"
          "gbrain.service"
        ];
        wants = [ "network-online.target" ];
        wantedBy = [ "multi-user.target" ];
        path = [
          pkgs.bash
          pkgs.coreutils
          pkgs.curl
          pkgs.git
          pkgs.jq
          pkgs.pipewire
          pkgs.python3
          pkgs.systemd
          pkgs.tmux
          pkgs.xdg-utils
        ];
        environment = {
          COMMAND_CENTER_HOST = "0.0.0.0";
          COMMAND_CENTER_PORT = toString port;
          OVERSIGHT_HOST = "0.0.0.0";
          OVERSIGHT_PORT = toString port;
          OVERSIGHT_DATA_DIR = dataDir;
          NFP_GATE_DATA_DIR = gateDataDir;
          NFP_GATE_BOOKS_ROOT = booksRoot;
          NFP_ALERT_DIR = alertDir;
          NFP_GATE_URL = "https://gate.${tailnetDomain}";
          NFP_GATE_NTFY_URL = "http://127.0.0.1:${toString ntfyPort}/nfp-alerts";
          URGENT_ALERT_CHANNELS_JSON = urgentChannelsJson;
          PI_DURABLE_URL = "http://127.0.0.1:${toString (osConfig.layers.layer-71.harness.pi-durable-ts.port or 8089)}";
          GUARDRAILS_URL = "http://127.0.0.1:${toString (osConfig.layers.layer-78.llm-routers.guardrails.port or 4005)}";
          GBRAIN_URL = "http://127.0.0.1:${toString (osConfig.layers.layer-73.memory.gbrain.port or 8012)}";
          HONCHO_URL = "http://127.0.0.1:${toString (osConfig.services.honcho.port or 8000)}";
          NFP_TODO_FILE = "/home/${primaryUser}/Notes/EverOS/todo.md";
          GBRAIN_VAULT_DIR = "/home/${primaryUser}/Notes/EverOS";
          LANGFUSE_URL = "https://langfuse.${tailnetDomain}";
          GRAFANA_URL = "https://grafana.${tailnetDomain}";
          PYTHONPATH = "${oversightApp}";
          NO_PROXY = "127.0.0.1,localhost,luffy.${tailnetDomain},gate.${tailnetDomain}";
          XDG_RUNTIME_DIR = "/run/user/1000";
          STARVOX_64_BIN = "/run/current-system/sw/bin/starvox-64";
          STARVOX_BIN = "/run/current-system/sw/bin/starvox-64";
          PYTHONUNBUFFERED = "1";
        };
        serviceConfig = {
          Type = "simple";
          User = primaryUser;
          Group = "users";
          SupplementaryGroups = [ "hermes" ];
          ExecStart = "${pkgs.python3}/bin/python3 ${oversightApp}/command_center.py --host 0.0.0.0 --port ${toString port}";
          Restart = "on-failure";
          RestartSec = "5s";
          MemoryMax = "256M";
        };
      };

      systemd.services.hermes-6h-summary = {
        description = "Hermes Quarterly 6-Hour Agentic Summary & Starvox-64 Voice Brief";
        after = [
          "agent-oversight.service"
        ];
        wants = [ "agent-oversight.service" ];
        path = [
          pkgs.bash
          pkgs.coreutils
          pkgs.curl
          pkgs.pipewire
          pkgs.python3
          pkgs.systemd
        ];
        environment = {
          OVERSIGHT_DATA_DIR = dataDir;
          PYTHONPATH = "${oversightApp}";
          NO_PROXY = "127.0.0.1,localhost,luffy.nfp.nix";
          XDG_RUNTIME_DIR = "/run/user/1000";
          STARVOX_64_BIN = "/run/current-system/sw/bin/starvox-64";
          HERMES_SUMMARIES_DIR = "/home/${primaryUser}/Notes/EverOS/summaries";
          HERMES_DECISIONS_DIR = "/home/${primaryUser}/Notes/EverOS/decisions";
        };
        serviceConfig = {
          Type = "oneshot";
          User = primaryUser;
          Group = "users";
          SupplementaryGroups = [ "hermes" ];
          ExecStart = "${pkgs.python3}/bin/python3 ${oversightApp}/agent_oversight.py --generate-summary";
        };
      };

      systemd.timers.hermes-6h-summary = {
        description = "Run Hermes Agentic Review at 00:00, 08:00, 12:00, 16:00, 20:00";
        wantedBy = [ "timers.target" ];
        timerConfig = {
          OnCalendar = "00,08,12,16,20:00:00";
          Persistent = true;
          Unit = "hermes-6h-summary.service";
        };
      };

      # Agent 2: Promo, Intro-Offer & Bankroll-Ladder Strategist (every 3h)
      systemd.services.hermes-promo-hunter = {
        description = "Agent 2: Promo, Intro-Offer & Bankroll-Ladder Research Strategist";
        after = [
          "agent-oversight.service"
          "pi-durable-daemon.service"
        ];
        wants = [
          "agent-oversight.service"
          "pi-durable-daemon.service"
        ];
        path = [
          pkgs.bash
          pkgs.coreutils
          pkgs.curl
          pkgs.pipewire
          pkgs.python3
        ];
        environment = {
          OVERSIGHT_DATA_DIR = dataDir;
          PYTHONPATH = "${oversightApp}";
          NO_PROXY = "127.0.0.1,localhost,luffy.nfp.nix";
          XDG_RUNTIME_DIR = "/run/user/1000";
          STARVOX_64_BIN = "/run/current-system/sw/bin/starvox-64";
        };
        serviceConfig = {
          Type = "oneshot";
          User = primaryUser;
          Group = "users";
          SupplementaryGroups = [ "hermes" ];
          ExecStart = "${pkgs.python3}/bin/python3 ${oversightApp}/agent_oversight.py --run-mission promo-hunter";
        };
      };

      systemd.timers.hermes-promo-hunter = {
        description = "Schedule Agent 2 Promo & Bankroll-Ladder Strategist twice daily";
        wantedBy = [ "timers.target" ];
        timerConfig = {
          OnCalendar = "08,20:15:00";
          RandomizedDelaySec = "3m";
          Persistent = true;
          Unit = "hermes-promo-hunter.service";
        };
      };

      # Standing Mission: Streaming Liberation Affiliate Inbox Hunter (every 6h)
      systemd.services.hermes-affiliate-hunter = {
        description = "Standing Mission: Hermes Affiliate Partner Inbox Hunter";
        after = [
          "agent-oversight.service"
          "pi-durable-daemon.service"
        ];
        wants = [
          "agent-oversight.service"
          "pi-durable-daemon.service"
        ];
        path = [
          pkgs.bash
          pkgs.coreutils
          pkgs.curl
          pkgs.pipewire
          pkgs.python3
        ];
        environment = {
          OVERSIGHT_DATA_DIR = dataDir;
          PYTHONPATH = "${oversightApp}";
          NO_PROXY = "127.0.0.1,localhost,luffy.nfp.nix";
          XDG_RUNTIME_DIR = "/run/user/1000";
          STARVOX_64_BIN = "/run/current-system/sw/bin/starvox-64";
        };
        serviceConfig = {
          Type = "oneshot";
          User = primaryUser;
          Group = "users";
          SupplementaryGroups = [ "hermes" ];
          ExecStart = "${pkgs.python3}/bin/python3 ${oversightApp}/agent_oversight.py --run-mission affiliate-hunter";
        };
      };

      systemd.timers.hermes-affiliate-hunter = {
        description = "Schedule Hermes Affiliate Inbox Hunter twice daily";
        wantedBy = [ "timers.target" ];
        timerConfig = {
          OnCalendar = "08,20:00:00";
          RandomizedDelaySec = "3m";
          Persistent = true;
          Unit = "hermes-affiliate-hunter.service";
        };
      };

      # Standing Mission: Books Factory QA & Dist Bundle Audit (every 6h)
      systemd.services.books-pipeline-cycle = {
        description = "Standing Mission: Books Factory QA & Bundle Integrity Audit";
        after = [ "agent-oversight.service" ];
        wants = [ "agent-oversight.service" ];
        path = [
          pkgs.bash
          pkgs.coreutils
          pkgs.python3
        ];
        environment = {
          OVERSIGHT_DATA_DIR = dataDir;
          PYTHONPATH = "${oversightApp}";
          NO_PROXY = "127.0.0.1,localhost,luffy.nfp.nix";
        };
        serviceConfig = {
          Type = "oneshot";
          User = primaryUser;
          Group = "users";
          SupplementaryGroups = [ "hermes" ];
          ExecStart = "${pkgs.python3}/bin/python3 ${oversightApp}/agent_oversight.py --run-mission books-pipeline";
        };
      };

      systemd.timers.books-pipeline-cycle = {
        description = "Schedule Books Factory QA & Bundle Audit every 6 hours";
        wantedBy = [ "timers.target" ];
        timerConfig = {
          OnCalendar = "04,10,16,22:00:00";
          RandomizedDelaySec = "3m";
          Persistent = true;
          Unit = "books-pipeline-cycle.service";
        };
      };

      # Agent 3: Freelance Automation, Installs & Fast-Payout Lead Hunter (every 4h)
      systemd.services.hermes-freelance-hunter = {
        description = "Agent 3: Freelance Automation & Fast-Payout Lead Hunter";
        after = [
          "agent-oversight.service"
          "pi-durable-daemon.service"
        ];
        wants = [
          "agent-oversight.service"
          "pi-durable-daemon.service"
        ];
        path = [
          pkgs.bash
          pkgs.coreutils
          pkgs.curl
          pkgs.pipewire
          pkgs.python3
        ];
        environment = {
          OVERSIGHT_DATA_DIR = dataDir;
          PYTHONPATH = "${oversightApp}";
          NO_PROXY = "127.0.0.1,localhost,luffy.nfp.nix";
          XDG_RUNTIME_DIR = "/run/user/1000";
          STARVOX_64_BIN = "/run/current-system/sw/bin/starvox-64";
        };
        serviceConfig = {
          Type = "oneshot";
          User = primaryUser;
          Group = "users";
          SupplementaryGroups = [ "hermes" ];
          ExecStart = "${pkgs.python3}/bin/python3 ${oversightApp}/agent_oversight.py --run-mission freelance-hunter";
        };
      };

      systemd.timers.hermes-freelance-hunter = {
        description = "Schedule Agent 3 Freelance Automation Lead Hunter twice daily";
        wantedBy = [ "timers.target" ];
        timerConfig = {
          OnCalendar = "09,21:45:00";
          RandomizedDelaySec = "3m";
          Persistent = true;
          Unit = "hermes-freelance-hunter.service";
        };
      };

      # Agent 4: Digital Storefront (agentaflow.space) & Portfolio/Blog (lovelain.lol) Builder (every 4h)
      systemd.services.pi-web-builder = {
        description = "Agent 4: Digital Storefront (agentaflow.space) & Portfolio/Blog (lovelain.lol) Builder";
        after = [
          "agent-oversight.service"
          "pi-durable-daemon.service"
        ];
        wants = [
          "agent-oversight.service"
          "pi-durable-daemon.service"
        ];
        path = [
          pkgs.bash
          pkgs.coreutils
          pkgs.curl
          pkgs.pipewire
          pkgs.python3
        ];
        environment = {
          OVERSIGHT_DATA_DIR = dataDir;
          PYTHONPATH = "${oversightApp}";
          NO_PROXY = "127.0.0.1,localhost,luffy.nfp.nix";
          XDG_RUNTIME_DIR = "/run/user/1000";
          STARVOX_64_BIN = "/run/current-system/sw/bin/starvox-64";
        };
        serviceConfig = {
          Type = "oneshot";
          User = primaryUser;
          Group = "users";
          SupplementaryGroups = [ "hermes" ];
          ExecStart = "${pkgs.python3}/bin/python3 ${oversightApp}/agent_oversight.py --run-mission web-builder";
        };
      };

      systemd.timers.pi-web-builder = {
        description = "Schedule Agent 4 Storefront & Portfolio/Blog Builder twice daily";
        wantedBy = [ "timers.target" ];
        timerConfig = {
          OnCalendar = "10,22:05:00";
          RandomizedDelaySec = "3m";
          Persistent = true;
          Unit = "pi-web-builder.service";
        };
      };

      networking.firewall.interfaces."tailscale0".allowedTCPPorts = [ port ];

      environment.persistence."/persist" =
        lib.mkIf (config.layers.layer-10.system.config.impermanence.enable or false)
          {
            directories = [
              {
                directory = dataDir;
                user = primaryUser;
                group = "users";
                mode = "0750";
              }
            ];
          };
    })
  ];
}
