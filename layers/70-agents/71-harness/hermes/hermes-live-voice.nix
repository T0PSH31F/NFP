# Hermes Live Voice — Durable 24/7 Voice Agent Layer (Hermes Front Door + Pi A2A Worker)
#
# Provides:
# - Continuous low-latency voice gateway (:8880) with sentence-chunked Piper TTS (< 1.5s budget)
# - Watchdog heartbeat service & timer (notifies on failure via GLaDOS TTS + journald)
# - Nightly golden-path verification service & timer (models, streaming chat, tool call, STT->LLM->TTS)
# - Persistent state in /persist and user linger for 24/7 operation
{
  config,
  lib,
  pkgs,
  ...
}:
with lib;
let
  cfg = config.layers.layer-76.hermes-live-voice;
  voiceDir = ../../72-voice;
  voiceDaemon = "${voiceDir}/hermes-voice-daemon.py";
  voicePython = pkgs.python3.withPackages (ps: [
    ps.numpy
    ps.onnxruntime
  ]);
  routerEndpoints = config.layers.layer-78.llm-routers.endpoints;
  # Wire voice LLM leg exclusively to Phase 1 inline circuit-breaker endpoint (:4005)
  routerBaseUrl = routerEndpoints.guardrails;
  jevBaseUrl = routerEndpoints.guardrails;
in
{
  options.layers.layer-76.hermes-live-voice = {
    enable = mkEnableOption "Hermes 24/7 Durable Voice Agent (Hermes front door + Pi worker)";

    host = mkOption {
      type = types.str;
      default = "0.0.0.0";
      description = "Bind address for decoupled Starvox-64 / AsyncVoice gateway (restricted to tailscale0 firewall).";
    };

    modelsDir = mkOption {
      type = types.str;
      default = "/persist/var/lib/starvox/models";
      description = "Configurable ONNX voice model directory (replaces hardcoded home project path).";
    };

    port = mkOption {
      type = types.port;
      default = 8880;
      description = "Port for Hermes Live Voice gateway";
    };
  };

  config = mkIf cfg.enable {
    nfp.services.hermes-live-voice = mkIf (config.networking.hostName == "luffy") {
      enable = true;
      host = "luffy";
      bind = "127.0.0.1";
      inherit (cfg) port;
      tailnetName = "starvox";
      tls = "headscale";
      healthcheck = {
        enable = true;
        path = "/health";
        expectedStatus = [ 200 ];
      };
      homepage = {
        enable = true;
        category = "luffy";
        order = 4;
        title = "Starvox-64 Voice Gateway";
        subtitle = "Decoupled AsyncVoice · Whisper STT & GLaDOS TTS";
        icon = "hermes";
        metric = {
          mode = "health-only";
        };
      };
    };

    # Ensure user units survive logout on 24/7 hosts
    users.users.t0psh31f.linger = mkDefault true;
    users.users.hermes.linger = mkDefault true;

    environment.systemPackages = [
      (pkgs.writeShellScriptBin "hermes-live" ''
        exec ${pkgs.python3}/bin/python3 ${voiceDaemon} --serve --port ${toString cfg.port} "$@"
      '')
      (pkgs.writeShellScriptBin "nfp-voice-demo" ''
        exec ${pkgs.python3}/bin/python3 ${voiceDaemon} --demo --jev-url "${jevBaseUrl}" --router-url "${routerBaseUrl}" "$@"
      '')
      (pkgs.writeShellScriptBin "nfp-voice-golden-test" ''
        exec ${pkgs.python3}/bin/python3 ${voiceDaemon} --golden-test --jev-url "${jevBaseUrl}" --router-url "${routerBaseUrl}" "$@"
      '')
    ];

    systemd = {
      tmpfiles.rules = [
        "d /var/lib/hermes-voice 0750 hermes hermes -"
        "d ${cfg.modelsDir} 0750 hermes hermes -"
      ];

      services = {
        # 1. Decoupled Starvox-64 / AsyncVoice Gateway Service
        hermes-live-gateway = {
          description = "Starvox-64 / AsyncVoice Decoupled Voice Gateway";
          after = [
            "network-online.target"
            "hermes-agent.service"
          ];
          wants = [
            "network-online.target"
          ];
          wantedBy = [ "multi-user.target" ];
          path = with pkgs; [
            python3
            piper-tts
            espeak-ng
            curl
            coreutils
          ];

          serviceConfig = {
            ExecStart = "${voicePython}/bin/python3 ${voiceDaemon} --serve --port ${toString cfg.port}";
            Restart = "always";
            RestartSec = 3;
            StateDirectory = "hermes-voice";
            StateDirectoryMode = "0750";
            EnvironmentFile = optional (
              config.sops ? templates && config.sops.templates ? "hermes-env"
            ) config.sops.templates."hermes-env".path;
            Environment = [
              "HERMES_HOME=/persist/var/lib/hermes/.hermes"
              "HERMES_LIVE_HOST=${cfg.host}"
              "HERMES_LIVE_PORT=${toString cfg.port}"
              "HERMES_VOICE_STATE_DIR=/var/lib/hermes-voice"
              "STARVOX_MODELS_DIR=${cfg.modelsDir}"
              "NFP_PERSONA_STATE_DB=/var/lib/hermes-voice/state.sqlite"
              "ROUTER_BASE_URL=${routerBaseUrl}"
              "JEV_BASE_URL=${jevBaseUrl}"
              "OTEL_EXPORTER_OTLP_ENDPOINT=http://127.0.0.1:4318"
              "WYOMING_STT_HOST=127.0.0.1"
              "WYOMING_STT_PORT=10300"
            ];
          };
        };

        # 2. Watchdog Heartbeat Service & Timer (notifies on failure)
        hermes-voice-watchdog = {
          description = "Hermes 24/7 Voice Agent & Router Stack Watchdog Heartbeat";
          after = [ "hermes-live-gateway.service" ];
          path = with pkgs; [
            curl
            jq
            coreutils
            util-linux
            systemd
          ];
          serviceConfig = {
            Type = "oneshot";
            ExecStart = pkgs.writeShellScript "hermes-voice-watchdog" ''
              set -euo pipefail
              STATE_FILE="/var/lib/hermes-voice/heartbeat.json"
              mkdir -p /var/lib/hermes-voice
              FAILURES=()

              if ! curl -sf --max-time 3 "http://127.0.0.1:${toString cfg.port}/health" >/dev/null 2>&1; then
                FAILURES+=("hermes-live-gateway:${toString cfg.port}")
              fi
              if ! curl -sf --max-time 3 "${routerBaseUrl}/healthz" >/dev/null 2>&1; then
                FAILURES+=("circuit-breaker-gateway:${routerBaseUrl}")
              fi
              if ! curl -sf --max-time 3 "http://127.0.0.1:8089/healthz" >/dev/null 2>&1; then
                FAILURES+=("pi-durable-ts:8089")
              fi

              TS="$(date -Iseconds)"
              if [ "''${#FAILURES[@]}" -eq 0 ]; then
                printf '{"timestamp":"%s","status":"healthy","failures":[]}\n' "$TS" > "$STATE_FILE"
              else
                FAIL_STR="''${FAILURES[*]}"
                printf '{"timestamp":"%s","status":"degraded","failures":"%s"}\n' "$TS" "$FAIL_STR" > "$STATE_FILE"
                logger -t hermes-voice-watchdog -p daemon.err "[APERTURE SCIENCE ADVISORY] Voice/Router stack degraded: $FAIL_STR"
                if [ -x /home/t0psh31f/.local/bin/glados-alert.sh ]; then
                  /home/t0psh31f/.local/bin/glados-alert.sh --title "Voice/Router Watchdog Alert" --source "hermes-voice-watchdog" --risk high "Advisory. Degraded subsystems detected: $FAIL_STR" >/dev/null 2>&1 || true
                elif [ -x /home/t0psh31f/.local/bin/glados-tts-cli ]; then
                  /home/t0psh31f/.local/bin/glados-tts-cli "Advisory. A voice or router subsystem has failed its heartbeat check." >/dev/null 2>&1 || true
                fi
                exit 1
              fi
            '';
          };
        };

        # 3. Nightly Golden-Path E2E Verification Service & Timer
        nfp-voice-golden-test = {
          description = "Nightly Golden-Path Test (Models, Streaming Chat, Tool Call, STT->LLM->TTS)";
          after = [
            "network-online.target"
            "hermes-live-gateway.service"
          ];
          wants = [
            "network-online.target"
          ];
          path = with pkgs; [
            python3
            piper-tts
            espeak-ng
            curl
            coreutils
          ];
          serviceConfig = {
            Type = "oneshot";
            EnvironmentFile = optional (
              config.sops ? templates && config.sops.templates ? "hermes-env"
            ) config.sops.templates."hermes-env".path;
            ExecStart = "${pkgs.python3}/bin/python3 ${voiceDaemon} --golden-test --jev-url ${jevBaseUrl} --router-url ${routerBaseUrl}";
          };
        };
      };

      timers = {
        hermes-voice-watchdog = {
          description = "Periodic Watchdog Heartbeat Timer for 24/7 Voice Agent";
          wantedBy = [ "timers.target" ];
          timerConfig = {
            OnBootSec = "2m";
            OnUnitActiveSec = "2m";
            Unit = "hermes-voice-watchdog.service";
          };
        };

        nfp-voice-golden-test = {
          description = "Nightly Golden-Path Voice & Router Test Timer";
          wantedBy = [ "timers.target" ];
          timerConfig = {
            OnCalendar = "*-*-* 03:15:00";
            Persistent = true;
            Unit = "nfp-voice-golden-test.service";
          };
        };
      };
    };

    # 4. Impermanence /persist state binding
    environment.persistence."/persist" =
      mkIf (config.layers.layer-10.system.config.impermanence.enable or false)
        {
          directories = [
            {
              directory = "/var/lib/hermes-voice";
              user = "hermes";
              group = "hermes";
              mode = "0750";
            }
          ];
        };

    # Decoupled AsyncVoice/Starvox-64 binds 0.0.0.0 strictly behind tailscale0 firewall (never global WAN)
    networking.firewall.interfaces.tailscale0.allowedTCPPorts = [ cfg.port ];
  };
}
