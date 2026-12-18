# Tier: 75-mcp
# Module: mcptoon.nix
# Purpose: Unified zero-dependency MCP gateway & skill compressor (activeing123/mcptoon).
# Option Path: layers.layer-75.mcp.mcptoon
# Enabling Host Tags: ai-agent, workstation, desktop, agent-orchestrator, development
{
  config,
  lib,
  pkgs,
  inputs ? { },
  ...
}:
with lib;
let
  cfg = config.layers.layer-75.mcp;
  toonCfg = cfg.mcptoon;
  user = config.layers.meta.primaryUser or "t0psh31f";

  mcptoonPkg = pkgs.python3Packages.buildPythonApplication {
    pname = "mcptoon";
    version = "0.8.41";
    pyproject = true;

    src = pkgs.fetchFromGitHub {
      owner = "activeing123";
      repo = "mcptoon";
      rev = "1f61899168a42263e89d5c27b1aa64be0c1e6134";
      hash = "sha256-fHtmJAut0AntJIDZWe3d6BXu9kfkp6FW7Y+f8TPk5Vo=";
    };

    build-system = [ pkgs.python3Packages.setuptools ];
    dependencies = [ ];
    doCheck = false;

    meta = {
      description = "Zero-dependency MCP gateway and skill manager compressing schemas up to ~99%";
      homepage = "https://github.com/activeing123/mcptoon";
      license = licenses.asl20;
      mainProgram = "mcptoon";
    };
  };

  toMcptoonServer =
    _name: s:
    if (s.url or null) != null then
      {
        transport = "http";
        inherit (s) url;
      }
    else
      {
        transport = "stdio";
        inherit (s) command;
        args = s.args or [ ];
      }
      // (optionalAttrs ((s.env or { }) != { }) {
        inherit (s) env;
      });

  mcptoonConfigJson = builtins.toJSON {
    servers = mapAttrs toMcptoonServer (cfg.backendConfigs or { });
  };
in
{
  options.layers.layer-75.mcp.mcptoon = {
    enable = mkOption {
      type = types.bool;
      default = true;
      description = "Route all MCP server configs behind mcptoon serve unified gateway.";
    };

    package = mkOption {
      type = types.package;
      default = inputs.llm-agents.packages.${pkgs.stdenv.hostPlatform.system}.mcptoon or mcptoonPkg;
      description = "mcptoon package derivation.";
    };

    configPath = mkOption {
      type = types.str;
      default = "/etc/mcptoon/config.json";
      description = "System-wide declarative mcptoon upstream server config JSON.";
    };

    format = mkOption {
      type = types.str;
      default = "auto";
      description = "Output compression format passed to mcptoon serve.";
    };

    skillsRoots = mkOption {
      type = types.listOf types.str;
      default = [
        "/home/${user}/.gemini/config/skills"
        "/home/${user}/.agents/skills"
        "/home/${user}/.claude/skills"
        "/home/${user}/.config/opencode/skills"
        "/home/${user}/.pi/agent/skills"
        "/home/${user}/.hermes/skills"
        "/home/${user}/.kiro/skills"
        "/home/${user}/Clan/NFP/layers/70-agents/79-skills"
        "/var/lib/hermes/.hermes/skills"
      ];
      description = "Skill root directories indexed by mcptoon skills index/resolve.";
    };

    skillsViews = mkOption {
      type = types.listOf types.str;
      default = [
        "/home/${user}/.claude/skills"
        "/home/${user}/.config/opencode/skills"
        "/home/${user}/.gemini/config/skills"
        "/home/${user}/.pi/agent/skills"
        "/home/${user}/.hermes/skills"
        "/home/${user}/.codex/skills"
        "/home/${user}/.kiro/skills"
        "/home/${user}/.agents/skills"
      ];
      description = "Agent skill view directories managed/self-installed by mcptoon.";
    };

    gatewayEnv = mkOption {
      type = types.attrsOf types.str;
      readOnly = true;
      default = {
        MCPTOON_CONFIG_FILE = toonCfg.configPath;
        MCPTOON_SKILLS_ROOTS = concatStringsSep ":" toonCfg.skillsRoots;
        MCPTOON_SKILLS_VIEWS = concatStringsSep ":" toonCfg.skillsViews;
        MCPTOON_PIN_TOOLS = "1";
      };
      description = "Computed environment variables passed to mcptoon serve client configs.";
    };
  };

  config = mkIf (cfg.enable && toonCfg.enable) {
    environment.systemPackages = [ toonCfg.package ];

    environment.etc."mcptoon/config.json".text = mcptoonConfigJson;

    environment.sessionVariables = {
      MCPTOON_CONFIG_FILE = lib.mkDefault toonCfg.configPath;
      MCPTOON_SKILLS_ROOTS = lib.mkDefault (concatStringsSep ":" toonCfg.skillsRoots);
      MCPTOON_SKILLS_VIEWS = lib.mkDefault (concatStringsSep ":" toonCfg.skillsViews);
    };

    home-manager.users.${user} = {
      xdg.configFile."mcptoon/config.json" = {
        force = true;
        text = mcptoonConfigJson;
      };

      home.activation.mcptoonSkillsIndex = lib.hm.dag.entryAfter [ "writeBoundary" ] ''
        export MCPTOON_CONFIG_FILE="${toonCfg.configPath}"
        export MCPTOON_SKILLS_ROOTS="${concatStringsSep ":" toonCfg.skillsRoots}"
        export MCPTOON_SKILLS_VIEWS="${concatStringsSep ":" toonCfg.skillsViews}"
        ${lib.getExe toonCfg.package} skills install-self >/dev/null 2>&1 || true
        ${lib.getExe toonCfg.package} skills index >/dev/null 2>&1 || true
      '';
    };
  };
}
