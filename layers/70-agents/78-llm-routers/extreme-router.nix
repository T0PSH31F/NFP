# Tier: 78-llm-routers
# Module: extreme-router.nix
# Purpose: Hardened ExtremeRouter OCI gateway (Phase 1C personal backend for NFP)
#          - Bound strictly to 127.0.0.1 (accessed via Inline Circuit Breakers :4005 on tailscale0)
#          - Wires all verified SOPS provider keys + sanji:11434 ollama-cuda into tier-fast/tier-ops/tier-frontier combos
#          - Eliminates live SQLite mutation scripts (ExecStartPre SQLite backups + declarative API sync only)
#          - Fixes OTel export (routes to host OTel Collector :4318 -> HTTP Basic -> Langfuse MIT Core; zero Bearer auth)
#          - Disables Ponytail / Caveman / Headroom prompt injectors so Layer 1 cache-frozen prefixes remain byte-identical
# Option Path: layers.layer-78.llm-routers.extreme-router
{
  config,
  lib,
  pkgs,
  ...
}:
let
  cfg = config.layers.layer-78.llm-routers.extreme-router;
  sanjiHost = config.layers.meta.fleetAddresses.sanji or "sanji.nfp.nix";
  secretsFile = ../../00-cyberia/03-treasure/secrets/external_services.yaml;
  effectiveEnvFile =
    if cfg.environmentFile != null then
      cfg.environmentFile
    else
      config.sops.templates."extremerouter-secrets-env".path;

  declarativeCombos = {
    "tier-fast" = {
      kind = "rotation";
      description = "70% volume: triage, extraction, heartbeats, cheap/free multi-key pool + sanji Ollama CUDA";
      models = [
        "groq/llama-3.3-70b-versatile"
        "cerebras/llama-3.3-70b"
        "gemini/gemini-2.5-flash"
        "mistral/mistral-small-latest"
        "nvidia/meta/llama-3.3-70b-instruct"
        "openrouter/google/gemini-2.5-flash"
        "github/gpt-4o-mini"
        "cloudflare/@cf/meta/llama-3.3-70b-instruct-fp8-fast"
        "cohere/command-r"
        "ollama/qwen3.5:9b"
      ];
      ollama_base_url = "http://${sanjiHost}:11434/v1";
      preserve_system_prompt_cache = true;
    };
    "tier-ops" = {
      kind = "cascade";
      description = "20% volume: standard ops, Pi Durable workers, subagents with prompt caching";
      models = [
        "anthropic/claude-sonnet-4-20250514"
        "gemini/gemini-2.5-pro"
        "chutes/deepseek-ai/DeepSeek-V3"
        "openrouter/anthropic/claude-sonnet-4"
        "nous/Hermes-3-Llama-3.1-70B"
        "qwen/qwen-plus"
        "xiaomi/mimo-v2-flash"
      ];
      preserve_system_prompt_cache = true;
    };
    "tier-frontier" = {
      kind = "cascade";
      description = "10% volume: deep planning, architecture, synthesis";
      models = [
        "anthropic/claude-opus-4-20250514"
        "openrouter/anthropic/claude-opus-4"
        "gemini/gemini-2.5-pro"
      ];
      preserve_system_prompt_cache = true;
    };
    "local-ollama" = {
      kind = "direct";
      description = "Local RTX 1000 Ada Ollama CUDA fallback on sanji";
      models = [ "ollama/qwen3.5:9b" ];
      ollama_base_url = "http://${sanjiHost}:11434/v1";
    };
  };

  sqliteBackupScript = pkgs.writeShellScript "extreme-router-sqlite-backup" ''
    set -euo pipefail
    DB_PATH="${cfg.dataDir}/db/data.sqlite"
    BACKUP_DIR="${cfg.dataDir}/backups"
    mkdir -p "$BACKUP_DIR"
    if [ -f "$DB_PATH" ]; then
      TS="$(date -u +%Y%m%dT%H%M%SZ)"
      ${pkgs.sqlite}/bin/sqlite3 "$DB_PATH" ".backup '$BACKUP_DIR/data-$TS.sqlite'"
      # Keep rolling last 7 backups
      ls -1t "$BACKUP_DIR"/data-*.sqlite 2>/dev/null | tail -n +8 | xargs -r rm -f
    fi
  '';
in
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
    enable = lib.mkEnableOption "ExtremeRouter — Hardened AI gateway behind inline circuit breakers";

    port = lib.mkOption {
      type = lib.types.port;
      default = 20128;
      description = "ExtremeRouter loopback API port";
    };

    bindHost = lib.mkOption {
      type = lib.types.str;
      default = "127.0.0.1";
      description = "Host bind address for ExtremeRouter (127.0.0.1 forces all agent calls through :4005 inline middleware)";
    };

    dataDir = lib.mkOption {
      type = lib.types.str;
      default = "/var/lib/extreme-router";
      description = "Persistent data directory for ExtremeRouter";
    };

    image = lib.mkOption {
      type = lib.types.str;
      default = "docker.io/rsalmn/extremerouter@sha256:b710a8164939b64aebbbc3bff863a361e10367dd7b556f5159e0d81fe6b2fb3f";
      description = "Pinned OCI digest image for ExtremeRouter";
    };

    environmentFile = lib.mkOption {
      type = lib.types.nullOr lib.types.path;
      default = null;
      description = "Optional environment file override for ExtremeRouter secrets";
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
      description = "Web-cookie / ToS-risky providers flagged as tos:avoid";
    };

    enableRtk = lib.mkOption {
      type = lib.types.bool;
      default = true;
      description = "Enable RTK token metrics (non-mutating)";
    };

    enableHeadroom = lib.mkOption {
      type = lib.types.bool;
      default = false;
      description = "Disabled by default in Phase 1C (Layer 2 Observation Masking owns context hygiene)";
    };

    enableCaveman = lib.mkOption {
      type = lib.types.bool;
      default = false;
      description = "Disabled on Hermes & Pi Durable routes to keep Layer 1 cache-frozen prefixes byte-identical";
    };

    enablePonytail = lib.mkOption {
      type = lib.types.bool;
      default = false;
      description = "Disabled on Hermes & Pi Durable routes to keep Layer 1 cache-frozen prefixes byte-identical";
    };

    trustedProviders = lib.mkOption {
      type = lib.types.listOf lib.types.str;
      default = [
        "ollama"
        "anthropic"
        "openrouter"
        "gemini"
        "groq"
        "cerebras"
        "mistral"
        "nvidia"
        "cohere"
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

  config = lib.mkMerge [
    {
      nfp.services.extreme-router = {
        inherit (cfg) enable port;
        host = "luffy";
        bind = cfg.bindHost;
        homepage = {
          enable = true;
          category = "luffy";
          order = 20;
          title = "ExtremeRouter";
          subtitle = "Hardened Personal AI Gateway (Behind :4005 Guardrails)";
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
          message = "extreme-router requires impermanence on machines with tmpfs root.";
        }
        {
          assertion = !cfg.enableCaveman && !cfg.enablePonytail;
          message = "Phase 1C invariant: ExtremeRouter Caveman/Ponytail prompt injectors must remain disabled to preserve Layer 1 cache-frozen prefixes.";
        }
      ];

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

      # Fixed OTel export: routes through fixed host OTel Collector (:4318 -> HTTP Basic -> Langfuse MIT Core)
      # Zero Authorization=Bearer header!
      sops.templates."extremerouter-secrets-env" = {
        content = ''
          API_KEY_SECRET=${config.sops.placeholder.extremerouter_api_key}
          EXTREMEROUTER_API_KEY=${config.sops.placeholder.extremerouter_api_key}
          REQUIRE_API_KEY=${lib.boolToString cfg.requireApiKey}
          LANGFUSE_PUBLIC_KEY=${config.sops.placeholder.langfuse_public_key or ""}
          LANGFUSE_SECRET_KEY=${config.sops.placeholder.langfuse_secret_key or ""}
          LANGFUSE_HOST=http://host.containers.internal:3005
          LANGFUSE_BASE_URL=http://host.containers.internal:3005
          OTEL_EXPORTER_OTLP_ENDPOINT=http://host.containers.internal:4318
          OTEL_EXPORTER_OTLP_PROTOCOL=http/protobuf
          OTEL_SERVICE_NAME=extreme-router
          OLLAMA_BASE_URL=http://${sanjiHost}:11434/v1
        '';
        owner = "root";
        group = "root";
        mode = "0400";
      };

      systemd.tmpfiles.rules = [
        "d ${cfg.dataDir} 0750 1000 1000 -"
        "d ${cfg.dataDir}/backups 0750 1000 1000 -"
      ];

      environment.etc = {
        "extreme-router/provider-policy.json".text = builtins.toJSON {
          inherit (cfg) requireApiKey tosAvoidProviders trustedProviders;
          preserve_system_prompt_cache = true;
          prompt_injectors_disabled = [
            "ponytail"
            "caveman"
            "headroom"
          ];
        };

        "extreme-router/combos.json".text = builtins.toJSON declarativeCombos;
      };

      # Hardened OCI container bound strictly to 127.0.0.1 (accessed via :4005 inline middleware)
      virtualisation.oci-containers.containers.extreme-router = {
        inherit (cfg) image;
        ports = [
          "${cfg.bindHost}:${toString cfg.port}:20128"
        ];
        environment = {
          NODE_ENV = "production";
          PORT = "20128";
          HOSTNAME = "0.0.0.0";
          DATA_DIR = "/app/data";
          NEXT_PUBLIC_BASE_URL = "http://127.0.0.1:${toString cfg.port}";
          REQUIRE_API_KEY = lib.boolToString cfg.requireApiKey;
          TOS_AVOID_PROVIDERS = lib.concatStringsSep "," cfg.tosAvoidProviders;
          ENABLE_RTK = lib.boolToString cfg.enableRtk;
          ENABLE_HEADROOM = lib.boolToString cfg.enableHeadroom;
          ENABLE_CAVEMAN = lib.boolToString cfg.enableCaveman;
          ENABLE_PONYTAIL = lib.boolToString cfg.enablePonytail;
          PRESERVE_SYSTEM_PROMPT_CACHE = "true";
          STREAM = "true";
          MAX_RETRIES = "1";
          TTFT_TIMEOUT_MS = "12000";
          REASONING_TTFT_TIMEOUT_MS = "20000";
          HEALTH_CHECK_INTERVAL_MS = "30000";
          OLLAMA_BASE_URL = "http://${sanjiHost}:11434/v1";
        }
        // cfg.extraEnvironment;
        volumes = [
          "${cfg.dataDir}:/app/data"
        ];
        # Loads ALL 23+ verified SOPS provider keys from router-secrets.nix tmpfs template + JWT
        environmentFiles = [
          effectiveEnvFile
          config.sops.templates."omniroute-env".path
          config.clan.core.vars.generators.extreme-router-jwt.files."jwt.env".path
        ];
        extraOptions = [
          "--add-host=host.containers.internal:host-gateway"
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

      # Automated ExecStartPre SQLite WAL backup before container start (zero live SQLite mutation!)
      systemd.services.podman-extreme-router = {
        after = [ "opentelemetry-collector.service" ];
        serviceConfig = {
          ExecStartPre = lib.mkBefore [
            "+${sqliteBackupScript}"
          ];
        };
      };

      # Clean post-start declarative HTTP API combo sync (replaces extreme-router-combos.py & fleet-eval-optimizer.py)
      systemd.services.extreme-router-api-sync = {
        description = "ExtremeRouter — Declarative HTTP API Combo Sync (Zero Live SQLite Mutation)";
        after = [ "podman-extreme-router.service" ];
        requires = [ "podman-extreme-router.service" ];
        wantedBy = [ "multi-user.target" ];
        environment = {
          EXTREMEROUTER_BASE_URL = "http://127.0.0.1:${toString cfg.port}";
          EXTREMEROUTER_COMBOS_JSON = "/etc/extreme-router/combos.json";
          EXTREMEROUTER_API_KEY_FILE = config.sops.secrets.extremerouter_api_key.path;
        };
        serviceConfig = {
          Type = "oneshot";
          RemainAfterExit = true;
          ExecStart = "${pkgs.python3}/bin/python3 ${./extreme-router-api-sync.py}";
        };
      };

      # Tailnet-only firewall (never global WAN/LAN; loopback binding forces traffic via :4005 middleware)
      networking.firewall.interfaces."tailscale0".allowedTCPPorts = [ cfg.port ];

      security.pki.certificateFiles = lib.optional (builtins.pathExists "${cfg.dataDir}/ca.crt") "${cfg.dataDir}/ca.crt";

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
