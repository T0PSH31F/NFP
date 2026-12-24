# Tier: 71-harness
# Module: codex.nix
# Purpose: OpenAI Codex CLI terminal harness tool.
# Provider endpoints (ExtremeRouter primary + Jev):
#   extreme-router: http://luffy.nfp.nix:20128/v1 (or http://127.0.0.1:20128/v1 on luffy, /v1/responses profile)
#   jev:            http://127.0.0.1:20127/v1 (Jev tier router)
#   omniroute:      http://luffy.nfp.nix:20129/v1 (or http://127.0.0.1:20129/v1 on luffy)
# Option Path: layers.layer-70.agent.codex
# Enabling Host Tags: ai-agent, development
# RAM Footprint: light (<300MB)
{
  config,
  lib,
  pkgs,
  ...
}:
{
  imports = [
    (lib.mkAliasOptionModule
      [ "layers" "layer-70" "agent" "codex" ]
      [ "layers" "layer-71" "harness" "codex" ]
    )
  ];

  options.layers.layer-71.harness.codex = {
    enable = lib.mkEnableOption "OpenAI Codex coding agent";
  };

  nixos =
    let
      cfg = config.layers.layer-71.harness.codex;
      routerEndpoints = config.layers.layer-78.llm-routers.endpoints;
    in
    lib.mkIf cfg.enable {
      environment.systemPackages = lib.optional (pkgs ? codex) pkgs.codex;
      environment.sessionVariables = {
        OPENAI_BASE_URL = lib.mkDefault routerEndpoints.extremeRouter;
        OPENAI_BASE_URL_EXTREME_DIRECT = lib.mkDefault routerEndpoints.extremeRouterDirect;
      };
    };

  home =
    { osConfig, ... }:
    let
      cfg = osConfig.layers.layer-71.harness.codex;
      routerEndpoints = osConfig.layers.layer-78.llm-routers.endpoints;
      mcptoonEnabled =
        (osConfig.layers.layer-75.mcp.enable or false)
        && (osConfig.layers.layer-75.mcp.mcptoon.enable or false);
      codexManagedMeta = pkgs.writeText "codex-managed.json" (
        builtins.toJSON (
          {
            default_provider = "omniroute";
            default_model = "auto/best-coding";
            profiles = {
              responses = {
                model_provider = "omniroute";
                model = "auto/best-coding";
              };
              extreme = {
                model_provider = "extreme-router";
                model = "openrouter/auto";
              };
              magnitude-qwen4-35b = {
                model_provider = "extreme-router";
                model = "magnitude-qwen4-35b";
              };
              magnitude-lfm25-8b = {
                model_provider = "extreme-router";
                model = "magnitude-lfm25-8b";
              };
              magnitude-qwen35-2b = {
                model_provider = "extreme-router";
                model = "magnitude-qwen35-2b";
              };
              local-moe = {
                model_provider = "extreme-router";
                model = "fleet-local-moe";
              };
            };
            model_providers = {
              omniroute = {
                name = "OmniRoute";
                base_url = routerEndpoints.omniRoute;
                env_key = "OMNIROUTE_API_KEY";
                wire_api = "responses";
              };
              extreme-router = {
                name = "ExtremeRouter";
                base_url = routerEndpoints.extremeRouter;
                env_key = "EXTREMEROUTER_API_KEY";
                wire_api = "responses";
              };
              jev = {
                name = "Jev Tier Router";
                base_url = "http://127.0.0.1:20127/v1";
                env_key = "EXTREMEROUTER_API_KEY";
                wire_api = "responses";
              };
              extreme-direct = {
                name = "ExtremeRouter Direct";
                base_url = routerEndpoints.extremeRouterDirect;
                env_key = "EXTREMEROUTER_API_KEY";
                wire_api = "responses";
              };
              magnitude-luffy = {
                name = "Magnitude (luffy — Qwen4 35B-A3B)";
                base_url = routerEndpoints.magnitudeLuffy;
                env_key = "EXTREMEROUTER_API_KEY";
                wire_api = "chat";
              };
              magnitude-sanji = {
                name = "Magnitude (sanji — LFM2.5 8B / Qwen3.5 2B)";
                base_url = routerEndpoints.magnitudeSanji;
                env_key = "EXTREMEROUTER_API_KEY";
                wire_api = "chat";
              };
            };
          }
          // lib.optionalAttrs mcptoonEnabled {
            mcp_servers.mcptoon = {
              command = lib.getExe osConfig.layers.layer-75.mcp.mcptoon.package;
              args = [
                "serve"
              ];
              env = {
                MCPTOON_CONFIG_FILE = osConfig.layers.layer-75.mcp.mcptoon.configPath;
                MCPTOON_SKILLS_ROOTS = osConfig.layers.layer-75.mcp.mcptoon.gatewayEnv.MCPTOON_SKILLS_ROOTS;
                MCPTOON_SKILLS_VIEWS = osConfig.layers.layer-75.mcp.mcptoon.gatewayEnv.MCPTOON_SKILLS_VIEWS;
              };
            };
          }
        )
      );
      codexInstructions = ''
        # NFP Codex — Mandatory Operating & Voice Notification Directives

        1. **Mandatory Voice Notifications (ALWAYS ACTIVE)**:
           - Always vocalize task completions, milestone updates, and alerts using GLaDOS voice in the background:
             `/home/t0psh31f/.local/bin/glados-tts-cli "<concise update in GLaDOS voice>" >/dev/null 2>&1 &`
        2. **Multi-Agent Communication (`~/Notes/EverOS/todo.md`)**:
           - Coordinate with other agents via `nfp-todo` (`~/Notes/EverOS/todo.md`) and the 24/7 Pi Durable Worker (`http://127.0.0.1:8089/v1/delegate`).
        3. **Unified `mcptoon` MCP & Skills Gateway**:
           - All MCP tools and NFP skills are behind `mcptoon`. Use `mcptoon_manifest`/`mcptoon_inspect`/`mcptoon_call` for tools and `mcptoon_resolve_skills` (`k=5`) for skills.
      '';
    in
    lib.mkIf cfg.enable {
      xdg.configFile."codex/AGENTS.md".text = codexInstructions;
      home.file.".codex/AGENTS.md".text = codexInstructions;

      # Keep config.toml as a regular writable file so Codex can persist trust and preferences.
      home.activation.initCodexConfig = lib.hm.dag.entryAfter [ "writeBoundary" ] ''
        ${pkgs.python3}/bin/python3 - "${codexManagedMeta}" <<'PYEOF'
        import json, os, sys, tomllib

        with open(sys.argv[1], "r", encoding="utf-8") as f:
            managed = json.load(f)

        def toml_val(v):
            if isinstance(v, bool):
                return "true" if v else "false"
            if isinstance(v, (int, float)):
                return str(v)
            if isinstance(v, str):
                return json.dumps(v)
            if isinstance(v, list):
                return "[" + ", ".join(toml_val(x) for x in v) + "]"
            raise TypeError(f"Unsupported TOML scalar: {type(v)}")

        def dump_toml(doc):
            lines = []
            for k, v in doc.items():
                if not isinstance(v, dict):
                    lines.append(f"{k} = {toml_val(v)}")
            def write_section(prefix, tbl):
                scalars = {k: v for k, v in tbl.items() if not isinstance(v, dict)}
                nested = {k: v for k, v in tbl.items() if isinstance(v, dict)}
                if scalars or not nested:
                    if lines:
                        lines.append("")
                    lines.append(f"[{prefix}]")
                    for k, v in scalars.items():
                        lines.append(f"{k} = {toml_val(v)}")
                for k, v in nested.items():
                    key = k if k.replace("-", "").replace("_", "").isalnum() else json.dumps(k)
                    write_section(f"{prefix}.{key}", v)
            for k, v in doc.items():
                if isinstance(v, dict):
                    key = k if k.replace("-", "").replace("_", "").isalnum() else json.dumps(k)
                    write_section(key, v)
            return "\n".join(lines) + "\n"

        for p in [
            os.path.expanduser("~/.config/codex/config.toml"),
            os.path.expanduser("~/.codex/config.toml"),
        ]:
            os.makedirs(os.path.dirname(p), exist_ok=True)
            data = {}
            if os.path.lexists(p):
                try:
                    with open(p, "rb") as f:
                        data = tomllib.load(f)
                except Exception:
                    data = {}
                if os.path.islink(p):
                    os.unlink(p)
            if not data.get("model") or data.get("model") == "cascade/agent":
                data["model"] = managed["default_model"]
                data["model_provider"] = managed["default_provider"]
            elif not data.get("model_provider"):
                data["model_provider"] = managed["default_provider"]

            data.pop("profiles", None)

            mps = data.setdefault("model_providers", {})
            for mk, mv in managed["model_providers"].items():
                mps[mk] = mv

            if "mcp_servers" in managed:
                mcps = data.setdefault("mcp_servers", {})
                for sk, sv in managed["mcp_servers"].items():
                    mcps[sk] = sv

            with open(p, "w", encoding="utf-8") as f:
                f.write(dump_toml(data))
            os.chmod(p, 0o600)

            cfg_dir = os.path.dirname(p)
            for pk, pv in managed["profiles"].items():
                pp = os.path.join(cfg_dir, f"{pk}.config.toml")
                with open(pp, "w", encoding="utf-8") as f:
                    f.write(dump_toml(pv))
                os.chmod(pp, 0o600)
        PYEOF
      '';
    };
}
