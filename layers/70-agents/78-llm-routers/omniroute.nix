# Tier: 78-llm-routers
# Module: omniroute.nix
# Purpose: OmniRoute Next.js OCI container LLM routing and visual management app.
# Option Path: services.ai-services.omniroute
# Enabling Host Tags: ai-router, homelab
# RAM Footprint: medium (300MB-1GB)
{
  config,
  lib,
  pkgs,
  ...
}:
with lib;
{
  options.services.ai-services.omniroute = {
    enable = mkEnableOption "OmniRoute — AI gateway with RTK compression and 4-tier fallback";

    port = mkOption {
      type = types.port;
      default = 20129;
      description = "HTTP API port (host side)";
    };

    dataDir = mkOption {
      type = types.path;
      default = "/var/lib/omniroute";
      description = "Data directory for config, DB, and combo definitions";
    };

    environmentFile = mkOption {
      type = types.nullOr types.path;
      default = null;
      description = "Env file with provider API keys (merged into container env)";
    };
  };

  config =
    let
      cfg = config.services.ai-services.omniroute;

      composeTemplate = pkgs.writeText "omniroute-compose.yml" ''
        name: omniroute

        services:
          omniroute:
            image: ghcr.io/diegosouzapw/omniroute:latest
            user: "1000:1000"
            ports:
              - "127.0.0.1:${toString cfg.port}:20128"
            ${lib.optionalString (cfg.environmentFile != null) ''
              env_file:
                - "${toString cfg.environmentFile}"
            ''}
            environment:
              - NODE_ENV=production
              - PORT=20128
              - HOSTNAME=0.0.0.0
              - DATA_DIR=/app/data
              - REQUIRE_API_KEY=true
              - ENABLE_RTK=true
              - ENABLE_HEADROOM=true
              - ENABLE_CAVEMAN=true
              - STREAM=true
              - MAX_RETRIES=1
              - TTFT_TIMEOUT_MS=12000
              - REASONING_TTFT_TIMEOUT_MS=20000
              - HEALTH_CHECK_INTERVAL_MS=30000
              - NODE_OPTIONS=--max-old-space-size=512
            volumes:
              - ${cfg.dataDir}:/app/data
            healthcheck:
              test: ["CMD", "node", "-e", "fetch('http://127.0.0.1:20128/api/health').then(r=>process.exit(r.ok?0:1)).catch(()=>process.exit(1))"]
              interval: 30s
              timeout: 5s
              start_period: 60s
              retries: 3
            logging:
              driver: json-file
              options:
                max-size: "10m"
                max-file: "3"
            security_opt:
              - no-new-privileges:true
            mem_limit: 1g
            pids_limit: 512
            restart: unless-stopped
      '';

      helperPkg = pkgs.writeShellScriptBin "omniroute-ctl" ''
        set -e
        DATA_DIR="${cfg.dataDir}"
        COMPOSE_FILE="$DATA_DIR/docker-compose.yml"
        RUNTIME_ENV_FILE="${if cfg.environmentFile != null then toString cfg.environmentFile else ""}"

        mkdir -p "$DATA_DIR"
        chmod 750 "$DATA_DIR"
        chown -R 1000:1000 "$DATA_DIR" 2>/dev/null || true
        cp -f ${composeTemplate} "$COMPOSE_FILE"
        chmod 644 "$COMPOSE_FILE"
        # Phase 1A Security Lockdown: never persist decrypted SOPS secrets on disk.
        rm -f "$DATA_DIR/.env"

        ENV_ARGS=()
        if [ -n "$RUNTIME_ENV_FILE" ] && [ -f "$RUNTIME_ENV_FILE" ]; then
          ENV_ARGS+=(--env-file "$RUNTIME_ENV_FILE")
        fi

        case "''${1:-up}" in
          up)
            cd "$DATA_DIR"
            ${pkgs.podman}/bin/podman network exists omniroute_default || ${pkgs.podman}/bin/podman network create omniroute_default
            ${pkgs.podman-compose}/bin/podman-compose -f "$COMPOSE_FILE" "''${ENV_ARGS[@]}" down --remove-orphans >/dev/null 2>&1 || true
            ${pkgs.podman-compose}/bin/podman-compose -f "$COMPOSE_FILE" "''${ENV_ARGS[@]}" up -d --remove-orphans --force-recreate 2>&1
            ;;
          down)
            cd "$DATA_DIR"
            ${pkgs.podman-compose}/bin/podman-compose -f "$COMPOSE_FILE" down 2>&1 || true
            ;;
          restart)
            "$0" down; "$0" up
            ;;
          status)
            cd "$DATA_DIR"
            ${pkgs.podman-compose}/bin/podman-compose -f "$COMPOSE_FILE" ps 2>&1 || true
            ;;
          logs)
            cd "$DATA_DIR"; shift
            ${pkgs.podman-compose}/bin/podman-compose -f "$COMPOSE_FILE" logs "$@" 2>&1 || true
            ;;
          pull)
            cd "$DATA_DIR"
            ${pkgs.podman-compose}/bin/podman-compose -f "$COMPOSE_FILE" pull 2>&1
            ;;
          *)
            echo "Usage: $0 {up|down|restart|status|logs|pull}"
            exit 1
            ;;
        esac
      '';

      # Declarative, idempotent provisioning of provider connections + combo.
      # Runs after `omniroute-ctl up`; converges the running instance to the
      # desired provider set on every start.
      localOllamaUrl =
        if (config.services.ai-services.ollama.enable or false) then
          "http://host.containers.internal:${toString (config.services.ai-services.ollama.port or 11434)}/v1"
        else
          "";
      localMagnitudeUrl =
        if (config.services.magnitude-inference.enable or false) then
          "http://host.containers.internal:${toString config.services.magnitude-inference.port}/inference/v1"
        else
          "";
      provisionScript = pkgs.writeShellScript "omniroute-provision" ''
        exec ${pkgs.python3}/bin/python3 ${./omniroute-provision.py} \
          --base "http://127.0.0.1:${toString cfg.port}" \
          --admin-password-file "${config.sops.secrets.omniroute_admin_password.path}" \
          ${
            lib.optionalString (cfg.environmentFile != null) "--env-file \"${toString cfg.environmentFile}\""
          } \
          --luffy-url "http://${config.layers.meta.fleetAddresses.luffy or "luffy.nfp.nix"}:20128/v1" \
          --host-name "${config.networking.hostName}" \
          ${lib.optionalString (localOllamaUrl != "") "--local-ollama-url \"${localOllamaUrl}\""} \
          ${lib.optionalString (localMagnitudeUrl != "") "--local-magnitude-url \"${localMagnitudeUrl}\""}
      '';
    in
    mkMerge [
      {
        nfp.services.omniroute = {
          enable = config.services.ai-services.omniroute.enable;
          host = config.networking.hostName;
          bind = "0.0.0.0";
          inherit (cfg) port;
          homepage = {
            enable = true;
            category = config.networking.hostName;
            order = 30;
            title = "OmniRoute";
            subtitle = "RTK Compression Gateway";
            icon = "omniroute";
            metric = {
              mode = "health-only";
            };
          };
          healthcheck = {
            enable = true;
            path = "/api/health";
            expectedStatus = [ 200 ];
          };
        };
      }
      (mkIf cfg.enable {
        # Phase 1A Security Lockdown: Tailnet-only firewall (never global WAN/LAN)
        networking.firewall.interfaces.tailscale0.allowedTCPPorts = [ cfg.port ];

        # Dashboard/admin password (SOPS key: omniroute_api_key). Consumed only
        # by the provisioning script, never placed in the environment.
        sops.secrets.omniroute_admin_password = {
          sopsFile = ../../../layers/00-cyberia/03-treasure/secrets/external_services.yaml;
          key = "omniroute_api_key";
          mode = "0400";
        };

        environment.systemPackages = [
          pkgs.podman-compose
          helperPkg
        ];

        environment.persistence."/persist" =
          mkIf (config.layers.layer-10.system.config.impermanence.enable or false)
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

        systemd.tmpfiles.rules = [
          "d ${cfg.dataDir} 0750 1000 1000 -"
        ];

        systemd.services.omniroute = {
          description = "OmniRoute — AI gateway with RTK compression";
          after = [
            "network-online.target"
            "podman.service"
          ];
          wants = [ "network-online.target" ];
          wantedBy = [ "multi-user.target" ];

          path = with pkgs; [
            podman-compose
            podman
            coreutils
          ];

          script = ''
            ${helperPkg}/bin/omniroute-ctl up
            # Converge providers/combo to the declarative desired state.
            # Never fail the unit: the container is already running by now.
            ${provisionScript} || true
          '';
          preStop = ''
            ${helperPkg}/bin/omniroute-ctl down
          '';

          serviceConfig = {
            Type = "oneshot";
            RemainAfterExit = true;
            EnvironmentFile = lib.optional (cfg.environmentFile != null) cfg.environmentFile;
          };
        };
      })
    ];
}
