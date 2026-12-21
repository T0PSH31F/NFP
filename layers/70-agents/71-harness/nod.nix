# Tier: 71-harness
# Module: nod.nix
# Purpose: Nod by n8n Labs (github.com/n8n-io/nod) — open-source personal AI agent with its own
#          sandboxed Linux workspace, Chromium browser container, Vault, memory, and MCP support.
# Option Path: layers.layer-71.harness.nod
# Enabling Host Tags: ai-agent, homelab, workstation
# RAM Footprint: heavy (self-host stack ~2-4GB); desktop Flatpak client is light when connecting remotely.
{
  config,
  lib,
  pkgs,
  osConfig ? config,
  ...
}:
let
  cfg = osConfig.layers.layer-71.harness.nod or { };
  primaryUser = osConfig.layers.meta.primaryUser or "t0psh31f";
  nodVersion = cfg.version or "nod-v0.11.1";
  nodFlatpakUrl = "https://github.com/n8n-io/nod/releases/download/${nodVersion}/nod-linux-x64.flatpak";
  nodSha256Url = "https://github.com/n8n-io/nod/releases/download/${nodVersion}/SHA256SUMS-linux-x64";

  nodInstallDesktopScript = pkgs.writeShellScriptBin "nod-install-desktop" ''
    set -euo pipefail
    TMPDIR="$(mktemp -d)"
    trap 'rm -rf "$TMPDIR"' EXIT
    cd "$TMPDIR"
    echo "[nod] Downloading Nod ${nodVersion} Linux Flatpak + SHA256SUMS..."
    ${pkgs.curl}/bin/curl -fsSL -o SHA256SUMS-linux-x64 "${nodSha256Url}"
    ${pkgs.curl}/bin/curl -fsSL -o nod-linux-x64.flatpak "${nodFlatpakUrl}"
    ${pkgs.gnugrep}/bin/grep "nod-linux-x64.flatpak" SHA256SUMS-linux-x64 | ${pkgs.coreutils}/bin/sha256sum --check -
    ${pkgs.flatpak}/bin/flatpak remote-add --user --if-not-exists flathub https://dl.flathub.org/repo/flathub.flatpakrepo
    ${pkgs.flatpak}/bin/flatpak install --user -y --noninteractive ./nod-linux-x64.flatpak
    echo "[nod] Installed io.n8n.Nod (${nodVersion}). Launch with: flatpak run io.n8n.Nod"
  '';

  nodLauncherScript = pkgs.writeShellScriptBin "nod-desktop" ''
    exec ${pkgs.flatpak}/bin/flatpak run io.n8n.Nod "$@"
  '';
in
{
  options.layers.layer-71.harness.nod = {
    enable = lib.mkEnableOption "Nod by n8n Labs — personal AI agent with sandboxed computer & browser";

    version = lib.mkOption {
      type = lib.types.str;
      default = "nod-v0.11.1";
      description = "Pinned n8n-io/nod GitHub release tag";
    };

    port = lib.mkOption {
      type = lib.types.port;
      default = 4310;
      description = "Port for self-hosted Nod server web UI and API";
    };

    dataDir = lib.mkOption {
      type = lib.types.str;
      default = "/var/lib/nod";
      description = "Persistent directory for Nod source checkout, compose config, and state";
    };

    remoteHost = lib.mkOption {
      type = lib.types.str;
      default = "luffy.nfp.nix";
      description = "Central host running the self-hosted Nod server";
    };

    server.enable = lib.mkOption {
      type = lib.types.bool;
      default = false;
      description = "Run the self-hosted Nod server stack via Podman Compose on this host";
    };

    desktop.enable = lib.mkOption {
      type = lib.types.bool;
      default = true;
      description = "Install nod-install-desktop and nod-desktop Flatpak helper scripts for io.n8n.Nod";
    };
  };

  config = lib.mkMerge [
    {
      nfp.services.nod = {
        enable = (cfg.enable or false) && (cfg.server.enable or false);
        host = "luffy";
        port = cfg.port or 4310;
        homepage = {
          enable = true;
          category = "luffy";
          order = 26;
          title = "Nod (n8n Labs)";
          subtitle = "Personal AI Agent + Sandbox";
          icon = "n8n";
          metric = {
            mode = "health-only";
          };
        };
        healthcheck = {
          enable = true;
          path = "/";
          expectedStatus = 200;
        };
      };
    }

    (lib.mkIf (cfg.enable or false) {
      environment.systemPackages = lib.optionals (cfg.desktop.enable or true) [
        nodInstallDesktopScript
        nodLauncherScript
      ];

      environment.sessionVariables = {
        NOD_SERVER_URL = "http://${cfg.remoteHost}:${toString cfg.port}";
      };
    })

    (lib.mkIf ((cfg.enable or false) && (cfg.server.enable or false)) {
      # Secrets managed declaratively via clan.core.vars (never hardcoded in Nix store)
      clan.core.vars.generators.nod = {
        files."secrets.env" = {
          secret = true;
          owner = "root";
          group = "root";
          mode = "0400";
        };
        script = ''
          AUTH_TOKEN=$(${pkgs.openssl}/bin/openssl rand -hex 32)
          VAULT_KEY=$(${pkgs.openssl}/bin/openssl rand -base64 32)
          PG_PASS=$(${pkgs.openssl}/bin/openssl rand -hex 32)
          cat > "$out/secrets.env" <<EOF
          NOD_AUTH_TOKEN=$AUTH_TOKEN
          NOD_VAULT_KEY=$VAULT_KEY
          NOD_POSTGRES_PASSWORD=$PG_PASS
          EOF
        '';
      };

      systemd.tmpfiles.rules = [
        "d ${cfg.dataDir} 0750 ${primaryUser} users -"
        "d ${cfg.dataDir}/repo 0750 ${primaryUser} users -"
      ];

      systemd.services.nod-server = {
        description = "Nod by n8n Labs — Self-Hosted Personal AI Agent Stack";
        after = [
          "network-online.target"
          "podman.socket"
        ];
        wants = [
          "network-online.target"
          "podman.socket"
        ];
        wantedBy = [ "multi-user.target" ];
        path = [
          pkgs.git
          pkgs.podman
          pkgs.podman-compose
          pkgs.coreutils
          pkgs.gnused
        ];
        environment = {
          DOCKER_HOST = "unix:///run/podman/podman.sock";
          COMPOSE_PROJECT_NAME = "nod-nfp";
          PORT = toString cfg.port;
          NOD_BIND_ADDRESS = "0.0.0.0";
          NOD_PUBLIC_URL = "http://${cfg.remoteHost}:${toString cfg.port}";
          NOD_ANALYTICS_ENABLED = "false";
          NOD_SERVER_MEMORY = "2g";
          NOD_BROWSER_MEMORY = "3g";
          NOD_WORKSPACE_MEMORY = "2g";
        };
        serviceConfig = {
          Type = "oneshot";
          RemainAfterExit = true;
          WorkingDirectory = cfg.dataDir;
          EnvironmentFile = config.clan.core.vars.generators.nod.files."secrets.env".path;
        };
        script = ''
          set -euo pipefail
          if [ ! -d "${cfg.dataDir}/repo/.git" ]; then
            git clone --depth 1 --branch "${cfg.version}" https://github.com/n8n-io/nod.git "${cfg.dataDir}/repo"
          fi
          cd "${cfg.dataDir}/repo/deployment/self-host"
          umask 077
          cat > .env <<EOF
          COMPOSE_PROJECT_NAME=nod-nfp
          PORT=${toString cfg.port}
          NOD_BIND_ADDRESS=0.0.0.0
          NOD_PUBLIC_URL=http://${cfg.remoteHost}:${toString cfg.port}
          NOD_AUTH_TOKEN=$NOD_AUTH_TOKEN
          NOD_VAULT_KEY=$NOD_VAULT_KEY
          NOD_POSTGRES_PASSWORD=$NOD_POSTGRES_PASSWORD
          NOD_ANALYTICS_ENABLED=false
          NOD_SERVER_MEMORY=2g
          NOD_BROWSER_MEMORY=3g
          NOD_WORKSPACE_MEMORY=2g
          EOF
          podman-compose --file compose.yaml --env-file .env up -d
        '';
        preStop = ''
          if [ -f "${cfg.dataDir}/repo/deployment/self-host/compose.yaml" ]; then
            cd "${cfg.dataDir}/repo/deployment/self-host"
            podman-compose --file compose.yaml --env-file .env down || true
          fi
        '';
      };

      networking.firewall.interfaces."tailscale0".allowedTCPPorts = [ cfg.port ];

      environment.persistence."/persist" =
        lib.mkIf (config.layers.layer-10.system.config.impermanence.enable or false)
          {
            directories = [
              {
                directory = cfg.dataDir;
                user = primaryUser;
                group = "users";
                mode = "0750";
              }
            ];
          };
    })
  ];
}
