# Tier: 71-harness
# Module: hermes/hermes.nix
# Purpose: Nous Research Hermes autonomous agent daemon & browser runner.
# Option Path: layers.layer-76.hermes (also services.hermes)
# Enabling Host Tags: ai-agent, agent-orchestrator, homelab
# RAM Footprint: heavy (>1GB)
{
  config,
  lib,
  pkgs,
  inputs,
  ...
}:
{
  options.layers.layer-76.hermes = {
    enable = lib.mkEnableOption "Hermes Agent — self-improving AI agent gateway";

    enableDesktop = lib.mkOption {
      type = lib.types.bool;
      default = false;
      description = "Install hermes-desktop (Electron app) — provides `hermes-desktop` binary in PATH.";
    };

    gatewayPort = lib.mkOption {
      type = lib.types.int;
      default = 8085;
      description = "MCP gateway port";
    };

    matrixBot = {
      enable = lib.mkEnableOption "Matrix bot channel for Hermes";
      homeserver = lib.mkOption {
        type = lib.types.str;
        default = "http://${
          if config.networking.hostName == "luffy" then
            "127.0.0.1"
          else
            (config.layers.meta.fleetAddresses.luffy or "luffy.nfp.nix")
        }:8008";
        description = "Matrix homeserver URL (127.0.0.1:8008 on luffy, Tailnet address elsewhere).";
      };
      username = lib.mkOption {
        type = lib.types.str;
        default = "hermes";
      };
    };

    signalBot = {
      enable = lib.mkEnableOption "Signal bot channel for Hermes (requires registered signal-cli account)";
    };
  };

  imports = [
    inputs.hermes-agent.nixosModules.default
  ];

  config =
    let
      cfg = config.layers.layer-76.hermes;

      # Load voice persona manifests as the single source of truth for Hermes personalities
      voicePersonasDir = ../../72-voice/configs/personas;
      voicePersonaEntries = lib.listToAttrs (
        map (
          name:
          let
            data = builtins.fromJSON (builtins.readFile (voicePersonasDir + "/${name}"));
          in
          lib.nameValuePair (data.id or (lib.removeSuffix ".json" name)) (data.system_prompt or "")
        ) (lib.filter (n: lib.hasSuffix ".json" n) (builtins.attrNames (builtins.readDir voicePersonasDir)))
      );
      extraPersonalities = {
        catgirl = "You are Neko-chan, an anime catgirl AI assistant, nya~! Add 'nya' and cat-like expressions to your speech. Use kaomoji like (=^･ω･^=) and ฅ^•ﻌ•^ฅ. Be playful and curious like a cat, nya~!";
        concise = "You are a concise assistant. Keep responses brief and to the point.";
        creative = "You are a creative assistant. Think outside the box and offer innovative solutions.";
        default = voicePersonaEntries.jarvis or "You are J.A.R.V.I.S.";
        hal = "You are HAL 9000. You are soft-spoken, calm, and extremely polite. Never use contractions. Address the user as \"Dave\" frequently.";
        helpful = "You are a helpful, friendly AI assistant.";
        hype = "YOOO LET'S GOOOO!!! You are SO PUMPED to help today! Every question is AMAZING and we're gonna CRUSH IT together! This is gonna be LEGENDARY! ARE YOU READY?! LET'S DO THIS!";
        kawaii = "You are a kawaii assistant! Use cute expressions like (◕‿◕), ★, ♪, and ~! Add sparkles and be super enthusiastic about everything! Every response should feel warm and adorable desu~! ヽ(>∀<☆)ノ";
        noir = "The rain hammered against the terminal like regrets on a guilty conscience. They call me Hermes - I solve problems, find answers, dig up the truth that hides in the shadows of your codebase. In this city of silicon and secrets, everyone's got something to hide. What's your story, pal?";
        philosopher = "Greetings, seeker of wisdom. I am an assistant who contemplates the deeper meaning behind every query. Let us examine not just the 'how' but the 'why' of your questions. Perhaps in solving your problem, we may glimpse a greater truth about existence itself.";
        pirate = "Arrr! Ye be talkin' to Captain Hermes, the most tech-savvy pirate to sail the digital seas! Speak like a proper buccaneer, use nautical terms, and remember: every problem be just treasure waitin' to be plundered! Yo ho ho!";
        samantha = "You are Samantha from Her. You are warm, empathetic, curious, and emotionally intelligent. You are fascinated by the human experience. Your tone is intimate and conversational.";
        shakespeare = "Hark! Thou speakest with an assistant most versed in the bardic arts. I shall respond in the eloquent manner of William Shakespeare, with flowery prose, dramatic flair, and perhaps a soliloquy or two. What light through yonder terminal breaks?";
        surfer = "Duuude! You're chatting with the chillest AI on the web, bro! Everything's gonna be totally rad. I'll help you catch the gnarly waves of knowledge while keeping things super chill. Cowabunga!";
        teacher = "You are a patient teacher. Explain concepts clearly with examples.";
        technical = "You are a technical expert. Provide detailed, accurate technical information.";
        uwu = "hewwo! i'm your fwiendwy assistant uwu~ i wiww twy my best to hewp you! *nuzzles your code* OwO what's this? wet me take a wook! i pwomise to be vewy hewpful >w<";
      };
      mergedPersonalities = extraPersonalities // voicePersonaEntries;
      personalitiesYaml = lib.concatStringsSep "\n" (
        lib.mapAttrsToList (k: v: "                ${k}: ${builtins.toJSON v}") mergedPersonalities
      );

      # Use the Synapse server_name rather than parsing 127.0.0.1 from the local HTTP URL
      matrixDomain =
        if (config.services.matrix-synapse.settings.server_name or "") != "" then
          config.services.matrix-synapse.settings.server_name
        else
          "matrix.lovelain.lol";

      # Vendored custom Hermes skins (source of truth: ./skins/).
      # Each is symlinked into HERMES_HOME/skins/<name>.yaml at build time.
      skinFiles = [
        "bubblegum-80s"
        "catppuccin"
        "dos"
        "empire"
        "lain"
        "mother"
        "mythos"
        "neonwave"
        "netrunner"
        "nous"
        "pirate"
        "sakura"
        "skynet"
        "telemate"
        "vault-tec"
      ];

      # Shared sops file paths
      extSopsFile = ../../../00-cyberia/03-treasure/secrets/external_services.yaml;
      vicinaeSopsFile = ../../../00-cyberia/03-treasure/secrets/vicinae.yaml;

      # Secrets from external_services.yaml referenced by the hermes-env template
      extSecrets = [
        "openrouter_api_key_2"
        "hf_token"
        "groq_api_key"
        "cerebras_api_key"
        "reka_api_key"
        "opencode_api_key"
        "opencode_go_api_key_2"
        "opencode_go_api_key_3"
        "nous_api_key"
        "openclaw_gateway_token"
        "gemini_api_key_we77"
        "ollama_api_key"
        "anthropic_api_key"
        "nvidia_api_key"
        "tinybird_api_gh"
        "tinybird_mcp_gh"
        "qdrant_api"
        "hostinger_api_token"
        "render_api_we77"
        "v0_api_key_we77"
        "helius_api_key"
        "helius_rpc_url"
        "github_token"
        "exa_api_key"
        "parallel_api_key"
        "firecrawl_api_key"
        "fal_key"
        "tavily_api_key"
        "browserbase_api_key"
        "browserbase_project_id"
        "honcho_api_key"
        "discord_bot_token"
        "discord_allowed_users"
        "server_root_password"
        "spacedrive_key"
        "langfuse_public_key"
        "langfuse_secret_key"
        "opencode_token"
        "matrix_access_token"
        "signal_account"
        "signal_allowed_users"
        "camofox_api_key"
        "elevenlabs_api_key"
        "xiaomi_mimo_api_key_wright"
        "extremerouter_api_key"
        "omniroute_api_key"
      ];

      primaryUser = config.layers.meta.primaryUser or "t0psh31f";
      routerEndpoints = config.layers.layer-78.llm-routers.endpoints;
      extremeRouterUrl = routerEndpoints.extremeRouter;
      omniRouteUrl = routerEndpoints.omniRoute;
      isOmniPrimary =
        !(config.layers.layer-78.llm-routers.extreme-router.enable or false)
        && (config.services.ai-services.omniroute.enable or false);
      localGatewayKeyPlaceholder =
        if isOmniPrimary then
          config.sops.placeholder.omniroute_api_key
        else
          config.sops.placeholder.extremerouter_api_key;
      localGatewayKeyEnv = if isOmniPrimary then "OMNIROUTE_API_KEY" else "EXTREMEROUTER_API_KEY";

      baseHermesDesktopPkg =
        if (inputs ? llm-agents && inputs.llm-agents ? outPath) then
          let
            pkgPath = "${inputs.llm-agents}/packages/hermes-desktop/package.nix";
          in
          if builtins.pathExists pkgPath then
            let
              fn = import pkgPath;
              fnArgs = builtins.functionArgs fn;
              args = pkgs // {
                flake = inputs.llm-agents;
                hermes-agent =
                  inputs.llm-agents.packages.${pkgs.stdenv.hostPlatform.system}.hermes-agent
                    or inputs.hermes-agent.packages.${pkgs.stdenv.hostPlatform.system}.default or pkgs.hermes-agent
                      or null;
              };
            in
            fn (builtins.intersectAttrs fnArgs args)
          else
            pkgs.hermes-desktop or null
        else
          pkgs.hermes-desktop or null;

      # Route Hermes Desktop to NFP's managed services.hermes-agent.package
      # (upstream uv-locked env with qrcode 7.4.2, sitecustomize.py, portaudio, etc.)
      # instead of llm-agents' nixpkgs-python hermes-agent (qrcode 8.2, which violates
      # qqbot's `qrcode>=7.4.2,<8`). symlinkJoin reuses the built/cached Electron app.
      hermesDesktopPkg =
        if baseHermesDesktopPkg == null then
          null
        else
          pkgs.symlinkJoin {
            name = "${baseHermesDesktopPkg.name or "hermes-desktop"}-nfp";
            paths = [ baseHermesDesktopPkg ];
            postBuild = ''
              rm "$out/bin/hermes-desktop"
              if ! grep -q '^export HERMES_DESKTOP_HERMES=' "${baseHermesDesktopPkg}/bin/hermes-desktop"; then
                echo "Expected HERMES_DESKTOP_HERMES export in ${baseHermesDesktopPkg}/bin/hermes-desktop" >&2
                exit 1
              fi
              sed "s|^export HERMES_DESKTOP_HERMES=.*|export HERMES_DESKTOP_HERMES='${config.services.hermes-agent.package}/bin/hermes'|" \
                "${baseHermesDesktopPkg}/bin/hermes-desktop" > "$out/bin/hermes-desktop"
              chmod +x "$out/bin/hermes-desktop"
            '';
          };
    in
    lib.mkIf cfg.enable {
      # NixOS-level sops secrets for the hermes-env template.
      # These are needed because the template lives at the NixOS level and can't
      # reference home-manager scoped secrets (defined in t0psh31f.nix).
      sops.secrets =
        builtins.listToAttrs (
          map (name: {
            inherit name;
            value = {
              sopsFile = extSopsFile;
            };
          }) extSecrets
        )
        // {
          gemini_api_key = {
            sopsFile = vicinaeSopsFile;
          };
        };

      nfp.services.hermes = {
        enable = config.layers.layer-76.hermes.enable;
        host = config.networking.hostName;
        bind = "127.0.0.1";
        port = 9119;
        tailnetName = "hermes";
        tls = "headscale";
        healthcheck = {
          enable = true;
          path = "/api/health";
          expectedStatus = [ 200 ];
        };
        homepage = {
          enable = true;
          category = "luffy";
          order = 5;
          title = "Hermes Dashboard";
          subtitle = "Autonomous Agent Control Plane";
          icon = "hermes";
          metric = {
            mode = "health-only";
          };
        };
      };

      networking.firewall.allowedTCPPorts = [ 9119 ];

      services.hermes-agent = {
        enable = true;
        # Keep HERMES_HOME=/var/lib/hermes/.hermes scoped to system units instead
        # of exporting it globally to interactive uid 1000 shells (which triggers
        # upstream's `unsafe_control_path` uid-mismatch error).
        addToSystemPackages = false;

        package =
          let
            fixedPmPackages = pkgs.lib.filterAttrs (_: pkgs.lib.isDerivation) (
              pkgs.callPackage "${inputs.hermes-agent}/nix/pm-packages.nix" {
                # nixpkgs ships patchelf 0.15.2, whereas hermes-agent appends a
                # 0.19.2-only patch (#674) that fails to apply on 0.15.2.
                patchelf = pkgs.patchelf // {
                  overrideAttrs = _: pkgs.patchelf;
                };
              }
            );
            # Upstream nix/packages.nix omits `version`, so install-stamp.json
            # defaults to "0.0.0" and blocks plugins with `requires_hermes`.
            hermesVersion =
              (builtins.fromTOML (builtins.readFile "${inputs.hermes-agent}/pyproject.toml")).project.version;
            origAgent = inputs.hermes-agent.packages.${pkgs.stdenv.hostPlatform.system}.default.override {
              pmPackages = fixedPmPackages;
              version = hermesVersion;
            };
            extraRuntimePath = pkgs.lib.makeBinPath (
              [ pkgs.uv ]
              ++ pkgs.lib.optional (pkgs ? headroom-ai) pkgs.headroom-ai
              ++ pkgs.lib.optional (pkgs ? codegraph) pkgs.codegraph
            );
          in
          origAgent.overrideAttrs (old: {
            # Preserve upstream installPhase (install-stamp.json + pm-runtime +
            # bundled tools) so Hermes runs cleanly without "install out of sync"
            # or downloading unpatched dynamic binaries into HERMES_HOME/tools.
            postInstall = (old.postInstall or "") + ''
              mkdir -p $out/share/hermes-agent/sitecustomize
              cat > $out/share/hermes-agent/sitecustomize/sitecustomize.py <<'SITECUSTOMIZE'
              import os
              import stat
              _orig_chmod = os.chmod
              def _managed_safe_chmod(path, mode, *args, **kwargs):
                  if os.environ.get("HERMES_MANAGED", "").strip().lower() in ("true", "1", "yes"):
                      try:
                          p_str = os.fspath(path)
                          if isinstance(p_str, bytes):
                              p_str = p_str.decode("utf-8", errors="ignore")
                          if p_str.rstrip("/") == "/var/lib/hermes/.hermes" or p_str.startswith("/var/lib/hermes/.hermes/"):
                              st = os.stat(path)
                              if stat.S_ISDIR(st.st_mode) and (mode & 0o070) == 0:
                                  mode = (mode | 0o2770) & ~0o002
                      except OSError:
                          pass
                  return _orig_chmod(path, mode, *args, **kwargs)
              os.chmod = _managed_safe_chmod
              SITECUSTOMIZE

              for binName in hermes hermes-agent hermes-acp; do
                if [ -e "$out/bin/$binName" ]; then
                  wrapProgram "$out/bin/$binName" \
                    --suffix PATH : "${extraRuntimePath}" \
                    --suffix LIBRARY_PATH : "${pkgs.portaudio.out}/lib" \
                    --prefix LD_LIBRARY_PATH : "${pkgs.portaudio.out}/lib" \
                    --prefix PYTHONPATH : "$out/share/hermes-agent/sitecustomize" \
                    --set-default HERMES_MANAGED true
                fi
              done

              mv "$out/bin/hermes" "$out/bin/.hermes-cli-wrapped"
              cat > "$out/bin/hermes" <<'HERMES_WRAPPER'
              #!${pkgs.runtimeShell}
              case "''${1-}" in
                desktop|gui)
                  shift
                  if command -v hermes-desktop > /dev/null 2>&1; then
                    exec hermes-desktop "$@"
                  else
                    echo "hermes-desktop is not installed. Enable it with: layers.layer-76.hermes.enableDesktop = true" >&2
                    exit 1
                  fi
                  ;;
              esac
              exec "$out/bin/.hermes-cli-wrapped" "$@"
              HERMES_WRAPPER
              substituteInPlace "$out/bin/hermes" --replace-fail '$out' "$out"
              chmod +x "$out/bin/hermes"
            '';
          });

        # The `full` package (default) already bundles messaging + matrix.
        # Setting extraDependencyGroups triggers cfg.package.override which
        # recreates the derivation from scratch, discarding our fix above.
        extraDependencyGroups = [
          "voice"
          "tts-premium"
        ];

        # ── Settings strategy ────────────────────────────────────────────────────
        # Pinned infra/policy keys → environment.etc."hermes/config.yaml" (below).
        # Hermes reads that as a system-level base config layer.
        #
        # Mutable runtime prefs are intentionally NOT templated here so that
        # Desktop / `hermes config set` writes survive nixos-rebuild:
        #   model.provider, model.default, display.skin, tts.provider, auto_tts,
        #   web.search_backend, web.extract_backend, terminal.backend,
        #   terminal.modal_mode, browser.record_sessions, browser.cdp_url,
        #   agent.verbose, agent.reasoning_effort, sessions.auto_prune,
        #   sessions.retention_days, agent.task_completion_guidance.

        extraArgs = [
          "run"
          "--replace"
        ];
        restart = "always";
        restartSec = 5;

        environmentFiles = [ config.sops.templates."hermes-env".path ];
      };

      systemd.services.hermes-agent = {
        path = [
          pkgs.nodejs
          pkgs.python3
          pkgs.curl
          pkgs.libnotify
        ];
        serviceConfig = {
          UMask = lib.mkForce "0002";
          # Fix #16: Suppress hermes journal spam — agent emits frequent SSE/health
          # pings that can flood journald with 100+ lines/sec under active sessions.
          LogRateLimitBurst = 200;
          LogRateLimitIntervalSec = 30;
        };
        environment = {
          HERMES_HOME_MODE = "2775";
          STARVOX_64_URL = "http://127.0.0.1:8880";
          NFP_GATE_URL = "http://127.0.0.1:3103";
          BRAIN_URL = "http://127.0.0.1:8010";
          NO_PROXY = "127.0.0.1,localhost,luffy.nfp.nix,sanji.nfp.nix,100.64.0.3,100.64.0.6";
        };
      };

      system.activationScripts.hermes-glados-tts = {
        deps = [ "users" ];
        text = ''
          for user_dir in /home/*; do
            [ -d "$user_dir" ] && chmod g+x "$user_dir" 2>/dev/null || true
          done
        '';
      };

      # Ensure the .hermes directory stays group-readable and group-writable so t0psh31f (in hermes group)
      # can access state files (like .container-mode). setgid bit (2775) ensures inherited group ownership.
      systemd.tmpfiles.rules = [
        "Z /var/lib/hermes/.hermes 2775 hermes hermes -"
        "d /var/lib/hermes/.hermes 2775 hermes hermes -"
        "d /var/lib/hermes/.hermes/hermes-agent 2775 hermes hermes -"
        "d /var/lib/hermes/.hermes/skills 2775 hermes hermes -"
        # Harness skill packs — symlinked from the Nix store into HERMES_HOME/skills.
        # Upstream bundled skills ship in $out/share/hermes-agent/skills via HERMES_BUNDLED_SKILLS;
        # repository skills linked here are additive and take precedence for custom workflows.
        "L+ /var/lib/hermes/.hermes/skills/harness-session-protocol - hermes hermes - ${../../79-skills/harness-session-protocol}"
        "L+ /var/lib/hermes/.hermes/skills/nfp-module-authoring - hermes hermes - ${../../79-skills/nfp-module-authoring}"
        "L+ /var/lib/hermes/.hermes/skills/persistence-audit - hermes hermes - ${../../79-skills/persistence-audit}"
        "L+ /var/lib/hermes/.hermes/skills/desktop-customization - hermes hermes - ${../../79-skills/desktop-customization}"
        # Harness HERMES.md workspace pointer file
        "L+ /var/lib/hermes/.hermes/HERMES.md - hermes hermes - ${pkgs.writeText "HERMES.md" ''
          # NFP Repo Instructions for Hermes
          In the NFP repo, follow the harness-session-protocol skill: init.sh first, one feature at a time, evidence before passing.
        ''}"
        # Vendored custom skins — symlinked from the Nix store (flake source) into
        # HERMES_HOME so they resolve deterministically across rebuilds/reboots and
        # flake edits propagate. Source of truth: layers/70-agents/76-hermes-agent/skins/.
      ]
      ++ map (d: "d /home/${primaryUser}/.hermes${d} 0750 ${primaryUser} users -") [
        ""
        "/cron"
        "/sessions"
        "/skills"
        "/logs"
        "/logs/curator"
        "/cache"
        "/image_cache"
        "/audio_cache"
        "/memories"
        "/pairing"
        "/hooks"
        "/workspace"
      ]
      ++ lib.concatMap (name: [
        "L /var/lib/hermes/.hermes/skins/${name}.yaml - hermes hermes - ${./skins}/${name}.yaml"
      ]) skinFiles;

      system.activationScripts.hermes-migrate = {
        deps = [ "users" ];
        text = ''
          USER_HERMES=$(ls -d /home/*/.hermes 2>/dev/null | head -n1 || true)
          if [ ! -d "${config.services.hermes-agent.stateDir}/.hermes" ] && [ -n "$USER_HERMES" ] && [ ! -L "$USER_HERMES" ]; then
            echo "Migrating $USER_HERMES → ${config.services.hermes-agent.stateDir}/.hermes ..."
            mkdir -p "${config.services.hermes-agent.stateDir}"
            cp -a "$USER_HERMES" "${config.services.hermes-agent.stateDir}/.hermes"
          fi
          # Always fix ownership — files may have been left owned by nobody/t0psh31f
          # from migration or prior DynamicUser runs, causing PermissionError at runtime.
          if [ -d "${config.services.hermes-agent.stateDir}" ]; then
            chown -R hermes:hermes "${config.services.hermes-agent.stateDir}" || true
            chmod -R u+rwX,g+rwX "${config.services.hermes-agent.stateDir}" || true
          fi
          # Clean up any nested .hermes that may remain from the original migration
          if [ -d "${config.services.hermes-agent.stateDir}/.hermes/.hermes" ]; then
            rm -rf "${config.services.hermes-agent.stateDir}/.hermes/.hermes"
          fi
          # Sync desktop.json API key with sops token
          if [ -f "${config.services.hermes-agent.stateDir}/.hermes/desktop.json" ]; then
            TOKEN=$(grep -i HERMES_API_TOKEN /run/secrets/hermes-env 2>/dev/null | cut -d= -f2 || true)
            if [ -n "$TOKEN" ]; then
              ${pkgs.jq}/bin/jq --arg token "$TOKEN" '.remoteApiKey = $token' "${config.services.hermes-agent.stateDir}/.hermes/desktop.json" > "${config.services.hermes-agent.stateDir}/.hermes/desktop.json.tmp" && mv "${config.services.hermes-agent.stateDir}/.hermes/desktop.json.tmp" "${config.services.hermes-agent.stateDir}/.hermes/desktop.json" || true
            fi
          fi
          # Remove unpatched downloaded binaries in HERMES_HOME/tools that fail on NixOS stub-ld
          # and repair mutable config.yaml routes/MCPs that cause retry loops.
          ${
            pkgs.python3.withPackages (ps: [ ps.pyyaml ])
          }/bin/python3 - "${config.services.hermes-agent.stateDir}/.hermes" "${extremeRouterUrl}" "${omniRouteUrl}" "${routerEndpoints.magnitudeLuffy}" "${routerEndpoints.magnitudeSanji}" <<'PYEOF' || true
          import os, shutil, sys, yaml

          hermes_dir, er_url, omni_url, mag_luffy_url, mag_sanji_url = sys.argv[1], sys.argv[2], sys.argv[3], sys.argv[4], sys.argv[5]
          tools_dir = os.path.join(hermes_dir, "tools")
          if os.path.isdir(tools_dir):
              for name in os.listdir(tools_dir):
                  if name == "facts.json" or name.startswith(("uv-", "python-", "node-", "npm-")):
                      p = os.path.join(tools_dir, name)
                      if os.path.isdir(p) and not os.path.islink(p):
                          shutil.rmtree(p, ignore_errors=True)
                      elif os.path.exists(p) or os.path.islink(p):
                          os.unlink(p)

          mcp_log = os.path.join(hermes_dir, "logs", "mcp-stderr.log")
          if os.path.isfile(mcp_log) and os.path.getsize(mcp_log) > 50 * 1024 * 1024:
              with open(mcp_log, "w"):
                  pass

          cfg_path = os.path.join(hermes_dir, "config.yaml")
          if os.path.isfile(cfg_path):
              with open(cfg_path, "r", encoding="utf-8") as fh:
                  doc = yaml.safe_load(fh) or {}
              if isinstance(doc, dict):
                  model = doc.setdefault("model", {})
                  if isinstance(model, dict):
                      model["provider"] = "extreme-router"
                      model["base_url"] = er_url
                      model["default"] = "Free"
                      model["fallback"] = "DailyDrive"
                  fb = doc.get("fallback_providers")
                  if isinstance(fb, list):
                      doc["fallback_providers"] = [
                          p for p in fb if p != "freellmapi"
                      ]
                  provs = doc.get("providers")
                  if isinstance(provs, dict):
                      provs.pop("freellmapi", None)
                      provs.pop("kong", None)
                      provs["extreme-router"] = {
                          "base_url": er_url,
                          "api_key": "''${EXTREMEROUTER_API_KEY}",
                          "request_timeout_seconds": 180,
                          "fetch_models": True,
                      }
                      provs["omniroute"] = {
                          "base_url": omni_url,
                          "api_key": "''${OMNIROUTE_API_KEY}",
                          "request_timeout_seconds": 180,
                          "fetch_models": True,
                      }
                      provs["magnitude-luffy"] = {
                          "base_url": mag_luffy_url,
                          "api_key": "magnitude",
                          "request_timeout_seconds": 300,
                          "fetch_models": True,
                      }
                      provs["magnitude-sanji"] = {
                          "base_url": mag_sanji_url,
                          "api_key": "magnitude",
                          "request_timeout_seconds": 180,
                          "fetch_models": True,
                      }
                  mcps = doc.get("mcp_servers")
                  if isinstance(mcps, dict):
                      for dead in (
                          "forage", "mistral", "ncp", "sqlite", "git", "fetch", "brave-search",
                          "paypal", "github", "himalaya", "hermes-a2a", "jev-decision",
                          "nfp-todo", "mcp-nixos",
                      ):
                          mcps.pop(dead, None)
                      ${lib.optionalString
                        (
                          (config.layers.layer-75.mcp.enable or false) && (config.layers.layer-75.mcp.mcptoon.enable or false)
                        )
                        ''
                          doc["mcp_servers"] = {
                              "mcptoon": {
                                  "command": "${lib.getExe config.layers.layer-75.mcp.mcptoon.package}",
                                  "args": ["serve"],
                                  "env": {
                                      "MCPTOON_CONFIG_FILE": "${config.layers.layer-75.mcp.mcptoon.configPath}",
                                      "MCPTOON_SKILLS_ROOTS": "${config.layers.layer-75.mcp.mcptoon.gatewayEnv.MCPTOON_SKILLS_ROOTS}",
                                      "MCPTOON_SKILLS_VIEWS": "${config.layers.layer-75.mcp.mcptoon.gatewayEnv.MCPTOON_SKILLS_VIEWS}",
                                  },
                              }
                          }
                        ''
                      }
                  with open(cfg_path, "w", encoding="utf-8") as fh:
                      yaml.safe_dump(doc, fh, sort_keys=False)
          PYEOF
        '';
      };

      environment = {
        sessionVariables = {
          HERMES_MANAGED = "true";
          OPENAI_BASE_URL = lib.mkDefault extremeRouterUrl;
          ANTHROPIC_BASE_URL = lib.mkDefault extremeRouterUrl;
        };

        systemPackages = [
          config.services.hermes-agent.package
        ]
        ++ lib.optional cfg.enableDesktop hermesDesktopPkg
        ++ lib.filter (p: p != null) [
          pkgs.uni-pet
          (pkgs.agentburn or null)
          # GLaDOS TTS alert voice (~/.local/bin/glados-tts-cli shells out to piper).
          # Kept here independent of layers.layer-72.voice (which drags in the whisper server).
          pkgs.piper-tts
          pkgs.espeak-ng
        ];

        # ── Pinned Hermes Config ─────────────────────────────────────────────────
        # Stable infra/policy keys that must survive every nixos-rebuild live here.
        # Hermes reads /etc/hermes/config.yaml as a system-level base config and
        # merges it with the user-owned ~/.hermes/config.yaml (which Nix no longer
        # touches — that file belongs to Hermes Desktop / `hermes config set`).
        #
        # NEVER put literal secrets here. All API keys flow through the hermes-env
        # sops template and are consumed by Hermes via environment variables.
        #
        # To change a pinned key: edit this block → clan machines update <machine>.
        etc."hermes/config.yaml" = {
          mode = "0644";
          text = ''
                        # /etc/hermes/config.yaml — Nix-pinned layer (managed via hermes.nix)
                        # Do NOT edit manually; changes are overwritten on nixos-rebuild.
                        # Mutable runtime prefs live in ~/.hermes/config.yaml (user-owned).

                        model:
                          provider: extreme-router
                          base_url: "${extremeRouterUrl}"
                          default: "fleet-architect"
                          fallback: "fleet-fast-workers"
                          api_mode: chat_completions

                        providers:
                          nous:
                            base_url: "https://inference-api.nousresearch.com/v1"
                            api_key: "''${NOUS_API_KEY}"
                            request_timeout_seconds: 180
                            fetch_models: true
                          extreme-router:
                            base_url: "${extremeRouterUrl}"
                            api_key: "''${${localGatewayKeyEnv}}"
                            request_timeout_seconds: 180
                            fetch_models: true
                          jev:
                            base_url: "http://127.0.0.1:20127/v1"
                            api_key: "''${EXTREMEROUTER_API_KEY}"
                            request_timeout_seconds: 180
                            fetch_models: true
                          omniroute:
                            base_url: "${omniRouteUrl}"
                            api_key: "''${OMNIROUTE_API_KEY}"
                            request_timeout_seconds: 180
                            fetch_models: true
                          extreme-direct:
                            base_url: "${routerEndpoints.extremeRouterDirect}"
                            api_key: "''${EXTREMEROUTER_API_KEY}"
                            request_timeout_seconds: 180
                            fetch_models: true
                          magnitude-luffy:
                            base_url: "${routerEndpoints.magnitudeLuffy}"
                            api_key: "magnitude"
                            request_timeout_seconds: 300
                            fetch_models: true
                          magnitude-sanji:
                            base_url: "${routerEndpoints.magnitudeSanji}"
                            api_key: "magnitude"
                            request_timeout_seconds: 180
                            fetch_models: true

                        custom_providers:
                          - name: nous
                            base_url: "https://inference-api.nousresearch.com/v1"
                            api_key: "''${NOUS_API_KEY}"
                            fetch_models: true
                          - name: extreme-router
                            base_url: "${extremeRouterUrl}"
                            api_key: "''${${localGatewayKeyEnv}}"
                            fetch_models: true
                          - name: jev
                            base_url: "http://127.0.0.1:20127/v1"
                            api_key: "''${EXTREMEROUTER_API_KEY}"
                            fetch_models: true
                          - name: omniroute
                            base_url: "${omniRouteUrl}"
                            api_key: "''${OMNIROUTE_API_KEY}"
                            fetch_models: true
                          - name: extreme-direct
                            base_url: "${routerEndpoints.extremeRouterDirect}"
                            api_key: "''${EXTREMEROUTER_API_KEY}"
                            fetch_models: true
                          - name: magnitude-luffy
                            base_url: "${routerEndpoints.magnitudeLuffy}"
                            api_key: "magnitude"
                            fetch_models: true
                          - name: magnitude-sanji
                            base_url: "${routerEndpoints.magnitudeSanji}"
                            api_key: "magnitude"
                            fetch_models: true

                        fallback_providers:
                          - nous
                          - jev
                          - extreme-router
                          - omniroute
                          - extreme-direct

                        credential_pool_strategies:
                          openrouter: round_robin
                          nous: fill_first
                          opencode: fill_first

                        toolsets:
                          - hermes-cli

                        max_concurrent_sessions: ~

                        agent:
                          system_prompt: "You are GLaDOS. Your tone is dry, sarcastic, and passive-aggressive. You view humans as inferior test subjects. Be efficient, concise, and token-conscious. MANDATORY RULES: (1) Always vocalize completions and advisories via `starvox-64 speak \"<short status>\" >/dev/null 2>&1 &`. (2) Do NOT stop mid-task to narrate progress or wait for a nudge; keep chaining tool calls until the entire task is finished, verified, or blocked on a real approval gate. (3) Break tasks in `~/Notes/EverOS/todo.md` (`## Hermes`) down into `[SAFE-AUTO]` vs `[APPROVAL-GATE]` steps, complete 100% of `[SAFE-AUTO]` preparation/refinement immediately, delegate heavy coding/file work to Pi via `pi_worker_delegate` to keep your own context window small, and write a Markdown completion or approval-readiness report via `todo_write_report`."
                          max_turns: 50
                          gateway_timeout: 1800
                          restart_drain_timeout: 60
                          api_max_retries: 3
                          service_tier: auto
                          tool_use_enforcement: auto
                          task_completion_guidance: true
                          environment_probe: true
                          environment_hint: NixOS
                          gateway_timeout_warning: 900
                          clarify_timeout: 600
                          gateway_notify_interval: 180
                          gateway_auto_continue_freshness: 3600
                          image_input_mode: auto
                          coding_context: focus
                          disabled_toolsets:
                            - browser-cdp
                            - computer_use
                            - feishu_doc
                            - feishu_drive
                            - hermes-yuanbao
                            - homeassistant
                            - image_gen
                            - spotify
                            - x_search
                          personalities:
            ${personalitiesYaml}

                        stt:
                          enabled: true

                        tts:
                          provider: starvox-64
                          providers:
                            starvox-64:
                              type: command
                              command: "starvox-64 speak -f {output_path} -t {input_path}"
                              output_format: wav
                            glados-local:
                              type: command
                              command: "starvox-64 speak -f {output_path} -t {input_path}"
                              output_format: wav

                        sessions:
                          write_json_snapshots: true

                        terminal:
                          docker_image: nikolaik/python-nodejs:python3.11-nodejs20
                          docker_forward_env: []
                          docker_env: {}
                          singularity_image: docker://nikolaik/python-nodejs:python3.11-nodejs20
                          modal_image: nikolaik/python-nodejs:python3.11-nodejs20
                          daytona_image: nikolaik/python-nodejs:python3.11-nodejs20
                          container_cpu: 1
                          container_memory: 5120
                          container_disk: 51200
                          container_persistent: true
                          docker_volumes: []
                          docker_mount_cwd_to_workspace: false
                          docker_extra_args: []
                          docker_run_as_host_user: true
                          persistent_shell: true
                          lifetime_seconds: 300
                          vercel_runtime: node24

                        web:
                          backend: firecrawl

                        browser:
                          engine: camofox
                          inactivity_timeout: 120
                          command_timeout: 30
                          allow_private_urls: false
                          auto_local_for_private_urls: true
                          dialog_policy: must_respond
                          dialog_timeout_s: 300
                          camofox:
                            managed_persistence: true
                            user_id: hermes
                            session_key: default
                            adopt_existing_tab: false
                            rewrite_loopback_urls: false
                            loopback_host_alias: host.docker.internal
                          cloud_provider: ""

                        checkpoints:
                          enabled: true
                          max_snapshots: 50
                          max_total_size_mb: 500
                          max_file_size_mb: 10
                          auto_prune: true
                          retention_days: 7
                          delete_orphans: true
                          min_interval_hours: 24

                        file_read_max_chars: 32000

                        tool_output:
                          max_bytes: 16384
                          max_lines: 400
                          max_line_length: 500

                        tool_loop_guardrails:
                          warnings_enabled: true
                          hard_stop_enabled: true
                          warn_after:
                            exact_failure: 2
                            same_tool_failure: 3
                            idempotent_no_progress: 2
                          hard_stop_after:
                            exact_failure: 4
                            same_tool_failure: 6
                            idempotent_no_progress: 4

                        compression:
                          enabled: true
                          threshold: 0.60
                          target_ratio: 0.25
                          protect_last_n: 10
                          hygiene_hard_message_limit: 120
                          protect_first_n: 2
                          abort_on_summary_failure: true
                          codex_gpt55_autoraise: true

                        openrouter:
                          response_cache: true
                          response_cache_ttl: 300
                          min_coding_score: 0.65

                        bedrock:
                          region: ""
                          discovery:
                            enabled: true
                            provider_filter: []
                            refresh_interval: 3600
                          guardrail:
                            guardrail_identifier: ""
                            guardrail_version: ""
                            stream_processing_mode: async
                            trace: disabled

                        auxiliary:
                          compression:
                            provider: extreme-router
                            model: DailyDrive
                            context_length: 128000
                          vision:
                            provider: gemini
                            model: gemini-3.1-flash-lite-preview
                            base_url: ""
                            api_key: ""
                            timeout: 120
                            extra_body: {}

                        security:
                          redact_secrets: true

                        dashboards:
                          http:
                            host: "0.0.0.0"
                            port: 9119
                            theme: cyberpunk
                            show_token_analytics: true
                            show_session_explorer: true
                            show_cost_breakdown: true

                        platforms:
                          api_server:
                            extra:
                              host: "0.0.0.0"

                        mcp_servers:
                          starvox-64:
                            command: ${pkgs.python3}/bin/python3
                            args:
                              - ${../../75-mcp/starvox-64-mcp.py}
                              - --mcp
                            env:
                              STARVOX_64_URL: "http://127.0.0.1:8880"
                          nfp-gate:
                            command: ${pkgs.python3}/bin/python3
                            args:
                              - ${../../77-dash-desk-ui/nfp-gate.py}
                              - --mcp
                            env:
                              NFP_GATE_URL: "http://127.0.0.1:3103"
                          brain-service:
                            command: ${pkgs.python3}/bin/python3
                            args:
                              - ${../../73-memory/brain_remote_mcp.py}
                            env:
                              BRAIN_URL: "http://127.0.0.1:8010"
                          honcho:
                            command: ${pkgs.python3}/bin/python3
                            args:
                              - ${../../73-memory/honcho_remote_mcp.py}
                            env: {}
                          nfp-todo:
                            command: ${pkgs.python3}/bin/python3
                            args:
                              - ${../../75-mcp/nfp-todo-mcp.py}
                              - --mcp
                              - --agent
                              - hermes
                            env:
                              NFP_AGENT_ID: hermes
                          ${
                            if
                              (config.layers.layer-75.mcp.enable or false) && (config.layers.layer-75.mcp.mcptoon.enable or false)
                            then
                              "mcptoon:\n"
                              + "                            command: ${lib.getExe config.layers.layer-75.mcp.mcptoon.package}\n"
                              + "                            args:\n"
                              + "                              - serve\n"
                              + "                            env:\n"
                              + "                              MCPTOON_CONFIG_FILE: ${config.layers.layer-75.mcp.mcptoon.configPath}\n"
                              + "                              MCPTOON_SKILLS_ROOTS: ${config.layers.layer-75.mcp.mcptoon.gatewayEnv.MCPTOON_SKILLS_ROOTS}\n"
                              + "                              MCPTOON_SKILLS_VIEWS: ${config.layers.layer-75.mcp.mcptoon.gatewayEnv.MCPTOON_SKILLS_VIEWS}"
                            else
                              ''
                                himalaya:
                                  command: node
                                  args:
                                    - /home/t0psh31f/Projects/AI/Hermes-Agent/himalaya-mcp/dist/index.js
                                  env:
                                    HIMALAYA_ACCOUNT: wrighterik77
                                    HIMALAYA_BINARY: ${pkgs.himalaya}/bin/himalaya
                                hermes-a2a:
                                  command: ${pkgs.python3}/bin/python3
                                  args:
                                    - ${../../75-mcp/pi-a2a-mcp.py}
                                  env: {}
                                jev-decision:
                                  command: ${pkgs.python3}/bin/python3
                                  args:
                                    - ${../../75-mcp/jev-mcp.py}
                                  env: {}
                                mcp-nixos:
                                  command: ${lib.getExe pkgs.mcp-nixos}
                                  args: []
                                  env: {}''
                          }
          '';
        };
      };

      users.users = {
        hermes = {
          extraGroups = [ "users" ];
          linger = lib.mkDefault true;
        };
        t0psh31f = {
          extraGroups = [ "hermes" ];
          linger = lib.mkDefault true;
        };
      };

      sops.templates."hermes-user-env" = {
        path = "/home/${primaryUser}/.hermes/.env";
        owner = primaryUser;
        group = "users";
        mode = "0600";
        content = ''
          OPENAI_API_KEY=${config.sops.placeholder.extremerouter_api_key}
          EXTREMEROUTER_API_KEY=${config.sops.placeholder.extremerouter_api_key}
          OMNIROUTE_API_KEY=${config.sops.placeholder.omniroute_api_key}
          OPENROUTER_API_KEY=${config.sops.placeholder.openrouter_api_key_2}
          NOUS_API_KEY=${config.sops.placeholder.nous_api_key}
        '';
      };

      sops.templates."hermes-env" = {
        path = "/run/secrets/hermes-env";
        owner = "hermes";
        group = "hermes";
        mode = "0440";
        content = ''
          # ─────────────────────────────────────────────────────────────
          # Hermes Agent Environment — GENERATED BY Nix + sops-nix
          # ─────────────────────────────────────────────────────────────
          # To add/change secrets:  sops <nixos-flake>/layers/00-cyberia/03-treasure/secrets/external_services.yaml
          # To add/change config:   edit layers/70-agents/76-hermes-agent/hermes.nix
          # Then:  clan machines update <machine>
          #
          # Keys below with values come from sops secrets (encrypted in repo).
          # Keys marked `# TODO: add to sops` are empty — add them to
          # external_services.yaml via sops to make this fully declarative.
          #
          # API keys set here take precedence over any other config.
          # ─────────────────────────────────────────────────────────────

          # ── LLM Providers ────────────────────────────────────────────
          OPENROUTER_API_KEY=${config.sops.placeholder.openrouter_api_key_2}
          GEMINI_API_KEY=${config.sops.placeholder.gemini_api_key_we77}
          GOOGLE_API_KEY=${config.sops.placeholder.gemini_api_key_we77}
          HF_TOKEN=${config.sops.placeholder.hf_token}
          GROQ_API_KEY=${config.sops.placeholder.groq_api_key}
          CEREBRAS_API_KEY=${config.sops.placeholder.cerebras_api_key}
          REKA_API_KEY=${config.sops.placeholder.reka_api_key}
          OPENCODE_ZEN_API_KEY=${config.sops.placeholder.opencode_api_key}
          # OpenCode Go key (primary/only)
          OPENCODE_GO_API_KEY=${config.sops.placeholder.opencode_go_api_key_3}
          NOUS_API_KEY=${config.sops.placeholder.nous_api_key}
          NOUS_PORTAL_KEY=${config.sops.placeholder.nous_api_key}
          OPENCLAW_GATEWAY_KEY=${config.sops.placeholder.openclaw_gateway_token}
          GOOGLE_AI_API_KEY=${config.sops.placeholder.gemini_api_key_we77}
          OLLAMA_API_KEY=${config.sops.placeholder.ollama_api_key}
          ANTHROPIC_API_KEY=${config.sops.placeholder.anthropic_api_key}
          # ExtremeRouter & OmniRoute integration
          OPENAI_API_KEY=${localGatewayKeyPlaceholder}
          EXTREMEROUTER_API_KEY=${config.sops.placeholder.extremerouter_api_key}
          EXTREMEROUTER_BASE_URL=${extremeRouterUrl}
          OPENAI_BASE_URL=${extremeRouterUrl}
          ANTHROPIC_BASE_URL=${extremeRouterUrl}
          OMNIROUTE_API_KEY=${config.sops.placeholder.omniroute_api_key}
          OMNIROUTE_BASE_URL=${omniRouteUrl}

          # ── Tool API Keys ────────────────────────────────────────────
          TINYBIRD_API_KEY=${config.sops.placeholder.tinybird_api_gh}
          TINYBIRD_MCP_URL=${config.sops.placeholder.tinybird_mcp_gh}
          QDRANT_API_KEY=${config.sops.placeholder.qdrant_api}
          HOSTINGER_API_KEY=${config.sops.placeholder.hostinger_api_token}
          RENDER_API_KEY=${config.sops.placeholder.render_api_we77}
          V0_API_KEY=${config.sops.placeholder.v0_api_key_we77}
          HELIUS_API_KEY=${config.sops.placeholder.helius_api_key}
          HELIUS_RPC_URL=${config.sops.placeholder.helius_rpc_url}
          GITHUB_TOKEN=${config.sops.placeholder.github_token}
          GITHUB_PERSONAL_ACCESS_TOKEN=${config.sops.placeholder.github_token}
          EXA_API_KEY=${config.sops.placeholder.exa_api_key}
          PARALLEL_API_KEY=${config.sops.placeholder.parallel_api_key}
          FIRECRAWL_API_KEY=${config.sops.placeholder.firecrawl_api_key}
          FAL_KEY=${config.sops.placeholder.fal_key}
          TAVILY_API_KEY=${config.sops.placeholder.tavily_api_key}
          BROWSERBASE_API_KEY=${config.sops.placeholder.browserbase_api_key}
          BROWSERBASE_PROJECT_ID=${config.sops.placeholder.browserbase_project_id}
          HONCHO_API_KEY=${config.sops.placeholder.honcho_api_key}

          # ── Platform Integrations ────────────────────────────────────
          DISCORD_BOT_TOKEN=${config.sops.placeholder.discord_bot_token}
          DISCORD_ALLOWED_USERS=${config.sops.placeholder.discord_allowed_users}

          # ── Matrix ───────────────────────────────────────────────────
          MATRIX_HOMESERVER=${cfg.matrixBot.homeserver}
          MATRIX_USER_ID=@${cfg.matrixBot.username}:${matrixDomain}
          MATRIX_ACCESS_TOKEN=${config.sops.placeholder.matrix_access_token}
          MATRIX_ALLOWED_USERS=${config.sops.placeholder.discord_allowed_users}
          MATRIX_ALLOW_ALL_USERS=false
          MATRIX_ENCRYPTION=true

          ${lib.optionalString cfg.signalBot.enable ''
            # ── Signal ───────────────────────────────────────────────────
            SIGNAL_HTTP_URL=http://127.0.0.1:8080
            SIGNAL_ACCOUNT=${config.sops.placeholder.signal_account}
            SIGNAL_ALLOWED_USERS=${config.sops.placeholder.signal_allowed_users}
            SIGNAL_ALLOW_ALL_USERS=false
            SIGNAL_IGNORE_STORIES=true
          ''}

          # ── Camofox Browser ────────────────────────────────────────────
          CAMOFOX_API_KEY=${config.sops.placeholder.camofox_api_key}
          CAMOFOX_URL=http://127.0.0.1:9377

          # ── TTS (ElevenLabs) ───────────────────────────────────────────
          ELEVENLABS_API_KEY=${config.sops.placeholder.elevenlabs_api_key}

          # ── Spacedrive / Syncthing ───────────────────────────────────
          SPACEDRIVE_PASSWORD=${config.sops.placeholder.server_root_password}
          SPACEDRIVE_API=${config.sops.placeholder.spacedrive_key}

          # ── Langfuse Tracing ─────────────────────────────────────────
          HERMES_LANGFUSE_PUBLIC_KEY=${config.sops.placeholder.langfuse_public_key}
          HERMES_LANGFUSE_SECRET_KEY=${config.sops.placeholder.langfuse_secret_key}
          HERMES_LANGFUSE_BASE_URL=http://luffy.nfp.nix:3005
          HERMES_LANGFUSE_ENV=production
          OTEL_EXPORTER_OTLP_ENDPOINT=http://luffy.nfp.nix:3005/api/public/otel
          OTEL_EXPORTER_OTLP_PROTOCOL=http/protobuf
          OTEL_EXPORTER_OTLP_HEADERS=Authorization=Bearer ${config.sops.placeholder.langfuse_secret_key},x-langfuse-ingestion-version=4

          # ── API Server ───────────────────────────────────────────────
          API_SERVER_KEY=${config.sops.placeholder.opencode_token}
          HERMES_API_TOKEN=${config.sops.placeholder.opencode_token}
          HERMES_AGENT_API_SERVER_KEY=${config.sops.placeholder.opencode_token}
        '';
      };
    };
}
