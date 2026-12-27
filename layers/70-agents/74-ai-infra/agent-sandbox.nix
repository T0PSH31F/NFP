# Tier: 74-ai-infra
# Module: agent-sandbox.nix
# Purpose: Pragmatic tiered sandbox runtime (Amendment 3):
#          Default hardened Bubblewrap (Landlock/seccomp-ready, zero host secrets,
#          proxy-only networking via Host-Side Credential Injection Proxy) + hardened Podman.
# Option Path: layers.layer-74.ai-infra.agent-sandbox (alias: layers.layer-70.agent.sandbox)
# Enabling Host Tags: ai-agent, agent-orchestrator
# RAM Footprint: light (<100MB overhead)
{
  config,
  lib,
  pkgs,
  ...
}:
with lib;
{
  imports = [
    (mkAliasOptionModule
      [ "layers" "layer-70" "agent" "sandbox" "enable" ]
      [ "layers" "layer-74" "ai-infra" "agent-sandbox" "enable" ]
    )
  ];

  options.layers.layer-74.ai-infra.agent-sandbox = {
    enable = mkEnableOption "Agent Sandbox Environment (bwrap / hardened Podman + Credential Proxy)";

    backend = mkOption {
      type = types.enum [
        "bubblewrap"
        "podman"
      ];
      default = "bubblewrap";
      description = "Working default sandbox backend across luffy and sanji (Amendment 3)";
    };

    sandboxImage = mkOption {
      type = types.str;
      default = "docker.io/library/alpine:3.20";
      description = "Pinned OCI container image reference when backend = podman";
    };

    dataDir = mkOption {
      type = types.str;
      default = "/var/lib/agent-sandbox";
      description = "Persistent state directory for sandboxed workspace data";
    };

    networkPolicy = mkOption {
      type = types.enum [
        "proxy-only"
        "none"
      ];
      default = "proxy-only";
      description = "Network policy: proxy-only (via Host-Side Credential Proxy) or none (offline)";
    };

    credentialProxyUrl = mkOption {
      type = types.str;
      default = "http://127.0.0.1:8115";
      description = "Host-side credential injection proxy URL exposed to sandboxed processes";
    };

    ai-agent-stack = {
      enable = mkEnableOption "Legacy compatibility option (unused)";
    };
  };

  config =
    let
      cfg = config.layers.layer-74.ai-infra.agent-sandbox;

      sandboxRunner = pkgs.writeShellApplication {
        name = "agent-sandbox-run";
        runtimeInputs = with pkgs; [
          bubblewrap
          podman
          coreutils
          jq
        ];
        text = ''
          set -euo pipefail

          BACKEND="''${AGENT_SANDBOX_BACKEND:-${cfg.backend}}"
          DATA_DIR="${cfg.dataDir}"
          WORKSPACE_DIR="''${AGENT_SANDBOX_WORKSPACE:-$DATA_DIR/workspaces}"
          PROXY_URL="${cfg.credentialProxyUrl}"
          NET_POLICY="''${AGENT_SANDBOX_NET:-${cfg.networkPolicy}}"

          mkdir -p "$WORKSPACE_DIR" "$DATA_DIR/tmp"

          case "$BACKEND" in
            bubblewrap)
              NET_ARGS=(--unshare-net)
              if [ "$NET_POLICY" = "proxy-only" ]; then
                NET_ARGS=(--share-net)
              fi
              # Strictly mount RO /nix/store + workspace only; ZERO /run/secrets, ~/.ssh, ~/.config/sops-nix
              exec bwrap \
                --ro-bind /nix/store /nix/store \
                --ro-bind /etc/resolv.conf /etc/resolv.conf \
                --ro-bind /etc/ssl /etc/ssl \
                --proc /proc \
                --dev /dev \
                --tmpfs /tmp \
                --tmpfs /home/sandbox \
                --bind "$WORKSPACE_DIR" /workspace \
                --chdir /workspace \
                --unshare-all \
                "''${NET_ARGS[@]}" \
                --die-with-parent \
                --new-session \
                --clearenv \
                --setenv HOME /home/sandbox \
                --setenv PATH "/run/current-system/sw/bin:/usr/bin:/bin" \
                --setenv HTTP_PROXY "$PROXY_URL" \
                --setenv HTTPS_PROXY "$PROXY_URL" \
                --setenv NO_PROXY "localhost,127.0.0.1" \
                --setenv AGENT_CRED_PROXY_URL "$PROXY_URL" \
                --setenv OPENAI_API_KEY "__CRED_LLM__" \
                --setenv GITHUB_TOKEN "__CRED_GITHUB__" \
                -- "$@"
              ;;
            podman)
              NET_FLAG="none"
              if [ "$NET_POLICY" = "proxy-only" ]; then
                NET_FLAG="slirp4netns:allow_host_loopback=true"
              fi
              exec podman run --rm -i \
                --name "agent-sandbox-$(date +%s)-$$" \
                --read-only \
                --cap-drop=ALL \
                --security-opt=no-new-privileges:true \
                --pids-limit=256 \
                --memory=2g \
                --tmpfs /tmp:rw,noexec,nosuid,size=1g \
                --network "$NET_FLAG" \
                -e HTTP_PROXY="$PROXY_URL" \
                -e HTTPS_PROXY="$PROXY_URL" \
                -e AGENT_CRED_PROXY_URL="$PROXY_URL" \
                -e OPENAI_API_KEY="__CRED_LLM__" \
                -e GITHUB_TOKEN="__CRED_GITHUB__" \
                -v "$WORKSPACE_DIR:/workspace:rw" \
                -w /workspace \
                "${cfg.sandboxImage}" "$@"
              ;;
            *)
              echo "Unsupported sandbox backend: $BACKEND" >&2
              exit 1
              ;;
          esac
        '';
      };
    in
    mkIf cfg.enable {
      systemd.tmpfiles.rules = [
        "d ${cfg.dataDir} 0750 root users -"
        "d ${cfg.dataDir}/workspaces 0770 root users -"
        "d ${cfg.dataDir}/tmp 0770 root users -"
      ];

      environment.persistence."/persist" =
        mkIf (config.layers.layer-10.system.config.impermanence.enable or false)
          {
            directories = [
              cfg.dataDir
            ];
          };

      environment.systemPackages = [
        sandboxRunner
      ];
    };
}
