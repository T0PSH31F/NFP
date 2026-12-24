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
  extremeLocal = config.layers.layer-78.llm-routers.extreme-router.enable or false;
  routerBaseUrl =
    if extremeLocal then
      "http://127.0.0.1:20128"
    else
      "http://${config.layers.meta.fleetAddresses.luffy}:20128";
  jevLocal =
    (config.layers.layer-78.llm-routers.jev.enable or false)
    || (config.layers.layer-78.llm-routers.jev-router-plugin.enable or false);
  jevBaseUrl =
    if jevLocal then
      "http://127.0.0.1:${
        toString (
          if (config.layers.layer-78.llm-routers.jev.enable or false) then
            config.layers.layer-78.llm-routers.jev.port
          else
            (config.layers.layer-78.llm-routers.jev-router-plugin.port or 20127)
        )
      }"
    else
      routerBaseUrl;
in
{
  options.layers.layer-76.hermes-live-voice = {
    enable = mkEnableOption "Hermes 24/7 Durable Voice Agent (Hermes front door + Pi worker)";

    port = mkOption {
      type = types.port;
      default = 8880;
      description = "Port for Hermes Live Voice gateway";
    };
  };

  config = mkIf cfg.enable {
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
      ];

      services = {
        # 1. Durable 24/7 Voice Gateway Service
        hermes-live-gateway = {
          description = "Hermes + Pi 24/7 Durable Voice Agent Gateway";
          after = [
            "network-online.target"
            "hermes-agent.service"
            "nfp-jev-classifier.service"
          ];
          wants = [
            "network-online.target"
            "hermes-agent.service"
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
              "HERMES_HOME=/var/lib/hermes/.hermes"
              "HERMES_LIVE_PORT=${toString cfg.port}"
              "HERMES_VOICE_STATE_DIR=/var/lib/hermes-voice"
              "NFP_PERSONA_STATE_DB=/var/lib/hermes-voice/state.sqlite"
              "ROUTER_BASE_URL=${routerBaseUrl}"
              "JEV_BASE_URL=${jevBaseUrl}"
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
              ${optionalString jevLocal ''
                if ! curl -sf --max-time 3 "${jevBaseUrl}/health" >/dev/null 2>&1; then
                  FAILURES+=("jev-router:${jevBaseUrl}")
                fi
              ''}
              if ! curl -sf --max-time 3 "${routerBaseUrl}/api/health" >/dev/null 2>&1; then
                FAILURES+=("extreme-router:${routerBaseUrl}")
              fi
              if ! curl -sf --max-time 3 "http://127.0.0.1:8089/healthz" >/dev/null 2>&1; then
                FAILURES+=("pi-durable-daemon:8089")
                systemctl restart pi-durable-daemon.service >/dev/null 2>&1 || true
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
            "nfp-jev-classifier.service"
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

    networking.firewall.allowedTCPPorts = [ cfg.port ];
  };
}
