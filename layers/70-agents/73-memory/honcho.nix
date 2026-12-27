# Tier: 73-memory
# Module: honcho.nix
# Purpose: Honcho user profile & memory state engine (containerized API, deriver, Redis).
# Option Path: services.honcho
# Enabling Host Tags: pkb-node, ai-agent, homelab
# RAM Footprint: heavy (>1GB)
{
  config,
  lib,
  pkgs,
  ...
}:
with lib;
{
  options.services.honcho = {
    enable = mkEnableOption "Honcho — self-hosted cross-agent memory";

    port = mkOption {
      type = types.port;
      default = 8000;
      description = "Port for Honcho API server";
    };

    bindHosts = mkOption {
      type = types.listOf types.str;
      default = [ "127.0.0.1" ];
      description = "Explicit bind addresses for Honcho API (loopback and/or tailscale0 IP; never 0.0.0.0).";
    };

    authTokenFile = mkOption {
      type = types.nullOr types.path;
      default = null;
      description = "Optional sops-nix env file containing AUTH_USE_AUTH=true and auth token/secret for Honcho API.";
    };

    llmApiKeyFile = mkOption {
      type = types.nullOr types.path;
      default = null;
      description = "Optional sops-nix env file containing OPENAI_API_KEY for Honcho's :4005/v1 LLM calls.";
    };

    dataDir = mkOption {
      type = types.str;
      default = "/var/lib/honcho";
      description = "Data directory for Honcho";
    };

    databaseUrl = mkOption {
      type = types.str;
      default = "postgresql://honcho:***@host.containers.internal:5432/honcho";
      description = "PostgreSQL connection string (used when databaseUrlFile is null)";
    };

    databaseUrlFile = mkOption {
      type = types.nullOr types.path;
      default = null;
      description = "Path to a file containing 'DATABASE_URL=<url>' (sops template). Takes precedence over databaseUrl.";
    };

    llmProvider = mkOption {
      type = types.str;
      default = "openai";
      description = "LLM provider for memory extraction (openai, anthropic, etc.)";
    };

    llmModel = mkOption {
      type = types.str;
      default = "tier-fast";
      description = "LLM model/tier for background dialectic memory extraction (routed via :4005/v1).";
    };

    llmBaseUrl = mkOption {
      type = types.str;
      default = "http://host.containers.internal:4005/v1";
      description = "Inline circuit-breaker gateway /v1 endpoint so Honcho respects breakers & Langfuse traces.";
    };

    enableDeriver = mkOption {
      type = types.bool;
      default = true;
      description = "Enable the deriver background worker for memory processing";
    };
  };

  config =
    let
      cfg = config.services.honcho;
    in
    mkIf cfg.enable {
      nfp.services.honcho = {
        enable = true;
        host = "luffy";
        bind = "127.0.0.1";
        inherit (cfg) port;
        tailnetName = "honcho";
        tls = "headscale";
        homepage = {
          enable = true;
          category = "luffy";
          order = 33;
          title = "Honcho Memory (L2)";
          subtitle = "Dialectic User Modeling on tier-fast";
          icon = "database";
          metric = {
            mode = "health-only";
          };
        };
        healthcheck = {
          enable = true;
          path = "/v1/health";
          expectedStatus = 200;
        };
      };

      # PostgreSQL with pgvector
      services.postgresql = {
        enable = true;
        ensureDatabases = [ "honcho" ];
        ensureUsers = [
          {
            name = "honcho";
            ensureDBOwnership = true;
          }
        ];
        extensions = ps: with ps; [ pgvector ];
        initialScript = pkgs.writeText "honcho-init" ''
          \c honcho
          CREATE EXTENSION IF NOT EXISTS vector;
        '';
      };

      # Containers
      virtualisation.oci-containers.containers = {
        honcho-api = {
          image = "ghcr.io/plastic-labs/honcho@sha256:950a1695fd3b855900283c66f425f3a599ae4809b01e0c671a7d43e3d4e0d8b0"; # nicepkg/honcho on ghcr no longer exists (403)
          # Strictly loopback/tailscale0 — NEVER 0.0.0.0
          ports = map (h: "${h}:${toString cfg.port}:8000") cfg.bindHosts;
          environment = {
            CACHE__ENABLED = "true";
            CACHE__URL = "redis://host.containers.internal:6379/0";
            AUTH_USE_AUTH = if cfg.authTokenFile != null then "true" else "false";
            METRICS_ENABLED = "true";
            OTEL_EXPORTER_OTLP_ENDPOINT = "http://host.containers.internal:4318";
          }
          // optionalAttrs (cfg.databaseUrlFile == null) {
            DATABASE_URL = cfg.databaseUrl;
            DB__CONNECTION_URI =
              builtins.replaceStrings [ "postgresql://" ] [ "postgresql+psycopg://" ]
                cfg.databaseUrl;
          }
          // optionalAttrs (cfg.llmBaseUrl != "") {
            OPENAI_BASE_URL = cfg.llmBaseUrl;
            DERIVER_MODEL_CONFIG__OVERRIDES__BASE_URL = cfg.llmBaseUrl;
            DERIVER_MODEL_CONFIG__OVERRIDES__MODEL = cfg.llmModel;
            DIALECTIC_MODEL_CONFIG__OVERRIDES__BASE_URL = cfg.llmBaseUrl;
            DIALECTIC_MODEL_CONFIG__OVERRIDES__MODEL = cfg.llmModel;
            SUMMARY_MODEL_CONFIG__OVERRIDES__BASE_URL = cfg.llmBaseUrl;
            SUMMARY_MODEL_CONFIG__OVERRIDES__MODEL = cfg.llmModel;
          };
          # Inject DATABASE_URL / LLM API key / Auth secrets at runtime via podman --env-file (never plaintext)
          extraOptions =
            optional (cfg.databaseUrlFile != null) "--env-file=${cfg.databaseUrlFile}"
            ++ optional (cfg.llmApiKeyFile != null) "--env-file=${cfg.llmApiKeyFile}"
            ++ optional (cfg.authTokenFile != null) "--env-file=${cfg.authTokenFile}";
          volumes = [
            "${cfg.dataDir}:/app/data"
          ];
          dependsOn = [ "honcho-redis" ];
          autoStart = true;
        };

        honcho-deriver = mkIf cfg.enableDeriver {
          image = "ghcr.io/plastic-labs/honcho@sha256:950a1695fd3b855900283c66f425f3a599ae4809b01e0c671a7d43e3d4e0d8b0"; # nicepkg/honcho on ghcr no longer exists (403)
          cmd = [
            "/app/.venv/bin/python3"
            "-m"
            "src.deriver"
          ];
          environment = {
            CACHE__ENABLED = "true";
            CACHE__URL = "redis://host.containers.internal:6379/0";
            OTEL_EXPORTER_OTLP_ENDPOINT = "http://host.containers.internal:4318";
          }
          // optionalAttrs (cfg.databaseUrlFile == null) {
            DATABASE_URL = cfg.databaseUrl;
            DB__CONNECTION_URI =
              builtins.replaceStrings [ "postgresql://" ] [ "postgresql+psycopg://" ]
                cfg.databaseUrl;
          }
          // optionalAttrs (cfg.llmBaseUrl != "") {
            OPENAI_BASE_URL = cfg.llmBaseUrl;
            DERIVER_MODEL_CONFIG__OVERRIDES__BASE_URL = cfg.llmBaseUrl;
            DERIVER_MODEL_CONFIG__OVERRIDES__MODEL = cfg.llmModel;
          };
          extraOptions =
            optional (cfg.databaseUrlFile != null) "--env-file=${cfg.databaseUrlFile}"
            ++ optional (cfg.llmApiKeyFile != null) "--env-file=${cfg.llmApiKeyFile}";
          volumes = [
            "${cfg.dataDir}:/app/data"
          ];
          dependsOn = [ "honcho-redis" ];
          autoStart = true;
        };

        honcho-redis = {
          image = "docker.io/library/redis:7-alpine";
          ports = [ "127.0.0.1:6379:6379" ];
          volumes = [
            "${cfg.dataDir}/redis:/data"
          ];
          autoStart = true;
        };
      };

      # Tailscale-only exposure so all fleet agents (sanji, luffy) can reach Honcho
      networking.firewall.interfaces.tailscale0.allowedTCPPorts = [ cfg.port ];

      # Data directory
      systemd.tmpfiles.rules = [
        "d ${cfg.dataDir} 0755 root root -"
        "d ${cfg.dataDir}/redis 0755 root root -"
      ];

      # Impermanence persistence
      environment.persistence."/persist" =
        mkIf (config.layers.layer-10.system.config.impermanence.enable or false)
          {
            directories = [
              cfg.dataDir
            ];
          };
    };
}
