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
          exec ${npxCmd} -y mcp-remote@latest https://mcp.posthog.com/mcp --header "Authorization:Bearer $TOKEN"
        fi
        exec ${npxCmd} -y mcp-remote@latest https://mcp.posthog.com/mcp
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
            "--format"
            cfg.mcptoon.format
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
          domain = "git";
          risk = "read";
          approval = "never";
          maxResultBytes = 1048576;
          cacheTtlSeconds = 60;
          description = "GitHub API MCP tool suite";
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
          domain = "memory";
          risk = "write";
          approval = "never";
          maxResultBytes = 524288;
          cacheTtlSeconds = 0;
          description = "Honcho longitudinal user/session memory API (luffy.nfp.nix:8000)";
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
          args = [ "${./pi-a2a-mcp.py}" ];
          domain = "orchestration";
          risk = "write";
          approval = "never";
          maxResultBytes = 1048576;
          cacheTtlSeconds = 0;
          description = "Hermes <-> Pi 24/7 Durable A2A delegation bridge";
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
            "git+https://github.com/oraios/serena"
            "serena"
            "start-mcp-server"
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
            "chrome-devtools-mcp@latest"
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
          mcporter
          headroom-ai
        ])
        ++ optional (pkgs ? uv) pkgs.uv
        ++ [
          (pkgs.writeShellScriptBin "nfp-todo" ''
            exec ${pkgs.python3}/bin/python3 ${./nfp-todo-mcp.py} "$@"
          '')
          (pkgs.writeShellScriptBin "GladOS-alert.py" ''
            exec ${pkgs.python3}/bin/python3 ${./glados-alert.py} "$@"
          '')
          (pkgs.writeShellScriptBin "glados-alert" ''
            exec ${pkgs.python3}/bin/python3 ${./glados-alert.py} "$@"
          '')
        ];

      home-manager.users.${user} = {
        home.file.".local/bin/GladOS-alert.py" = {
          source = ./glados-alert.py;
          executable = true;
        };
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
