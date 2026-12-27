# Tier: 20-services / 27-automation
# Module: artex.nix
# Purpose: BaaRai/ARTEX — Self-hosted autonomous penetration testing platform
#          backed by native host PostgreSQL and routed through ExtremeRouter's
#          NanoGPT uncensored combo (`fleet-uncensored`).
{
  config,
  lib,
  pkgs,
  ...
}:
with lib;
let
  cfg = config.layers.layer-20.services.config.artex;
  guardrailsPort = config.layers.layer-78.llm-routers.guardrails.port or 4005;
  luffyTailnetIp = config.layers.meta.fleetAddresses.luffy or "100.64.0.3";
in
{
  options.layers.layer-20.services.config.artex = {
    enable = mkEnableOption "ARTEX autonomous penetration testing platform";

    port = mkOption {
      type = types.port;
      default = 8790;
      description = "Loopback HTTP port for ARTEX web UI (8787 is reserved for Readarr)";
    };

    proxyPort = mkOption {
      type = types.port;
      default = 8791;
      description = "Loopback port for ARTEX recording MITM proxy (8788 is reserved for collie)";
    };

    image = mkOption {
      type = types.str;
      default = "ghcr.io/baarai/artex:0.7.2";
      description = "ARTEX container image tag (pinned >= v0.7.1 for GHSA-9fqx-7xv3-gj58 & CVE-2026-151916 fixes)";
    };

    dataDir = mkOption {
      type = types.str;
      default = "/var/lib/artex";
      description = "Persistent data and JWT/secret key directory for ARTEX";
    };

    llmBaseUrl = mkOption {
      type = types.str;
      default = "http://host.containers.internal:${toString guardrailsPort}/v1";
      description = "OpenAI-compatible LLM base URL routed through inline circuit breakers (:4005/v1)";
    };

    llmModel = mkOption {
      type = types.str;
      default = "fleet-uncensored";
      description = "Default LLM model/combo (NanoGPT uncensored cascade via ExtremeRouter)";
    };
  };

  config = mkIf cfg.enable {
    nfp.services.artex = {
      enable = true;
      host = config.networking.hostName;
      bind = "127.0.0.1";
      inherit (cfg) port;
      tailnetName = "artex";
      tls = "headscale";
      healthcheck = {
        enable = true;
        path = "/";
        expectedStatus = [
          200
          302
          307
        ];
      };
      homepage = {
        enable = true;
        category = "luffy";
        order = 62;
        title = "ARTEX";
        subtitle = "Autonomous Pentest, Findings & MCP (v0.7.2)";
        icon = "shield";
        dashboardUrl = "https://artex.${config.layers.meta.tailnetDomain or "nfp.nix"}";
        metric = {
          mode = "health-only";
        };
      };
    };

    clan.core.vars.generators.artex = {
      files."pg_password" = {
        secret = true;
        owner = "root";
        group = "root";
        mode = "0400";
      };
      files."runner_token" = {
        secret = true;
        owner = "root";
        group = "root";
        mode = "0400";
      };
      files."secret_key" = {
        secret = true;
        owner = "root";
        group = "root";
        mode = "0400";
      };
      runtimeInputs = [ pkgs.openssl ];
      script = ''
        openssl rand -hex 24 > "$out/pg_password"
        openssl rand -hex 32 > "$out/runner_token"
        openssl rand -base64 32 > "$out/secret_key"
      '';
    };

    sops.templates."artex-env" = {
      owner = "root";
      group = "root";
      mode = "0400";
      content = ''
        ARTEX_LLM_API_KEY=${config.sops.placeholder.extremerouter_api_key}
        OPENAI_API_KEY=${config.sops.placeholder.extremerouter_api_key}
      '';
    };

    services.postgresql = {
      enable = true;
      ensureDatabases = [ "artex" ];
      ensureUsers = [
        {
          name = "artex";
          ensureDBOwnership = true;
        }
      ];
      authentication = lib.mkAfter ''
        host artex artex 10.88.0.0/16 scram-sha-256
        host artex artex 10.89.0.0/16 scram-sha-256
      '';
    };

    systemd.tmpfiles.rules = [
      "d ${cfg.dataDir} 0750 root root -"
      "d ${cfg.dataDir}/data 0750 root root -"
      "d ${cfg.dataDir}/keys 0700 root root -"
    ];

    # Sync PostgreSQL password for artex role and assemble runtime env file with clan vars
    systemd.services.artex-env-init = {
      description = "Prepare ARTEX PostgreSQL credentials and runtime environment";
      after = [
        "postgresql.service"
        "postgresql-setup.service"
        "sops-nix.service"
      ];
      requires = [
        "postgresql.service"
        "postgresql-setup.service"
      ];
      before = [ "podman-artex.service" ];
      wantedBy = [ "podman-artex.service" ];
      serviceConfig = {
        Type = "oneshot";
        RemainAfterExit = true;
      };
      script = ''
        install -d -m 0750 ${cfg.dataDir} ${cfg.dataDir}/data
        install -d -m 0700 ${cfg.dataDir}/keys
        PG_PW="$(cat ${config.clan.core.vars.generators.artex.files."pg_password".path})"
        RUNNER_TOK="$(cat ${config.clan.core.vars.generators.artex.files."runner_token".path})"
        SEC_KEY="$(cat ${config.clan.core.vars.generators.artex.files."secret_key".path})"
        # Pass SQL via stdin so sudo does not log the password in journald
        printf "ALTER USER artex WITH PASSWORD '%s';\n" "$PG_PW" \
          | ${pkgs.sudo}/bin/sudo -u postgres ${pkgs.postgresql}/bin/psql -d postgres -v ON_ERROR_STOP=1 >/dev/null
        install -m 0400 /dev/null /run/artex-runtime.env
        {
          printf 'ARTEX_PG_PASSWORD=%s\n' "$PG_PW"
          printf 'ARTEX_RUNNER_TOKEN=%s\n' "$RUNNER_TOK"
          printf 'ARTEX_SECRET_KEY=%s\n' "$SEC_KEY"
        } > /run/artex-runtime.env
        chmod 0400 /run/artex-runtime.env
      '';
    };

    virtualisation.oci-containers.containers.artex = {
      inherit (cfg) image;
      autoStart = true;
      extraOptions = [
        "--add-host=host.containers.internal:host-gateway"
        "--security-opt=no-new-privileges:true"
      ];
      ports = [
        "127.0.0.1:${toString cfg.port}:8787"
        "${luffyTailnetIp}:${toString cfg.port}:8787"
        "127.0.0.1:${toString cfg.proxyPort}:8788"
      ];
      volumes = [
        "${cfg.dataDir}/data:/app/data"
        "${cfg.dataDir}/keys:/app/keys"
      ];
      environmentFiles = [
        config.sops.templates."artex-env".path
        "/run/artex-runtime.env"
      ];
      environment = {
        ARTEX_PG_HOST = "host.containers.internal";
        ARTEX_PG_PORT = "5432";
        ARTEX_PG_USER = "artex";
        ARTEX_PG_DBNAME = "artex";
        ARTEX_PG_SSLMODE = "disable";
        ARTEX_JWT_KEY_DIR = "/app/keys";
        ARTEX_LLM_PROVIDER = "openai";
        ARTEX_LLM_BASE_URL = cfg.llmBaseUrl;
        ARTEX_LLM_MODEL = cfg.llmModel;
        ARTEX_LLM_PRIVATE_ENDPOINTS = "host.containers.internal:${toString guardrailsPort},127.0.0.1:${toString guardrailsPort}";
        ARTEX_SANDBOX = "off";
        NO_PROXY = "127.0.0.1,localhost,host.containers.internal";
      };
    };

    # Tailscale-only panel/MCP access (:8790 -> container :8787); recording proxy (:8791 -> :8788) remains strictly 127.0.0.1
    networking.firewall.interfaces.tailscale0.allowedTCPPorts = [ cfg.port ];

    systemd.services.podman-artex = {
      after = [
        "postgresql.service"
        "artex-env-init.service"
        "agent-guardrails.service"
      ];
      requires = [ "artex-env-init.service" ];
    };

    environment.persistence."/persist" =
      mkIf (config.layers.layer-10.system.config.impermanence.enable or false)
        {
          directories = [ cfg.dataDir ];
        };
  };
}
