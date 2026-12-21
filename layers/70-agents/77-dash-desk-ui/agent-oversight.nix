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
  oversightApp = pkgs.runCommand "agent-oversight-app" { } ''
    mkdir -p $out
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
  };

  config = lib.mkMerge [
    {
      nfp.services.agent-oversight = {
        enable = cfg.enable or false;
        host = "luffy";
        inherit port;
        homepage = {
          enable = true;
          category = "luffy";
          order = 18;
          title = "Agent Oversight";
          subtitle = "Evals, Tasks & Token Economy";
          icon = "grafana";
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
      systemd.tmpfiles.rules = [
        "d ${dataDir} 0750 ${primaryUser} users -"
      ];

      systemd.services.agent-oversight = {
        description = "NFP Agent Oversight & Token Economy Web Console";
        after = [
          "network-online.target"
          "podman-extreme-router.service"
        ];
        wants = [ "network-online.target" ];
        wantedBy = [ "multi-user.target" ];
        path = [
          pkgs.bash
          pkgs.coreutils
          pkgs.curl
          pkgs.jq
          pkgs.pipewire
          pkgs.python3
          pkgs.systemd
        ];
        environment = {
          OVERSIGHT_HOST = "0.0.0.0";
          OVERSIGHT_PORT = toString port;
          OVERSIGHT_DATA_DIR = dataDir;
          PYTHONPATH = "${oversightApp}";
          NO_PROXY = "127.0.0.1,localhost,luffy.nfp.nix";
          XDG_RUNTIME_DIR = "/run/user/1000";
          STARVOX_64_BIN = "/run/current-system/sw/bin/starvox-64";
        };
        serviceConfig = {
          Type = "simple";
          User = primaryUser;
          Group = "users";
          SupplementaryGroups = [ "hermes" ];
          ExecStart = "${pkgs.python3}/bin/python3 ${oversightApp}/agent_oversight.py --host 0.0.0.0 --port ${toString port}";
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
        description = "Run Hermes 6-Hour Agentic Executive Review quarterly throughout the day";
        wantedBy = [ "timers.target" ];
        timerConfig = {
          OnCalendar = "00,06,12,18:00:00";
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
        description = "Schedule Agent 2 Promo & Bankroll-Ladder Strategist every 3 hours";
        wantedBy = [ "timers.target" ];
        timerConfig = {
          OnCalendar = "01,04,07,10,13,16,19,22:15:00";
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
        description = "Schedule Hermes Affiliate Inbox Hunter every 6 hours";
        wantedBy = [ "timers.target" ];
        timerConfig = {
          OnCalendar = "02,08,14,20:00:00";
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
        description = "Schedule Agent 3 Freelance Automation Lead Hunter every 4 hours";
        wantedBy = [ "timers.target" ];
        timerConfig = {
          OnCalendar = "00,04,08,12,16,20:45:00";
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
        description = "Schedule Agent 4 Storefront & Portfolio/Blog Builder every 4 hours";
        wantedBy = [ "timers.target" ];
        timerConfig = {
          OnCalendar = "02,06,10,14,18,22:05:00";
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
