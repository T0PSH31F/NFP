# Tier: 20-services / 25-data
# Module: aifiles-pipeline.nix
# Purpose: Declarative two-stage file organization pipeline using jjuliano/aifiles (LLM triage)
#          and beets / Calibre / Arr-stack handoff on luffy.
{
  config,
  lib,
  pkgs,
  ...
}:
with lib;
let
  cfg = config.layers.layer-20.services.data.aifiles-pipeline;
  user = config.layers.meta.primaryUser or "t0psh31f";
  homeDir = "/home/${user}";

  allowedCategories = [
    ".backgrounds"
    ".cursors"
    ".icons"
    ".themes"
    "Agents"
    "Assets"
    "Appimg_Flatpak"
    "Database"
    "Notes"
    "OS"
    "Programs"
    "Projects"
    "Calibre"
    "Mobile/chopper"
    "Games"
    "Inbox"
    "Courses"
    "Library/Fiction"
    "Library/Non-Fiction/Technology/AI"
    "Library/Non-Fiction/Technology/AI Agents"
    "Library/Non-Fiction/Technology/Programming"
    ".personal"
    "Inbox/Docs"
    "Inbox/Music"
    "Inbox/Media"
  ];

  fieldsJson = builtins.toJSON {
    internal_file_category = {
      type = "string";
      enum = allowedCategories;
      description = "Strict target category for two-stage aifiles triage. Preserve leading dots and exact casing verbatim; never invent new top-level directories.";
    };
  };

  backlogTriageTemplate = builtins.toJSON {
    name = "backlog_triage_storage";
    description = "Backlog Triage (/storage) — dry-run / manual review first";
    basePath = cfg.storageRoot;
    naming = "{file_category_1}/{file_title}";
    case = "snake_case";
    autoOrganize = false;
    watch = false;
  };

  libraryDocsTemplate = builtins.toJSON {
    name = "library_and_docs_cleanup";
    description = "Library & Docs Cleanup (~/Documents)";
    basePath = "${homeDir}/Documents";
    naming = "{file_category_1}/{file_category_2}/{file_title}";
    case = "snake_case";
    autoOrganize = false;
    watch = false;
  };

  liveDownloadsTemplate = builtins.toJSON {
    name = "live_downloads_watcher";
    description = "Live Downloads Watcher (~/Downloads) — auto-organize disabled until dry-run verified";
    basePath = "${homeDir}/Downloads";
    naming = "{file_category_1}/{file_title}";
    case = "snake_case";
    autoOrganize = false;
    watch = true;
  };

  templatesIndexJson = builtins.toJSON {
    templates = [
      (builtins.fromJSON backlogTriageTemplate)
      (builtins.fromJSON libraryDocsTemplate)
      (builtins.fromJSON liveDownloadsTemplate)
    ];
  };

  defaultAifilesConfig = pkgs.writeText "aifiles-config" ''
    # jjuliano/aifiles configuration (declarative baseline; user edits preserved)
    # Local LLM endpoint (Ollama default). For llama-cpp-server, switch to:
    #   LLM_PROVIDER=openai
    #   LLM_BASE_URL=http://127.0.0.1:8091/v1
    LLM_PROVIDER=ollama
    LLM_BASE_URL=${cfg.llmBaseUrl}
    LLM_MODEL=${cfg.llmModel}

    # Strict structured JSON output and safe manual-approval defaults
    STRICT_JSON=true
    RESPONSE_FORMAT=json_object
    AUTO_ORGANIZE=false

    # Preserve version/revert history for aifiles filemanager (F6 re-analyze / revert)
    ENABLE_VERSION_HISTORY=true
    VERSION_HISTORY_DIR=${homeDir}/.aifiles/history
    MAX_VERSIONS=20

    # Strict taxonomy & templates paths
    FIELDS_FILE=${homeDir}/.aifiles/fields.json
    TEMPLATES_DIR=${homeDir}/.aifiles/templates
  '';

  defaultBeetsConfig = pkgs.writeText "beets-config.yaml" ''
    # Beets configuration (declarative baseline; user edits preserved)
    directory: ${cfg.musicDir}
    library: ${cfg.beetsLibrary}

    import:
      move: yes
      copy: no
      write: yes
      quiet: yes
      log: ${homeDir}/.local/share/beets/import.log

    asciify_paths: yes
    replace:
      '[\\/:*?"<>|]': _
      '^\.+': _
      '\s+': _
      '[^a-zA-Z0-9._/-]': _

    paths:
      default: %lower{$albumartist}/%if{$original_year,$original_year-%if{$original_month,$original_month,01}-%if{$original_day,$original_day,01},%if{$year,$year-01-01,0000-01-01}}-%lower{$album}/%if{$disc,disc-$disc/,}$track-%lower{$title}
      singleton: %lower{$artist}/singletons/%if{$year,$year-01-01,0000-01-01}-%lower{$title}
      comp: compilations/%if{$year,$year-01-01,0000-01-01}-%lower{$album}/%if{$disc,disc-$disc/,}$track-%lower{$artist}-%lower{$title}
  '';

  fieldsFile = pkgs.writeText "aifiles-fields.json" fieldsJson;
  backlogTemplateFile = pkgs.writeText "aifiles-template-backlog.json" backlogTriageTemplate;
  libraryTemplateFile = pkgs.writeText "aifiles-template-library.json" libraryDocsTemplate;
  downloadsTemplateFile = pkgs.writeText "aifiles-template-downloads.json" liveDownloadsTemplate;
  templatesIndexFile = pkgs.writeText "aifiles-templates.json" templatesIndexJson;

  # Helper to seed ~/.aifiles and ~/.config/beets without overwriting user edits
  aifilesInitScript = pkgs.writeShellScriptBin "aifiles-init-config" ''
    set -euo pipefail
    FORCE="''${1:-}"

    mkdir -p \
      "${homeDir}/.aifiles/templates" \
      "${homeDir}/.aifiles/history" \
      "${homeDir}/.config/beets" \
      "${homeDir}/.local/share/beets" \
      "${homeDir}/.local/bin"

    seed_file() {
      local src="$1"
      local dst="$2"
      if [ "$FORCE" = "--force" ] || [ ! -e "$dst" ]; then
        install -m 0644 "$src" "$dst"
      fi
    }

    seed_file "${defaultAifilesConfig}" "${homeDir}/.aifiles/config"
    seed_file "${fieldsFile}" "${homeDir}/.aifiles/fields.json"
    seed_file "${backlogTemplateFile}" "${homeDir}/.aifiles/templates/backlog_triage.json"
    seed_file "${libraryTemplateFile}" "${homeDir}/.aifiles/templates/library_and_docs.json"
    seed_file "${downloadsTemplateFile}" "${homeDir}/.aifiles/templates/live_downloads.json"
    seed_file "${templatesIndexFile}" "${homeDir}/.aifiles/templates.json"
    seed_file "${defaultBeetsConfig}" "${homeDir}/.config/beets/config.yaml"
  '';

  # User setup helper to install jjuliano/aifiles into ~/.local/share/aifiles-npm without unpinned npx in services
  aifilesSetupScript = pkgs.writeShellScriptBin "aifiles-setup" ''
    set -euo pipefail
    PREFIX="${homeDir}/.local/share/aifiles-npm"
    BIN_LINK="${homeDir}/.local/bin/aifiles"

    ${aifilesInitScript}/bin/aifiles-init-config "''${1:-}"

    mkdir -p "$PREFIX" "${homeDir}/.local/bin"
    echo "Installing/updating aifiles into $PREFIX using pinned system Node.js..."
    ${pkgs.nodejs}/bin/npm install --prefix "$PREFIX" --no-audit --no-fund aifiles
    ln -sf "$PREFIX/node_modules/.bin/aifiles" "$BIN_LINK"
    echo "aifiles installed at $BIN_LINK"
  '';

  # Wrapper used by systemd user units (never calls unpinned npx)
  aifilesRunner = pkgs.writeShellScriptBin "aifiles-run" ''
    set -euo pipefail
    export PATH="${
      lib.makeBinPath [
        pkgs.nodejs
        pkgs.pandoc
        pkgs.exiftool
        pkgs.poppler-utils
        pkgs.csvkit
        pkgs.ffmpeg
        pkgs.beets
        pkgs.coreutils
      ]
    }:$PATH"

    if [ -x "${homeDir}/.local/bin/aifiles" ]; then
      exec "${homeDir}/.local/bin/aifiles" "$@"
    elif [ -x "${homeDir}/.local/share/aifiles-npm/node_modules/.bin/aifiles" ]; then
      exec "${homeDir}/.local/share/aifiles-npm/node_modules/.bin/aifiles" "$@"
    else
      echo "aifiles binary not found. Run 'aifiles-setup' first to install it into ~/.local/share/aifiles-npm." >&2
      exit 1
    fi
  '';

  # Stage 2 handoff script: routes staged categories into beets, Paperless/Notes, Media, Calibre, and /storage/<TLD>
  handoffScript = pkgs.writeShellScriptBin "aifiles-handoff" ''
        set -euo pipefail
        export PATH="${
          lib.makeBinPath [
            pkgs.coreutils
            pkgs.findutils
            pkgs.beets
            pkgs.util-linux
            pkgs.python3
          ]
        }:$PATH"

        DRY_RUN=false
        if [ "''${1:-}" = "--dry-run" ] || [ "''${1:-}" = "-n" ]; then
          DRY_RUN=true
        fi

        STORAGE_ROOT="${cfg.storageRoot}"
        STAGING_ROOT="''${AIFILES_STAGING_ROOT:-$STORAGE_ROOT}"
        PAPERLESS_CONSUME="${cfg.paperlessConsumeDir}"
        MEDIA_INGEST="${cfg.mediaDir}"
        CALIBRE_INGEST="${cfg.calibreIngestDir}"

        run_cmd() {
          if [ "$DRY_RUN" = true ]; then
            echo "[DRY-RUN] $*"
          else
            "$@"
          fi
        }

        is_protected_dotdir() {
          case "$1" in
            .backgrounds|.cursors|.icons|.themes|.personal|.*)
              return 0
              ;;
            *)
              return 1
              ;;
          esac
        }

        standardize_calibre_name() {
          local filepath="$1"
          ${pkgs.python3}/bin/python3 - "$filepath" <<'PY'
    import os, re, sys

    path = sys.argv[1]
    base = os.path.basename(path)
    stem, ext = os.path.splitext(base)

    date_match = re.match(r'^\[(\d{4}(?:-\d{2}-\d{2})?)\]\s*(.+)$', stem)
    iso_date = date_match.group(1) if date_match else "0000-00-00"
    if len(iso_date) == 4:
        iso_date = f"{iso_date}-00-00"
    rest = date_match.group(2) if date_match else stem

    if " - " in rest:
        title_part, authors_part = rest.split(" - ", 1)
    elif "-" in rest:
        title_part, authors_part = rest.split("-", 1)
    elif "_" in rest:
        title_part, authors_part = rest.split("_", 1)
    else:
        title_part, authors_part = rest, "unknown"

    def to_snake(s):
        s = re.sub(r'[^a-zA-Z0-9]+', '_', s.strip().lower())
        return re.sub(r'_+', '_', s).strip('_')

    title_snake = to_snake(title_part) or "untitled"
    authors = [to_snake(a) for a in authors_part.split(",") if to_snake(a)]
    authors_snake = ",".join(authors) if authors else "unknown"

    print(f"[{iso_date}]{title_snake}-{authors_snake}{ext.lower()}")
    PY
        }

        move_tree_contents() {
          local src_dir="$1"
          local dst_dir="$2"
          [ -d "$src_dir" ] || return 0
          run_cmd mkdir -p "$dst_dir"
          find "$src_dir" -mindepth 1 -maxdepth 1 ! -name '.*' -print0 | while IFS= read -r -d "" item; do
            run_cmd mv -n "$item" "$dst_dir/"
          done
        }

        # 1. Never touch dot-directories (.backgrounds, .cursors, .icons, .themes, .personal)
        for dotdir in .backgrounds .cursors .icons .themes .personal; do
          if [ -e "$STAGING_ROOT/$dotdir" ]; then
            echo "[SKIP] Protected dot-directory left untouched: $STAGING_ROOT/$dotdir"
          fi
        done

        # 2. Inbox/Docs -> Paperless-ngx consume (if present) or /storage/Notes
        if [ -d "$STAGING_ROOT/Inbox/Docs" ]; then
          if [ -d "$PAPERLESS_CONSUME" ]; then
            echo "[ROUTE] Inbox/Docs -> $PAPERLESS_CONSUME"
            move_tree_contents "$STAGING_ROOT/Inbox/Docs" "$PAPERLESS_CONSUME"
          else
            echo "[ROUTE] Inbox/Docs -> $STORAGE_ROOT/Notes"
            move_tree_contents "$STAGING_ROOT/Inbox/Docs" "$STORAGE_ROOT/Notes"
          fi
        fi

        # 3. Inbox/Music -> beets quiet import pipeline
        if [ -d "$STAGING_ROOT/Inbox/Music" ] && [ -n "$(find "$STAGING_ROOT/Inbox/Music" -mindepth 1 -maxdepth 1 2>/dev/null)" ]; then
          echo "[ROUTE] Inbox/Music -> beet import -q"
          run_cmd beet import -q "$STAGING_ROOT/Inbox/Music"
        fi

        # 4. Inbox/Media -> /Vegapunk_Records/Media
        if [ -d "$STAGING_ROOT/Inbox/Media" ]; then
          echo "[ROUTE] Inbox/Media -> $MEDIA_INGEST"
          move_tree_contents "$STAGING_ROOT/Inbox/Media" "$MEDIA_INGEST"
        fi

        # 5. Calibre ebooks -> standardize to [YYYY-MM-DD]title_of_book-author_names.ext (lowercase snake_case) and ingest
        if [ -d "$STAGING_ROOT/Calibre" ]; then
          find "$STAGING_ROOT/Calibre" -type f ! -name '.*' -print0 | while IFS= read -r -d "" ebook; do
            new_name="$(standardize_calibre_name "$ebook")"
            if [ -d "$CALIBRE_INGEST" ]; then
              echo "[ROUTE] Calibre -> $CALIBRE_INGEST/$new_name"
              run_cmd mv -n "$ebook" "$CALIBRE_INGEST/$new_name"
            else
              dir_name="$(dirname "$ebook")"
              if [ "$(basename "$ebook")" != "$new_name" ]; then
                echo "[RENAME] Calibre -> $dir_name/$new_name"
                run_cmd mv -n "$ebook" "$dir_name/$new_name"
              fi
            fi
          done
        fi

        # 6. Everything else in staging -> exact matched /storage/<TLD> or Mobile/chopper
        if [ "$STAGING_ROOT" != "$STORAGE_ROOT" ] && [ -d "$STAGING_ROOT" ]; then
          for tld in Agents Assets Appimg_Flatpak Database Notes OS Programs Projects Games Inbox; do
            if [ -d "$STAGING_ROOT/$tld" ]; then
              echo "[ROUTE] $tld -> $STORAGE_ROOT/$tld"
              move_tree_contents "$STAGING_ROOT/$tld" "$STORAGE_ROOT/$tld"
            fi
          done
          if [ -d "$STAGING_ROOT/Mobile/chopper" ]; then
            echo "[ROUTE] Mobile/chopper -> $STORAGE_ROOT/Mobile/chopper"
            move_tree_contents "$STAGING_ROOT/Mobile/chopper" "$STORAGE_ROOT/Mobile/chopper"
          fi
        fi
  '';
in
{
  options.layers.layer-20.services.data.aifiles-pipeline = {
    enable = mkEnableOption "jjuliano/aifiles + beets two-stage file organization pipeline";

    storageRoot = mkOption {
      type = types.str;
      default = "/storage";
      description = "Primary storage root for backlog triage and non-media TLDs.";
    };

    musicDir = mkOption {
      type = types.str;
      default = "/Vegapunk_Records/Music";
      description = "Beets managed music library directory.";
    };

    beetsLibrary = mkOption {
      type = types.str;
      default = "/storage/Database/beets_music.db";
      description = "Path to the beets SQLite library database.";
    };

    mediaDir = mkOption {
      type = types.str;
      default = "/Vegapunk_Records/Media";
      description = "Arr stack / Jellyfin media ingest directory.";
    };

    calibreIngestDir = mkOption {
      type = types.str;
      default = "/Vegapunk_Records/Calibre/cwa-ingest";
      description = "Calibre-Web Automated ingest directory.";
    };

    paperlessConsumeDir = mkOption {
      type = types.str;
      default = "/storage/Paperless/consume";
      description = "Paperless-ngx consume directory (falls back to /storage/Notes if absent).";
    };

    llmBaseUrl = mkOption {
      type = types.str;
      default = "http://127.0.0.1:11434";
      description = "Local LLM base URL for aifiles (Ollama default; or http://127.0.0.1:8091/v1 for llama-cpp-server).";
    };

    llmModel = mkOption {
      type = types.str;
      default = "qwen3:4b";
      description = "Local LLM model name for aifiles classification.";
    };
  };

  config = mkIf cfg.enable {
    environment.systemPackages = with pkgs; [
      pandoc
      exiftool
      poppler-utils
      csvkit
      beets
      ffmpeg
      nodejs
      aifilesInitScript
      aifilesSetupScript
      aifilesRunner
      handoffScript
    ];

    # Seed user configuration files once on boot/activation without overwriting user edits
    system.userActivationScripts.aifiles-pipeline-init = {
      text = ''
        if [ "$(id -un)" = "${user}" ]; then
          ${aifilesInitScript}/bin/aifiles-init-config
        fi
      '';
    };

    # Opt-in user services (wantedBy = [] until dry-run verification is complete)
    systemd.user.services.aifiles-watch = {
      description = "aifiles Live Downloads Watcher (auto-organize disabled until verified)";
      wantedBy = [ ];
      serviceConfig = {
        Type = "simple";
        ExecStart = "${aifilesRunner}/bin/aifiles-run watch ${homeDir}/Downloads";
        Restart = "on-failure";
        RestartSec = "15s";
      };
    };

    systemd.user.services.aifiles-handoff = {
      description = "Stage 2 Handoff (beets, Calibre, Paperless/Notes, Media, /storage TLDs)";
      wantedBy = [ ];
      serviceConfig = {
        Type = "oneshot";
        ExecStart = "${pkgs.util-linux}/bin/flock -n /run/user/%U/aifiles-handoff.lock ${handoffScript}/bin/aifiles-handoff";
        Nice = 10;
        IOSchedulingClass = "idle";
      };
    };

    systemd.user.timers.aifiles-handoff = {
      description = "Periodic Stage 2 aifiles-handoff Timer (manual opt-in)";
      wantedBy = [ ];
      timerConfig = {
        OnCalendar = "*:0/15";
        RandomizedDelaySec = "30s";
        Persistent = true;
      };
    };
  };
}
