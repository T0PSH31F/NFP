# Tier: 71-harness
# Module: opencode.nix
# Purpose: OpenCode terminal agent harness with custom skills, agents, and configs.
# Option Path: layers.layer-70.agent.opencode
# Enabling Host Tags: ai-agent, development, workstation
# RAM Footprint: medium (300MB-1GB)
{
  lib,
  pkgs,
  ...
}:
{
  imports = [
    (lib.mkAliasOptionModule
      [ "layers" "layer-70" "agent" "opencode" ]
      [ "layers" "layer-71" "harness" "opencode" ]
    )
  ];

  options.layers.layer-71.harness.opencode = {
    enable = lib.mkEnableOption "OpenCode AI coding agent";
    desktop = lib.mkEnableOption "OpenCode desktop application";

    agents = lib.mkOption {
      type = lib.types.attrsOf lib.types.anything;
      default = { };
      description = "Custom agents for opencode";
    };
  };

  home =
    { config, osConfig, ... }:
    let
      pluginLabel = "oh-my-opencode-slim";
      routerEndpoints = osConfig.layers.layer-78.llm-routers.endpoints;
      extremeRouterUrl = routerEndpoints.extremeRouter;
      omniRouteUrl = routerEndpoints.omniRoute;
      isOmniPrimary =
        !(osConfig.layers.layer-78.llm-routers.extreme-router.enable or false)
        && (osConfig.services.ai-services.omniroute.enable or false);
      localGatewayKeyEnv = if isOmniPrimary then "OMNIROUTE_API_KEY" else "EXTREMEROUTER_API_KEY";
    in
    {
      config = lib.mkIf osConfig.layers.layer-71.harness.opencode.enable {
        home = {
          sessionVariables = {
            OPENAI_BASE_URL = lib.mkDefault routerEndpoints.llmGateway;
            ANTHROPIC_BASE_URL = lib.mkDefault routerEndpoints.llmGateway;
          };

          activation.initOpenCodeSkills = lib.hm.dag.entryAfter [ "writeBoundary" ] ''
            SKILLS_DIR="/persist/home/t0psh31f/.config/opencode/skills"
            if [ ! -d "$SKILLS_DIR" ]; then
              $DRY_RUN_CMD mkdir -p "$SKILLS_DIR"
              $DRY_RUN_CMD cp -r ${./opencode/skills}/* "$SKILLS_DIR"/ 2>/dev/null || true
              $DRY_RUN_CMD chmod -R u+w "$SKILLS_DIR"
            fi
          '';

          packages = lib.optional osConfig.layers.layer-71.harness.opencode.desktop pkgs.opencode-desktop ++ [
            pkgs.libcanberra-gtk3 # canberra-gtk-play for warcraft-notifications fallback
            pkgs.alsa-utils # aplay for warcraft-notifications wav playback
            pkgs.pulseaudio # paplay (silent playback, preferred by warcraft-notifications)

            # oh-my-opencode-slim CLI + companion binary
            (pkgs.writeShellScriptBin "omos" ''
              exec ${pkgs.nodejs}/bin/npx oh-my-opencode-slim "$@"
            '')
            (pkgs.writeShellScriptBin "oh-my-opencode-slim" ''
              exec ${pkgs.nodejs}/bin/npx oh-my-opencode-slim "$@"
            '')
          ];
        };

        programs.opencode = {
          enable = true;
          enableMcpIntegration = true;
          web.enable = true;

          agents = ./opencode/agents;
          tools = ./opencode/tools;
          skills = {
            outPath = "/persist/home/t0psh31f/.config/opencode/skills";
          };
          commands = ./opencode/commands;
          context = ./opencode/rules.md;

          cli = {
            theme.name = lib.mkForce "noctalia";
            keybinds."command.palette.show" = "ctrl+shift+p";
          };
        };

        programs.opencode.settings = {
          model = "extreme-router/fleet-architect";
          mcp =
            if
              (osConfig.layers.layer-75.mcp.enable or false)
              && (osConfig.layers.layer-75.mcp.mcptoon.enable or false)
            then
              {
                mcptoon = {
                  type = "local";
                  command = [
                    "${lib.getExe osConfig.layers.layer-75.mcp.mcptoon.package}"
                    "serve"
                  ];
                  enabled = true;
                  environment = osConfig.layers.layer-75.mcp.mcptoon.gatewayEnv;
                };
                # Lumify — hosted remote sports-intelligence MCP (schedules, multi-book
                # odds, splits, player props, predictive bet intelligence).
                # Key comes from LUMIFY_API_KEY session var (sops: lumify_api_key).
                lumify = {
                  type = "remote";
                  url = "https://lumify.ai/mcp";
                  headers = {
                    Authorization = "Bearer {env:LUMIFY_API_KEY}";
                  };
                  enabled = true;
                };
              }
            else
              {
                codegraph = {
                  command = [
                    "codegraph"
                    "serve"
                    "--mcp"
                  ];
                  enabled = true;
                  type = "local";
                };
                himalaya = {
                  command = [
                    "node"
                    "/home/t0psh31f/Projects/AI/Hermes-Agent/himalaya-mcp/dist/index.js"
                  ];
                  enabled = true;
                  type = "local";
                  env = {
                    HIMALAYA_ACCOUNT = "wrighterik77";
                    HIMALAYA_FOLDER = "INBOX";
                    HIMALAYA_BINARY = "${pkgs.himalaya}/bin/himalaya";
                  };
                };
                headroom = {
                  command = [
                    "headroom"
                    "mcp"
                    "serve"
                  ];
                  enabled = true;
                  type = "local";
                };
                nfp-todo = {
                  command = [
                    "${pkgs.python3}/bin/python3"
                    "${../75-mcp/nfp-todo-mcp.py}"
                    "--mcp"
                    "--agent"
                    "opencode"
                  ];
                  enabled = true;
                  type = "local";
                  env = {
                    NFP_AGENT_ID = "opencode";
                  };
                };
                # Lumify — hosted remote sports-intelligence MCP.
                # Key comes from LUMIFY_API_KEY session var (sops: lumify_api_key).
                lumify = {
                  type = "remote";
                  url = "https://lumify.ai/mcp";
                  headers = {
                    Authorization = "Bearer {env:LUMIFY_API_KEY}";
                  };
                  enabled = true;
                };
              };
          plugin = [
            pluginLabel
            "@pantheon-ai/opencode-warcraft-notifications"
            "opencode-antigravity-auth"
            "octto"
            "file:~/.config/opencode/plugins/context-capture"
          ];

          agent = {
            explore.disable = true;
            general.disable = true;
          };
          lsp = true;

          # Model metadata limits (context & output limits) source URLs to verify on bumps:
          # Google Gemini models: https://ai.google.dev/gemini-api/docs/models/experimental-models
          # Anthropic Claude models: https://docs.anthropic.com/en/docs/about-claude/models
          provider = {
            google.models = {
              antigravity-gemini-3-pro = {
                name = "Gemini 3 Pro (Antigravity)";
                limit = {
                  context = 1048576;
                  output = 65535;
                };
                modalities = {
                  input = [
                    "text"
                    "image"
                    "pdf"
                  ];
                  output = [ "text" ];
                };
                variants = {
                  low = {
                    thinkingLevel = "low";
                  };
                  high = {
                    thinkingLevel = "high";
                  };
                };
              };
              "antigravity-gemini-3.1-pro" = {
                name = "Gemini 3.1 Pro (Antigravity)";
                limit = {
                  context = 1048576;
                  output = 65535;
                };
                modalities = {
                  input = [
                    "text"
                    "image"
                    "pdf"
                  ];
                  output = [ "text" ];
                };
                variants = {
                  low = {
                    thinkingLevel = "low";
                  };
                  high = {
                    thinkingLevel = "high";
                  };
                };
              };
              antigravity-gemini-3-flash = {
                name = "Gemini 3 Flash (Antigravity)";
                limit = {
                  context = 1048576;
                  output = 65536;
                };
                modalities = {
                  input = [
                    "text"
                    "image"
                    "pdf"
                  ];
                  output = [ "text" ];
                };
                variants = {
                  minimal = {
                    thinkingLevel = "minimal";
                  };
                  low = {
                    thinkingLevel = "low";
                  };
                  medium = {
                    thinkingLevel = "medium";
                  };
                  high = {
                    thinkingLevel = "high";
                  };
                };
              };
              "antigravity-gemini-3.7-flash" = {
                name = "Gemini 3.7 Flash (Antigravity)";
                limit = {
                  context = 1048576;
                  output = 65536;
                };
                modalities = {
                  input = [
                    "text"
                    "image"
                    "pdf"
                  ];
                  output = [ "text" ];
                };
                variants = {
                  minimal = {
                    thinkingLevel = "minimal";
                  };
                  low = {
                    thinkingLevel = "low";
                  };
                  medium = {
                    thinkingLevel = "medium";
                  };
                  high = {
                    thinkingLevel = "high";
                  };
                };
              };
              "antigravity-gemini-3.7-pro" = {
                name = "Gemini 3.7 Pro (Antigravity)";
                limit = {
                  context = 1048576;
                  output = 65536;
                };
                modalities = {
                  input = [
                    "text"
                    "image"
                    "pdf"
                  ];
                  output = [ "text" ];
                };
                variants = {
                  low = {
                    thinkingLevel = "low";
                  };
                  high = {
                    thinkingLevel = "high";
                  };
                };
              };
              "antigravity-gemini-3.8-flash" = {
                name = "Gemini 3.8 Flash (Antigravity)";
                limit = {
                  context = 1048576;
                  output = 65536;
                };
                modalities = {
                  input = [
                    "text"
                    "image"
                    "pdf"
                  ];
                  output = [ "text" ];
                };
                variants = {
                  minimal = {
                    thinkingLevel = "minimal";
                  };
                  low = {
                    thinkingLevel = "low";
                  };
                  medium = {
                    thinkingLevel = "medium";
                  };
                  high = {
                    thinkingLevel = "high";
                  };
                };
              };
              "antigravity-gemini-4-argon" = {
                name = "Gemini 4 Argon (Antigravity)";
                limit = {
                  context = 1048576;
                  output = 65536;
                };
                modalities = {
                  input = [
                    "text"
                    "image"
                    "pdf"
                  ];
                  output = [ "text" ];
                };
                variants = {
                  low = {
                    thinkingLevel = "low";
                  };
                  medium = {
                    thinkingLevel = "medium";
                  };
                  high = {
                    thinkingLevel = "high";
                  };
                };
              };
              antigravity-claude-sonnet-4-6 = {
                name = "Claude Sonnet 4.6 (Antigravity)";
                limit = {
                  context = 200000;
                  output = 64000;
                };
                modalities = {
                  input = [
                    "text"
                    "image"
                    "pdf"
                  ];
                  output = [ "text" ];
                };
              };
              antigravity-claude-opus-4-6-thinking = {
                name = "Claude Opus 4.6 Thinking (Antigravity)";
                limit = {
                  context = 200000;
                  output = 64000;
                };
                modalities = {
                  input = [
                    "text"
                    "image"
                    "pdf"
                  ];
                  output = [ "text" ];
                };
                variants = {
                  low = {
                    thinkingConfig = {
                      thinkingBudget = 8192;
                    };
                  };
                  max = {
                    thinkingConfig = {
                      thinkingBudget = 32768;
                    };
                  };
                };
              };
              "gemini-2.5-flash" = {
                name = "Gemini 2.5 Flash (Gemini CLI)";
                limit = {
                  context = 1048576;
                  output = 65536;
                };
                modalities = {
                  input = [
                    "text"
                    "image"
                    "pdf"
                  ];
                  output = [ "text" ];
                };
              };
              "gemini-2.5-pro" = {
                name = "Gemini 2.5 Pro (Gemini CLI)";
                limit = {
                  context = 1048576;
                  output = 65536;
                };
                modalities = {
                  input = [
                    "text"
                    "image"
                    "pdf"
                  ];
                  output = [ "text" ];
                };
              };
              gemini-3-flash-preview = {
                name = "Gemini 3 Flash Preview (Gemini CLI)";
                limit = {
                  context = 1048576;
                  output = 65536;
                };
                modalities = {
                  input = [
                    "text"
                    "image"
                    "pdf"
                  ];
                  output = [ "text" ];
                };
              };
              gemini-3-pro-preview = {
                name = "Gemini 3 Pro Preview (Gemini CLI)";
                limit = {
                  context = 1048576;
                  output = 65535;
                };
                modalities = {
                  input = [
                    "text"
                    "image"
                    "pdf"
                  ];
                  output = [ "text" ];
                };
              };
              "gemini-3.1-pro-preview" = {
                name = "Gemini 3.1 Pro Preview (Gemini CLI)";
                limit = {
                  context = 1048576;
                  output = 65535;
                };
                modalities = {
                  input = [
                    "text"
                    "image"
                    "pdf"
                  ];
                  output = [ "text" ];
                };
              };
              "gemini-3.1-pro-preview-customtools" = {
                name = "Gemini 3.1 Pro Preview Custom Tools (Gemini CLI)";
                limit = {
                  context = 1048576;
                  output = 65535;
                };
                modalities = {
                  input = [
                    "text"
                    "image"
                    "pdf"
                  ];
                  output = [ "text" ];
                };
              };
            };

            # ExtremeRouter Primary LLM Provider (combos + routed models)
            extreme-router = {
              npm = "@ai-sdk/openai-compatible";
              env = [ localGatewayKeyEnv ];
              baseUrl = extremeRouterUrl;
              options = {
                baseURL = extremeRouterUrl;
                apiKey = "{env:${localGatewayKeyEnv}}";
              };
              name = "ExtremeRouter";
              models = {
                "fleet-uncensored" = {
                  name = "Fleet Uncensored Combo (Chutes -> OR :free -> NIM -> Local)";
                  limit = {
                    context = 128000;
                    output = 16384;
                  };
                };
                "fleet-architect" = {
                  name = "Fleet Architect Combo (Google AI Pro -> OR :free -> Mistral)";
                  limit = {
                    context = 1048576;
                    output = 64000;
                  };
                };
                "fleet-fast-workers" = {
                  name = "Fleet Fast Workers Combo (Groq -> Cerebras -> GH Models -> CF -> Local)";
                  limit = {
                    context = 128000;
                    output = 16384;
                  };
                };
                "magnitude-qwen4-35b" = {
                  name = "Huihui Qwen4 35B-A3B Abliterated (Magnitude luffy via ER)";
                  limit = {
                    context = 1048576;
                    output = 32768;
                  };
                  modalities = {
                    input = [
                      "text"
                      "image"
                    ];
                    output = [ "text" ];
                  };
                };
                "magnitude-lfm25-8b" = {
                  name = "LFM2.5 8B-A1B Hermes Agentic Coder Abliterated v3 (Magnitude sanji via ER)";
                  limit = {
                    context = 128000;
                    output = 32000;
                  };
                };
                "magnitude-qwen35-2b" = {
                  name = "Qwen3.5 2B-A1.3B MoE Abliterated (Magnitude sanji via ER)";
                  limit = {
                    context = 262144;
                    output = 32768;
                  };
                };
                "fleet-local-moe" = {
                  name = "Fleet Local Uncensored MoE Cascade (sanji 8B -> luffy 35B -> sanji 2B)";
                  limit = {
                    context = 128000;
                    output = 32000;
                  };
                };
                "Coding" = {
                  name = "ExtremeRouter Coding Combo (Cascade)";
                  limit = {
                    context = 200000;
                    output = 64000;
                  };
                };
                "DailyDrive" = {
                  name = "ExtremeRouter DailyDrive Combo";
                  limit = {
                    context = 128000;
                    output = 16384;
                  };
                };
                "Penny-Pincher" = {
                  name = "ExtremeRouter Penny-Pincher Combo (Voice/Fast)";
                  limit = {
                    context = 128000;
                    output = 8192;
                  };
                };
                "Free" = {
                  name = "ExtremeRouter Free Swarm Combo";
                  limit = {
                    context = 128000;
                    output = 16384;
                  };
                };
                "Research" = {
                  name = "ExtremeRouter Research Combo";
                  limit = {
                    context = 200000;
                    output = 32768;
                  };
                };
                "Judge" = {
                  name = "ExtremeRouter Judge Combo (Frontier)";
                  limit = {
                    context = 200000;
                    output = 64000;
                  };
                };
                "ag/claude-sonnet-4-6" = {
                  name = "Claude Sonnet 4.6 (ExtremeRouter)";
                  limit = {
                    context = 200000;
                    output = 64000;
                  };
                };
                "ag/claude-opus-4-6-thinking" = {
                  name = "Claude Opus 4.6 Thinking (ExtremeRouter)";
                  limit = {
                    context = 200000;
                    output = 64000;
                  };
                };
                "ocg/mimo-v2.5-pro" = {
                  name = "MiMo V2.5 Pro (OpenCode Go via ExtremeRouter)";
                  limit = {
                    context = 128000;
                    output = 16384;
                  };
                };
                "xmtp/mimo-v2.5-pro" = {
                  name = "MiMo V2.5 Pro (Xiaomi Token Plan via ExtremeRouter)";
                  limit = {
                    context = 128000;
                    output = 16384;
                  };
                };
                "cx/gpt-5.3-codex" = {
                  name = "GPT-5.3 Codex (ExtremeRouter)";
                  limit = {
                    context = 200000;
                    output = 32768;
                  };
                };
                "deepseek-v4-pro" = {
                  name = "DeepSeek V4 Pro (ExtremeRouter)";
                  limit = {
                    context = 128000;
                    output = 16384;
                  };
                };
                "deepseek-v4-flash" = {
                  name = "DeepSeek V4 Flash (ExtremeRouter)";
                  limit = {
                    context = 128000;
                    output = 16384;
                  };
                };
                "deepseek-r1" = {
                  name = "DeepSeek R1 (ExtremeRouter)";
                  limit = {
                    context = 128000;
                    output = 16384;
                  };
                };
                "mimo-2.5-pro" = {
                  name = "Mimo 2.5 Pro (ExtremeRouter — token plan)";
                  limit = {
                    context = 128000;
                    output = 16384;
                  };
                };
                "xiaomi-tokenplan/mimo-v2.5-pro" = {
                  name = "MiMo V2.5 Pro (Xiaomi Token Plan via ExtremeRouter)";
                  limit = {
                    context = 128000;
                    output = 16384;
                  };
                };
                "hy3" = {
                  name = "Hunyuan 3 / HY3 (ExtremeRouter)";
                  limit = {
                    context = 128000;
                    output = 8192;
                  };
                };
                "kimi-k3" = {
                  name = "Kimi K3 (ExtremeRouter)";
                  limit = {
                    context = 200000;
                    output = 16384;
                  };
                };
                "kimi-k2.7code" = {
                  name = "Kimi K2.7 Code (ExtremeRouter)";
                  limit = {
                    context = 200000;
                    output = 16384;
                  };
                };
                "kimi-k2.6" = {
                  name = "Kimi K2.6 (ExtremeRouter)";
                  limit = {
                    context = 200000;
                    output = 8192;
                  };
                };
                "glm-5.3" = {
                  name = "GLM 5.3 (ExtremeRouter)";
                  limit = {
                    context = 128000;
                    output = 16384;
                  };
                };
                "glm-5.2" = {
                  name = "GLM 5.2 (ExtremeRouter)";
                  limit = {
                    context = 128000;
                    output = 8192;
                  };
                };
                "claude-3-7-sonnet" = {
                  name = "Claude 3.7 Sonnet (ExtremeRouter)";
                  limit = {
                    context = 200000;
                    output = 64000;
                  };
                };
                "claude-3-5-sonnet" = {
                  name = "Claude 3.5 Sonnet (ExtremeRouter)";
                  limit = {
                    context = 200000;
                    output = 8192;
                  };
                };
                "gpt-4o" = {
                  name = "GPT-4o (ExtremeRouter)";
                  limit = {
                    context = 128000;
                    output = 16384;
                  };
                };
                "qwen-2.5-coder-32b" = {
                  name = "Qwen 2.5 Coder 32B (ExtremeRouter)";
                  limit = {
                    context = 128000;
                    output = 8192;
                  };
                };
                "free-deepseek-r1" = {
                  name = "Free DeepSeek R1 (ExtremeRouter)";
                  limit = {
                    context = 128000;
                    output = 16384;
                  };
                };
                "free-claude-3-7-sonnet" = {
                  name = "Free Claude 3.7 Sonnet (ExtremeRouter)";
                  limit = {
                    context = 200000;
                    output = 64000;
                  };
                };
                "free-gpt-4o" = {
                  name = "Free GPT-4o (ExtremeRouter)";
                  limit = {
                    context = 128000;
                    output = 16384;
                  };
                };
                "free-gemini-2.5-pro" = {
                  name = "Free Gemini 2.5 Pro (ExtremeRouter)";
                  limit = {
                    context = 1048576;
                    output = 65536;
                  };
                };
                "free-qwen-2.5-coder-32b" = {
                  name = "Free Qwen 2.5 Coder 32B (ExtremeRouter)";
                  limit = {
                    context = 128000;
                    output = 8192;
                  };
                };
                "free-llama-3.3-70b" = {
                  name = "Free Llama 3.3 70B (ExtremeRouter)";
                  limit = {
                    context = 128000;
                    output = 8192;
                  };
                };
              };
            };

            omniroute = {
              npm = "@ai-sdk/openai-compatible";
              env = [ "OMNIROUTE_API_KEY" ];
              baseUrl = omniRouteUrl;
              options = {
                baseURL = omniRouteUrl;
                apiKey = "{env:OMNIROUTE_API_KEY}";
              };
              name = "OmniRoute";
              models = {
                "Failover" = {
                  name = "OmniRoute Failover Combo";
                  limit = {
                    context = 128000;
                    output = 16384;
                  };
                };
                "auto/best-coding" = {
                  name = "OmniRoute Auto Best Coding";
                  limit = {
                    context = 200000;
                    output = 64000;
                  };
                };
                "auto/best-free" = {
                  name = "OmniRoute Auto Best Free";
                  limit = {
                    context = 128000;
                    output = 16384;
                  };
                };
                "magnitude-qwen4-35b" = {
                  name = "Huihui Qwen4 35B-A3B Abliterated (Magnitude luffy via OmniRoute)";
                  limit = {
                    context = 1048576;
                    output = 32768;
                  };
                };
                "magnitude-lfm25-8b" = {
                  name = "LFM2.5 8B-A1B Hermes Agentic Coder Abliterated v3 (Magnitude sanji via OmniRoute)";
                  limit = {
                    context = 128000;
                    output = 32000;
                  };
                };
                "magnitude-qwen35-2b" = {
                  name = "Qwen3.5 2B-A1.3B MoE Abliterated (Magnitude sanji via OmniRoute)";
                  limit = {
                    context = 262144;
                    output = 32768;
                  };
                };
                "fleet-local-moe" = {
                  name = "Fleet Local Uncensored MoE Cascade (via OmniRoute)";
                  limit = {
                    context = 128000;
                    output = 32000;
                  };
                };
              };
            };

            magnitude-luffy = {
              npm = "@ai-sdk/openai-compatible";
              baseUrl = routerEndpoints.magnitudeLuffy;
              options = {
                baseURL = routerEndpoints.magnitudeLuffy;
                apiKey = "magnitude";
              };
              name = "Magnitude (luffy — 35B MoE)";
              models = {
                "hf:huihui-ai/Huihui-Qwen4-35B-A3B-abliterated-GGUF/unsloth/UD-Q4_K_M/Qwen4-35B-A3B-UD-Q4_K_M-00001-of-00002.gguf" =
                  {
                    name = "Huihui Qwen4 35B-A3B Abliterated (UD-Q4_K_M)";
                    limit = {
                      context = 1048576;
                      output = 32768;
                    };
                    modalities = {
                      input = [
                        "text"
                        "image"
                      ];
                      output = [ "text" ];
                    };
                  };
              };
            };

            magnitude-sanji = {
              npm = "@ai-sdk/openai-compatible";
              baseUrl = routerEndpoints.magnitudeSanji;
              options = {
                baseURL = routerEndpoints.magnitudeSanji;
                apiKey = "magnitude";
              };
              name = "Magnitude (sanji — Fast MoEs)";
              models = {
                "hf:mradermacher/LFM2.5-8B-A1B-Hermes-Agentic-Coder-Abliterated-v3-i1-GGUF/LFM2.5-8B-A1B-Hermes-Agentic-Coder-Abliterated-v3.i1-Q4_K_M.gguf" =
                  {
                    name = "LFM2.5 8B-A1B Hermes Agentic Coder Abliterated v3 (Q4_K_M)";
                    limit = {
                      context = 128000;
                      output = 32000;
                    };
                  };
                "hf:mradermacher/Qwen3.5-2B-MoE-A1.3B-abliterated-i1-GGUF/Qwen3.5-2B-MoE-A1.3B-abliterated.i1-Q6_K.gguf" =
                  {
                    name = "Qwen3.5 2B-A1.3B MoE Abliterated (Q6_K)";
                    limit = {
                      context = 262144;
                      output = 32768;
                    };
                  };
              };
            };

            jev = {
              npm = "@ai-sdk/openai-compatible";
              env = [ "EXTREMEROUTER_API_KEY" ];
              baseUrl = "http://127.0.0.1:20127/v1";
              options = {
                baseURL = "http://127.0.0.1:20127/v1";
                apiKey = "{env:EXTREMEROUTER_API_KEY}";
              };
              name = "Jev Tier Router";
            };

            extreme-direct = {
              npm = "@ai-sdk/openai-compatible";
              env = [ "EXTREMEROUTER_API_KEY" ];
              baseUrl = routerEndpoints.extremeRouterDirect;
              options = {
                baseURL = routerEndpoints.extremeRouterDirect;
                apiKey = "{env:EXTREMEROUTER_API_KEY}";
              };
              name = "ExtremeRouter Direct (Backup)";
            };
          };
        };

        xdg.configFile = {
          "opencode/plugin.json".text = builtins.toJSON {
            "@pantheon-ai/opencode-warcraft-notifications" = {
              faction = "horde";
              showDescriptionInToast = true;
            };
          };
          # NOTE: not using home-manager's `config.lib.file.mkOutOfStoreSymlink` here
          # because this "home" block is pre-evaluated by mkDendriticModule using
          # the outer NixOS config, which has no `lib.file` (that's a real
          # home-manager module-scope helper). Replicate it directly instead.
          "opencode/themes/noctalia.json".source =
            pkgs.runCommandLocal "opencode-noctalia-theme-symlink" { }
              ''
                ln -s ${lib.escapeShellArg "${config.home.homeDirectory}/.config/noctalia/templates/opencode-theme.json"} $out
              '';
          "opencode/oh-my-opencode-slim.json".source = ./opencode/oh-my-opencode-slim.json;
          "opencode/AGENTS.md".text = ''
            # NFP OpenCode — Mandatory Operating & Voice Notification Directives

            1. **Mandatory Voice Notifications (ALWAYS ACTIVE)**:
               - For every task completion, milestone update, or advisory, trigger a concise 1-2 sentence GLaDOS voice notification in the background:
                 `/home/t0psh31f/.local/bin/glados-tts-cli "<concise update in GLaDOS voice>" >/dev/null 2>&1 &`
            2. **Multi-Agent Communication & Shared Todo (`~/Notes/EverOS/todo.md`)**:
               - Use the `nfp-todo` MCP tools (`todo_list`, `todo_add`, `todo_complete`, `todo_claim`) to read the shared board and update your fenced `## OpenCode` section.
               - Delegate background coding tasks to the durable Pi worker (`http://127.0.0.1:8089/v1/delegate`) or tag `@pi` / `@hermes`.
          '';

          # Context-capture plugin — automatic session persistence to context-forge FTS5
          "opencode/plugins/context-capture/package.json".text = builtins.toJSON {
            name = "opencode-context-capture";
            version = "1.0.0";
            type = "module";
            main = "context-capture.js";
            exports = {
              "." = "./context-capture.js";
            };
          };
          "opencode/plugins/context-capture/context-capture.js".source =
            ./opencode/plugins/context-capture.js;
        };
      };
    };
}
