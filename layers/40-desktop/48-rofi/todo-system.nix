{
  config,
  lib,
  pkgs,
  osConfig ? config,
  ...
}:

let
  cfg =
    if
      (osConfig ? layers)
      && (osConfig.layers ? layer-79)
      && (osConfig.layers.layer-79 ? skills)
      && (osConfig.layers.layer-79.skills ? todo-system)
    then
      osConfig.layers.layer-79.skills.todo-system
    else
      { enable = false; };
  user = osConfig.layers.meta.primaryUser or "t0psh31f";
  userHome = "/home/${user}";
  todoBackend = ../../70-agents/75-mcp/nfp-todo-mcp.py;
  pythonBin = "${pkgs.python3}/bin/python3";
  rofiBin = "${pkgs.rofi}/bin/rofi";
  jqBin = "${pkgs.jq}/bin/jq";

  # Rofi multi-repo & multi-agent to-do launcher, chat bridge & quick-add popup
  rofi-todo = pkgs.writeShellScriptBin "rofi-todo" ''
    set -euo pipefail

    TODO_FILE="''${TODO_FILE:-$HOME/Notes/EverOS/todo.md}"
    EDITOR_CMD="''${EDITOR:-nvim}"

    "${pythonBin}" "${todoBackend}" --file "$TODO_FILE" init >/dev/null

    open_url() {
      local url="$1"
      if command -v brave >/dev/null 2>&1; then
        brave --app="$url" >/dev/null 2>&1 &
      else
        xdg-open "$url" >/dev/null 2>&1 &
      fi
    }

    quick_add_prompt() {
      local default_tag="''${1:-}"
      local new_task
      new_task=$("${rofiBin}" -dmenu -i -p "Quick Add (@agent #project, e.g. @agy #nfp ...):" -filter "$default_tag" -theme-str 'window {width: 54%; listview {lines: 0;}}') || true
      if [ -n "''${new_task:-}" ]; then
        local res proj
        res=$("${pythonBin}" "${todoBackend}" --file "$TODO_FILE" --agent erik add --cwd "$PWD" "$new_task" 2>/dev/null || echo '{}')
        proj=$(echo "$res" | "${jqBin}" -r '.project_title // "EverOS"')
        if command -v notify-send >/dev/null 2>&1; then
          notify-send -a "NFP Todo" "Task Filed [$proj]" "$new_task" >/dev/null 2>&1 || true
        fi
      fi
    }

    chat_about_task() {
      local proj="$1"
      local sec="$2"
      local desc="$3"
      while true; do
        local msg
        msg=$("${rofiBin}" -dmenu -i -p "Chat [$proj / $sec]:" -theme-str 'window {width: 60%; listview {lines: 0;}}') || true
        [ -z "''${msg:-}" ] && return 0

        if command -v notify-send >/dev/null 2>&1; then
          notify-send -a "NFP Todo" "Dispatching to @$sec..." "$msg" >/dev/null 2>&1 || true
        fi

        local res reply
        res=$("${pythonBin}" "${todoBackend}" --file "$TODO_FILE" chat --project "$proj" --section "$sec" --message "$msg" "$desc" 2>/dev/null || echo '{}')
        reply=$(echo "$res" | "${jqBin}" -r '.reply // "Message saved to task thread."')

        if command -v notify-send >/dev/null 2>&1; then
          notify-send -a "@$sec ($proj)" "Task Reply" "$(echo "$reply" | cut -c1-240)" >/dev/null 2>&1 || true
        fi

        local follow
        follow=$(printf '%s\n' "💬 Send Another Message" "🖥️ Open Interactive CLI (Ghostty)" "🌐 Open Web Board (:8765)" "⬅ Back" | "${rofiBin}" -dmenu -i -mesg "$(echo "$reply" | cut -c1-420)" -p "Reply Actions:" -theme-str 'window {width: 64%;}') || true
        case "''${follow:-}" in
          "💬 Send Another Message")
            continue
            ;;
          "🖥️ Open Interactive CLI"*)
            "${pythonBin}" "${todoBackend}" --file "$TODO_FILE" launch --project "$proj" --section "$sec" "$desc" >/dev/null 2>&1 || true
            exit 0
            ;;
          "🌐 Open Web Board"*)
            open_url "http://127.0.0.1:8765"
            exit 0
            ;;
          *)
            return 0
            ;;
        esac
      done
    }

    task_action_menu() {
      local proj="$1"
      local sec="$2"
      local desc="$3"

      local inspect_json cur_status target_file
      inspect_json=$("${pythonBin}" "${todoBackend}" --file "$TODO_FILE" inspect --project "$proj" --section "$sec" "$desc" 2>/dev/null || echo '{"actions":[],"task":{"status":" "}}')
      cur_status=$(echo "$inspect_json" | "${jqBin}" -r '.task.status // " "')
      target_file=$(echo "$inspect_json" | "${jqBin}" -r '.task.file // ""')
      [ -n "$target_file" ] || target_file="$TODO_FILE"

      local action_items=()
      action_items+=("💬 Chat with Agent about Task...")
      action_items+=("🖥️ Open Interactive Agent Session (Ghostty)")

      local targets_raw
      targets_raw=$(echo "$inspect_json" | "${jqBin}" -r '.actions[]? | "\(.label)\t\(.type)\t\(.target)"')

      local target_entries=()
      if [ -n "$targets_raw" ]; then
        while IFS= read -r line; do
          [ -n "$line" ] && target_entries+=("$line")
        done <<< "$targets_raw"
      fi

      for entry in "''${target_entries[@]}"; do
        local lbl
        lbl=$(echo "$entry" | cut -f1)
        action_items+=("$lbl")
      done

      if [ "$cur_status" = "x" ]; then
        action_items+=("🔄 Re-Open Task (mark [ ])")
      else
        action_items+=("✓ Mark Completed ([x])")
        if [ "$cur_status" != ">" ]; then
          action_items+=("▶ Mark In-Progress / Review ([>])")
        else
          action_items+=("☐ Mark as Open ([ ])")
        fi
      fi

      action_items+=("📦 Move Task to Project Repo...")
      action_items+=("🤖 Reassign to Agent...")
      action_items+=("📝 Open Todo File in Editor")
      action_items+=("🗑️ Delete Task")
      action_items+=("⬅ Back to Task List")

      local short_desc
      short_desc=$(echo "$desc" | cut -c1-48)
      [ ''${#desc} -gt 48 ] && short_desc="''${short_desc}..."

      local action_choice
      action_choice=$(printf '%s\n' "''${action_items[@]}" | "${rofiBin}" -dmenu -i -p "Action [$proj/$sec]: $short_desc" -theme-str 'window {width: 62%;}') || true

      [ -z "''${action_choice:-}" ] || [ "$action_choice" = "⬅ Back to Task List" ] && return 0

      for entry in "''${target_entries[@]}"; do
        local lbl t_type target
        lbl=$(echo "$entry" | cut -f1)
        t_type=$(echo "$entry" | cut -f2)
        target=$(echo "$entry" | cut -f3)

        if [ "$action_choice" = "$lbl" ]; then
          case "$t_type" in
            url)
              open_url "$target"
              exit 0
              ;;
            file)
              if command -v ghostty >/dev/null 2>&1; then
                ghostty -e "$EDITOR_CMD" "$target" >/dev/null 2>&1 &
              else
                xdg-open "$target" >/dev/null 2>&1 &
              fi
              exit 0
              ;;
            dir)
              if command -v dolphin >/dev/null 2>&1; then
                dolphin "$target" >/dev/null 2>&1 &
              elif command -v ghostty >/dev/null 2>&1; then
                ghostty --working-directory="$target" >/dev/null 2>&1 &
              else
                xdg-open "$target" >/dev/null 2>&1 &
              fi
              exit 0
              ;;
          esac
        fi
      done

      case "$action_choice" in
        "💬 Chat with Agent"*)
          chat_about_task "$proj" "$sec" "$desc"
          ;;
        "🖥️ Open Interactive Agent Session"*)
          "${pythonBin}" "${todoBackend}" --file "$TODO_FILE" launch --project "$proj" --section "$sec" "$desc" >/dev/null 2>&1 || true
          exit 0
          ;;
        "✓ Mark Completed"*)
          "${pythonBin}" "${todoBackend}" --file "$TODO_FILE" --agent erik toggle --project "$proj" --section "$sec" "$desc" --state x >/dev/null || true
          ;;
        "🔄 Re-Open Task"*)
          "${pythonBin}" "${todoBackend}" --file "$TODO_FILE" --agent erik toggle --project "$proj" --section "$sec" "$desc" --state " " >/dev/null || true
          ;;
        "▶ Mark In-Progress"*)
          "${pythonBin}" "${todoBackend}" --file "$TODO_FILE" --agent erik toggle --project "$proj" --section "$sec" "$desc" --state ">" >/dev/null || true
          ;;
        "☐ Mark as Open"*)
          "${pythonBin}" "${todoBackend}" --file "$TODO_FILE" --agent erik toggle --project "$proj" --section "$sec" "$desc" --state " " >/dev/null || true
          ;;
        "📦 Move Task to Project Repo...")
          local target_proj
          target_proj=$(printf '%s\n' "nfp" "everos" "jarvis" "streaming-liberation" | "${rofiBin}" -dmenu -i -p "Move to Project:" -theme-str 'window {width: 28%;}') || true
          if [ -n "''${target_proj:-}" ]; then
            "${pythonBin}" "${todoBackend}" --file "$TODO_FILE" --agent erik reassign --from-project "$proj" --from-section "$sec" --to-project "$target_proj" "$desc" >/dev/null || true
          fi
          ;;
        "🤖 Reassign to Agent...")
          local target_agent
          target_agent=$(printf '%s\n' "agy" "hermes" "pi" "opencode" "claude" "erik" "ideas" | "${rofiBin}" -dmenu -i -p "Reassign to Agent:" -theme-str 'window {width: 25%;}') || true
          if [ -n "''${target_agent:-}" ]; then
            "${pythonBin}" "${todoBackend}" --file "$TODO_FILE" --agent erik reassign --from-project "$proj" --from-section "$sec" --to-section "$target_agent" "$desc" >/dev/null || true
          fi
          ;;
        "📝 Open Todo File in Editor")
          if command -v ghostty >/dev/null 2>&1; then
            ghostty -e "$EDITOR_CMD" "$target_file" >/dev/null 2>&1 &
          else
            "$EDITOR_CMD" "$target_file"
          fi
          exit 0
          ;;
        "🗑️ Delete Task")
          local confirm
          confirm=$(printf '%s\n' "Yes, delete task" "Cancel" | "${rofiBin}" -dmenu -i -p "Confirm Deletion:" -theme-str 'window {width: 25%;}') || true
          if [ "$confirm" = "Yes, delete task" ]; then
            "${pythonBin}" "${todoBackend}" --file "$TODO_FILE" --agent erik delete --project "$proj" --section "$sec" "$desc" >/dev/null || true
          fi
          ;;
      esac
    }

    if [ "''${1:-}" = "--quick-add" ] || [ "''${1:-}" = "-a" ]; then
      shift
      quick_add_prompt "''${*:-}"
      exit 0
    fi

    SECTION_FILTER=""
    PROJECT_FILTER=""

    while true; do
      tasks_output=$("${pythonBin}" "${todoBackend}" --file "$TODO_FILE" list --rofi ''${PROJECT_FILTER:+--project "$PROJECT_FILTER"} ''${SECTION_FILTER:+--section "$SECTION_FILTER"})

      menu_items=()
      if [ -n "$tasks_output" ]; then
        while IFS= read -r line; do
          [ -n "$line" ] && menu_items+=("$line")
        done <<< "$tasks_output"
      fi

      menu_items+=("➕ Quick Add Task (@agent #nfp / auto-routes to repo)")
      menu_items+=("🌐 Open Multi-Repo Todo & Agent Chat Board (127.0.0.1:8765)")
      if [ -n "$PROJECT_FILTER" ]; then
        menu_items+=("📁 Show All Projects (current: $PROJECT_FILTER)")
      else
        menu_items+=("📁 Filter by Project Repo...")
      fi
      if [ -n "$SECTION_FILTER" ]; then
        menu_items+=("🔎 Show All Agents (current: $SECTION_FILTER)")
      else
        menu_items+=("🔎 Filter by Agent / Section...")
      fi
      menu_items+=("⚡ Open Jarvis Command Center (127.0.0.1:8096)")
      menu_items+=("📂 Open Agent Reports (~/Notes/EverOS/reports)")
      menu_items+=("📝 Open EverOS Todo in Editor")
      menu_items+=("❌ Quit")

      prompt_label="Todo (type task, #nfp, or select):"
      [ -n "$PROJECT_FILTER" ] && prompt_label="Todo [$PROJECT_FILTER]:"
      [ -n "$SECTION_FILTER" ] && prompt_label="''${prompt_label} [@$SECTION_FILTER]"

      choice=$(printf '%s\n' "''${menu_items[@]}" | "${rofiBin}" -dmenu -i -p "$prompt_label" -theme-str 'window {width: 62%;}') || true

      [ -z "''${choice:-}" ] && exit 0

      case "$choice" in
        "➕ Quick Add Task"*)
          quick_add_prompt ""
          ;;
        "🌐 Open Multi-Repo Todo & Agent Chat Board"*)
          open_url "http://127.0.0.1:8765"
          exit 0
          ;;
        "📁 Show All Projects"*)
          PROJECT_FILTER=""
          ;;
        "📁 Filter by Project Repo...")
          proj_choice=$(printf '%s\n' "all" "nfp" "everos" "jarvis" "streaming-liberation" | "${rofiBin}" -dmenu -i -p "Project:" -theme-str 'window {width: 32%;}') || true
          if [ -z "''${proj_choice:-}" ] || [ "$proj_choice" = "all" ]; then
            PROJECT_FILTER=""
          else
            PROJECT_FILTER="$proj_choice"
          fi
          ;;
        "🔎 Show All Agents"*)
          SECTION_FILTER=""
          ;;
        "🔎 Filter by Agent / Section...")
          sec_choice=$(printf '%s\n' "all" "erik" "agy" "pi" "hermes" "opencode" "claude" "ideas" | "${rofiBin}" -dmenu -i -p "Section:" -theme-str 'window {width: 30%;}') || true
          if [ -z "''${sec_choice:-}" ] || [ "$sec_choice" = "all" ]; then
            SECTION_FILTER=""
          else
            SECTION_FILTER="$sec_choice"
          fi
          ;;
        "⚡ Open Jarvis Command Center"*)
          open_url "http://127.0.0.1:8096"
          exit 0
          ;;
        "📂 Open Agent Reports"*)
          mkdir -p "$HOME/Notes/EverOS/reports"
          if command -v dolphin >/dev/null 2>&1; then
            dolphin "$HOME/Notes/EverOS/reports" >/dev/null 2>&1 &
          else
            xdg-open "$HOME/Notes/EverOS/reports" >/dev/null 2>&1 &
          fi
          exit 0
          ;;
        "📝 Open EverOS Todo in Editor")
          if command -v ghostty >/dev/null 2>&1; then
            exec ghostty -e "$EDITOR_CMD" "$TODO_FILE"
          else
            exec "$EDITOR_CMD" "$TODO_FILE"
          fi
          ;;
        "❌ Quit")
          exit 0
          ;;
        "✓ ["*|"☐ ["*|"▶ ["*)
          proj_raw=$(echo "$choice" | sed -E 's/^[✓☐▶] \[([^/]+)[[:space:]]*\/[[:space:]]*([^]]+)\].*$/\1/' | xargs | tr '[:upper:]' '[:lower:]')
          sec_raw=$(echo "$choice" | sed -E 's/^[✓☐▶] \[([^/]+)[[:space:]]*\/[[:space:]]*([^]]+)\].*$/\2/' | xargs | tr '[:upper:]' '[:lower:]')
          desc=$(echo "$choice" | sed -E 's/^[✓☐▶] \[[^]]+\][[:space:]]+//' | sed -E 's/ \([0-9]+ msg\)$//')
          if [ -n "$desc" ]; then
            task_action_menu "$proj_raw" "$sec_raw" "$desc"
          fi
          ;;
        *)
          "${pythonBin}" "${todoBackend}" --file "$TODO_FILE" --agent erik add --cwd "$PWD" "$choice" >/dev/null || true
          ;;
      esac
    done
  '';

  # Hermes/Agent auto-claim watcher preserving project routing
  todo-hermes-hook = pkgs.writeShellScriptBin "todo-hermes-hook" ''
    set -euo pipefail

    TODO_FILE="''${TODO_FILE:-$HOME/Notes/EverOS/todo.md}"
    STATE_FILE="''${STATE_FILE:-$HOME/.local/share/todo-hook-state.txt}"
    LOG_FILE="''${LOG_FILE:-$HOME/.local/share/todo-hook.log}"
    LOCK_FILE="''${XDG_RUNTIME_DIR:-/tmp}/todo-hermes-hook.lock"

    mkdir -p "$(dirname "$LOG_FILE")" "$(dirname "$STATE_FILE")"
    log() { echo "[$(date '+%Y-%m-%d %H:%M:%S')] $*" >> "$LOG_FILE"; }

    exec 200>"$LOCK_FILE"
    flock -n 200 || { log "Hook already running, skipping"; exit 0; }

    "${pythonBin}" "${todoBackend}" --file "$TODO_FILE" init >/dev/null
    [ ! -f "$STATE_FILE" ] && touch "$STATE_FILE"

    raw_json=$("${pythonBin}" "${todoBackend}" --file "$TODO_FILE" list --section erik --status open --json 2>/dev/null || echo '{"tasks":[]}')

    while IFS=$'\t' read -r proj task; do
      [ -z "$task" ] && continue
      key="''${proj}:''${task}"
      grep -Fxq "$key" "$STATE_FILE" 2>/dev/null && continue
      echo "$key" >> "$STATE_FILE"
      if [[ "$task" =~ @hermes ]]; then
        "${pythonBin}" "${todoBackend}" --file "$TODO_FILE" --agent hermes claim --project "$proj" "$task" >/dev/null 2>&1 || true
      elif [[ "$task" =~ @pi ]]; then
        "${pythonBin}" "${todoBackend}" --file "$TODO_FILE" --agent pi claim --project "$proj" "$task" >/dev/null 2>&1 || true
      elif [[ "$task" =~ @opencode ]]; then
        "${pythonBin}" "${todoBackend}" --file "$TODO_FILE" --agent opencode claim --project "$proj" "$task" >/dev/null 2>&1 || true
      elif [[ "$task" =~ @agy || "$task" =~ @antigravity || "$task" =~ @gemini ]]; then
        "${pythonBin}" "${todoBackend}" --file "$TODO_FILE" --agent agy claim --project "$proj" "$task" >/dev/null 2>&1 || true
      fi
    done < <(echo "$raw_json" | ${jqBin} -r '.tasks[]? | select(.status == " " and (.text | test("\\(claimed by @") | not)) | "\(.project)\t\(.text)"')
  '';

  todo-morning-roundup = pkgs.writeShellScriptBin "todo-morning-roundup" ''
    set -euo pipefail

    TODO_FILE="''${TODO_FILE:-$HOME/Notes/EverOS/todo.md}"
    LOG_FILE="''${LOG_FILE:-$HOME/.local/share/todo-hook.log}"
    mkdir -p "$(dirname "$LOG_FILE")"

    "${pythonBin}" "${todoBackend}" --file "$TODO_FILE" init >/dev/null
    count=$("${pythonBin}" "${todoBackend}" --file "$TODO_FILE" list --status pending --json | ${jqBin} '.count')

    if [ "$count" -eq 0 ]; then
      summary="Good morning, Subject. Your multi-repo todo queue is unexpectedly empty."
    else
      summary="Good morning, Subject. There are $count open or review tasks across your shared project queues."
    fi

    if [ -x /home/t0psh31f/.local/bin/glados-tts-cli ]; then
      /home/t0psh31f/.local/bin/glados-tts-cli "$summary" >/dev/null 2>&1 || true
    elif command -v espeak-ng >/dev/null 2>&1; then
      espeak-ng "$summary" >/dev/null 2>&1 || true
    fi
  '';

  todoTemplate = ''
    # NFP Shared Todo List

    > Shared between Erik and NFP AI Agents. Tag tasks with `@hermes`, `@pi`, `@opencode`, `@claude`, or `@agy`.

    ## Erik

    ## Hermes

    ## Pi

    ## OpenCode

    ## Claude

    ## Antigravity

    ## Ideas
  '';

in
{
  config = lib.mkIf cfg.enable {
    environment.systemPackages = [
      pkgs.rofi
      rofi-todo
      todo-hermes-hook
      todo-morning-roundup
    ];

    systemd.user = {
      paths.todo-hermes-hook = {
        description = "Shared Multi-Repo To-Do Hook Watcher";
        pathConfig = {
          PathModified = [
            "%h/Notes/EverOS/todo.md"
            "%h/Clan/NFP/TODO.md"
            "%h/Clan/Jarvis/TODO.md"
          ];
          Unit = "todo-hermes-hook.service";
        };
        wantedBy = [ "default.target" ];
      };

      services = {
        todo-hermes-hook = {
          description = "Shared Multi-Repo To-Do Auto-Claim Hook";
          script = "${todo-hermes-hook}/bin/todo-hermes-hook";
          serviceConfig = {
            Type = "oneshot";
            Environment = "TODO_FILE=%h/Notes/EverOS/todo.md";
          };
        };

        nfp-todo-web = lib.mkIf (config.layers.layer-79.skills.todo-system.enableWebUi or false) {
          description = "NFP Multi-Repo Todo & Agent Chat Web Board (127.0.0.1:8765)";
          after = [ "network-online.target" ];
          wantedBy = [ "default.target" ];
          unitConfig.ConditionUser = user;
          serviceConfig = {
            Type = "simple";
            ExecStart = "${pythonBin} ${todoBackend} --web --host 127.0.0.1 --port 8765";
            Restart = "always";
            RestartSec = "3s";
            Environment = [
              "TODO_FILE=%h/Notes/EverOS/todo.md"
              "PATH=/run/current-system/sw/bin:%h/.local/bin"
            ];
          };
        };

        todo-morning-roundup = {
          description = "To-Do Morning Roundup with GLaDOS TTS";
          script = "${todo-morning-roundup}/bin/todo-morning-roundup";
          serviceConfig = {
            Type = "oneshot";
            Environment = "TODO_FILE=%h/Notes/EverOS/todo.md";
          };
        };
      };

      timers.todo-morning-roundup = {
        description = "Daily 9:00 AM To-Do Morning Roundup";
        timerConfig = {
          OnCalendar = "09:00";
          Persistent = true;
        };
        wantedBy = [ "timers.target" ];
      };
    };

    home-manager.users.${user} = _: {
      config = {
        xdg.dataFile."todo-template.md".text = todoTemplate;

        wayland.windowManager.hyprland = {
          enable = true;
          configType = "hyprlang";
          settings = {
            bind = [
              "$mod, period, exec, ${rofi-todo}/bin/rofi-todo"
              "$mod SHIFT, period, exec, ${rofi-todo}/bin/rofi-todo --quick-add"
            ];
          };
        };
      };
    };

    systemd.tmpfiles.rules = [
      "d ${userHome}/Notes 0755 ${user} users -"
      "d ${userHome}/Notes/EverOS 0775 ${user} users -"
    ];
  };
}
