# OpenTelemetry Fleet Telemetry Pipeline Module (Amendment 8 Fixed)
# Integrates mrVanDalo/nixos-telemetry and OTel Collector Contrib:
#   - Replaces debug={} blackhole on server with real exporters:
#       * otlphttp/langfuse (HTTP Basic base64(pk:sk) + PII/secret redaction)
#       * prometheusremotewrite -> VictoriaMetrics (:8428)
#       * otlphttp/loki -> Loki (:3100)
#   - Moves OTel internal metrics off :8888 (collided with SearXNG) to :8889
{
  config,
  lib,
  pkgs,
  ...
}:
with lib;
let
  cfg = config.layers.layer-20.services.config.telemetry;
  isLuffy = config.networking.hostName == "luffy";
  isServer = cfg.role == "server" || cfg.role == "standalone";
  langfuseEnabled =
    (config.services.infrastructure.langfuse.enable or false)
    && ((config.services.infrastructure.langfuse.profile or "full") == "full");
  secretsFile = ../../00-cyberia/03-treasure/secrets/external_services.yaml;
in
{
  options.layers.layer-20.services.config.telemetry = {
    enable = mkEnableOption "OpenTelemetry-native fleet telemetry pipeline";

    role = mkOption {
      type = types.enum [
        "agent"
        "server"
        "standalone"
      ];
      default = if isLuffy then "server" else "agent";
      description = "Node role in the fleet telemetry topology (server aggregates on luffy, agents push from sanji)";
    };

    otlpGrpcPort = mkOption {
      type = types.port;
      default = 4317;
      description = "OpenTelemetry Collector OTLP/gRPC port";
    };

    otlpHttpPort = mkOption {
      type = types.port;
      default = 4318;
      description = "OpenTelemetry Collector OTLP/HTTP port";
    };

    metricsPort = mkOption {
      type = types.port;
      default = 8889;
      description = "OTel Collector internal Prometheus metrics port (moved from :8888 to avoid SearXNG collision)";
    };

    remoteCollector = mkOption {
      type = types.str;
      default = "luffy.nfp.nix:4317";
      description = "Remote OpenTelemetry collector endpoint for agent nodes";
    };

    prometheusEndpoint = mkOption {
      type = types.str;
      default = "http://127.0.0.1:8428/api/v1/write";
      description = "VictoriaMetrics Prometheus remote-write endpoint (server mode)";
    };

    lokiEndpoint = mkOption {
      type = types.str;
      default = "http://127.0.0.1:3100/otlp";
      description = "Loki OTLP logs push endpoint (server mode)";
    };

    tracesEndpoint = mkOption {
      type = types.str;
      default = "http://127.0.0.1:3005/api/public/otel";
      description = "Langfuse MIT Core OTLP traces base endpoint (HTTP Basic auth)";
    };
  };

  config = mkIf cfg.enable {
    # ── SOPS keys for Langfuse OTLP HTTP Basic Auth on server ──────────
    sops.secrets = mkIf (isServer && langfuseEnabled) {
      otel_langfuse_public_key = {
        sopsFile = secretsFile;
        key = "langfuse_public_key";
        owner = "root";
        group = "root";
        mode = "0400";
      };
      otel_langfuse_secret_key = {
        sopsFile = secretsFile;
        key = "langfuse_secret_key";
        owner = "root";
        group = "root";
        mode = "0400";
      };
    };

    # ── mrVanDalo/nixos-telemetry Integration ──────────────────────────
    telemetry = {
      enable = true;
      alloy.enable = false;
      prometheus.enable = false;
      loki.enable = false;
      grafana.enable = false;

      opentelemetry = {
        exporter.endpoints = mkIf (cfg.role == "agent") {
          fleet = cfg.remoteCollector;
        };
      };
    };

    # ── OpenTelemetry Collector Contrib (:4318; internal metrics :8889) ─
    services.opentelemetry-collector = {
      enable = true;
      package = pkgs.opentelemetry-collector-contrib;
      settings = {
        receivers.otlp.protocols.http.endpoint = "0.0.0.0:${toString cfg.otlpHttpPort}";

        processors = {
          # Strip sensitive/PII attributes deterministically before exporting spans/logs
          "attributes/redact_pii" = {
            actions = [
              {
                key = "http.request.header.authorization";
                action = "delete";
              }
              {
                key = "http.request.header.cookie";
                action = "delete";
              }
              {
                key = "http.request.header.x-api-key";
                action = "delete";
              }
              {
                key = "api_key";
                action = "delete";
              }
              {
                key = "password";
                action = "delete";
              }
              {
                key = "secret";
                action = "delete";
              }
              {
                key = "token";
                action = "delete";
              }
              {
                key = "user.email";
                action = "hash";
              }
            ];
          };
          batch = {
            timeout = "5s";
            send_batch_size = 512;
          };
        };

        exporters =
          if cfg.role == "agent" then
            {
              otlphttp.endpoint = "http://luffy.nfp.nix:${toString cfg.otlpHttpPort}";
            }
          else
            {
              "prometheusremotewrite/victoriametrics" = {
                endpoint = cfg.prometheusEndpoint;
              };
              "otlphttp/loki" = {
                endpoint = cfg.lokiEndpoint;
              };
            }
            // optionalAttrs langfuseEnabled {
              "otlphttp/langfuse" = {
                endpoint = cfg.tracesEndpoint;
                headers = {
                  Authorization = "Basic \${env:LANGFUSE_OTLP_BASIC_AUTH}";
                };
              };
            };

        service = {
          telemetry.metrics = {
            level = "basic";
            readers = [
              {
                pull.exporter.prometheus = {
                  host = "127.0.0.1";
                  port = cfg.metricsPort;
                };
              }
            ];
          };
          pipelines =
            if cfg.role == "agent" then
              {
                traces = {
                  receivers = [ "otlp" ];
                  processors = [
                    "attributes/redact_pii"
                    "batch"
                  ];
                  exporters = [ "otlphttp" ];
                };
                metrics = {
                  receivers = [ "otlp" ];
                  processors = [ "batch" ];
                  exporters = [ "otlphttp" ];
                };
                logs = {
                  receivers = [ "otlp" ];
                  processors = [
                    "attributes/redact_pii"
                    "batch"
                  ];
                  exporters = [ "otlphttp" ];
                };
              }
            else
              {
                metrics = {
                  receivers = [ "otlp" ];
                  processors = [ "batch" ];
                  exporters = [ "prometheusremotewrite/victoriametrics" ];
                };
                logs = {
                  receivers = [ "otlp" ];
                  processors = [
                    "attributes/redact_pii"
                    "batch"
                  ];
                  exporters = [ "otlphttp/loki" ];
                };
              }
              // optionalAttrs langfuseEnabled {
                traces = {
                  receivers = [ "otlp" ];
                  processors = [
                    "attributes/redact_pii"
                    "batch"
                  ];
                  exporters = [ "otlphttp/langfuse" ];
                };
              };
        };
      };
    };

    # Generate runtime HTTP Basic Auth env file (base64(pk:sk)) in /run/otel-collector tmpfs
    systemd.services.opentelemetry-collector = mkIf (isServer && langfuseEnabled) {
      serviceConfig = {
        RuntimeDirectory = "otel-collector";
        RuntimeDirectoryMode = "0750";
        ExecStartPre = [
          "+${pkgs.writeShellScript "otel-langfuse-basic-auth" ''
            set -euo pipefail
            PK="$(cat ${lib.escapeShellArg config.sops.secrets.otel_langfuse_public_key.path})"
            SK="$(cat ${lib.escapeShellArg config.sops.secrets.otel_langfuse_secret_key.path})"
            B64="$(printf '%s:%s' "$PK" "$SK" | ${pkgs.coreutils}/bin/base64 -w0)"
            umask 0177
            printf 'LANGFUSE_OTLP_BASIC_AUTH=%s\n' "$B64" > /run/otel-collector/langfuse-auth.env
            chmod 0644 /run/otel-collector/langfuse-auth.env
          ''}"
        ];
        EnvironmentFile = [ "-/run/otel-collector/langfuse-auth.env" ];
      };
    };

    # ── Firewall Rules (Tailnet ONLY; :8889 avoids SearXNG :8888 collision) ──
    networking.firewall.interfaces."tailscale0" = {
      allowedTCPPorts = [
        cfg.otlpGrpcPort
        cfg.otlpHttpPort
        cfg.metricsPort
      ];
    };

    # ── Service Contract for Homepage & Healthcheck ───────────────────
    nfp.services.opentelemetry-collector = {
      enable = true;
      host = config.networking.hostName;
      bind = "0.0.0.0";
      port = cfg.otlpHttpPort;
      tailnetName = "otel";
      tls = "none";
      healthcheck = {
        enable = true;
        path = "/";
        expectedStatus = [
          200
          404
        ];
      };
      homepage = {
        enable = true;
        category = "usopp";
        order = 45;
        title = "OpenTelemetry";
        subtitle = "Fleet Telemetry Hub (OTLP + PII Redaction)";
        icon = "opentelemetry";
        metric = {
          mode = "health-only";
        };
      };
    };
  };
}
