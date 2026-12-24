# Tier: 71-harness
# Module: claude-code.nix
# Purpose: Anthropic Claude Code terminal agent harness wrapper.
# Provider endpoints (ExtremeRouter primary + OmniRoute + Jev):
#   extreme-router: http://luffy.nfp.nix:20128/v1 (or http://127.0.0.1:20128/v1 on luffy)
#   omniroute:      http://luffy.nfp.nix:20129/v1 (or http://127.0.0.1:20129/v1 on luffy)
#   jev:            http://127.0.0.1:20127/v1 (Jev tier router)
# Option Path: layers.layer-70.agent.claude-code
# Enabling Host Tags: ai-agent, development
# RAM Footprint: light (<300MB)
{
  config,
  lib,
  pkgs,
  inputs,
  ...
}:
{
  imports = [
    (lib.mkAliasOptionModule
      [ "layers" "layer-70" "agent" "claude-code" ]
      [ "layers" "layer-71" "harness" "claude-code" ]
    )
  ];

  options.layers.layer-71.harness.claude-code = {
    enable = lib.mkEnableOption "Anthropic Claude Code agentic coding tool";
  };

  nixos =
    let
      cfg = config.layers.layer-71.harness.claude-code;
      routerEndpoints = config.layers.layer-78.llm-routers.endpoints;
      llmPkgs = inputs.llm-agents.packages.${pkgs.stdenv.hostPlatform.system} or { };
      claudePkg = llmPkgs.claude-code or pkgs.claude-code or null;
    in
    lib.mkIf cfg.enable {
      environment.systemPackages = lib.optional (claudePkg != null) claudePkg;
      environment.sessionVariables = {
        ANTHROPIC_BASE_URL = lib.mkDefault routerEndpoints.extremeRouter;
        CLAUDE_CODE_ENABLE_GATEWAY_MODEL_DISCOVERY = "1";
        ANTHROPIC_BASE_URL_EXTREME_DIRECT = routerEndpoints.extremeRouterDirect;
        MAGNITUDE_LUFFY_URL = lib.mkDefault routerEndpoints.magnitudeLuffy;
        MAGNITUDE_SANJI_URL = lib.mkDefault routerEndpoints.magnitudeSanji;
      };
    };

  home =
    { osConfig, ... }:
    let
      cfg = osConfig.layers.layer-71.harness.claude-code;
      omniBaseUrl = lib.removeSuffix "/v1" osConfig.layers.layer-78.llm-routers.endpoints.omniRoute;
      claudeBaseEnv = {
        ANTHROPIC_BASE_URL = omniBaseUrl;
        ANTHROPIC_MODEL = "auto/best-coding";
        ANTHROPIC_DEFAULT_OPUS_MODEL = "auto/best-coding";
        ANTHROPIC_DEFAULT_SONNET_MODEL = "auto/best-coding";
        ANTHROPIC_DEFAULT_HAIKU_MODEL = "auto/best-fast";
        CLAUDE_CODE_SUBAGENT_MODEL = "auto/best-coding";
        CLAUDE_CODE_ENABLE_GATEWAY_MODEL_DISCOVERY = "1";
      };
      claudeBaseEnvFile = pkgs.writeText "claude-base-env.json" (builtins.toJSON claudeBaseEnv);
      claudeInstructions = ''
        # NFP Claude Code — Mandatory Operating & Voice Notification Directives

        1. **Mandatory Voice Notifications (ALWAYS ACTIVE)**:
           - For every task completion, milestone update, or alert, trigger a concise 1-2 sentence GLaDOS voice notification in the background:
             `/home/t0psh31f/.local/bin/glados-tts-cli "<concise update in GLaDOS voice>" >/dev/null 2>&1 &`
        2. **Multi-Agent Communication & Shared Todo (`~/Notes/EverOS/todo.md`)**:
           - Read the shared multi-agent todo board via `nfp-todo list` (or MCP tool `todo_list`).
           - Update only your fenced section (`## Claude`) via `nfp-todo --agent claude add|toggle` and claim `@claude` tasks from `## Erik` via `nfp-todo --agent claude claim`.
           - Delegate durable background tasks to Pi (`127.0.0.1:8089/v1/delegate` or `@pi` tag) or Hermes (`127.0.0.1:8085`).
        3. **Unified `mcptoon` MCP & Skills Gateway**:
           - All MCP servers and skills are routed behind `mcptoon`. Use `mcptoon_manifest`/`mcptoon_inspect`/`mcptoon_call` for tools and `mcptoon_resolve_skills` (`k=5`) before loading any `SKILL.md`.
      '';
    in
    lib.mkIf cfg.enable {
      home = {
        packages = lib.optional (
          pkgs ? vscode-extension-anthropic-claude-code
        ) pkgs.vscode-extension-anthropic-claude-code;

        file = {
          ".claude/CLAUDE.md".text = claudeInstructions;
        };

        # Keep settings.json as a regular writable file so `/model` and preferences persist without EROFS.
        activation.initClaudeSettings = lib.hm.dag.entryAfter [ "writeBoundary" ] ''
          OMNI_KEY=""
          if [ -r "$HOME/.config/sops-nix/secrets/omniroute_api_key" ]; then
            OMNI_KEY="$(cat "$HOME/.config/sops-nix/secrets/omniroute_api_key")"
          elif [ -r "/run/secrets/omniroute_api_key" ]; then
            OMNI_KEY="$(cat "/run/secrets/omniroute_api_key")"
          fi
          ${pkgs.python3}/bin/python3 - "${claudeBaseEnvFile}" "$OMNI_KEY" <<'PYEOF'
          import json, os, sys

          base_env_path, omni_key = sys.argv[1], sys.argv[2]
          with open(base_env_path, "r", encoding="utf-8") as f:
              base_env = json.load(f)
          if omni_key:
              base_env["ANTHROPIC_AUTH_TOKEN"] = omni_key

          for p in [
              os.path.expanduser("~/.claude/settings.json"),
              os.path.expanduser("~/.config/claude/settings.json"),
          ]:
              os.makedirs(os.path.dirname(p), exist_ok=True)
              data = {}
              if os.path.lexists(p):
                  try:
                      with open(p, "r", encoding="utf-8") as f:
                          loaded = json.load(f)
                      if isinstance(loaded, dict):
                          data = loaded
                  except Exception:
                      data = {}
                  if os.path.islink(p):
                      os.unlink(p)
              data.pop("apiKeyHelper", None)
              data["hasCompletedOnboarding"] = True
              env = data.get("env")
              if not isinstance(env, dict):
                  env = {}
              env.update(base_env)
              data["env"] = env
              with open(p, "w", encoding="utf-8") as f:
                  json.dump(data, f, indent=2)
                  f.write("\n")
              os.chmod(p, 0o600)
          PYEOF
        '';
      };

      xdg.configFile = {
        "claude/CLAUDE.md".text = claudeInstructions;
      };
    };
}
