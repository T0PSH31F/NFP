# Tier: 71-harness
# Module: pi-coding-agent.nix
# Purpose: Pi Durable Coding Agent (earendil-works/Pi) terminal AI harness with
#          durable execution, NFP LLM router hierarchy & MCP integration.
#
# Provider endpoints (ExtremeRouter + Jev Tier Router + OmniRoute + Local Ollama):
#   extreme-router: http://luffy.nfp.nix:20128/v1 (or http://127.0.0.1:20128/v1 on luffy)
#   jev:            http://127.0.0.1:20127/v1 (Jev async streaming tier router)
#   omniroute:      http://luffy.nfp.nix:20129/v1 (or http://127.0.0.1:20129/v1 on luffy)
#   ollama:         http://127.0.0.1:11434/v1 (Ollama local inference)
#
# Option Path: layers.layer-71.harness.pi-coding-agent (and programs.pi / programs.pi-durable)
# Enabling Host Tags: ai-agent, development
{
  config,
  lib,
  pkgs,
  inputs ? { },
  osConfig ? config,
  ...
}:

with lib;

let
  cfg = config.layers.layer-71.harness.pi-coding-agent;
  user = osConfig.layers.meta.primaryUser or "t0psh31f";
  sys = pkgs.stdenv.hostPlatform.system;
  piPkg = inputs.pi.packages.${sys}.default or (pkgs.pi or null);
  routerEndpoints = osConfig.layers.layer-78.llm-routers.endpoints;
  extremeRouterEndpoint = routerEndpoints.extremeRouter;
  omniRouteEndpoint = routerEndpoints.omniRoute;
  isOmniPrimary =
    !(osConfig.layers.layer-78.llm-routers.extreme-router.enable or false)
    && (osConfig.services.ai-services.omniroute.enable or false);
in
{
  imports = [
    (lib.mkAliasOptionModule
      [ "programs" "pi-coding-agent" ]
      [ "layers" "layer-71" "harness" "pi-coding-agent" ]
    )
    (lib.mkAliasOptionModule [ "programs" "pi" ] [ "layers" "layer-71" "harness" "pi-coding-agent" ])
    (lib.mkAliasOptionModule
      [ "programs" "pi-durable" ]
      [ "layers" "layer-71" "harness" "pi-coding-agent" ]
    )
    (lib.mkAliasOptionModule
      [ "layers" "layer-70" "agent" "pi-coding-agent" ]
      [ "layers" "layer-71" "harness" "pi-coding-agent" ]
    )
    (lib.mkAliasOptionModule
      [ "layers" "layer-71" "harness" "pi" ]
      [ "layers" "layer-71" "harness" "pi-coding-agent" ]
    )
    (lib.mkAliasOptionModule
      [ "layers" "layer-71" "harness" "pi-durable" ]
      [ "layers" "layer-71" "harness" "pi-coding-agent" ]
    )
    (lib.mkAliasOptionModule
      [ "layers" "layer-71" "harness" "omp" ]
      [ "layers" "layer-71" "harness" "pi-coding-agent" ]
    )
  ];

  options.layers.layer-71.harness.pi-coding-agent = {
    enable = mkEnableOption "Pi durable coding agent (earendil-works/Pi)";

    package = mkOption {
      type = types.nullOr types.package;
      default = piPkg;
      description = "Package to use for Pi coding agent (durable agent)";
    };

    defaultModel = mkOption {
      type = types.str;
      default = "fleet-architect";
      description = "Default model or router combo for Pi coding agent";
    };

    routerEndpoint = mkOption {
      type = types.str;
      default = routerEndpoints.llmGateway;
      description = "NFP LLM gateway endpoint (Phase 1 inline circuit-breaker middleware :4005/v1)";
    };

    enableMcp = mkOption {
      type = types.bool;
      default = true;
      description = "Enable Model Context Protocol (MCP) integrations with MCP-NixOS, Jev Decision Engine, and Shared Todo";
    };

    autoCommit = mkOption {
      type = types.bool;
      default = true;
      description = "Enable automatic git commit generation after AI code modifications";
    };

    thinkingBudget = mkOption {
      type = types.int;
      default = 2048;
      description = "Token budget allocated for deep reasoning/thinking steps";
    };

    enableDaemon = mkOption {
      type = types.bool;
      default = true;
      description = "Run Pi as a durable 24/7 background worker daemon (pi-durable-daemon.service) with persistent /persist sessions and autonomous shared-todo polling.";
    };

    daemonPort = mkOption {
      type = types.port;
      default = 8089;
      description = "Loopback port for the 24/7 Pi Durable Worker HTTP/A2A daemon.";
    };
  };

  config = mkIf cfg.enable {
    users.users.${user}.linger = lib.mkDefault true;

    systemd.tmpfiles.rules = [
      "d /persist/var/lib/pi-agent 0750 ${user} users -"
      "d /persist/var/lib/pi-agent/sessions 0750 ${user} users -"
    ];

    systemd.services.pi-durable-daemon = mkIf cfg.enableDaemon {
      description = "Pi Durable 24/7 Coding Worker & Shared-Todo Autonomous Daemon";
      after = [ "network-online.target" ];
      wants = [ "network-online.target" ];
      wantedBy = [ "multi-user.target" ];
      path = [
        pkgs.bash
        pkgs.coreutils
        pkgs.curl
        pkgs.gh
        pkgs.git
        pkgs.nix
        pkgs.openssh
        pkgs.ripgrep
        pkgs.python3
        pkgs.piper-tts
        pkgs.pipewire
      ]
      ++ optional (cfg.package != null) cfg.package;
      environment = {
        HOME = "/home/${user}";
        USER = user;
        PI_CODING_AGENT_DIR = "/home/${user}/.pi/agent";
        PI_SESSION_DIR = "/persist/var/lib/pi-agent/sessions";
        PI_STATE_DIR = "/persist/var/lib/pi-agent";
        PI_DAEMON_HOST = "127.0.0.1";
        PI_DAEMON_PORT = toString cfg.daemonPort;
        PI_PROVIDER = "extreme-router";
        PI_DEFAULT_MODEL = cfg.defaultModel;
        PI_FREE_MODEL = cfg.defaultModel;
        OPENAI_BASE_URL = cfg.routerEndpoint;
        NFP_TODO_BIN = "/run/current-system/sw/bin/nfp-todo";
        XDG_RUNTIME_DIR = "/run/user/1000";
      }
      // lib.optionalAttrs (config.layers.layer-75.mcp.mcptoon.enable or false
      ) config.layers.layer-75.mcp.mcptoon.gatewayEnv;
      serviceConfig = {
        Type = "simple";
        User = user;
        Group = "users";
        WorkingDirectory = "/home/${user}";
        ExecStart = pkgs.writeShellScript "pi-durable-daemon-launch" ''
          if [ -z "''${GITHUB_TOKEN:-}" ] && [ -r "/home/${user}/.config/sops-nix/secrets/github_token" ]; then
            GITHUB_TOKEN="$(cat "/home/${user}/.config/sops-nix/secrets/github_token")"
            export GITHUB_TOKEN
            export GITHUB_PERSONAL_ACCESS_TOKEN="$GITHUB_TOKEN"
          fi
          exec ${pkgs.python3}/bin/python3 ${./pi-durable-daemon.py}
        '';
        Restart = "always";
        RestartSec = "5s";
      };
    };

    systemd.services.pi-crypto-cycle =
      mkIf (cfg.enableDaemon && config.networking.hostName == "luffy")
        {
          description = "Recurring 24/7 Pi Zero-Capital Crypto Strategy Cycle";
          after = [ "pi-durable-daemon.service" ];
          wants = [ "pi-durable-daemon.service" ];
          serviceConfig = {
            Type = "oneshot";
            User = user;
            Group = "users";
            WorkingDirectory = "/home/${user}";
            ExecStart =
              let
                triggerScript = pkgs.writeScript "pi-crypto-cycle" ''
                  #!${pkgs.python3}/bin/python3
                  import datetime, hashlib, json, pathlib, re, sys, urllib.request
                  opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
                  # Respect Agent Oversight runtime budget circuit breaker
                  try:
                      with opener.open("http://127.0.0.1:3102/api/guardrails", timeout=3) as gr:
                          if json.loads(gr.read().decode("utf-8", "replace")).get("pause_background_workers"):
                              print("[pi-crypto-cycle] Skipped: Control Plane budget guardrail active.", flush=True)
                              raise SystemExit(0)
                  except SystemExit:
                      raise
                  except Exception:
                      pass

                  pdir = pathlib.Path("/home/${user}/Notes/EverOS/projects/01-crypto-compounding")
                  mission = pdir / "mission.md"
                  if not mission.exists():
                      mission = pathlib.Path("/home/${user}/Notes/EverOS/pi-crypto-mission.md")
                  if not mission.exists():
                      raise SystemExit(0)
                  for sub in ("notes", "updates", "work"):
                      (pdir / sub).mkdir(parents=True, exist_ok=True)
                  # Zero-token short-circuit: skip LLM call if intel.md has not changed since last cycle
                  intel_path = pdir / "intel.md"
                  if intel_path.exists():
                      cur_hash = hashlib.sha256(intel_path.read_bytes()).hexdigest()
                      stamp_file = pdir / ".last_intel_sha256"
                      if stamp_file.exists() and stamp_file.read_text(encoding="utf-8").strip() == cur_hash:
                          print(f"[pi-crypto-cycle] Skipped (0 tokens): intel.md unchanged ({cur_hash[:12]}).", flush=True)
                          raise SystemExit(0)
                      stamp_file.write_text(cur_hash, encoding="utf-8")
                  prompt = (
                      f"STANDING MISSION: Agent 1 — Zero-Capital Crypto & Compounding Strategist (Dedicated Workspace: {pdir}). "
                      f"Run one scheduled cycle of {pdir}/mission.md. Read {pdir}/intel.md and {pdir}/ledger.md. "
                      f"Keep all research notes in {pdir}/notes/ and working drafts in {pdir}/work/. "
                      "Vet ROI/safety cleanly with ZERO capital and NO CAPTCHA/anti-bot bypassing, "
                      "strategize how earned crypto compounds into higher yield tiers, execute any [SAFE-AUTO] non-gated research/prep, "
                      f"append a concise timestamped entry to {pdir}/ledger.md, and append guide-ready "
                      "takeaways to /home/${user}/Projects/Autonomous_Income/Books/crypto-zero-to-stack-guide/research_feed.md. "
                      "If a verified opportunity needs Erik's wallet/KYC/phone/CAPTCHA, print `HUMAN_HANDS_READY: <concise action>`."
                  )
                  now_hhmm = datetime.datetime.now().strftime("%Y-%m-%d %H:%M")
                  stamp = datetime.datetime.now().strftime("%Y-%m-%d_%H%M")
                  sid = f"pi-crypto-{stamp}"
                  for mdl in ("${cfg.defaultModel}", "Free", "Coding"):
                      req = urllib.request.Request(
                          "http://127.0.0.1:${toString cfg.daemonPort}/v1/delegate",
                          data=json.dumps({
                              "task": prompt,
                              "session_id": sid,
                              "cwd": str(pdir),
                              "model": mdl,
                              "timeout": 240,
                              "notify_voice": False,
                          }).encode("utf-8"),
                          headers={"Content-Type": "application/json"},
                          method="POST",
                      )
                      with opener.open(req, timeout=260) as resp:
                          raw = resp.read().decode("utf-8", errors="replace")
                      print(raw, flush=True)
                      try:
                          res = json.loads(raw)
                          output = str(res.get("output") or "").strip()
                          if res.get("status") == "completed" and output:
                              # Write dated update & append progress inside agent's dedicated folder
                              upd_file = pdir / "updates" / f"{stamp}.md"
                              try:
                                  upd_file.write_text(
                                      f"---\ndate: {datetime.datetime.now(datetime.timezone.utc).isoformat()}\nproject: 01-crypto-compounding\nagent: pi\n---\n\n"
                                      f"# Crypto Compounding Cycle ({now_hhmm})\n\n{output or 'Completed.'}\n",
                                      encoding="utf-8",
                                  )
                                  with (pdir / "progress.md").open("a", encoding="utf-8") as pf:
                                      pf.write(f"- `{stamp}` **@pi** — Crypto cycle: {re.sub(r'\\s+', ' ', output)[:200]} (`updates/{stamp}.md`)\n")
                              except Exception:
                                  pass
                              # Record Work Receipt in Agent Oversight (:3102)
                              try:
                                  rec_req = urllib.request.Request(
                                      "http://127.0.0.1:3102/api/projects/receipt-append",
                                      data=json.dumps({
                                          "project_id": "proj-crypto-ops",
                                          "title": f"Zero-Capital Crypto Compounding Cycle ({now_hhmm})",
                                          "by": "pi",
                                          "summary": output[-380:] if output else "Scheduled crypto cycle completed.",
                                          "files_changed": [f"{pdir}/ledger.md", str(upd_file), "crypto-zero-to-stack-guide/research_feed.md"],
                                          "artifacts": [f"pi-session:{sid}"],
                                      }).encode("utf-8"),
                                      headers={"Content-Type": "application/json"},
                                      method="POST",
                                  )
                                  opener.open(rec_req, timeout=4).close()
                              except Exception:
                                  pass
                              m = re.search(r"HUMAN_HANDS_READY:\s*(.+)", output)
                              if m:
                                  try:
                                      esc_req = urllib.request.Request(
                                          "http://127.0.0.1:3102/api/tasks/escalate",
                                          data=json.dumps({
                                              "title": f"[Crypto Human Hands] {m.group(1).strip()[:110]}",
                                              "question": m.group(1).strip(),
                                              "owner": "pi",
                                              "cwd": "/home/${user}/Notes/EverOS",
                                              "risk": "medium",
                                              "speak": True,
                                          }).encode("utf-8"),
                                          headers={"Content-Type": "application/json"},
                                          method="POST",
                                      )
                                      opener.open(esc_req, timeout=4).close()
                                  except Exception:
                                      pass
                              raise SystemExit(0)
                      except SystemExit:
                          raise
                      except Exception:
                          pass
                  sys.exit(1)
                '';
              in
              "${triggerScript}";
          };
        };

    systemd.timers.pi-crypto-cycle = mkIf (cfg.enableDaemon && config.networking.hostName == "luffy") {
      description = "Schedule 24/7 Pi Zero-Capital Crypto Strategy Cycle twice daily";
      wantedBy = [ "timers.target" ];
      timerConfig = {
        OnCalendar = "09,21:30:00";
        RandomizedDelaySec = "2m";
        Persistent = true;
      };
    };

    environment.systemPackages = optional (cfg.package != null) cfg.package ++ [
      (pkgs.writeShellScriptBin "nfp-llm-doctor" (
        builtins.readFile ../../00-cyberia/06-scripts/nfp-llm-doctor.sh
      ))
    ];

    environment.sessionVariables = {
      PI_CODING_AGENT_DIR = "$HOME/.pi/agent";
      OPENAI_BASE_URL = lib.mkDefault cfg.routerEndpoint;
      ANTHROPIC_BASE_URL = lib.mkDefault cfg.routerEndpoint;
      OPENAI_BASE_URL_EXTREME_ROUTER = lib.mkDefault cfg.routerEndpoint;
      OPENAI_BASE_URL_OMNIROUTE = lib.mkDefault omniRouteEndpoint;
      OPENAI_BASE_URL_JEV_PREFLIGHT = lib.mkDefault "http://127.0.0.1:20127/v1";
      OPENAI_BASE_URL_EXTREME_DIRECT = lib.mkDefault routerEndpoints.extremeRouterDirect;
      OTEL_EXPORTER_OTLP_ENDPOINT = lib.mkDefault "http://127.0.0.1:4318";
      LANGFUSE_BASE_URL = lib.mkDefault "http://luffy.nfp.nix:3005";
    };

    home-manager.users.${user} =
      { pkgs, ... }:
      let
        piApiKeyCmd =
          if isOmniPrimary then
            "!cat /home/t0psh31f/.config/sops-nix/secrets/omniroute_api_key 2>/dev/null || cat /run/secrets/omniroute_api_key 2>/dev/null || printf '%s' \"$OMNIROUTE_API_KEY\""
          else
            "!cat /home/t0psh31f/.config/sops-nix/secrets/extremerouter_api_key 2>/dev/null || cat /run/secrets/extremerouter_api_key 2>/dev/null || printf '%s' \"$EXTREMEROUTER_API_KEY\"";
        omniApiKeyCmd = "!cat /home/t0psh31f/.config/sops-nix/secrets/omniroute_api_key 2>/dev/null || cat /run/secrets/omniroute_api_key 2>/dev/null || printf '%s' \"$OMNIROUTE_API_KEY\"";

        # Explicit model IDs pulled from ExtremeRouter /v1/models (combos + top providers)
        explicitRouterModels = [
          {
            id = "fleet-uncensored";
            name = "Fleet Uncensored Combo (Chutes -> OR :free -> NIM -> Local)";
            input = [ "text" ];
          }
          {
            id = "fleet-architect";
            name = "Fleet Architect Combo (Google AI Pro -> OR :free -> Mistral)";
            input = [
              "text"
              "image"
            ];
          }
          {
            id = "fleet-fast-workers";
            name = "Fleet Fast Workers Combo (Groq -> Cerebras -> GH Models -> CF -> Local)";
            input = [ "text" ];
          }
          {
            id = "magnitude-qwen4-35b";
            name = "Huihui Qwen4 35B-A3B Abliterated (Magnitude luffy via ER)";
            input = [
              "text"
              "image"
            ];
            contextWindow = 1048576;
            maxTokens = 32768;
            cost = {
              input = 0;
              output = 0;
              cacheRead = 0;
              cacheWrite = 0;
            };
          }
          {
            id = "magnitude-lfm25-8b";
            name = "LFM2.5 8B-A1B Hermes Agentic Coder Abliterated v3 (Magnitude sanji via ER)";
            input = [ "text" ];
            contextWindow = 128000;
            maxTokens = 32000;
            cost = {
              input = 0;
              output = 0;
              cacheRead = 0;
              cacheWrite = 0;
            };
          }
          {
            id = "magnitude-qwen35-2b";
            name = "Qwen3.5 2B-A1.3B MoE Abliterated (Magnitude sanji via ER)";
            input = [ "text" ];
            contextWindow = 262144;
            maxTokens = 32768;
            cost = {
              input = 0;
              output = 0;
              cacheRead = 0;
              cacheWrite = 0;
            };
          }
          {
            id = "fleet-local-moe";
            name = "Fleet Local Uncensored MoE Cascade (sanji 8B -> luffy 35B -> sanji 2B)";
            input = [ "text" ];
            contextWindow = 128000;
            maxTokens = 32000;
            cost = {
              input = 0;
              output = 0;
              cacheRead = 0;
              cacheWrite = 0;
            };
          }
          {
            id = "openrouter/auto";
            name = "OpenRouter Auto (via ExtremeRouter)";
            input = [
              "text"
              "image"
            ];
          }
          {
            id = "Coding";
            name = "ExtremeRouter Coding Combo (Cascade)";
            input = [
              "text"
              "image"
            ];
          }
          {
            id = "DailyDrive";
            name = "ExtremeRouter DailyDrive Combo (Round-Robin)";
            input = [ "text" ];
          }
          {
            id = "Penny-Pincher";
            name = "ExtremeRouter Penny-Pincher Combo (Voice/Fast)";
            input = [ "text" ];
          }
          {
            id = "Free";
            name = "ExtremeRouter Free Combo (Zero-Cost Swarm)";
            input = [ "text" ];
          }
          {
            id = "Research";
            name = "ExtremeRouter Research Combo (Smart-Routing)";
            input = [ "text" ];
          }
          {
            id = "Judge";
            name = "ExtremeRouter Judge Combo (Frontier Fusion)";
            input = [ "text" ];
          }
          {
            id = "deepseek-swarm";
            name = "ExtremeRouter DeepSeek Swarm Combo";
            input = [ "text" ];
          }
          {
            id = "ag/claude-sonnet-4-6";
            name = "Claude Sonnet 4.6 (Antigravity via ER)";
            input = [
              "text"
              "image"
            ];
          }
          {
            id = "ag/claude-opus-4-6-thinking";
            name = "Claude Opus 4.6 Thinking (Antigravity via ER)";
            input = [
              "text"
              "image"
            ];
          }
          {
            id = "ag/gemini-3.6-flash-high";
            name = "Gemini 3.6 Flash High (Antigravity via ER)";
            input = [
              "text"
              "image"
            ];
          }
          {
            id = "ag/gemini-3-flash";
            name = "Gemini 3 Flash (Antigravity via ER)";
            input = [
              "text"
              "image"
            ];
          }
          {
            id = "ag/gemini-pro-agent";
            name = "Gemini Pro Agent (Antigravity via ER)";
            input = [
              "text"
              "image"
            ];
          }
          {
            id = "kr/claude-sonnet-4.5";
            name = "Claude Sonnet 4.5 (Kiro via ER)";
            input = [
              "text"
              "image"
            ];
          }
          {
            id = "kr/claude-haiku-4.5";
            name = "Claude Haiku 4.5 (Kiro via ER)";
            input = [
              "text"
              "image"
            ];
          }
          {
            id = "kr/deepseek-3.2";
            name = "DeepSeek 3.2 (Kiro via ER)";
            input = [ "text" ];
          }
          {
            id = "ocg/mimo-v2.5-pro";
            name = "MiMo V2.5 Pro (OpenCode Go via ER)";
            input = [ "text" ];
          }
          {
            id = "xmtp/mimo-v2.5-pro";
            name = "MiMo V2.5 Pro (Xiaomi Token Plan via ER)";
            input = [ "text" ];
          }
          {
            id = "nvidia/deepseek-ai/deepseek-v4-pro";
            name = "DeepSeek V4 Pro (NVIDIA NIM via ER)";
            input = [ "text" ];
          }
          {
            id = "nvidia/deepseek-ai/deepseek-v4-flash";
            name = "DeepSeek V4 Flash (NVIDIA NIM via ER)";
            input = [ "text" ];
          }
          {
            id = "nvidia/z-ai/glm-5.2";
            name = "GLM 5.2 (NVIDIA NIM via ER)";
            input = [ "text" ];
          }
          {
            id = "nvidia/moonshotai/kimi-k2.6";
            name = "Kimi K2.6 (NVIDIA NIM via ER)";
            input = [ "text" ];
          }
          {
            id = "cx/gpt-5.3-codex";
            name = "GPT-5.3 Codex (Codex via ER)";
            input = [ "text" ];
          }
          {
            id = "groq/llama-3.3-70b-versatile";
            name = "Llama 3.3 70B Versatile (Groq via ER)";
            input = [ "text" ];
          }
          {
            id = "cerebras/llama-3.3-70b";
            name = "Llama 3.3 70B (Cerebras via ER)";
            input = [ "text" ];
          }
          {
            id = "ollama/qwen3.5";
            name = "Qwen 3.5 (Ollama via ER)";
            input = [ "text" ];
          }
        ];

        piSettings = {
          defaultProvider = "extreme-router";
          inherit (cfg) defaultModel;
          inherit (cfg) autoCommit;
          inherit (cfg) thinkingBudget;
        };
        piSettingsBaseFile = pkgs.writeText "pi-settings-base.json" (builtins.toJSON piSettings);

        piModels = {
          "$schema" = "https://pi.dev/schemas/models.schema.json";
          providers = {
            extreme-router = {
              baseUrl = cfg.routerEndpoint;
              api = "openai-completions";
              apiKey = piApiKeyCmd;
              models = map (
                m:
                m
                // {
                  compat = {
                    supportsStore = false;
                    supportsDeveloperRole = false;
                  };
                }
              ) explicitRouterModels;
            };
            omniroute = {
              baseUrl = omniRouteEndpoint;
              api = "openai-completions";
              apiKey = omniApiKeyCmd;
              models = [
                {
                  id = "Failover";
                  name = "OmniRoute Failover Combo (Free Multi-Provider)";
                  input = [ "text" ];
                }
                {
                  id = "auto/best-coding";
                  name = "OmniRoute Auto Best Coding";
                  input = [ "text" ];
                }
                {
                  id = "auto/coding";
                  name = "OmniRoute Auto Coding";
                  input = [ "text" ];
                }
                {
                  id = "auto/coding:free";
                  name = "OmniRoute Auto Coding Free";
                  input = [ "text" ];
                }
                {
                  id = "auto/best-free";
                  name = "OmniRoute Auto Best Free";
                  input = [ "text" ];
                }
                {
                  id = "auto/best-fast";
                  name = "OmniRoute Auto Best Fast";
                  input = [ "text" ];
                }
                {
                  id = "magnitude-qwen4-35b";
                  name = "Huihui Qwen4 35B-A3B Abliterated (Magnitude luffy via OmniRoute)";
                  input = [
                    "text"
                    "image"
                  ];
                }
                {
                  id = "magnitude-lfm25-8b";
                  name = "LFM2.5 8B-A1B Hermes Agentic Coder Abliterated v3 (Magnitude sanji via OmniRoute)";
                  input = [ "text" ];
                }
                {
                  id = "magnitude-qwen35-2b";
                  name = "Qwen3.5 2B-A1.3B MoE Abliterated (Magnitude sanji via OmniRoute)";
                  input = [ "text" ];
                }
                {
                  id = "fleet-local-moe";
                  name = "Fleet Local Uncensored MoE Cascade (via OmniRoute)";
                  input = [ "text" ];
                }
              ];
            };
            jev = {
              baseUrl = "http://127.0.0.1:20127/v1";
              api = "openai-completions";
              apiKey = piApiKeyCmd;
              models = [
                {
                  id = "voice-fast";
                  name = "Jev Tier: Voice Fast (Penny-Pincher)";
                  input = [ "text" ];
                }
                {
                  id = "free-first";
                  name = "Jev Tier: Free First (Free Swarm)";
                  input = [ "text" ];
                }
                {
                  id = "cascade-balanced";
                  name = "Jev Tier: Cascade Balanced (Coding)";
                  input = [
                    "text"
                    "image"
                  ];
                }
                {
                  id = "frontier";
                  name = "Jev Tier: Frontier (Judge / Research)";
                  input = [
                    "text"
                    "image"
                  ];
                }
              ]
              ++ explicitRouterModels;
            };
            ollama = {
              baseUrl = "http://127.0.0.1:11434/v1";
              api = "openai-completions";
              apiKey = "ollama";
              models = [
                {
                  id = "qwen3:4b";
                  name = "Qwen 3 4B (Local)";
                  input = [ "text" ];
                }
                {
                  id = "qwen2.5-coder:7b";
                  name = "Qwen 2.5 Coder 7B (Local)";
                  input = [ "text" ];
                }
              ];
            };
            magnitude-luffy = {
              baseUrl = routerEndpoints.magnitudeLuffy;
              api = "openai-completions";
              apiKey = "magnitude";
              models = [
                {
                  id = "hf:huihui-ai/Huihui-Qwen4-35B-A3B-abliterated-GGUF/unsloth/UD-Q4_K_M/Qwen4-35B-A3B-UD-Q4_K_M-00001-of-00002.gguf";
                  name = "Huihui Qwen4 35B-A3B Abliterated (luffy Magnitude Direct)";
                  input = [
                    "text"
                    "image"
                  ];
                  contextWindow = 1048576;
                  maxTokens = 32768;
                  cost = {
                    input = 0;
                    output = 0;
                    cacheRead = 0;
                    cacheWrite = 0;
                  };
                  compat = {
                    supportsStore = false;
                    supportsDeveloperRole = false;
                  };
                }
              ];
            };
            magnitude-sanji = {
              baseUrl = routerEndpoints.magnitudeSanji;
              api = "openai-completions";
              apiKey = "magnitude";
              models = [
                {
                  id = "hf:mradermacher/LFM2.5-8B-A1B-Hermes-Agentic-Coder-Abliterated-v3-i1-GGUF/LFM2.5-8B-A1B-Hermes-Agentic-Coder-Abliterated-v3.i1-Q4_K_M.gguf";
                  name = "LFM2.5 8B-A1B Hermes Agentic Coder Abliterated v3 (sanji Magnitude Direct)";
                  input = [ "text" ];
                  contextWindow = 128000;
                  maxTokens = 32000;
                  cost = {
                    input = 0;
                    output = 0;
                    cacheRead = 0;
                    cacheWrite = 0;
                  };
                  compat = {
                    supportsStore = false;
                    supportsDeveloperRole = false;
                  };
                }
                {
                  id = "hf:mradermacher/Qwen3.5-2B-MoE-A1.3B-abliterated-i1-GGUF/Qwen3.5-2B-MoE-A1.3B-abliterated.i1-Q6_K.gguf";
                  name = "Qwen3.5 2B-A1.3B MoE Abliterated (sanji Magnitude Direct)";
                  input = [ "text" ];
                  contextWindow = 262144;
                  maxTokens = 32768;
                  cost = {
                    input = 0;
                    output = 0;
                    cacheRead = 0;
                    cacheWrite = 0;
                  };
                  compat = {
                    supportsStore = false;
                    supportsDeveloperRole = false;
                  };
                }
              ];
            };
          };
        };

        piModelsBaseFile = pkgs.writeText "pi-models-base.json" (builtins.toJSON piModels);

        piMcp = {
          mcpServers = optionalAttrs cfg.enableMcp (
            if osConfig.layers.layer-75.mcp.enable or false then
              osConfig.layers.layer-75.mcp.clientConfigs
            else
              {
                mcp-nixos = {
                  command = "${lib.getExe pkgs.mcp-nixos}";
                  args = [ ];
                  description = "NixOS package and option query";
                };
                jev-decision = {
                  command = "${pkgs.python3}/bin/python3";
                  args = [ "${../75-mcp/jev-mcp.py}" ];
                  description = "Jev System-1 Decision Engine, Telemetry & Triage Oversight";
                };
                nfp-todo = {
                  command = "${pkgs.python3}/bin/python3";
                  args = [
                    "${../75-mcp/nfp-todo-mcp.py}"
                    "--mcp"
                    "--agent"
                    "pi"
                  ];
                  description = "Shared Multi-Agent Todo List (Pi fenced section + @pi claim)";
                };
                skill-author = {
                  command = "${pkgs.python3}/bin/python3";
                  args = [
                    "${../79-skills/skill_generator.py}"
                    "--mcp"
                  ];
                  description = "Dynamic on-the-fly modular skill authoring and catalog generation";
                };
              }
          );
        };

        piGlobalInstructions = ''
          # NFP Pi Durable Agent — Mandatory Operating & Voice Notification Directives

          1. **Mandatory Voice Notifications (ALWAYS ACTIVE)**:
             - For every task completion, milestone update, error alert, or advisory, you MUST trigger a concise 1-2 sentence GLaDOS voice notification in the background:
               `/home/t0psh31f/.local/bin/glados-tts-cli "<concise update in GLaDOS voice>" >/dev/null 2>&1 &`
          2. **Multi-Agent Communication & Shared Todo (`~/Notes/EverOS/todo.md`)**:
             - Read shared tasks across all agents using `nfp-todo list` (or MCP tool `todo_list`).
             - Only add or toggle tasks inside your own fenced section (`## Pi`) via `nfp-todo --agent pi add "<task>"` or `todo_add` / `todo_complete`.
             - Claim tasks delegated to `@pi` in `## Erik` via `nfp-todo --agent pi claim "<match>"` (`todo_claim`).
             - Hand off tasks to other agents by tagging `@hermes`, `@opencode`, `@claude`, or `@gemini`.
          3. **ExtremeRouter & Jev Tier Routing**:
             - Default provider is `extreme-router` (`${cfg.routerEndpoint}`) with OmniRoute (`${omniRouteEndpoint}`) and Jev decision router (`http://127.0.0.1:20127/v1`).
          4. **Unified `mcptoon` MCP & Skills Gateway**:
             - All MCP servers and skills are routed behind `mcptoon`. Use `mcptoon_manifest`/`mcptoon_inspect`/`mcptoon_call` for tools and `mcptoon_resolve_skills` (`k=5`) before loading any `SKILL.md`.
          5. **Available Memory, RAG, Browser & Fleet Tools**:
             - **RAG / PKB**: `brain-service` via `mcptoon` (`http://127.0.0.1:8010`).
             - **Conversational Memory**: `honcho` via `mcptoon` (`http://127.0.0.1:8000`).
             - **Camoufox Browser (REST)**: `http://127.0.0.1:9377` (`GET /health`, `POST /tabs`, `POST /tabs/<id>/navigate`) via `curl` (bypass proxy with `--noproxy '*'`). Do NOT claim you cannot browse before checking Camoufox, `mcp-searxng`, or `firecrawl-mcp`.
             - **GitHub / SSH / Nix**: `gh` (`GITHUB_TOKEN` preloaded as `T0PSH31F`), `github` MCP via `mcptoon`, passwordless `ssh` (`root@100.64.0.6` for `sanji`), and `nix` are available directly in `bash`.
        '';
      in
      {
        config = {
          # Pi Global Agent files (~/.pi/agent and ~/.config/pi/agent)
          home.file = {
            ".pi/agent/AGENTS.md".text = piGlobalInstructions;
            ".pi/agent/mcp.json".text = builtins.toJSON piMcp;
          };

          xdg.configFile = {
            "pi/agent/AGENTS.md".text = piGlobalInstructions;
            "pi/agent/mcp.json".text = builtins.toJSON piMcp;
          };

          # Keep settings.json writable (avoids Pi leaving settings.json.tmp.* on EROFS)
          home.activation.initPiSettings = lib.hm.dag.entryAfter [ "writeBoundary" ] ''
            ${pkgs.python3}/bin/python3 - "${piSettingsBaseFile}" <<'PYEOF'
            import glob, json, os, sys

            with open(sys.argv[1], "r", encoding="utf-8") as f:
                defaults = json.load(f)

            for target_dir in [
                os.path.expanduser("~/.pi/agent"),
                os.path.expanduser("~/.config/pi/agent"),
            ]:
                os.makedirs(target_dir, exist_ok=True)
                for tmp_path in glob.glob(os.path.join(target_dir, "settings.json.tmp.*")):
                    try:
                        os.unlink(tmp_path)
                    except OSError:
                        pass
                p = os.path.join(target_dir, "settings.json")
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
                for k, v in defaults.items():
                    if k not in data:
                        data[k] = v
                if data.get("defaultProvider") == "extreme-router" and data.get("defaultModel") == "DailyDrive":
                    data["defaultModel"] = defaults["defaultModel"]
                with open(p, "w", encoding="utf-8") as f:
                    json.dump(data, f, indent=2)
                    f.write("\n")
                os.chmod(p, 0o644)
            PYEOF
          '';

          # Generate ~/.pi/agent/models.json and ~/.config/pi/agent/models.json at activation time,
          # pulling explicit model IDs from ExtremeRouter /v1/models when reachable and merging with baseline.
          home.activation.syncPiModelsFromExtremeRouter = {
            after = [ "writeBoundary" ];
            before = [ ];
            data = ''
              for target_dir in "$HOME/.pi/agent" "$HOME/.config/pi/agent"; do
                mkdir -p "$target_dir"
                rm -f "$target_dir/models.json"
                cp "${piModelsBaseFile}" "$target_dir/models.json"
                chmod 0644 "$target_dir/models.json"
              done
              ER_KEY=""
              if [ -r "$HOME/.config/sops-nix/secrets/extremerouter_api_key" ]; then
                ER_KEY="$(cat "$HOME/.config/sops-nix/secrets/extremerouter_api_key")"
              elif [ -r "/run/secrets/extremerouter_api_key" ]; then
                ER_KEY="$(cat "/run/secrets/extremerouter_api_key")"
              fi
              if [ -n "$ER_KEY" ]; then
                ${pkgs.python3}/bin/python3 - "$ER_KEY" "${cfg.routerEndpoint}" <<'PYEOF' || true
              import json, os, sys, urllib.request
              key, base_url = sys.argv[1], sys.argv[2].rstrip("/")
              req = urllib.request.Request(
                  f"{base_url}/models",
                  headers={"Authorization": f"Bearer {key}"},
              )
              with urllib.request.urlopen(req, timeout=4) as resp:
                  payload = json.loads(resp.read().decode())
              live_ids = [m["id"] for m in payload.get("data", []) if isinstance(m, dict) and m.get("id")]
              if live_ids:
                  for p in [os.path.expanduser("~/.pi/agent/models.json"), os.path.expanduser("~/.config/pi/agent/models.json")]:
                      with open(p, "r") as f:
                          doc = json.load(f)
                      existing = {m["id"]: m for m in doc["providers"]["extreme-router"]["models"]}
                      for mid in live_ids:
                          if mid not in existing:
                              existing[mid] = {"id": mid, "name": mid, "input": ["text"]}
                      doc["providers"]["extreme-router"]["models"] = list(existing.values())
                      with open(p, "w") as f:
                          json.dump(doc, f, indent=2)
              PYEOF
              fi
            '';
          };
        };
      };
  };
}
