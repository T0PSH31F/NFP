# Tier: 78-llm-routers
# Module: litellm.nix
# Purpose: Pure MIT LiteLLM OSS Unified LLM Gateway with 70/20/10 Tiered Routing,
#          multi-key rotation, provider-native prompt caching, and OTel GenAI tracing.
# Option Path: layers.layer-78.llm-routers.litellm
# Enabling Host: luffy (sole AI control plane per Amendment 2)
# RAM Footprint: medium (~300MB)
{
  config,
  lib,
  pkgs,
  ...
}:
let
  cfg = config.layers.layer-78.llm-routers.litellm;
  sanjiHost = config.layers.meta.fleetAddresses.sanji or "sanji.nfp.nix";
  ollamaBaseUrl = "http://${sanjiHost}:11434";

  # Pure MIT LiteLLM OSS declarative 70/20/10 model_list (zero Enterprise UI/SSO/RBAC deps).
  # Multi-key rotation uses simple-shuffle + cooldown_time + fallback chains.
  modelList = [
    # ── TIER 1 (~70% volume): tier-fast (triage, extraction, heartbeats, cheap/free) ──
    {
      model_name = "tier-fast";
      litellm_params = {
        model = "groq/llama-3.3-70b-versatile";
        api_key = "os.environ/GROQ_API_KEY";
      };
    }
    {
      model_name = "tier-fast";
      litellm_params = {
        model = "groq/llama-3.3-70b-versatile";
        api_key = "os.environ/GROQ_API_KEY_LL";
      };
    }
    {
      model_name = "tier-fast";
      litellm_params = {
        model = "cerebras/llama-3.3-70b";
        api_key = "os.environ/CEREBRAS_API_KEY";
      };
    }
    {
      model_name = "tier-fast";
      litellm_params = {
        model = "gemini/gemini-2.5-flash";
        api_key = "os.environ/GEMINI_API_KEY";
      };
    }
    {
      model_name = "tier-fast";
      litellm_params = {
        model = "gemini/gemini-2.5-flash";
        api_key = "os.environ/GEMINI_API_KEY_LL";
      };
    }
    {
      model_name = "tier-fast";
      litellm_params = {
        model = "mistral/mistral-small-latest";
        api_key = "os.environ/MISTRAL_API_KEY";
      };
    }
    {
      model_name = "tier-fast";
      litellm_params = {
        model = "mistral/mistral-small-latest";
        api_key = "os.environ/MISTRAL_API_KEY_2";
      };
    }
    {
      model_name = "tier-fast";
      litellm_params = {
        model = "nvidia_nim/meta/llama-3.3-70b-instruct";
        api_key = "os.environ/NVIDIA_API_KEY";
      };
    }
    {
      model_name = "tier-fast";
      litellm_params = {
        model = "nvidia_nim/meta/llama-3.3-70b-instruct";
        api_key = "os.environ/NVIDIA_API_KEY_LL";
      };
    }
    {
      model_name = "tier-fast";
      litellm_params = {
        model = "openrouter/google/gemini-2.5-flash";
        api_key = "os.environ/OPENROUTER_API_KEY";
      };
    }
    {
      model_name = "tier-fast";
      litellm_params = {
        model = "openrouter/google/gemini-2.5-flash";
        api_key = "os.environ/OPENROUTER_API_KEY_2";
      };
    }
    {
      model_name = "tier-fast";
      litellm_params = {
        model = "openrouter/google/gemini-2.5-flash";
        api_key = "os.environ/OPENROUTER_API_KEY_3";
      };
    }
    {
      model_name = "tier-fast";
      litellm_params = {
        model = "github/gpt-4o-mini";
        api_key = "os.environ/GITHUB_MODELS_API";
      };
    }
    {
      model_name = "tier-fast";
      litellm_params = {
        model = "cloudflare/@cf/meta/llama-3.3-70b-instruct-fp8-fast";
        api_key = "os.environ/CLOUDFLARE_API_KEY";
      };
    }
    {
      model_name = "tier-fast";
      litellm_params = {
        model = "cohere_chat/command-r";
        api_key = "os.environ/COHERE_API_KEY";
      };
    }
    {
      model_name = "tier-fast";
      litellm_params = {
        model = "cohere_chat/command-r";
        api_key = "os.environ/COHERE_API_KEY_2";
      };
    }

    # ── TIER 2 (~20% volume): tier-ops (standard ops, Pi Durable workers, subagents) ──
    {
      model_name = "tier-ops";
      litellm_params = {
        model = "anthropic/claude-sonnet-4-20250514";
        api_key = "os.environ/ANTHROPIC_API_KEY";
        cache_control_injection_points = [
          {
            location = "message";
            role = "system";
          }
        ];
      };
    }
    {
      model_name = "tier-ops";
      litellm_params = {
        model = "gemini/gemini-2.5-pro";
        api_key = "os.environ/GEMINI_API_KEY";
      };
    }
    {
      model_name = "tier-ops";
      litellm_params = {
        model = "gemini/gemini-2.5-pro";
        api_key = "os.environ/GEMINI_API_KEY_LL";
      };
    }
    {
      model_name = "tier-ops";
      litellm_params = {
        model = "openai/deepseek-ai/DeepSeek-V3";
        api_base = "https://llm.chutes.ai/v1";
        api_key = "os.environ/CHUTES_API_KEY_WE77";
      };
    }
    {
      model_name = "tier-ops";
      litellm_params = {
        model = "openai/deepseek-ai/DeepSeek-V3";
        api_base = "https://llm.chutes.ai/v1";
        api_key = "os.environ/CHUTES_API_KEY_LL";
      };
    }
    {
      model_name = "tier-ops";
      litellm_params = {
        model = "openrouter/anthropic/claude-sonnet-4";
        api_key = "os.environ/OPENROUTER_API_KEY";
      };
    }
    {
      model_name = "tier-ops";
      litellm_params = {
        model = "openrouter/anthropic/claude-sonnet-4";
        api_key = "os.environ/OPENROUTER_API_KEY_2";
      };
    }
    {
      model_name = "tier-ops";
      litellm_params = {
        model = "openrouter/anthropic/claude-sonnet-4";
        api_key = "os.environ/OPENROUTER_API_KEY_3";
      };
    }
    {
      model_name = "tier-ops";
      litellm_params = {
        model = "openai/Hermes-3-Llama-3.1-70B";
        api_base = "https://inference-api.nousresearch.com/v1";
        api_key = "os.environ/NOUS_API_KEY";
      };
    }
    {
      model_name = "tier-ops";
      litellm_params = {
        model = "openai/qwen-plus";
        api_base = "https://dashscope-intl.aliyuncs.com/compatible-mode/v1";
        api_key = "os.environ/QWENCLOUD_API_KEY";
      };
    }
    {
      model_name = "tier-ops";
      litellm_params = {
        model = "openai/mimo-v2-flash";
        api_base = "https://api.xiaomimimo.com/v1";
        api_key = "os.environ/XIAOMI_MIMO_API_KEY_WRIGHT";
      };
    }
    {
      model_name = "tier-ops";
      litellm_params = {
        model = "openai/mimo-v2-flash";
        api_base = "https://api.xiaomimimo.com/v1";
        api_key = "os.environ/XIAOMI_MIMO_API_KEY_JASMINE";
      };
    }

    # ── TIER 3 (~10% volume): tier-frontier (deep planning, architecture, synthesis) ──
    {
      model_name = "tier-frontier";
      litellm_params = {
        model = "anthropic/claude-opus-4-20250514";
        api_key = "os.environ/ANTHROPIC_API_KEY";
        cache_control_injection_points = [
          {
            location = "message";
            role = "system";
          }
        ];
      };
    }
    {
      model_name = "tier-frontier";
      litellm_params = {
        model = "openrouter/anthropic/claude-opus-4";
        api_key = "os.environ/OPENROUTER_API_KEY";
      };
    }
    {
      model_name = "tier-frontier";
      litellm_params = {
        model = "openrouter/anthropic/claude-opus-4";
        api_key = "os.environ/OPENROUTER_API_KEY_2";
      };
    }
    {
      model_name = "tier-frontier";
      litellm_params = {
        model = "openrouter/anthropic/claude-opus-4";
        api_key = "os.environ/OPENROUTER_API_KEY_3";
      };
    }

    # ── LOCAL FALLBACK: sanji RTX 1000 Ada Ollama CUDA (:11434 over tailscale0) ──
    {
      model_name = "local-ollama";
      litellm_params = {
        model = "ollama_chat/${cfg.localOllamaModel}";
        api_base = ollamaBaseUrl;
      };
    }
    {
      model_name = "embeddings";
      litellm_params = {
        model = "ollama/nomic-embed-text";
        api_base = ollamaBaseUrl;
      };
    }
  ];

  litellmSettings = {
    model_list = modelList;
    router_settings = {
      routing_strategy = "simple-shuffle";
      num_retries = 2;
      allowed_fails = 3;
      cooldown_time = 60;
      timeout = 120;
      enable_pre_call_checks = true;
      fallbacks = [
        { "tier-frontier" = [ "tier-ops" ]; }
        { "tier-ops" = [ "tier-fast" ]; }
        { "tier-fast" = [ "local-ollama" ]; }
      ];
    };
    litellm_settings = {
      drop_params = true;
      set_verbose = false;
      redact_user_api_key_info = true;
      callbacks = [ "otel" ];
      success_callback = [ "otel" ];
      failure_callback = [ "otel" ];
    };
    general_settings = {
      master_key = "os.environ/LITELLM_MASTER_KEY";
      store_model_in_db = false;
      disable_spend_logs = false;
      # Strictly pure MIT OSS: disable Enterprise UI/SSO/RBAC surfaces
      ui_access_mode = "admin_only";
      disable_error_logs = false;
    };
  };
in
{
  options.layers.layer-78.llm-routers.litellm = {
    enable = lib.mkEnableOption "Pure MIT LiteLLM OSS Unified Gateway (70/20/10 routing)";

    port = lib.mkOption {
      type = lib.types.port;
      default = 4000;
      description = "HTTP listen port for LiteLLM OpenAI-compatible gateway";
    };

    host = lib.mkOption {
      type = lib.types.str;
      default = "0.0.0.0";
      description = "Listen address (firewall strictly restricted to tailscale0 + loopback)";
    };

    localOllamaModel = lib.mkOption {
      type = lib.types.str;
      default = "qwen3.5:9b";
      description = "Default local Ollama CUDA model on sanji for offline/zero-cost fallback";
    };
  };

  config = lib.mkMerge [
    {
      nfp.services.litellm = {
        inherit (cfg) enable port;
        host = "luffy";
        bind = cfg.host;
        tailnetName = "llm";
        tls = "headscale";
        healthcheck = {
          enable = true;
          path = "/health/liveliness";
          expectedStatus = [ 200 ];
        };
        homepage = {
          enable = true;
          category = "luffy";
          order = 29;
          title = "LiteLLM Gateway";
          subtitle = "70/20/10 Unified LLM Router (MIT OSS)";
          icon = "openai";
          metric = {
            mode = "health-only";
          };
        };
      };
    }

    (lib.mkIf cfg.enable {
      users.users.litellm = {
        isSystemUser = true;
        group = "litellm";
        home = "/var/lib/litellm";
        createHome = true;
      };
      users.groups.litellm = { };

      clan.core.vars.generators.litellm = {
        files."litellm-core.env" = {
          secret = true;
          owner = "litellm";
          group = "litellm";
          mode = "0400";
        };
        files."pg-password" = {
          secret = true;
          owner = "postgres";
          group = "postgres";
          mode = "0400";
        };
        script = ''
          MASTER_KEY="sk-nfp-$(${pkgs.openssl}/bin/openssl rand -hex 24)"
          SALT_KEY="$(${pkgs.openssl}/bin/openssl rand -hex 32)"
          PG_PW="$(${pkgs.openssl}/bin/openssl rand -hex 24)"
          printf '%s' "$PG_PW" > "$out/pg-password"
          cat > "$out/litellm-core.env" <<EOF
          LITELLM_MASTER_KEY=$MASTER_KEY
          LITELLM_SALT_KEY=$SALT_KEY
          DATABASE_URL=postgresql://litellm:$PG_PW@127.0.0.1:5432/litellm
          STORE_MODEL_IN_DB=False
          EOF
        '';
      };

      clan.core.postgresql = {
        enable = true;
        databases.litellm.create.enable = true;
      };

      systemd.services.litellm-db-init = {
        description = "Provision PostgreSQL role and password for LiteLLM Gateway";
        wantedBy = [ "multi-user.target" ];
        after = [ "postgresql.service" ];
        requires = [ "postgresql.service" ];
        before = [ "litellm.service" ];
        serviceConfig = {
          Type = "oneshot";
          RemainAfterExit = true;
          ExecStart = pkgs.writeShellScript "litellm-db-init" ''
            set -euo pipefail
            until ${config.services.postgresql.package}/bin/pg_isready -q; do
              sleep 1
            done
            PG_PW="$(cat ${
              lib.escapeShellArg config.clan.core.vars.generators.litellm.files."pg-password".path
            })"
            ${pkgs.util-linux}/bin/runuser -u postgres -- \
              ${config.services.postgresql.package}/bin/psql -v ON_ERROR_STOP=1 -v pg_pw="$PG_PW" -d litellm <<'SQL'
            SELECT format('CREATE ROLE litellm LOGIN PASSWORD %L', :'pg_pw')
            WHERE NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'litellm') \gexec
            SELECT format('ALTER ROLE litellm WITH PASSWORD %L', :'pg_pw') \gexec
            GRANT ALL PRIVILEGES ON DATABASE litellm TO litellm;
            GRANT ALL ON SCHEMA public TO litellm;
            ALTER SCHEMA public OWNER TO litellm;
            SQL
          '';
        };
      };

      services.litellm = {
        enable = true;
        package = pkgs.litellm;
        inherit (cfg) host port;
        openFirewall = false;
        environmentFile = config.sops.templates."litellm-env".path;
        settings = litellmSettings;
      };

      systemd.services.litellm = {
        after = [
          "postgresql.service"
          "litellm-db-init.service"
          "opentelemetry-collector.service"
        ];
        requires = [ "litellm-db-init.service" ];
        serviceConfig = {
          DynamicUser = lib.mkForce false;
          User = "litellm";
          Group = "litellm";
          EnvironmentFile = lib.mkAfter [
            config.clan.core.vars.generators.litellm.files."litellm-core.env".path
          ];
          NoNewPrivileges = true;
          PrivateTmp = true;
          ProtectSystem = "strict";
          ProtectHome = true;
          ReadWritePaths = [ "/var/lib/litellm" ];
          MemoryMax = "1G";
        };
      };

      # Export static copy of declarative routing table for verification & diagnostics
      environment.etc."litellm/nfp-routing-policy.json".text = builtins.toJSON litellmSettings;

      # Tailnet-only firewall exposure (never global WAN/LAN)
      networking.firewall.interfaces.tailscale0.allowedTCPPorts = [ cfg.port ];

      environment.persistence."/persist" =
        lib.mkIf (config.layers.layer-10.system.config.impermanence.enable or false)
          {
            directories = [
              {
                directory = "/var/lib/litellm";
                user = "litellm";
                group = "litellm";
                mode = "0750";
              }
            ];
          };
    })
  ];
}
