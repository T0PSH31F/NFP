# Tier: 75-mcp
# Module: server-catalog.nix
# Purpose: Declarative Model Context Protocol (MCP) server catalog & registry.
# Option Path: layers.layer-75.mcp
# Enabling Host Tags: ai-agent, workstation, desktop
# RAM Footprint: light (<300MB)
{
  config,
  lib,
  pkgs,
  ...
}:
with lib;
let
  serverSubmodule = types.submodule (_: {
    options = {
      enable = mkOption {
        type = types.bool;
        default = true;
        description = "Whether to enable this MCP server entry.";
      };

      transport = mkOption {
        type = types.enum [
          "stdio"
          "streamable-http"
          "sse"
          "openapi"
          "graphql"
        ];
        default = "stdio";
        description = "MCP transport protocol type.";
      };

      package = mkOption {
        type = types.nullOr types.package;
        default = null;
        description = "Package providing the executable.";
      };

      command = mkOption {
        type = types.nullOr types.str;
        default = null;
        description = "Command string or executable path for stdio transport.";
      };

      url = mkOption {
        type = types.nullOr types.str;
        default = null;
        description = "Endpoint URL for HTTP/SSE/OpenAPI/GraphQL transport.";
      };

      headers = mkOption {
        type = types.attrsOf types.str;
        default = { };
        description = "Optional HTTP headers for Streamable HTTP/SSE MCP endpoints (supports runtime env expansion).";
      };

      args = mkOption {
        type = types.listOf types.str;
        default = [ ];
        description = "Command-line arguments for stdio transport.";
      };

      environmentFile = mkOption {
        type = types.nullOr types.path;
        default = null;
        description = "Path to environment file containing runtime secrets.";
      };

      env = mkOption {
        type = types.attrsOf types.str;
        default = { };
        description = "Static environment variables passed to stdio MCP subprocess.";
      };

      scope = mkOption {
        type = types.enum [
          "fleet"
          "host"
          "project"
        ];
        default = "host";
        description = "Deployment scope for this server definition.";
      };

      domain = mkOption {
        type = types.str;
        default = "general";
        description = "Functional domain (e.g. nix, git, home-automation, memory).";
      };

      tags = mkOption {
        type = types.listOf types.str;
        default = [ ];
        description = "Capability tags.";
      };

      risk = mkOption {
        type = types.enum [
          "read"
          "write"
          "destructive"
          "credentialed"
        ];
        default = "read";
        description = "Risk level classification.";
      };

      approval = mkOption {
        type = types.enum [
          "never"
          "write"
          "always"
        ];
        default = "never";
        description = "User approval requirement class.";
      };

      dataClasses = mkOption {
        type = types.listOf types.str;
        default = [ ];
        description = "Data classifications (e.g. public, internal, sensitive).";
      };

      maxResultBytes = mkOption {
        type = types.int;
        default = 1048576; # 1MB default
        description = "Maximum allowed response size in bytes.";
      };

      cacheTtlSeconds = mkOption {
        type = types.int;
        default = 0;
        description = "Cache TTL in seconds (only applicable for read operations).";
      };

      description = mkOption {
        type = types.str;
        default = "";
        description = "Concise description of the server for discovery.";
      };
    };
  });
in
{
  options.layers.layer-75.mcp = {
    enable = mkEnableOption "MCP server catalog and registry";

    servers = mkOption {
      type = types.attrsOf serverSubmodule;
      default = { };
      description = "Declarative registry of typed MCP server definitions.";
    };

    backendConfigs = mkOption {
      type = types.attrsOf types.anything;
      readOnly = true;
      description = "Raw per-server client connection records behind mcptoon.";
    };

    clientConfigs = mkOption {
      type = types.attrsOf types.anything;
      readOnly = true;
      description = "Normalized client connection records exposed to agents (mcptoon gateway when enabled).";
    };

    childAllowlists = mkOption {
      type = types.attrsOf (types.listOf types.str);
      readOnly = true;
      default = {
        default = [
          "gbrain"
          "mcp-nixos"
          "codegraph"
          "mcp-searxng"
        ];
        research = [
          "gbrain"
          "mcp-nixos"
          "codegraph"
          "mcp-searxng"
          "context7"
        ];
      };
      description = "Scoped read-only MCP allowlists inherited by bounded child/subagent runs (zero blanket write MCPs).";
    };
  };

  config =
    let
      cfg = config.layers.layer-75.mcp;
      user = config.layers.meta.primaryUser or "t0psh31f";
      isDesktop = elem "desktop" (config.machine.tags or [ ]);
      npxCmd = if pkgs ? nodejs then lib.getExe' pkgs.nodejs "npx" else "npx";
      uvCmd = if pkgs ? uv then lib.getExe pkgs.uv else "uv";
      posthogSecretPath =
        config.home-manager.users.${user}.sops.secrets.posthog_api_key.path
          or "/home/${user}/.config/sops-nix/secrets/posthog_api_key";
      posthogMcpBridge = pkgs.writeShellScriptBin "posthog-mcp-bridge" ''
        set -euo pipefail
        TOKEN="''${POSTHOG_PERSONAL_API_KEY:-}"
        if [ -z "$TOKEN" ] && [ -r "${posthogSecretPath}" ]; then
          TOKEN="$(< "${posthogSecretPath}")"
        fi
        if [ -n "$TOKEN" ]; then
          exec ${npxCmd} -y mcp-remote@0.19.0 https://mcp.posthog.com/mcp --header "Authorization:Bearer $TOKEN"
        fi
        exec ${npxCmd} -y mcp-remote@0.19.0 https://mcp.posthog.com/mcp
      '';

      firecrawlMcpWrapper = pkgs.writeShellScript "firecrawl-mcp-sops-wrapper" ''
        if [ -r "/home/${user}/.config/sops-nix/secrets/firecrawl_api_key" ]; then
          export FIRECRAWL_API_KEY="$(cat "/home/${user}/.config/sops-nix/secrets/firecrawl_api_key")"
        elif [ -r "/run/secrets/firecrawl_api_key" ]; then
          export FIRECRAWL_API_KEY="$(cat "/run/secrets/firecrawl_api_key")"
        fi
        exec ${lib.getExe pkgs.firecrawl-mcp} "$@"
      '';

      githubMcpWrapper = pkgs.writeShellScript "github-mcp-sops-wrapper" ''
        if [ -z "''${GITHUB_PERSONAL_ACCESS_TOKEN:-}" ]; then
          if [ -r "/home/${user}/.config/sops-nix/secrets/github_token" ]; then
            export GITHUB_PERSONAL_ACCESS_TOKEN="$(cat "/home/${user}/.config/sops-nix/secrets/github_token")"
          elif [ -r "/run/secrets/github_token" ]; then
            export GITHUB_PERSONAL_ACCESS_TOKEN="$(cat "/run/secrets/github_token")"
          fi
        fi
        exec ${lib.getExe pkgs.github-mcp-server} "$@"
      '';

      enabledServers = filterAttrs (_n: s: s.enable) cfg.servers;

      toClientConfig =
        s:
        (
          if s.transport == "stdio" then
            {
              command =
                if s.command != null then
                  s.command
                else if s.package != null && lib.isDerivation s.package then
                  lib.getExe s.package
                else
                  "";
              inherit (s) args;
            }
            // (optionalAttrs (s.env != { }) {
              inherit (s) env;
            })
          else
            {
              inherit (s) url;
            }
        )
        // {
          inherit (s) maxResultBytes cacheTtlSeconds;
        };

      rawClientConfigs = mapAttrs (_n: toClientConfig) enabledServers;
      gatewayClientConfig = {
        mcptoon = {
          command = lib.getExe cfg.mcptoon.package;
          args = [
            "serve"
          ];
          env = cfg.mcptoon.gatewayEnv;
          maxResultBytes = 1048576;
          cacheTtlSeconds = 0;
          description = "mcptoon unified MCP gateway (~99% schema token compression)";
        };
      };
      clientConfigs = if (cfg.mcptoon.enable or false) then gatewayClientConfig else rawClientConfigs;
    in
    mkIf cfg.enable {
      layers.layer-75.mcp.servers = {
        mcp-nixos = {
          enable = true;
          transport = "stdio";
          package = pkgs.mcp-nixos;
          domain = "nix";
          risk = "read";
          approval = "never";
          maxResultBytes = 1048576;
          cacheTtlSeconds = 300;
          description = "Immutable NixOS package and option query provider";
        };
        github = {
          enable = true;
          transport = "stdio";
          package = pkgs.github-mcp-server;
          command = "${githubMcpWrapper}";
          domain = "git";
          risk = "read";
          approval = "never";
          maxResultBytes = 1048576;
          cacheTtlSeconds = 60;
          description = "GitHub API MCP tool suite (reads GITHUB_PERSONAL_ACCESS_TOKEN from sops)";
        };
        ha-mcp = {
          enable = true;
          transport = "stdio";
          package = pkgs.ha-mcp;
          domain = "home-automation";
          risk = "read";
          approval = "never";
          maxResultBytes = 1048576;
          cacheTtlSeconds = 0;
          description = "Home Assistant MCP tool suite";
        };
        firecrawl-mcp = {
          enable = true;
          transport = "stdio";
          package = pkgs.firecrawl-mcp;
          command = "${firecrawlMcpWrapper}";
          domain = "web";
          risk = "read";
          approval = "never";
          maxResultBytes = 1048576;
          cacheTtlSeconds = 60;
          description = "Firecrawl web scraping, crawling, and extraction MCP server (reads FIRECRAWL_API_KEY from sops)";
        };
        mcp-grafana = {
          enable = true;
          transport = "stdio";
          package = pkgs.mcp-grafana;
          domain = "monitoring";
          risk = "read";
          approval = "never";
          maxResultBytes = 1048576;
          cacheTtlSeconds = 30;
          description = "Grafana dashboards, datasources, Loki, and Prometheus MCP server";
        };
        mcp-searxng = {
          enable = true;
          transport = "stdio";
          package = pkgs.mcp-searxng;
          domain = "web";
          risk = "read";
          approval = "never";
          maxResultBytes = 1048576;
          cacheTtlSeconds = 60;
          description = "SearXNG privacy-respecting metasearch MCP server";
        };
        mcp-reva = {
          enable = true;
          transport = "stdio";
          package = pkgs.mcp-reva;
          domain = "security";
          risk = "read";
          approval = "never";
          maxResultBytes = 1048576;
          cacheTtlSeconds = 0;
          description = "ReVA reverse-engineering assistant MCP server";
        };
        mcp-discovery = {
          enable = true;
          transport = "stdio";
          package = pkgs.mcp-discovery;
          domain = "meta";
          risk = "read";
          approval = "never";
          maxResultBytes = 524288;
          cacheTtlSeconds = 60;
          description = "MCP server capability inspection and discovery tool";
        };
        thunderbird-mcp = {
          enable = false;
          transport = "stdio";
          package = pkgs.thunderbird-mcp;
          domain = "communication";
          risk = "write";
          approval = "write";
          maxResultBytes = 1048576;
          cacheTtlSeconds = 0;
          description = "Thunderbird email, calendar, and contacts MCP server (disabled; use himalaya)";
        };
        headroom = {
          enable = true;
          transport = "stdio";
          package = pkgs.headroom-ai;
          command = "${lib.getExe pkgs.headroom-ai}";
          args = [
            "mcp"
            "serve"
          ];
          domain = "context";
          risk = "read";
          approval = "never";
          maxResultBytes = 524288;
          cacheTtlSeconds = 0;
          description = "Headroom Context Token Compression Engine";
        };
        beeper = {
          enable = true;
          transport = "streamable-http";
          url = "http://127.0.0.1:23373/v0/mcp";
          domain = "communication";
          risk = "write";
          approval = "write";
          maxResultBytes = 1048576;
          cacheTtlSeconds = 0;
          description = "Beeper Desktop universal chat MCP tool suite (WhatsApp, Signal, Telegram, Discord, Google Messages, Voice, LinkedIn)";
        };
        artex = {
          enable = true;
          transport = "stdio";
          command = "${pkgs.python3}/bin/python3";
          args = [ "${./artex-mcp.py}" ];
          env = {
            ARTEX_URL = "http://${
              if (config.layers.layer-20.services.config.artex.enable or false) then
                "127.0.0.1"
              else
                (config.layers.meta.fleetAddresses.luffy or "100.64.0.3")
            }:${toString (config.layers.layer-20.services.config.artex.port or 8790)}";
          };
          domain = "security";
          risk = "write";
          approval = "always";
          maxResultBytes = 1048576;
          cacheTtlSeconds = 0;
          description = "BaaRai/ARTEX (>=v0.7.2) stdio MCP bridge for top-level Hermes pentest piloting only (auto-JWT auth, excluded from child subagent allowlists)";
        };
        nfp-dashboard = {
          enable = true;
          transport = "stdio";
          command = "${pkgs.python3}/bin/python3";
          args = [ "${./nfp-dashboard-mcp.py}" ];
          domain = "monitoring";
          risk = "read";
          approval = "never";
          maxResultBytes = 1048576;
          cacheTtlSeconds = 15;
          description = "NFP Homepage Command Center read-only contract & telemetry projection MCP server";
        };
        jev-decision = {
          enable = true;
          transport = "stdio";
          command = "${pkgs.python3}/bin/python3";
          args = [ "${./jev-mcp.py}" ];
          domain = "decision";
          risk = "read";
          approval = "never";
          maxResultBytes = 1048576;
          cacheTtlSeconds = 0;
          description = "High-speed System-1 Jev decision, email triage & filesystem routing engine";
        };
        nfp-todo = {
          enable = true;
          transport = "stdio";
          command = "${pkgs.python3}/bin/python3";
          args = [
            "${./nfp-todo-mcp.py}"
            "--mcp"
          ];
          domain = "memory";
          risk = "write";
          approval = "never";
          maxResultBytes = 262144;
          cacheTtlSeconds = 0;
          description = "Shared multi-agent Todo list MCP server with flock and per-agent section write guards";
        };
        nfp-gate = {
          enable = true;
          transport = "stdio";
          command = "${pkgs.python3}/bin/python3";
          args = [
            "${../77-dash-desk-ui/nfp-gate.py}"
            "--mcp"
          ];
          env = {
            NFP_GATE_URL =
              if (config.layers.layer-77.agent-oversight.enable or false) then
                "http://127.0.0.1:${toString (config.layers.layer-77.agent-oversight.port or 3102)}"
              else
                "http://${config.layers.meta.fleetAddresses.luffy or "luffy.nfp.nix"}:3102";
          };
          domain = "decision";
          risk = "write";
          approval = "never";
          maxResultBytes = 262144;
          cacheTtlSeconds = 0;
          description = "Fleet-wide human review gate, KYC hand-off & approval WebUI (gui_status, gate_request, gate_wait, gate_open, gate_list, gate_cancel, gate_pickup_secret)";
        };
        starvox-64 = {
          enable = true;
          transport = "stdio";
          command = "${pkgs.python3}/bin/python3";
          args = [
            "${./starvox-64-mcp.py}"
            "--mcp"
          ];
          env = {
            STARVOX_64_URL =
              if (config.layers.layer-76.hermes-live-voice.enable or false) then
                "http://127.0.0.1:${toString (config.layers.layer-76.hermes-live-voice.port or 8880)}"
              else
                "http://${config.layers.meta.fleetAddresses.luffy or "luffy.nfp.nix"}:8880";
          };
          domain = "voice";
          risk = "write";
          approval = "never";
          maxResultBytes = 131072;
          cacheTtlSeconds = 0;
          description = "Starvox-64 fleet-wide TTS & hot-swappable persona/voice preset control via hermes-live-gateway (:8880)";
        };
        vaultwarden = {
          enable = true;
          transport = "stdio";
          command = "${pkgs.python3}/bin/python3";
          args = [
            "${./vaultwarden-mcp.py}"
            "--mcp"
          ];
          env = {
            VW_SERVER_URL = "https://vault.lovelain.lol";
            VW_ALLOWED_COLLECTIONS = "agents-shared,service-credentials";
            BW_BIN = lib.getExe pkgs.bitwarden-cli;
          };
          domain = "secrets";
          risk = "credentialed";
          approval = "write";
          maxResultBytes = 262144;
          cacheTtlSeconds = 0;
          description = "Scoped Vaultwarden MCP server (read/upsert service credentials and handoff notes in shared collections via bw CLI)";
        };
        brain-service = {
          enable = true;
          transport = "stdio";
          command = "${pkgs.python3}/bin/python3";
          args = [ "${../73-memory/brain_remote_mcp.py}" ];
          domain = "memory";
          risk = "write";
          approval = "never";
          maxResultBytes = 1048576;
          cacheTtlSeconds = 0;
          description = "NFP Brain RAG knowledge base & Calibre AI books vector index (luffy.nfp.nix:8010)";
        };
        honcho = {
          enable = true;
          transport = "stdio";
          command = "${pkgs.python3}/bin/python3";
          args = [ "${../73-memory/honcho_remote_mcp.py}" ];
          env = {
            HONCHO_URL =
              if (config.services.honcho.enable or false) then
                "http://127.0.0.1:${toString (config.services.honcho.port or 8000)}"
              else
                "http://${config.layers.meta.fleetAddresses.luffy or "luffy.nfp.nix"}:8000";
          };
          domain = "memory";
          risk = "write";
          approval = "never";
          maxResultBytes = 524288;
          cacheTtlSeconds = 0;
          description = "Honcho Layer 2 dialectic user/session memory API (loopback/tailscale0 :8000, Layer 4 firewall guarded)";
        };
        skill-author = {
          enable = true;
          transport = "stdio";
          command = "${pkgs.python3}/bin/python3";
          args = [
            "${../79-skills/skill_generator.py}"
            "--mcp"
          ];
          domain = "skills";
          risk = "write";
          approval = "never";
          maxResultBytes = 262144;
          cacheTtlSeconds = 0;
          description = "Dynamic on-the-fly modular skill authoring and catalog generation";
        };
        hermes-a2a = {
          enable = true;
          transport = "stdio";
          command = "${pkgs.python3}/bin/python3";
          args = [ "${./pi-durable-mcp.py}" ];
          env = {
            PI_DURABLE_URL =
              if (config.layers.layer-71.harness.pi-durable-ts.enable or false) then
                "http://127.0.0.1:${toString (config.layers.layer-71.harness.pi-durable-ts.port or 8089)}"
              else
                "http://${config.layers.meta.fleetAddresses.luffy or "luffy.nfp.nix"}:8089";
          };
          domain = "orchestration";
          risk = "write";
          approval = "never";
          maxResultBytes = 1048576;
          cacheTtlSeconds = 0;
          description = "Hermes <-> Pi Durable (@earendil-works/pi-durable MIT TS) MCP work-order submission bridge (replaces legacy pi-a2a-mcp.py)";
        };
        gbrain = {
          enable = true;
          transport = "stdio";
          command = "${pkgs.python3}/bin/python3";
          args = [ "${./gbrain-mcp.py}" ];
          env = {
            GBRAIN_URL =
              if (config.layers.layer-73.memory.gbrain.enable or false) then
                "http://127.0.0.1:${toString (config.layers.layer-73.memory.gbrain.port or 8012)}"
              else
                "http://${config.layers.meta.fleetAddresses.luffy or "luffy.nfp.nix"}:8012";
          };
          domain = "memory";
          risk = "write";
          approval = "never";
          maxResultBytes = 1048576;
          cacheTtlSeconds = 0;
          description = "GBrain (MIT) 4-Layer Memory & Write-Admission Firewall scoped MCP server (luffy:8012)";
        };
        agentaflow-books-mcp = {
          enable = true;
          transport = "streamable-http";
          url =
            if config.networking.hostName == "luffy" then
              "http://127.0.0.1:8766/mcp"
            else
              "http://${config.layers.meta.fleetAddresses.luffy or "luffy.nfp.nix"}:8766/mcp";
          domain = "books";
          risk = "write";
          approval = "write";
          maxResultBytes = 1048576;
          cacheTtlSeconds = 0;
          description = "AgentaFlow Books Factory FastMCP server (:8766, decoupled from Pi Durable)";
        };
        chopper-phone = {
          enable = cfg.phone-mcp.enable or false;
          transport = "stdio";
          command = "${pkgs.python3}/bin/python3";
          args = [ "${./phone-mcp.py}" ];
          env = {
            PHONE_HOST = cfg.phone-mcp.host;
            PHONE_PORT = toString cfg.phone-mcp.port;
            PHONE_ADB_PORT = toString cfg.phone-mcp.adbPort;
            PHONE_TOKEN_FILE =
              if cfg.phone-mcp.tokenFile != null then
                cfg.phone-mcp.tokenFile
              else
                config.clan.core.vars.generators.chopper-bridge.files."api-token".path;
            ADB_BIN = if pkgs ? android-tools then lib.getExe' pkgs.android-tools "adb" else "adb";
          };
          domain = "mobile";
          risk = "write";
          approval = "write";
          maxResultBytes = 1048576;
          cacheTtlSeconds = 0;
          description = "Chopper (Google Pixel 10 Pro XL) permanent Tailnet/Termux:API/Shizuku UI & device automation MCP";
        };
        codegraph = {
          enable = pkgs ? codegraph;
          transport = "stdio";
          command = lib.mkIf (pkgs ? codegraph) (lib.getExe' pkgs.codegraph "codegraph");
          args = [
            "serve"
            "--mcp"
          ];
          domain = "code";
          risk = "read";
          approval = "never";
          maxResultBytes = 1048576;
          cacheTtlSeconds = 60;
          description = "Semantic CodeGraph AST property graph MCP server";
        };
        serena = {
          enable = pkgs ? uv;
          transport = "stdio";
          command = uvCmd;
          args = [
            "tool"
            "run"
            "--from"
            "git+https://github.com/oraios/serena@15c49a362957deeb31adacabe482ec1e32b1667c"
            "serena"
            "start-mcp-server"
            "--context"
            "ide-assistant"
            "--enable-web-dashboard"
            "false"
          ];
          domain = "code";
          risk = "write";
          approval = "write";
          maxResultBytes = 1048576;
          cacheTtlSeconds = 0;
          description = "Serena LSP symbol-level code retrieval & editing MCP server (oraios/serena)";
        };
        context7 = {
          enable = true;
          transport = "streamable-http";
          url = "https://mcp.context7.com/mcp";
          domain = "docs";
          risk = "read";
          approval = "never";
          maxResultBytes = 1048576;
          cacheTtlSeconds = 300;
          description = "Context7 up-to-date library & framework documentation MCP";
        };
        himalaya = {
          enable = (pkgs ? nodejs) && (pkgs ? himalaya);
          transport = "stdio";
          command = if pkgs ? nodejs then lib.getExe pkgs.nodejs else "node";
          args = [ "/home/${user}/Projects/AI/Hermes-Agent/himalaya-mcp/dist/index.js" ];
          env = {
            HIMALAYA_ACCOUNT = "wrighterik77";
            HIMALAYA_FOLDER = "INBOX";
            HIMALAYA_BINARY = if pkgs ? himalaya then lib.getExe pkgs.himalaya else "himalaya";
          };
          domain = "communication";
          risk = "write";
          approval = "write";
          maxResultBytes = 1048576;
          cacheTtlSeconds = 0;
          description = "Himalaya IMAP/SMTP email management MCP server";
        };
        sequential-thinking = {
          enable = pkgs ? nodejs;
          transport = "stdio";
          command = npxCmd;
          args = [
            "-y"
            "@modelcontextprotocol/server-sequential-thinking"
          ];
          domain = "reasoning";
          risk = "read";
          approval = "never";
          maxResultBytes = 524288;
          cacheTtlSeconds = 0;
          description = "Structured step-by-step reflective reasoning MCP server";
        };
        chrome-devtools-mcp = {
          enable = (pkgs ? nodejs) && isDesktop;
          transport = "stdio";
          command = npxCmd;
          args = [
            "-y"
            "chrome-devtools-mcp@1.17.0"
          ];
          domain = "browser";
          risk = "write";
          approval = "write";
          maxResultBytes = 1048576;
          cacheTtlSeconds = 0;
          description = "Chrome DevTools browser automation & inspection MCP";
        };
        canva = {
          enable = (pkgs ? nodejs) && isDesktop;
          transport = "stdio";
          command = npxCmd;
          args = [
            "-y"
            "mcp-remote"
            "https://mcp.canva.com/mcp"
          ];
          domain = "design";
          risk = "write";
          approval = "write";
          maxResultBytes = 1048576;
          cacheTtlSeconds = 0;
          description = "Canva design automation MCP bridge";
        };
        cloudflare = {
          enable = (pkgs ? nodejs) && isDesktop;
          transport = "stdio";
          command = npxCmd;
          args = [
            "-y"
            "mcp-remote"
            "https://mcp.cloudflare.com/mcp"
          ];
          domain = "cloud";
          risk = "write";
          approval = "write";
          maxResultBytes = 1048576;
          cacheTtlSeconds = 0;
          description = "Cloudflare docs and account MCP bridge";
        };
        vercel = {
          enable = isDesktop;
          transport = "streamable-http";
          url = "https://mcp.vercel.com";
          domain = "cloud";
          risk = "write";
          approval = "write";
          maxResultBytes = 1048576;
          cacheTtlSeconds = 0;
          description = "Vercel deployment MCP endpoint";
        };
        coinbase = {
          enable = true;
          transport = "streamable-http";
          url = "https://agents.coinbase.com/mcp";
          domain = "finance";
          risk = "write";
          approval = "always";
          maxResultBytes = 1048576;
          cacheTtlSeconds = 0;
          description = "Coinbase Agents remote MCP (OAuth; allowlisted harnesses: Hermes, Claude Code, Codex CLI)";
        };
        posthog = {
          enable = pkgs ? nodejs;
          transport = "stdio";
          command = lib.getExe posthogMcpBridge;
          domain = "monitoring";
          risk = "write";
          approval = "write";
          maxResultBytes = 1048576;
          cacheTtlSeconds = 0;
          description = "PostHog analytics, feature flags, and product telemetry MCP bridge";
        };
      };

      layers.layer-75.mcp.backendConfigs = rawClientConfigs;
      layers.layer-75.mcp.clientConfigs = clientConfigs;

      environment.systemPackages =
        (with pkgs; [
          mcp-nixos
          ha-mcp
          github-mcp-server
          perplexity-mcp
          thunderbird-mcp
          firecrawl-mcp
          mcp-grafana
          mcp-searxng
          mcp-reva
          mcp-discovery
          mcporter
          headroom-ai
        ])
        ++ optional (pkgs ? uv) pkgs.uv
        ++ [
          (pkgs.writeShellScriptBin "nfp-todo" ''
            exec ${pkgs.python3}/bin/python3 ${./nfp-todo-mcp.py} "$@"
          '')
          (pkgs.writeShellScriptBin "nfp-gate" ''
            export NFP_GATE_URL="''${NFP_GATE_URL:-${
              if (config.layers.layer-77.nfp-gate.enable or false) then
                "http://127.0.0.1:${toString (config.layers.layer-77.nfp-gate.port or 3103)}"
              else
                "http://${config.layers.meta.fleetAddresses.luffy or "luffy.nfp.nix"}:3103"
            }}"
            exec ${pkgs.python3}/bin/python3 ${../77-dash-desk-ui/nfp-gate.py} "$@"
          '')
          (pkgs.writeShellScriptBin "starvox-response-channel" ''
            export STARVOX_64_URL="''${STARVOX_64_URL:-''${NFP_VOICE_URL:-${
              if (config.layers.layer-76.hermes-live-voice.enable or false) then
                "http://127.0.0.1:${toString (config.layers.layer-76.hermes-live-voice.port or 8880)}"
              else
                "http://${config.layers.meta.fleetAddresses.luffy or "luffy.nfp.nix"}:8880"
            }}}"
            export WYOMING_STT_HOST="''${WYOMING_STT_HOST:-${
              if (config.services.wyoming-services.enable or false) then
                "127.0.0.1"
              else
                (config.layers.meta.fleetAddresses.luffy or "luffy.nfp.nix")
            }}"
            export WYOMING_STT_PORT="''${WYOMING_STT_PORT:-10300}"
            export STARVOX_POPUP_DIR="''${STARVOX_POPUP_DIR:-${../72-voice/response-popup}}"
            export PATH="${
              lib.makeBinPath (
                with pkgs;
                [
                  pipewire
                  pulseaudio
                  zenity
                  coreutils
                ]
                ++ lib.optional (pkgs ? quickshell) pkgs.quickshell
              )
            }:/etc/profiles/per-user/${user}/bin:/run/current-system/sw/bin:$PATH"
            exec ${pkgs.python3}/bin/python3 ${../72-voice/starvox-response-channel.py} "$@"
          '')
          (pkgs.writeShellScriptBin "starvox-64" ''
            export STARVOX_64_URL="''${STARVOX_64_URL:-''${NFP_VOICE_URL:-${
              if (config.layers.layer-76.hermes-live-voice.enable or false) then
                "http://127.0.0.1:${toString (config.layers.layer-76.hermes-live-voice.port or 8880)}"
              else
                "http://${config.layers.meta.fleetAddresses.luffy or "luffy.nfp.nix"}:8880"
            }}}"
            export STARVOX_CHANNEL_BIN="''${STARVOX_CHANNEL_BIN:-/run/current-system/sw/bin/starvox-response-channel}"
            export PATH="${
              lib.makeBinPath (
                with pkgs;
                [
                  pipewire
                  pulseaudio
                ]
              )
            }:$PATH"
            exec ${pkgs.python3}/bin/python3 ${./starvox-64-mcp.py} "$@"
          '')
          (pkgs.writeShellScriptBin "glados-tts-cli" ''
            exec starvox-64 "$@"
          '')
          (pkgs.writeShellScriptBin "glados-speak" ''
            exec starvox-64 speak "$@"
          '')
          (pkgs.writeShellScriptBin "glados-alert" ''
            exec ${pkgs.python3}/bin/python3 ${./glados-alert.py} "$@"
          '')
          (pkgs.writeShellScriptBin "vaultwarden-mcp" ''
            export VW_SERVER_URL="''${VW_SERVER_URL:-https://vault.lovelain.lol}"
            export VW_ALLOWED_COLLECTIONS="''${VW_ALLOWED_COLLECTIONS:-agents-shared,service-credentials}"
            export BW_BIN="''${BW_BIN:-${lib.getExe pkgs.bitwarden-cli}}"
            exec ${pkgs.python3}/bin/python3 ${./vaultwarden-mcp.py} "$@"
          '')
        ];

      home-manager.users.${user} = {
        xdg.configFile."mcp/config.json".text = builtins.toJSON {
          mcpServers = clientConfigs;
        };
        xdg.configFile."Claude/claude_desktop_config.json".text = builtins.toJSON {
          mcpServers = clientConfigs;
        };
      };

      assertions =
        mapAttrsToList (
          name: s:
          if s.enable then
            {
              assertion =
                if s.transport == "stdio" then
                  (s.command != null || s.package != null) && s.url == null
                else
                  s.url != null && s.command == null && s.package == null;
              message = "MCP server '${name}': stdio transport requires command or package and forbids url; HTTP/SSE/OpenAPI/GraphQL requires url and forbids command/package.";
            }
          else
            {
              assertion = true;
              message = "";
            }
        ) enabledServers
        ++ mapAttrsToList (
          name: s:
          if s.enable then
            {
              assertion = !(s.risk == "destructive" && s.approval == "never");
              message = "MCP server '${name}': destructive operations must require approval ('write' or 'always'), not 'never'.";
            }
          else
            {
              assertion = true;
              message = "";
            }
        ) enabledServers
        ++ mapAttrsToList (
          name: s:
          if s.enable && s.transport != "stdio" && s.url != null then
            {
              assertion =
                builtins.match ".*192\\.168\\..*" s.url == null && builtins.match ".*47\\.254\\..*" s.url == null;
              message = "MCP server '${name}': enabled remote endpoints must use Tailnet DNS (*.nfp.nix) or 127.0.0.1, not raw fleet IPs.";
            }
          else
            {
              assertion = true;
              message = "";
            }
        ) enabledServers
        ++ mapAttrsToList (
          name: s:
          if s.enable then
            {
              assertion = s.maxResultBytes > 0 && s.maxResultBytes <= 10485760;
              message = "MCP server '${name}': maxResultBytes must be > 0 and <= 10MB (10485760 bytes).";
            }
          else
            {
              assertion = true;
              message = "";
            }
        ) enabledServers;
    };
}
