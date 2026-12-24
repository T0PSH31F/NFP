# Tier: 78-llm-routers
# Module: extreme-router.nix
# Purpose: ExtremeRouter OCI container proxy — 154+ LLM providers with web UI & /v1/* API.
# Polyfloor (76-orchestrators) can point services.polyfloor.routerEndpoint here
# (http://127.0.0.1:<port>/v1) and enumerate models via GET /v1/models.
# Option Path: layers.layer-78.llm-routers.extreme-router
# Enabling Host Tags: ai-router, ai-agent, workstation
# RAM Footprint: medium (300MB-1GB)
{
  config,
  lib,
  pkgs,
  ...
}:
{
  imports = [
    (lib.mkRenamedOptionModule
      [ "services" "ai-services" "extreme-router" "enable" ]
      [ "layers" "layer-78" "llm-routers" "extreme-router" "enable" ]
    )
    (lib.mkRenamedOptionModule
      [ "services" "ai-services" "extreme-router" "port" ]
      [ "layers" "layer-78" "llm-routers" "extreme-router" "port" ]
    )
    (lib.mkRenamedOptionModule
      [ "layers" "layer-20" "services" "extreme-router" "enable" ]
      [ "layers" "layer-78" "llm-routers" "extreme-router" "enable" ]
    )
    (lib.mkRenamedOptionModule
      [ "layers" "layer-20" "services" "extreme-router" "port" ]
      [ "layers" "layer-78" "llm-routers" "extreme-router" "port" ]
    )
  ];

  options.layers.layer-78.llm-routers.extreme-router = {
    enable = lib.mkEnableOption "ExtremeRouter — AI gateway with 154+ providers and RTK token savings";

    port = lib.mkOption {
      type = lib.types.port;
      default = 20128;
      description = "ExtremeRouter web UI and API port";
    };

    dataDir = lib.mkOption {
      type = lib.types.str;
      default = "/var/lib/extreme-router";
      description = "Persistent data directory for ExtremeRouter";
    };

    image = lib.mkOption {
      type = lib.types.str;
      default = "docker.io/rsalmn/extremerouter@sha256:b710a8164939b64aebbbc3bff863a361e10367dd7b556f5159e0d81fe6b2fb3f";
      description = "Docker image for ExtremeRouter";
    };

    environmentFile = lib.mkOption {
      type = lib.types.nullOr lib.types.path;
      default = null;
      description = "Environment file for ExtremeRouter secrets (JWT_SECRET, API_KEY_SECRET, etc.)";
    };

    requireApiKey = lib.mkOption {
      type = lib.types.bool;
      default = true;
      description = "Require API key authentication on all /v1/* and /api/* requests";
    };

    tosAvoidProviders = lib.mkOption {
      type = lib.types.listOf lib.types.str;
      default = [
        "felo-web"
        "freebuff-web"
        "perplexity-web"
        "puter"
        "v0-vercel-web"
        "veoaifree-web"
      ];
      description = "Web-cookie / ToS-risky providers flagged as tos:avoid (excluded from sensitive prompts)";
    };

    enableRtk = lib.mkOption {
      type = lib.types.bool;
      default = true;
      description = "Enable RTK token saving optimization";
    };

    enableHeadroom = lib.mkOption {
      type = lib.types.bool;
      default = true;
      description = "Enable Headroom context token compression";
    };

    enableCaveman = lib.mkOption {
      type = lib.types.bool;
      default = false;
      description = "Enable Caveman ultra-terse token compression engine (opt-in on non-cached routes)";
    };

    roleQuotas = lib.mkOption {
      type = lib.types.attrsOf (
        lib.types.submodule {
          options = {
            tier0Unlimited = lib.mkOption {
              type = lib.types.bool;
              default = true;
              description = "Unlimited Tier 0 (Local Ollama) execution";
            };
            tier1DailyUsd = lib.mkOption {
              type = lib.types.float;
              default = 1.0;
              description = "Daily USD cap for Tier 1 cloud pool";
            };
            tier2MonthlyUsd = lib.mkOption {
              type = lib.types.float;
              default = 0.0;
              description = "Monthly USD cap for Tier 2 frontier models";
            };
          };
        }
      );
      default = {
        junior = {
          tier0Unlimited = true;
          tier1DailyUsd = 1.0;
          tier2MonthlyUsd = 20.0;
        };
        senior = {
          tier0Unlimited = true;
          tier1DailyUsd = 10.0;
          tier2MonthlyUsd = 150.0;
        };
        exec = {
          tier0Unlimited = true;
          tier1DailyUsd = 100.0;
          tier2MonthlyUsd = 10000.0;
        };
      };
      description = "JWT scoped multi-tenant role budget caps";
    };

    trustedProviders = lib.mkOption {
      type = lib.types.listOf lib.types.str;
      default = [
        "ollama"
        "magnitude"
        "magnitude-sanji"
        "anthropic"
        "openrouter"
        "gemini"
        "groq"
        "mistral"
        "nvidia"
        "xiaomi-tokenplan"
      ];
      description = "Trusted API/local providers eligible for sensitive prompts";
    };

    extraEnvironment = lib.mkOption {
      type = lib.types.attrsOf lib.types.str;
      default = { };
      description = "Extra environment variables for ExtremeRouter";
    };
  };

  config =
    let
      cfg = config.layers.layer-78.llm-routers.extreme-router;
      secretsFile = ../../00-cyberia/03-treasure/secrets/external_services.yaml;
      effectiveEnvFile =
        if cfg.environmentFile != null then
          cfg.environmentFile
        else
          config.sops.templates."extremerouter-secrets-env".path;
    in
    lib.mkMerge [
      {
        nfp.services.extreme-router = {
          enable = config.layers.layer-78.llm-routers.extreme-router.enable;
          host = "luffy";
          port = 20128;
          homepage = {
            enable = true;
            category = "luffy";
            order = 20;
            title = "ExtremeRouter";
            subtitle = "154-Provider AI Gateway";
            icon = "extreme-router";
            metric = {
              mode = "health-only";
            };
          };
          healthcheck = {
            enable = true;
            path = "/api/health";
            expectedStatus = 200;
          };
        };
      }
      (lib.mkIf cfg.enable {
        assertions = [
          {
            assertion =
              !(config.fileSystems."/" ? fsType && config.fileSystems."/".fsType == "tmpfs")
              || (config.layers.layer-10.system.config.impermanence.enable or false);
            message = "services.ai-services.extreme-router requires impermanence to be enabled (config.layers.layer-10.system.config.impermanence.enable = true) on machines with tmpfs root to prevent API key loss on reboot.";
          }
        ];

        # Sops secret & environment template for persistent JWT_SECRET, API_KEY_SECRET, and Langfuse/OTEL
        sops.secrets = {
          extremerouter_api_key = {
            sopsFile = secretsFile;
            owner = "root";
            group = "root";
            mode = "0400";
          };
          langfuse_public_key = {
            sopsFile = secretsFile;
            owner = "root";
            group = "root";
            mode = "0400";
          };
          langfuse_secret_key = {
            sopsFile = secretsFile;
            owner = "root";
            group = "root";
            mode = "0400";
          };
        };

        clan.core.vars.generators.extreme-router-jwt = {
          files."jwt.env" = {
            secret = true;
          };
          script = ''
            JWT_SECRET=$(${pkgs.openssl}/bin/openssl rand -hex 32)
            cat > "$out/jwt.env" <<EOF
            JWT_SECRET=$JWT_SECRET
            EOF
          '';
        };

        sops.templates."extremerouter-secrets-env" = {
          content = ''
            API_KEY_SECRET=${config.sops.placeholder.extremerouter_api_key}
            EXTREMEROUTER_API_KEY=${config.sops.placeholder.extremerouter_api_key}
            REQUIRE_API_KEY=${lib.boolToString cfg.requireApiKey}
            LANGFUSE_PUBLIC_KEY=${config.sops.placeholder.langfuse_public_key or ""}
            LANGFUSE_SECRET_KEY=${config.sops.placeholder.langfuse_secret_key or ""}
            LANGFUSE_HOST=http://luffy.nfp.nix:3005
            LANGFUSE_BASE_URL=http://luffy.nfp.nix:3005
            OTEL_EXPORTER_OTLP_ENDPOINT=http://luffy.nfp.nix:3005/api/public/otel
            OTEL_EXPORTER_OTLP_PROTOCOL=http/protobuf
            OTEL_EXPORTER_OTLP_HEADERS=Authorization=Bearer ${
              config.sops.placeholder.langfuse_secret_key or ""
            },x-langfuse-ingestion-version=4
            OTEL_SERVICE_NAME=extreme-router
          '';
          owner = "root";
          group = "root";
          mode = "0400";
        };

        # Create data directory with restricted permissions (0750, UID 1000) instead of 0777
        systemd.tmpfiles.rules = [
          "d ${cfg.dataDir} 0750 1000 1000 -"
        ];

        # Declarative provider policy metadata & ExtremeRouter cascade combo definition
        environment.etc = {
          "extreme-router/provider-policy.json".text = builtins.toJSON {
            inherit (cfg) requireApiKey;
            inherit (cfg) tosAvoidProviders;
            inherit (cfg) trustedProviders;
            labels = builtins.listToAttrs (
              map (p: {
                name = p;
                value = [
                  "web-cookie"
                  "tos:avoid"
                ];
              }) cfg.tosAvoidProviders
            );
          };

          "extreme-router/combos.json".text = builtins.toJSON {
            "cascade/agent" = {
              kind = "cascade";
              tiers = {
                "0" = [ "ollama/qwen3.5:9b" ];
                "1" = [
                  "opencode/deepseek-v4"
                  "google/gemini-2.5-flash"
                  "openrouter/free"
                ];
                "2" = [
                  "hermes/claude-sonnet-4.5"
                  "google/gemini-2.5-pro"
                ];
              };
              models = [
                "ollama/qwen3.5:9b"
                "opencode/deepseek-v4"
                "google/gemini-2.5-flash"
                "openrouter/free"
                "hermes/claude-sonnet-4.5"
                "google/gemini-2.5-pro"
              ];
            };
          };

          "extreme-router/jwt-quotas.json".text = builtins.toJSON {
            inherit (cfg) enableCaveman;
            inherit (cfg) enableRtk;
            roles = cfg.roleQuotas;
          };
        };

        # OCI container via podman (non-root UID 1000:1000)
        virtualisation.oci-containers.containers.extreme-router = {
          inherit (cfg) image;
          ports = [
            "${toString cfg.port}:20128"
          ];
          environment = {
            NODE_ENV = "production";
            PORT = "20128";
            HOSTNAME = "0.0.0.0";
            DATA_DIR = "/app/data";
            NEXT_PUBLIC_BASE_URL = "http://localhost:${toString cfg.port}";
            REQUIRE_API_KEY = lib.boolToString cfg.requireApiKey;
            TOS_AVOID_PROVIDERS = lib.concatStringsSep "," cfg.tosAvoidProviders;
            ENABLE_RTK = lib.boolToString cfg.enableRtk;
            ENABLE_HEADROOM = lib.boolToString cfg.enableHeadroom;
            ENABLE_CAVEMAN = lib.boolToString cfg.enableCaveman;
            STREAM = "true";
            MAX_RETRIES = "1";
            TTFT_TIMEOUT_MS = "12000";
            REASONING_TTFT_TIMEOUT_MS = "20000";
            HEALTH_CHECK_INTERVAL_MS = "30000";
            CASCADE_AGENT_MODELS = "ollama/qwen3.5:9b,opencode/deepseek-v4,google/gemini-2.5-flash,openrouter/free,hermes/claude-sonnet-4.5,google/gemini-2.5-pro";
          }
          // cfg.extraEnvironment;
          volumes = [
            "${cfg.dataDir}:/app/data"
          ];
          environmentFiles = [
            effectiveEnvFile
            config.clan.core.vars.generators.extreme-router-jwt.files."jwt.env".path
          ];
          extraOptions = [
            "--health-cmd=node -e \"fetch('http://127.0.0.1:20128/api/health').then(r=>process.exit(r.ok?0:1)).catch(()=>process.exit(1))\""
            "--health-interval=30s"
            "--health-timeout=5s"
            "--health-start-period=60s"
            "--health-retries=3"
            "--memory=1g"
            "--pids-limit=512"
            "--security-opt=no-new-privileges:true"
          ];
          autoStart = true;
        };

        # Firewall: open port on tailscale0 interface ONLY (loopback is allowed by default)
        # Converge combo definitions (free-tier connectors) before the container
        # starts. Idempotent: appends only models that are missing, and exits
        # harmlessly when the DB does not exist yet. Placed before the podman
        # unit because SQLite must not be written while the app is running.
        systemd.services.extreme-router-combos = {
          description = "ExtremeRouter — seed SOPS API key and merge free-tier connectors into combos";
          before = [ "podman-extreme-router.service" ];
          wantedBy = [ "multi-user.target" ];
          serviceConfig = {
            Type = "oneshot";
            RemainAfterExit = true;
          };
          script = ''
            ${pkgs.python3}/bin/python3 ${./extreme-router-combos.py} \
              --db ${cfg.dataDir}/db/data.sqlite \
              --api-key-file ${config.sops.secrets.extremerouter_api_key.path} \
              --machine-id-file ${cfg.dataDir}/machine-id \
              --env-file ${effectiveEnvFile} \
              --llama-url "http://sanji.nfp.nix:11434/v1" \
              --sanji-magnitude-url "http://100.64.0.6:11436/inference/v1" \
              --seed-missing-combos${
                lib.optionalString (config.services.magnitude-inference.enable or false)
                  " \\\n              --magnitude-url \"http://host.containers.internal:${toString config.services.magnitude-inference.port}/inference/v1\""
              } || true
          '';
        };

        systemd.services.fleet-eval-optimizer = {
          description = "NFP Fleet Eval, Pi/Hermes Watchdog & ExtremeRouter Combo Auto-Optimizer";
          after = [
            "network-online.target"
            "podman-extreme-router.service"
            "extreme-router-combos.service"
          ];
          wants = [
            "network-online.target"
            "podman-extreme-router.service"
          ];
          path = [ pkgs.systemd ];
          serviceConfig = {
            Type = "oneshot";
            ExecStart = ''
              ${pkgs.python3}/bin/python3 ${./fleet-eval-optimizer.py} \
                --base-url http://127.0.0.1:${toString cfg.port} \
                --api-key-file ${config.sops.secrets.extremerouter_api_key.path} \
                --db ${cfg.dataDir}/db/data.sqlite \
                --status-out ${cfg.dataDir}/eval-status.json \
                --optimize
            '';
          };
        };

        systemd.timers.fleet-eval-optimizer = {
          description = "Run NFP Fleet Eval & Pi/Hermes Watchdog every 30 minutes";
          wantedBy = [ "timers.target" ];
          timerConfig = {
            OnBootSec = "3min";
            OnUnitActiveSec = "30min";
            Persistent = true;
          };
        };

        networking.firewall.interfaces."tailscale0".allowedTCPPorts = [ cfg.port ];

        # MITM proxy root CA certificate trust
        security.pki.certificateFiles = lib.optional (builtins.pathExists "${cfg.dataDir}/ca.crt") "${cfg.dataDir}/ca.crt";

        # Impermanence persistence support
        environment.persistence."/persist" =
          lib.mkIf (config.layers.layer-10.system.config.impermanence.enable or false)
            {
              directories = [
                {
                  directory = cfg.dataDir;
                  user = "1000";
                  group = "1000";
                  mode = "0750";
                }
              ];
            };
      })
    ];
}
