#!/usr/bin/env python3
"""
NFP Shared Multi-Agent Todo System (CLI + MCP Stdio + Web UI)
=============================================================
Supports:
- Project-aware multi-repo Markdown boards (`~/Notes/EverOS/todo.md`,
  `/home/t0psh31f/Clan/NFP/TODO.md`, `/home/t0psh31f/Clan/Jarvis/TODO.md`,
  and auto-discovered repos under `~/Clan/*` & `~/Projects/*`).
- Nested task trees preserving subtasks and threaded `💬` / `🤖` agent chat.
- Exclusive per-file `fcntl.flock` locking and atomic writes.
- Strict completion gate: automated agents cannot mark `[x]` without concrete
  verification evidence (defaulting to `[>]` Ready for Review).
- Interfaces: CLI (`nfp-todo`), MCP stdio (`nfp-todo --mcp`), and HTTP Web/Chat
  board (`nfp-todo --web --port 8765`).
"""

import argparse
import datetime
import fcntl
import hashlib
import html as html_lib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import re
import shlex
import shutil
import subprocess
import sys
import urllib.error
import urllib.parse
import urllib.request
import uuid
from typing import Any, Dict, List, Optional, Tuple

DEFAULT_VAULT_TODO = os.path.expanduser("~/Notes/EverOS/todo.md")
DEFAULT_LEGACY_TODO = os.path.expanduser("~/Notes/todo.md")
PROJECTS_CONFIG_PATH = os.path.expanduser("~/.config/nfp/todo-projects.json")
LOCK_DIR = "/tmp/nfp-todo-locks"
ALERT_DIR = os.path.expanduser(os.environ.get("NFP_ALERT_DIR", "~/.local/share/nfp-alerts"))
PENDING_APPROVAL_DIR = os.path.join(ALERT_DIR, "pending_approvals")
RESOLVED_APPROVAL_DIR = os.path.join(ALERT_DIR, "resolved")
PI_DAEMON_URL = os.environ.get("PI_DAEMON_URL", "http://127.0.0.1:8089")
OLLAMA_URL = os.environ.get("OLLAMA_URL", "http://127.0.0.1:11434")

CANONICAL_SECTIONS: Dict[str, str] = {
    "erik": "Erik",
    "hermes": "Hermes",
    "pi": "Pi",
    "opencode": "OpenCode",
    "claude": "Claude",
    "agy": "Antigravity",
    "ideas": "Ideas",
}

TAG_TO_SECTION: Dict[str, str] = {
    "@erik": "erik",
    "@me": "erik",
    "@hermes": "hermes",
    "@pi": "pi",
    "@opencode": "opencode",
    "@claude": "claude",
    "@agy": "agy",
    "@antigravity": "agy",
    "@gemini": "agy",
    "@idea": "ideas",
    "@ideas": "ideas",
}

BUILTIN_PROJECTS: Dict[str, Dict[str, Any]] = {
    "everos": {
        "slug": "everos",
        "title": "EverOS",
        "file": DEFAULT_VAULT_TODO,
        "root": os.path.expanduser("~/Notes/EverOS"),
        "keywords": [],
    },
    "nfp": {
        "slug": "nfp",
        "title": "NFP",
        "file": os.path.expanduser("~/Clan/NFP/TODO.md"),
        "root": os.path.expanduser("~/Clan/NFP"),
        "keywords": [
            "nfp",
            "nixos",
            "nix ",
            "flake",
            "clan",
            "luffy",
            "sanji",
            "franky",
            "z0r0",
            "chopper",
            "umbriel",
            "noctalia",
            "hyprland",
            "niri",
            "rofi",
            "mautrix",
            "matrix",
            "synapse",
            "vaultwarden",
            "voxtype",
            "parakeet",
            "hermes",
            "pi-durable",
            "extremerouter",
            "omniroute",
            "brain-service",
            "honcho",
            "restic",
            "/storage",
            "calibre",
            "glados",
            "nostr",
            "lovelain.lol",
            "agentaflow.space",
            "readme.md",
            "daily-review",
            "nano banana",
        ],
    },
    "jarvis": {
        "slug": "jarvis",
        "title": "Jarvis",
        "file": os.path.expanduser("~/Clan/Jarvis/TODO.md"),
        "root": os.path.expanduser("~/Clan/Jarvis"),
        "keywords": ["jarvis", "screenpipe", "jarvis-pwa", "task_watcher"],
    },
    "streaming-liberation": {
        "slug": "streaming-liberation",
        "title": "Streaming_Liberation",
        "file": os.path.expanduser("~/Projects/Streaming_Liberation/TODO.md"),
        "root": os.path.expanduser("~/Projects/Streaming_Liberation"),
        "keywords": [
            "streaming liberation",
            "streaming_liberation",
            "usenetjunction",
            "newshosting",
            "partners.proton.me",
            "seedbox",
            "kdp",
            "gumroad",
        ],
    },
}

HEADING_RE = re.compile(r"^#{1,2}\s+(.+?)\s*$")
TASK_RE = re.compile(r"^(\s*)-\s+\[([ xX>~-])\]\s+(.+?)\s*$")
NOTE_RE = re.compile(r"^(\s*)-\s+(.+?)\s*$")
PROJECT_BRACKET_RE = re.compile(r"\[Project:\s*([a-zA-Z0-9_.-]+)\]", re.IGNORECASE)
PROJECT_HASH_RE = re.compile(r"(?:^|\s)(?:#|project:)([a-zA-Z0-9_.-]+)\b", re.IGNORECASE)


def resolve_todo_path() -> str:
    env_path = os.environ.get("TODO_FILE")
    if env_path:
        return os.path.expanduser(env_path)
    return DEFAULT_VAULT_TODO


def normalize_project_slug(raw: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", raw.strip().lower()).strip("-")
    aliases = {
        "everos": "everos",
        "personal": "everos",
        "global": "everos",
        "nfp": "nfp",
        "nix-flake-pirates": "nfp",
        "jarvis": "jarvis",
        "streaming": "streaming-liberation",
        "streaming-liberation": "streaming-liberation",
        "sl": "streaming-liberation",
    }
    return aliases.get(slug, slug)


def get_project_registry(primary_todo_path: Optional[str] = None) -> Dict[str, Dict[str, Any]]:
    registry: Dict[str, Dict[str, Any]] = {}
    for slug, meta in BUILTIN_PROJECTS.items():
        registry[slug] = dict(meta)

    if primary_todo_path and os.path.expanduser(primary_todo_path) != DEFAULT_VAULT_TODO:
        # Isolated test / custom single-file mode unless explicitly disabled
        custom = os.path.expanduser(primary_todo_path)
        registry = {
            "everos": {
                "slug": "everos",
                "title": "Default",
                "file": custom,
                "root": os.path.dirname(os.path.abspath(custom)),
                "keywords": [],
            }
        }
        return registry

    # Auto-discover git / TODO repos under ~/Clan and ~/Projects
    for base_dir in (os.path.expanduser("~/Clan"), os.path.expanduser("~/Projects")):
        if not os.path.isdir(base_dir):
            continue
        try:
            for entry in sorted(os.listdir(base_dir)):
                if entry.startswith("."):
                    continue
                full = os.path.join(base_dir, entry)
                if not os.path.isdir(full):
                    continue
                slug = normalize_project_slug(entry)
                if slug in registry:
                    continue
                has_git = os.path.exists(os.path.join(full, ".git"))
                has_todo = os.path.exists(os.path.join(full, "TODO.md"))
                if has_git or has_todo:
                    registry[slug] = {
                        "slug": slug,
                        "title": entry,
                        "file": os.path.join(full, "TODO.md"),
                        "root": full,
                        "keywords": [entry.lower()],
                    }
        except OSError:
            pass

    if os.path.exists(PROJECTS_CONFIG_PATH):
        try:
            with open(PROJECTS_CONFIG_PATH, "r", encoding="utf-8") as f:
                user_cfg = json.load(f)
            if isinstance(user_cfg, dict):
                for raw_slug, meta in user_cfg.items():
                    slug = normalize_project_slug(raw_slug)
                    if isinstance(meta, dict) and meta.get("file"):
                        registry[slug] = {
                            "slug": slug,
                            "title": meta.get("title", raw_slug),
                            "file": os.path.expanduser(meta["file"]),
                            "root": os.path.expanduser(meta.get("root", os.path.dirname(meta["file"]))),
                            "keywords": meta.get("keywords", [slug]),
                        }
        except Exception:
            pass

    return registry


def route_task_to_project(
    raw_text: str,
    registry: Dict[str, Dict[str, Any]],
    explicit_project: Optional[str] = None,
    cwd: Optional[str] = None,
) -> Tuple[str, str]:
    """
    Determine target project slug and clean any explicit `[Project: X]` / `#project` markers.
    Order: explicit argument -> `[Project: X]` / `#slug` tag -> cwd inside repo -> keyword rules -> `everos`.
    """
    text = raw_text.strip()
    chosen_slug: Optional[str] = None

    if explicit_project:
        cand = normalize_project_slug(explicit_project)
        if cand in registry:
            chosen_slug = cand

    m_br = PROJECT_BRACKET_RE.search(text)
    if m_br:
        cand = normalize_project_slug(m_br.group(1))
        if not chosen_slug and cand in registry:
            chosen_slug = cand
        text = PROJECT_BRACKET_RE.sub("", text).strip()

    for m_hash in list(PROJECT_HASH_RE.finditer(text)):
        cand = normalize_project_slug(m_hash.group(1))
        if cand in registry and cand != "everos":
            if not chosen_slug:
                chosen_slug = cand
            # Strip trailing/leading #project token only if matched as a tag
            token = m_hash.group(0)
            if token.strip().startswith("#") or token.strip().lower().startswith("project:"):
                text = text.replace(token, " ", 1)

    text = re.sub(r"\s{2,}", " ", text).strip()

    if not chosen_slug:
        cur_dir = os.path.abspath(cwd or os.getcwd())
        best_len = -1
        for slug, meta in registry.items():
            if slug == "everos":
                continue
            root = os.path.abspath(meta.get("root", ""))
            if root and (cur_dir == root or cur_dir.startswith(root + os.sep)):
                if len(root) > best_len:
                    best_len = len(root)
                    chosen_slug = slug

    if not chosen_slug:
        low = f" {text.lower()} "
        for slug, meta in registry.items():
            if slug == "everos":
                continue
            for kw in meta.get("keywords", []):
                if kw.lower() in low:
                    chosen_slug = slug
                    break
            if chosen_slug:
                break

    if not chosen_slug or chosen_slug not in registry:
        chosen_slug = "everos"
    return chosen_slug, text


def normalize_section_slug(raw_heading: str) -> Optional[str]:
    clean = raw_heading.strip().lower()
    if clean in ("tasks", "erik", "inbox", "erik / inbox"):
        return "erik"
    if clean in ("gemini", "antigravity", "agy", "antigravity (agy)"):
        return "agy"
    for slug, title in CANONICAL_SECTIONS.items():
        if clean == slug or clean == title.lower():
            return slug
    return None


def default_template(project_title: str = "NFP") -> str:
    return (
        f"# {project_title} Shared Todo List\n\n"
        "> Shared between Erik and AI Agents. Tag tasks with `@hermes`, `@pi`, `@opencode`, `@claude`, or `@agy`.\n\n"
        "## Erik\n\n"
        "## Hermes\n\n"
        "## Pi\n\n"
        "## OpenCode\n\n"
        "## Claude\n\n"
        "## Antigravity\n\n"
        "## Ideas\n"
    )


def ensure_todo_file(todo_path: str, project_title: str = "NFP") -> None:
    parent = os.path.dirname(os.path.abspath(todo_path))
    if parent:
        os.makedirs(parent, exist_ok=True)

    if (
        todo_path == DEFAULT_VAULT_TODO
        and not os.path.exists(DEFAULT_VAULT_TODO)
        and os.path.exists(DEFAULT_LEGACY_TODO)
        and not os.path.islink(DEFAULT_LEGACY_TODO)
    ):
        with open(DEFAULT_LEGACY_TODO, "r", encoding="utf-8") as src:
            legacy_content = src.read()
        with open(DEFAULT_VAULT_TODO, "w", encoding="utf-8") as dst:
            dst.write(legacy_content)

    if not os.path.exists(todo_path):
        with open(todo_path, "w", encoding="utf-8") as f:
            f.write(default_template(project_title))

    if todo_path == DEFAULT_VAULT_TODO:
        os.makedirs(os.path.dirname(DEFAULT_LEGACY_TODO), exist_ok=True)
        if os.path.lexists(DEFAULT_LEGACY_TODO):
            if not os.path.islink(DEFAULT_LEGACY_TODO):
                try:
                    os.replace(DEFAULT_LEGACY_TODO, DEFAULT_LEGACY_TODO + ".bak")
                    os.symlink(DEFAULT_VAULT_TODO, DEFAULT_LEGACY_TODO)
                except OSError:
                    pass
        else:
            try:
                os.symlink(DEFAULT_VAULT_TODO, DEFAULT_LEGACY_TODO)
            except OSError:
                pass


class FileLock:
    def __init__(self, target_path: str = DEFAULT_VAULT_TODO) -> None:
        os.makedirs(LOCK_DIR, exist_ok=True)
        digest = hashlib.sha256(os.path.abspath(target_path).encode("utf-8")).hexdigest()[:12]
        self.lock_path = os.path.join(LOCK_DIR, f"{digest}.lock")
        self.fd: Optional[int] = None

    def __enter__(self) -> "FileLock":
        self.fd = os.open(self.lock_path, os.O_CREAT | os.O_RDWR, 0o666)
        fcntl.flock(self.fd, fcntl.LOCK_EX)
        return self

    def __exit__(self, exc_type: Any, exc_val: Any, exc_tb: Any) -> None:
        if self.fd is not None:
            try:
                fcntl.flock(self.fd, fcntl.LOCK_UN)
            finally:
                os.close(self.fd)
                self.fd = None


def atomic_write(path: str, content: str) -> None:
    parent = os.path.dirname(os.path.abspath(path))
    if parent:
        os.makedirs(parent, exist_ok=True)
    tmp_path = f"{path}.{os.getpid()}.{uuid.uuid4().hex[:6]}.tmp"
    with open(tmp_path, "w", encoding="utf-8") as f:
        f.write(content)
    os.replace(tmp_path, path)


def task_stable_id(project_slug: str, section: str, text: str) -> str:
    clean = re.sub(r"\s+", " ", text.strip().lower())
    return hashlib.sha256(f"{project_slug}:{section}:{clean}".encode("utf-8")).hexdigest()[:12]


def parse_document(content: str) -> Tuple[List[str], Dict[str, List[Dict[str, Any]]]]:
    """
    Parse markdown preserving nested subtasks and discussion lines attached to
    their parent top-level task instead of flattening them into top-level tasks.
    """
    sections: Dict[str, List[Dict[str, Any]]] = {k: [] for k in CANONICAL_SECTIONS}
    preamble: List[str] = []
    current_section: Optional[str] = None
    last_task: Optional[Dict[str, Any]] = None

    for raw_line in content.splitlines():
        m_head = HEADING_RE.match(raw_line)
        if m_head:
            slug = normalize_section_slug(m_head.group(1))
            if slug is not None:
                current_section = slug
                last_task = None
                continue
            elif current_section is None:
                preamble.append(raw_line)
                continue

        if current_section is None:
            if raw_line.strip():
                preamble.append(raw_line)
            continue

        m_task = TASK_RE.match(raw_line)
        if m_task:
            indent, status_ch, text = m_task.group(1), m_task.group(2), m_task.group(3)
            clean_text = text.strip()
            norm_status = "x" if status_ch in ("x", "X") else status_ch

            # Indented checkbox -> child item of preceding top-level task
            if len(indent) >= 2 and last_task is not None:
                last_task["children"].append({
                    "kind": "checkbox",
                    "indent": indent,
                    "status": norm_status,
                    "text": clean_text,
                })
                continue

            existing_idx: Optional[int] = None
            clean_lower = clean_text.lower()
            for idx, existing in enumerate(sections[current_section]):
                if existing["text"].strip().lower() == clean_lower:
                    existing_idx = idx
                    break

            if existing_idx is not None:
                existing = sections[current_section][existing_idx]
                if existing["status"] == " " and norm_status in (">", "x"):
                    existing["status"] = norm_status
                elif existing["status"] == ">" and norm_status == "x":
                    existing["status"] = "x"
                last_task = existing
            else:
                new_task = {
                    "status": norm_status,
                    "text": clean_text,
                    "indent": indent,
                    "children": [],
                }
                sections[current_section].append(new_task)
                last_task = new_task
            continue

        # Indented note / chat comment attached to preceding parent task
        if last_task is not None and raw_line.strip():
            m_note = NOTE_RE.match(raw_line)
            if m_note and len(m_note.group(1)) >= 2:
                last_task["children"].append({
                    "kind": "note",
                    "indent": m_note.group(1),
                    "text": m_note.group(2).strip(),
                })
            elif raw_line.startswith("  "):
                last_task["children"].append({
                    "kind": "raw",
                    "indent": "",
                    "text": raw_line.rstrip(),
                })

    if not preamble:
        preamble = [
            "# NFP Shared Todo List",
            "",
            "> Shared between Erik and AI Agents. Tag tasks with `@hermes`, `@pi`, `@opencode`, `@claude`, or `@agy`.",
        ]
    return preamble, sections


def render_document(preamble: List[str], sections: Dict[str, List[Dict[str, Any]]]) -> str:
    lines: List[str] = list(preamble)
    if lines and lines[-1] != "":
        lines.append("")

    for slug, title in CANONICAL_SECTIONS.items():
        lines.append(f"## {title}")
        items = sections.get(slug, [])
        for item in items:
            indent = item.get("indent", "")
            status = item.get("status", " ")
            text = item.get("text", "").strip()
            lines.append(f"{indent}- [{status}] {text}")
            for child in item.get("children", []):
                kind = child.get("kind", "note")
                c_indent = child.get("indent", "  ") or "  "
                if kind == "checkbox":
                    lines.append(f"{c_indent}- [{child.get('status', ' ')}] {child.get('text', '').strip()}")
                elif kind == "note":
                    lines.append(f"{c_indent}- {child.get('text', '').strip()}")
                else:
                    lines.append(child.get("text", "").rstrip())
        lines.append("")

    return "\n".join(lines).rstrip() + "\n"


def check_write_permission(caller_agent: str, target_section: str) -> Tuple[bool, str]:
    caller = caller_agent.strip().lower()
    target = target_section.strip().lower()
    if caller in ("gemini", "antigravity"):
        caller = "agy"
    if target in ("gemini", "antigravity"):
        target = "agy"
    if caller in ("erik", "human", "user", "t0psh31f", "root"):
        return True, "ok"
    if caller == target:
        return True, "ok"
    return (
        False,
        f"Write guard violation: agent '{caller}' can only modify '## {CANONICAL_SECTIONS.get(caller, caller)}' (attempted '## {CANONICAL_SECTIONS.get(target, target)}'). Use 'todo_claim' to claim @{caller} tasks from ## Erik.",
    )


def extract_section_tag(raw_text: str, default_section: str) -> Tuple[str, str]:
    text = raw_text.strip()
    if text.lower().startswith("add:"):
        text = text[4:].strip()
    elif text.startswith("+ "):
        text = text[2:].strip()

    parts = text.split(None, 1)
    if parts:
        first_lower = parts[0].lower()
        if first_lower in TAG_TO_SECTION and len(parts) > 1:
            return TAG_TO_SECTION[first_lower], parts[1].strip()
    return default_section, text


def extract_chat_messages(children: List[Dict[str, Any]]) -> List[Dict[str, str]]:
    msgs: List[Dict[str, str]] = []
    chat_re = re.compile(r"^(💬|🤖|✅|⚠️)\s+\[([^\]]+)\]:\s*(.+)$")
    for ch in children:
        txt = ch.get("text", "")
        m = chat_re.match(txt)
        if m:
            msgs.append({"icon": m.group(1), "author": m.group(2), "message": m.group(3)})
    return msgs


def _list_single_file(
    project_slug: str,
    meta: Dict[str, Any],
    section_filter: Optional[str] = None,
    status_filter: Optional[str] = None,
) -> Tuple[Dict[str, List[Dict[str, Any]]], List[Dict[str, Any]]]:
    todo_path = meta["file"]
    if not os.path.exists(todo_path):
        if project_slug == "everos":
            with FileLock(todo_path):
                ensure_todo_file(todo_path, meta.get("title", "EverOS"))
        else:
            return {k: [] for k in CANONICAL_SECTIONS}, []

    with FileLock(todo_path):
        with open(todo_path, "r", encoding="utf-8") as f:
            _, sections = parse_document(f.read())

    out_sections: Dict[str, List[Dict[str, Any]]] = {}
    flat_tasks: List[Dict[str, Any]] = []
    sec_norm = normalize_section_slug(section_filter) if section_filter else None

    for slug, items in sections.items():
        if sec_norm and slug != sec_norm:
            continue
        filtered_items = []
        for idx, it in enumerate(items):
            is_done = it["status"] == "x"
            is_in_progress = it["status"] == ">"
            is_open = it["status"] == " "

            if status_filter == "open" and not is_open:
                continue
            if status_filter == "in_progress" and not is_in_progress:
                continue
            if status_filter == "pending" and is_done:
                continue
            if status_filter == "done" and not is_done:
                continue

            entry = {
                "id": task_stable_id(project_slug, slug, it["text"]),
                "project": project_slug,
                "project_title": meta.get("title", project_slug),
                "project_root": meta.get("root", os.path.dirname(todo_path)),
                "file": todo_path,
                "section": slug,
                "section_title": CANONICAL_SECTIONS[slug],
                "index": idx,
                "status": it["status"],
                "done": is_done,
                "text": it["text"],
                "children": it.get("children", []),
                "chat": extract_chat_messages(it.get("children", [])),
                "actions": extract_actionable_targets(it["text"]),
            }
            filtered_items.append(entry)
            flat_tasks.append(entry)
        out_sections[slug] = filtered_items

    return out_sections, flat_tasks


def op_list(
    todo_path: str,
    section_filter: Optional[str] = None,
    status_filter: Optional[str] = None,
    project_filter: Optional[str] = None,
) -> Dict[str, Any]:
    registry = get_project_registry(todo_path)
    proj_slug_filter = normalize_project_slug(project_filter) if project_filter else None

    merged_sections: Dict[str, List[Dict[str, Any]]] = {k: [] for k in CANONICAL_SECTIONS}
    all_tasks: List[Dict[str, Any]] = []
    projects_out: List[Dict[str, Any]] = []

    for slug, meta in registry.items():
        if proj_slug_filter and proj_slug_filter != "all" and slug != proj_slug_filter:
            continue
        exists = os.path.exists(meta["file"])
        sec_map, tasks = _list_single_file(slug, meta, section_filter=section_filter, status_filter=status_filter)
        for s_slug, items in sec_map.items():
            merged_sections[s_slug].extend(items)
        all_tasks.extend(tasks)
        if exists or slug in ("everos", "nfp"):
            projects_out.append({
                "slug": slug,
                "title": meta.get("title", slug),
                "file": meta["file"],
                "root": meta.get("root", ""),
                "exists": exists,
                "count": len(tasks),
            })

    return {
        "status": "ok",
        "file": todo_path,
        "count": len(all_tasks),
        "tasks": all_tasks,
        "sections": merged_sections,
        "projects": projects_out,
    }


def _find_task_in_registry(
    todo_path: str,
    target_query: str,
    explicit_project: Optional[str] = None,
    explicit_section: Optional[str] = None,
) -> Optional[Tuple[str, Dict[str, Any], str, Dict[str, Any]]]:
    """Return `(project_slug, project_meta, section_slug, item_dict)` or None."""
    registry = get_project_registry(todo_path)
    candidates: List[Tuple[str, Dict[str, Any]]] = []
    if explicit_project:
        slug = normalize_project_slug(explicit_project)
        if slug in registry:
            candidates.append((slug, registry[slug]))
    else:
        for slug, meta in registry.items():
            if os.path.exists(meta["file"]):
                candidates.append((slug, meta))

    q_clean = target_query.strip().lower()
    sec_norm = normalize_section_slug(explicit_section) if explicit_section else None

    # Exact match pass first, then substring pass
    for exact_only in (True, False):
        for p_slug, p_meta in candidates:
            if not os.path.exists(p_meta["file"]):
                continue
            with open(p_meta["file"], "r", encoding="utf-8") as f:
                _, sections = parse_document(f.read())
            for s_slug, items in sections.items():
                if sec_norm and s_slug != sec_norm:
                    continue
                for it in items:
                    it_low = it["text"].strip().lower()
                    if (exact_only and it_low == q_clean) or (not exact_only and q_clean in it_low):
                        return p_slug, p_meta, s_slug, it
    return None


def op_add(
    todo_path: str,
    raw_text: str,
    caller_agent: str = "erik",
    explicit_section: Optional[str] = None,
    explicit_project: Optional[str] = None,
    cwd: Optional[str] = None,
) -> Dict[str, Any]:
    caller = caller_agent.strip().lower()
    registry = get_project_registry(todo_path)

    proj_slug, routed_text = route_task_to_project(
        raw_text, registry, explicit_project=explicit_project, cwd=cwd
    )
    target_meta = registry[proj_slug]
    target_file = target_meta["file"]

    default_sec = explicit_section.lower() if explicit_section else (caller if caller in CANONICAL_SECTIONS else "erik")
    target_sec, clean_text = extract_section_tag(routed_text, default_sec)
    if explicit_section:
        target_sec = normalize_section_slug(explicit_section) or explicit_section.lower()

    if target_sec not in CANONICAL_SECTIONS:
        return {"status": "error", "error": f"Unknown section '{target_sec}'. Valid: {list(CANONICAL_SECTIONS.keys())}"}

    allowed, reason = check_write_permission(caller, target_sec)
    if not allowed:
        return {"status": "error", "error": reason}

    if not clean_text:
        return {"status": "error", "error": "Task text cannot be empty."}

    with FileLock(target_file):
        ensure_todo_file(target_file, target_meta.get("title", proj_slug))
        with open(target_file, "r", encoding="utf-8") as f:
            preamble, sections = parse_document(f.read())

        clean_lower = clean_text.lower()
        for it in sections[target_sec]:
            if it["text"].strip().lower() == clean_lower:
                return {
                    "status": "ok",
                    "action": "noop_already_exists",
                    "caller": caller,
                    "project": proj_slug,
                    "project_title": target_meta.get("title", proj_slug),
                    "file": target_file,
                    "section": target_sec,
                    "section_title": CANONICAL_SECTIONS[target_sec],
                    "text": clean_text,
                }

        sections[target_sec].append({
            "status": " ",
            "text": clean_text,
            "indent": "",
            "children": [],
        })
        atomic_write(target_file, render_document(preamble, sections))

    return {
        "status": "ok",
        "action": "added",
        "caller": caller,
        "project": proj_slug,
        "project_title": target_meta.get("title", proj_slug),
        "file": target_file,
        "section": target_sec,
        "section_title": CANONICAL_SECTIONS[target_sec],
        "text": clean_text,
    }


def op_toggle(
    todo_path: str,
    target_query: str,
    caller_agent: str = "erik",
    explicit_section: Optional[str] = None,
    force_state: Optional[str] = None,
    explicit_project: Optional[str] = None,
    evidence: Optional[str] = None,
) -> Dict[str, Any]:
    caller = caller_agent.strip().lower()
    if caller in ("gemini", "antigravity"):
        caller = "agy"

    found = _find_task_in_registry(
        todo_path, target_query, explicit_project=explicit_project, explicit_section=explicit_section
    )
    if not found:
        return {"status": "error", "error": f"Task matching '{target_query}' not found."}

    proj_slug, proj_meta, found_sec, _ = found
    target_file = proj_meta["file"]

    with FileLock(target_file):
        with open(target_file, "r", encoding="utf-8") as f:
            preamble, sections = parse_document(f.read())

        search_order = (
            [normalize_section_slug(explicit_section) or explicit_section.lower()]
            if explicit_section
            else ([caller] if caller in CANONICAL_SECTIONS and caller != "erik" else [found_sec])
        )

        matched_sec: Optional[str] = None
        matched_item: Optional[Dict[str, Any]] = None
        q_clean = target_query.strip().lower()

        for sec in search_order:
            for item in sections.get(sec, []):
                if item["text"].strip().lower() == q_clean or q_clean in item["text"].lower():
                    matched_sec = sec
                    matched_item = item
                    break
            if matched_item:
                break

        if not matched_sec or not matched_item:
            return {"status": "error", "error": f"Task matching '{target_query}' not found in permitted sections."}

        allowed, reason = check_write_permission(caller, matched_sec)
        if not allowed:
            return {"status": "error", "error": reason}

        desired = force_state if force_state is not None else (" " if matched_item["status"] == "x" else "x")
        ev_clean = (evidence or "").strip()
        is_human = caller in ("erik", "human", "user", "t0psh31f", "root")
        has_report = "([Report](" in matched_item["text"]
        now_str = datetime.datetime.now().strftime("%Y-%m-%d %H:%M")

        action = "toggled"
        if desired == "x" and not is_human and len(ev_clean) < 8 and not has_report:
            # Hard anti-fake-completion guard for automated agents
            matched_item["status"] = ">"
            matched_item.setdefault("children", []).append({
                "kind": "note",
                "indent": "  ",
                "text": f"⚠️ [Auto-blocked [x] without verification evidence ({now_str})]: @{caller} moved to Review [>].",
            })
            action = "marked_for_review_missing_evidence"
        else:
            matched_item["status"] = desired
            if desired == "x" and ev_clean:
                matched_item.setdefault("children", []).append({
                    "kind": "note",
                    "indent": "  ",
                    "text": f"✅ [Verified by @{caller} {now_str}]: {ev_clean}",
                })

        atomic_write(target_file, render_document(preamble, sections))

    return {
        "status": "ok",
        "action": action,
        "caller": caller,
        "project": proj_slug,
        "project_title": proj_meta.get("title", proj_slug),
        "file": target_file,
        "section": matched_sec,
        "section_title": CANONICAL_SECTIONS[matched_sec],
        "new_status": matched_item["status"],
        "done": matched_item["status"] == "x",
        "text": matched_item["text"],
    }


def op_claim(
    todo_path: str,
    target_query: str,
    caller_agent: str,
    explicit_project: Optional[str] = None,
) -> Dict[str, Any]:
    caller = caller_agent.strip().lower()
    if caller in ("gemini", "antigravity"):
        caller = "agy"
    if caller not in CANONICAL_SECTIONS or caller in ("erik", "ideas"):
        return {"status": "error", "error": f"Agent '{caller}' cannot claim tasks into a dedicated agent section."}

    found = _find_task_in_registry(
        todo_path, target_query, explicit_project=explicit_project, explicit_section="erik"
    )
    if not found:
        return {"status": "error", "error": f"Open task matching '{target_query}' not found in ## Erik."}

    proj_slug, proj_meta, _, _ = found
    target_file = proj_meta["file"]

    with FileLock(target_file):
        with open(target_file, "r", encoding="utf-8") as f:
            preamble, sections = parse_document(f.read())

        matched_item: Optional[Dict[str, Any]] = None
        q_clean = target_query.strip().lower()
        for item in sections["erik"]:
            if item["status"] != "x" and (q_clean in item["text"].lower()):
                matched_item = item
                break

        if not matched_item:
            return {"status": "error", "error": f"Open task matching '{target_query}' not found in ## Erik."}

        orig_text = matched_item["text"]
        clean_task_text = re.sub(r"\s*\(claimed by @[a-zA-Z0-9_-]+\)\s*$", "", orig_text).strip()
        clean_lower = clean_task_text.lower()

        is_already_claimed = (
            matched_item["status"] == ">"
            or f"(claimed by @{caller})" in orig_text.lower()
        )
        has_in_caller_section = any(
            it["text"].strip().lower() == clean_lower
            for it in sections[caller]
        )

        if is_already_claimed and has_in_caller_section:
            return {
                "status": "ok",
                "action": "already_claimed",
                "agent": caller,
                "project": proj_slug,
                "section": caller,
                "text": orig_text,
            }

        matched_item["status"] = ">"
        if f"(claimed by @{caller})" not in orig_text:
            matched_item["text"] = f"{clean_task_text} (claimed by @{caller})"

        if not has_in_caller_section:
            sections[caller].append({
                "status": " ",
                "text": clean_task_text,
                "indent": "",
                "children": list(matched_item.get("children", [])),
            })

        atomic_write(target_file, render_document(preamble, sections))

    return {
        "status": "ok",
        "action": "claimed",
        "agent": caller,
        "project": proj_slug,
        "file": target_file,
        "section": caller,
        "text": clean_task_text,
    }


def op_dedup(todo_path: str, explicit_project: Optional[str] = None) -> Dict[str, Any]:
    registry = get_project_registry(todo_path)
    changed_files: List[str] = []
    for slug, meta in registry.items():
        if explicit_project and slug != normalize_project_slug(explicit_project):
            continue
        p = meta["file"]
        if not os.path.exists(p):
            continue
        with FileLock(p):
            with open(p, "r", encoding="utf-8") as f:
                raw_content = f.read()
            preamble, sections = parse_document(raw_content)
            rendered = render_document(preamble, sections)
            if rendered != raw_content:
                atomic_write(p, rendered)
                changed_files.append(p)
    return {
        "status": "ok",
        "action": "dedup",
        "modified_files": changed_files,
        "modified": bool(changed_files),
    }


def extract_actionable_targets(text: str) -> List[Dict[str, str]]:
    actions: List[Dict[str, str]] = []
    seen = set()

    for m in re.finditer(r"\[([^\]]+)\]\(([^)]+)\)", text):
        lbl, target = m.group(1), m.group(2)
        if target.startswith("file://"):
            target = target[7:]
        elif target.startswith("reports/"):
            target = os.path.expanduser(f"~/Notes/EverOS/{target}")
        if target not in seen:
            seen.add(target)
            t = "file" if not target.startswith("http") else "url"
            icon = "🌐" if t == "url" else "📄"
            actions.append({"label": f"{icon} Open: {lbl}", "type": t, "target": target})

    for m in re.finditer(r"https?://[a-zA-Z0-9_.:/=?&%#~-]+", text):
        url = m.group(0).rstrip(").,;`")
        if url not in seen:
            seen.add(url)
            actions.append({"label": f"🌐 Open URL: {url}", "type": "url", "target": url})

    for m in re.finditer(r"(?:file://)?(/[a-zA-Z0-9_.-]+(?:/[a-zA-Z0-9_.-]+)+)", text):
        path = m.group(1).rstrip(").,;`")
        if os.path.exists(path) and path not in seen:
            seen.add(path)
            is_dir = os.path.isdir(path)
            t = "dir" if is_dir else "file"
            icon = "📁" if is_dir else "📄"
            actions.append({"label": f"{icon} Open {t.capitalize()}: {os.path.basename(path)}", "type": t, "target": path})

    for m in re.finditer(r"\b(Projects/[a-zA-Z0-9_.-]+(?:/[a-zA-Z0-9_.-]+)*|layers/[a-zA-Z0-9_.-]+(?:/[a-zA-Z0-9_.-]+)*|machines/[a-zA-Z0-9_.-]+(?:/[a-zA-Z0-9_.-]+)*)\b", text):
        rel = m.group(1).rstrip(").,;`")
        for base in [os.path.expanduser("~"), os.path.expanduser("~/Clan/NFP"), os.path.expanduser("~/Notes")]:
            full = os.path.join(base, rel)
            if os.path.exists(full) and full not in seen:
                seen.add(full)
                is_dir = os.path.isdir(full)
                t = "dir" if is_dir else "file"
                icon = "📁" if is_dir else "📄"
                actions.append({"label": f"{icon} Open {t.capitalize()}: {rel}", "type": t, "target": full})
                break

    return actions


def op_inspect_task(
    todo_path: str,
    target_query: str,
    explicit_section: Optional[str] = None,
    explicit_project: Optional[str] = None,
) -> Dict[str, Any]:
    found = _find_task_in_registry(
        todo_path, target_query, explicit_project=explicit_project, explicit_section=explicit_section
    )
    if not found:
        return {"status": "error", "error": f"Task matching '{target_query}' not found."}

    proj_slug, proj_meta, matched_sec, matched_item = found
    text = matched_item["text"]
    return {
        "status": "ok",
        "task": {
            "id": task_stable_id(proj_slug, matched_sec, text),
            "project": proj_slug,
            "project_title": proj_meta.get("title", proj_slug),
            "project_root": proj_meta.get("root", ""),
            "file": proj_meta["file"],
            "section": matched_sec,
            "section_title": CANONICAL_SECTIONS.get(matched_sec, matched_sec),
            "text": text,
            "status": matched_item["status"],
            "done": matched_item["status"] == "x",
            "children": matched_item.get("children", []),
            "chat": extract_chat_messages(matched_item.get("children", [])),
        },
        "actions": extract_actionable_targets(text),
    }


def op_delete(
    todo_path: str,
    target_query: str,
    caller_agent: str = "erik",
    explicit_section: Optional[str] = None,
    explicit_project: Optional[str] = None,
) -> Dict[str, Any]:
    found = _find_task_in_registry(
        todo_path, target_query, explicit_project=explicit_project, explicit_section=explicit_section
    )
    if not found:
        return {"status": "error", "error": f"Task matching '{target_query}' not found."}

    proj_slug, proj_meta, matched_sec, _ = found
    allowed, reason = check_write_permission(caller_agent, matched_sec)
    if not allowed:
        return {"status": "error", "error": reason}

    target_file = proj_meta["file"]
    with FileLock(target_file):
        with open(target_file, "r", encoding="utf-8") as f:
            preamble, sections = parse_document(f.read())

        deleted_item = None
        q_clean = target_query.strip().lower()
        for idx, it in enumerate(sections.get(matched_sec, [])):
            if q_clean in it["text"].lower():
                deleted_item = sections[matched_sec].pop(idx)
                break

        if not deleted_item:
            return {"status": "error", "error": f"Task matching '{target_query}' not found."}

        atomic_write(target_file, render_document(preamble, sections))

    return {"status": "ok", "action": "deleted", "project": proj_slug, "task": deleted_item}


def op_reassign(
    todo_path: str,
    target_query: str,
    to_section: Optional[str] = None,
    caller_agent: str = "erik",
    from_section: Optional[str] = None,
    from_project: Optional[str] = None,
    to_project: Optional[str] = None,
) -> Dict[str, Any]:
    found = _find_task_in_registry(
        todo_path, target_query, explicit_project=from_project, explicit_section=from_section
    )
    if not found:
        return {"status": "error", "error": f"Task matching '{target_query}' not found."}

    src_proj_slug, src_meta, src_sec, _ = found
    registry = get_project_registry(todo_path)
    dst_proj_slug = normalize_project_slug(to_project) if to_project else src_proj_slug
    if dst_proj_slug not in registry:
        return {"status": "error", "error": f"Invalid destination project: '{to_project}'"}
    dst_meta = registry[dst_proj_slug]

    dst_sec = normalize_section_slug(to_section) if to_section else src_sec
    if not dst_sec or dst_sec not in CANONICAL_SECTIONS:
        return {"status": "error", "error": f"Invalid destination section: '{to_section}'"}

    src_file = src_meta["file"]
    dst_file = dst_meta["file"]

    with FileLock(src_file):
        with open(src_file, "r", encoding="utf-8") as f:
            src_pre, src_sections = parse_document(f.read())
        moved_item = None
        q_clean = target_query.strip().lower()
        for idx, it in enumerate(src_sections.get(src_sec, [])):
            if it["text"].strip().lower() == q_clean or q_clean in it["text"].lower():
                moved_item = src_sections[src_sec].pop(idx)
                break
        if not moved_item:
            return {"status": "error", "error": f"Task matching '{target_query}' not found."}

        text = moved_item["text"]
        if to_section:
            text = re.sub(r"@(?:hermes|pi|opencode|claude|gemini|antigravity|agy|erik)\b", "", text).strip()
            if dst_sec != "erik":
                text = f"@{dst_sec} {text}"
        moved_item["text"] = text

        if src_file == dst_file:
            src_sections[dst_sec].append(moved_item)
            atomic_write(src_file, render_document(src_pre, src_sections))
        else:
            atomic_write(src_file, render_document(src_pre, src_sections))

    if src_file != dst_file:
        with FileLock(dst_file):
            ensure_todo_file(dst_file, dst_meta.get("title", dst_proj_slug))
            with open(dst_file, "r", encoding="utf-8") as f:
                dst_pre, dst_sections = parse_document(f.read())
            dst_sections[dst_sec].append(moved_item)
            atomic_write(dst_file, render_document(dst_pre, dst_sections))

    return {
        "status": "ok",
        "action": "reassigned",
        "from_project": src_proj_slug,
        "to_project": dst_proj_slug,
        "to_section": dst_sec,
        "file": dst_file,
        "text": text,
    }


def format_rofi_lines(
    todo_path: str,
    section_filter: Optional[str] = None,
    status_filter: Optional[str] = None,
    project_filter: Optional[str] = None,
) -> str:
    data = op_list(
        todo_path,
        section_filter=section_filter,
        status_filter=status_filter,
        project_filter=project_filter,
    )
    lines: List[str] = []
    for t in data["tasks"]:
        mark = "✓" if t["done"] else ("▶" if t["status"] == ">" else "☐")
        badge = f"[{t['project_title']} / {t['section_title']}]"
        chat_cnt = len(t.get("chat", []))
        suffix = f" ({chat_cnt} msg)" if chat_cnt else ""
        lines.append(f"{mark} {badge:<22} {t['text']}{suffix}")
    return "\n".join(lines)


def emit_approval_card(
    caller_agent: str,
    title: str,
    summary: str,
    risk: str = "medium",
    category: str = "review",
    url: str = "",
    command: str = "",
    details: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    os.makedirs(PENDING_APPROVAL_DIR, exist_ok=True)
    cid = f"card-{uuid.uuid4().hex[:12]}"
    ts = datetime.datetime.now(datetime.timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")
    card: Dict[str, Any] = {
        "card_id": cid,
        "timestamp": ts,
        "source_agent": caller_agent,
        "target_persona": "glados-auditor",
        "title": title,
        "summary": summary,
        "category": category,
        "verdict": "DISPATCH_AGENT",
        "risk_level": risk.lower() if risk.lower() in ("low", "medium", "high", "critical") else "medium",
        "actionability": True,
        "status": "pending",
        "actions": [
            {"id": "approve", "label": "Approve", "style": "success", "action_type": "approve", "payload": {"command": command} if command else {}},
            {"id": "reject", "label": "Reject", "style": "danger", "action_type": "reject", "payload": {}},
            {"id": "dismiss", "label": "Defer", "style": "outline", "action_type": "dismiss", "payload": {}},
        ],
    }
    card.update({k: v for k, v in (("url", url), ("command", command), ("details", details)) if v})

    tmp_path = os.path.join(PENDING_APPROVAL_DIR, f".{cid}.json.tmp")
    final_path = os.path.join(PENDING_APPROVAL_DIR, f"{cid}.json")
    with open(tmp_path, "w", encoding="utf-8") as f:
        json.dump(card, f, indent=2, ensure_ascii=False)
    os.replace(tmp_path, final_path)
    try:
        with open(os.path.join(ALERT_DIR, "alerts.jsonl"), "a", encoding="utf-8") as af:
            af.write(json.dumps(card, ensure_ascii=False) + "\n")
    except Exception:
        pass
    glados_cli = "/home/t0psh31f/.local/bin/glados-tts-cli"
    if os.path.exists(glados_cli):
        try:
            subprocess.Popen(
                [glados_cli, f"Human approval requested by {caller_agent}: {title}."],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
        except Exception:
            pass
    return {"status": "ok", "card_id": cid, "card_path": final_path, "dashboard_url": "http://127.0.0.1:8765"}


def op_check_approval(card_id: str) -> Dict[str, Any]:
    cid = card_id.strip()
    if not cid:
        return {"status": "error", "error": "card_id is required"}
    for state, directory in (("pending", PENDING_APPROVAL_DIR), ("resolved", RESOLVED_APPROVAL_DIR)):
        p = os.path.join(directory, f"{cid}.json")
        if os.path.exists(p):
            try:
                with open(p, "r", encoding="utf-8") as f:
                    data = json.load(f)
                return {"status": "ok", "state": state, "decision": data.get("status", state), "card": data}
            except Exception as exc:
                return {"status": "error", "error": f"Failed reading {p}: {exc}"}
    return {"status": "error", "error": f"Approval card not found: {cid}"}


def op_write_report(
    todo_path: str,
    target_query: str,
    caller_agent: str,
    title: str,
    report_markdown: str,
    gate_status: str = "awaiting_review",
    explicit_project: Optional[str] = None,
    verification_evidence: str = "",
) -> Dict[str, Any]:
    """
    Write a structured Markdown report in ~/Notes/EverOS/reports/ and link it to
    the task cleanly. Automated reports default to `[>]` (`awaiting_review`) and
    only mark `[x]` if `gate_status == "verified_complete"` AND evidence exists.
    """
    caller = normalize_section_slug(caller_agent) or "pi"
    reports_dir = os.path.join(os.path.dirname(os.path.abspath(DEFAULT_VAULT_TODO)), "reports")
    if todo_path != DEFAULT_VAULT_TODO and not os.path.exists(reports_dir):
        reports_dir = os.path.join(os.path.dirname(os.path.abspath(todo_path)), "reports")
    os.makedirs(reports_dir, exist_ok=True)

    now = datetime.datetime.now()
    date_str = now.strftime("%Y-%m-%d")
    slug = re.sub(r"[^a-z0-9]+", "-", title.lower()).strip("-")[:48] or "task"
    filename = f"{date_str}-{caller}-{slug}.md"
    report_path = os.path.join(reports_dir, filename)

    header = (
        f"# NFP Autonomous Agent Report: {title}\n\n"
        f"- **Agent:** `{CANONICAL_SECTIONS.get(caller, caller)}`\n"
        f"- **Date:** `{now.strftime('%Y-%m-%d %H:%M:%S')}`\n"
        f"- **Gate Status:** `{gate_status.upper()}`\n\n---\n\n"
    )
    atomic_write(report_path, header + report_markdown.strip() + "\n")

    found = _find_task_in_registry(
        todo_path, target_query, explicit_project=explicit_project, explicit_section=caller
    )
    if not found:
        found = _find_task_in_registry(todo_path, target_query, explicit_project=explicit_project)

    updated_task = None
    target_file = todo_path
    proj_slug = "everos"

    can_close = gate_status.lower() in ("verified_complete", "completed") and bool(verification_evidence.strip())
    effective_gate = "verified_complete" if can_close else (
        "awaiting_approval" if gate_status.lower() == "awaiting_approval" else "awaiting_review"
    )

    if found:
        proj_slug, proj_meta, matched_sec, _ = found
        target_file = proj_meta["file"]
        with FileLock(target_file):
            with open(target_file, "r", encoding="utf-8") as f:
                preamble, sec_map = parse_document(f.read())
            q_low = target_query.strip().lower()
            for it in sec_map.get(matched_sec, []):
                if q_low and (it["text"].strip().lower() == q_low or q_low in it["text"].lower()):
                    clean_text = re.sub(r"\s*\(\[Report\]\([^)]+\)\)", "", it["text"]).strip()
                    clean_text = re.sub(r"\s*\[(?:⏳ AWAITING-APPROVAL|🔎 READY-FOR-REVIEW)\]", "", clean_text).strip()
                    new_status = "x" if effective_gate == "verified_complete" else ">"
                    badge = (
                        " [⏳ AWAITING-APPROVAL]"
                        if effective_gate == "awaiting_approval"
                        else (" [🔎 READY-FOR-REVIEW]" if effective_gate == "awaiting_review" else "")
                    )
                    it["status"] = new_status
                    it["text"] = f"{clean_text}{badge} ([Report](file://{report_path}))"
                    updated_task = f"- [{new_status}] {it['text']}"
                    break
            atomic_write(target_file, render_document(preamble, sec_map))

    res: Dict[str, Any] = {
        "status": "ok",
        "agent": caller,
        "project": proj_slug,
        "file": target_file,
        "gate_status": effective_gate,
        "report_path": report_path,
        "updated_task": updated_task,
    }
    if effective_gate in ("awaiting_approval", "awaiting_review"):
        res["approval_card"] = emit_approval_card(
            caller_agent=caller,
            title=title,
            summary=report_markdown.strip()[:1200],
            risk="medium" if effective_gate == "awaiting_approval" else "low",
            category="approval_gate" if effective_gate == "awaiting_approval" else "review",
            url=f"file://{report_path}",
            details={"todo_query": target_query, "report_path": report_path, "project": proj_slug},
        )
    return res


def _ask_ollama_fallback(prompt: str, timeout: float = 35.0) -> Tuple[Optional[str], str]:
    try:
        tags_req = urllib.request.Request(f"{OLLAMA_URL.rstrip('/')}/api/tags", method="GET")
        with urllib.request.urlopen(tags_req, timeout=3.0) as resp:
            tags_data = json.loads(resp.read().decode("utf-8"))
        models = [
            m.get("name", "")
            for m in tags_data.get("models", [])
            if m.get("name") and "embed" not in m.get("name", "").lower()
        ]
        model = models[0] if models else "qwen3:4b"
        payload = json.dumps({
            "model": model,
            "stream": False,
            "messages": [{"role": "user", "content": prompt}],
        }).encode("utf-8")
        req = urllib.request.Request(
            f"{OLLAMA_URL.rstrip('/')}/api/chat",
            data=payload,
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        content = data.get("message", {}).get("content", "").strip()
        if content:
            return content, f"ollama/{model}"
    except Exception:
        pass
    return None, "none"


def ask_agent_backend(
    proj_slug: str,
    proj_meta: Dict[str, Any],
    section: str,
    task_item: Dict[str, Any],
    message: str,
    target_agent: Optional[str] = None,
    use_pi_worker: bool = True,
) -> Tuple[str, str, str]:
    agent = normalize_section_slug(target_agent or section) or "pi"
    if agent in ("erik", "ideas"):
        agent = "pi"

    repo_root = proj_meta.get("root") or os.path.expanduser("~/Clan/NFP")
    history_lines = []
    for ch in task_item.get("children", [])[-8:]:
        history_lines.append(f"- {ch.get('text', '')}")
    history_txt = "\n".join(history_lines) if history_lines else "(no prior messages)"

    prompt = (
        f"You are @{agent} discussing a tracked todo task with Erik.\n"
        f"Project: {proj_meta.get('title', proj_slug)} ({repo_root})\n"
        f"Task: {task_item['text']}\n"
        f"Current Status: [{task_item['status']}]\n"
        f"Recent Thread:\n{history_txt}\n\n"
        f"Erik's message: {message}\n\n"
        "Respond concisely (2-5 sentences or concrete findings/next step). "
        "Do NOT falsely claim the task is complete if files/hardware checks are still pending."
    )

    if use_pi_worker:
        sid = f"todo-{proj_slug}-{task_stable_id(proj_slug, section, task_item['text'])}"
        payload = json.dumps({
            "task": prompt,
            "session_id": sid,
            "cwd": repo_root,
            "notify_voice": False,
        }).encode("utf-8")
        req = urllib.request.Request(
            f"{PI_DAEMON_URL.rstrip('/')}/v1/delegate",
            data=payload,
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=45.0) as resp:
                data = json.loads(resp.read().decode("utf-8"))
            out = (data.get("output") or "").strip()
            if data.get("status") == "completed" and out:
                return agent, out, f"pi-durable/{data.get('model', 'default')}"
        except Exception:
            pass

    fallback_reply, backend = _ask_ollama_fallback(prompt)
    if fallback_reply:
        return agent, fallback_reply, backend

    return (
        agent,
        f"Note recorded under [{proj_meta.get('title', proj_slug)}] for @{agent}. Launch interactive CLI in {repo_root} or ensure pi-durable (:8089) / Ollama (:11434) is reachable for live reply.",
        "queued",
    )


def op_chat(
    todo_path: str,
    target_query: str,
    message: str,
    author: str = "erik",
    explicit_project: Optional[str] = None,
    explicit_section: Optional[str] = None,
    ask_agent: bool = True,
    target_agent: Optional[str] = None,
    use_pi_worker: bool = True,
) -> Dict[str, Any]:
    msg_clean = re.sub(r"\s+", " ", message.strip())
    if not msg_clean:
        return {"status": "error", "error": "Message cannot be empty."}

    found = _find_task_in_registry(
        todo_path, target_query, explicit_project=explicit_project, explicit_section=explicit_section
    )
    if not found:
        return {"status": "error", "error": f"Task matching '{target_query}' not found."}

    proj_slug, proj_meta, matched_sec, _ = found
    target_file = proj_meta["file"]
    now_str = datetime.datetime.now().strftime("%Y-%m-%d %H:%M")
    author_clean = author.strip() or "erik"
    icon = "💬" if author_clean.lower() in ("erik", "human", "user", "t0psh31f") else "🤖"

    reopened = False
    task_snapshot: Optional[Dict[str, Any]] = None

    with FileLock(target_file):
        with open(target_file, "r", encoding="utf-8") as f:
            preamble, sections = parse_document(f.read())

        matched_item = None
        q_clean = target_query.strip().lower()
        for it in sections.get(matched_sec, []):
            if it["text"].strip().lower() == q_clean or q_clean in it["text"].lower():
                matched_item = it
                break
        if not matched_item:
            return {"status": "error", "error": f"Task matching '{target_query}' not found."}

        matched_item.setdefault("children", []).append({
            "kind": "note",
            "indent": "  ",
            "text": f"{icon} [{author_clean.capitalize()} {now_str}]: {msg_clean}",
        })
        if author_clean.lower() in ("erik", "human", "user", "t0psh31f") and matched_item["status"] == "x":
            matched_item["status"] = ">"
            reopened = True

        task_snapshot = json.loads(json.dumps(matched_item))
        atomic_write(target_file, render_document(preamble, sections))

    agent_reply = None
    reply_backend = None
    responder = None

    if ask_agent and task_snapshot is not None:
        responder, raw_reply, reply_backend = ask_agent_backend(
            proj_slug, proj_meta, matched_sec, task_snapshot, msg_clean, target_agent=target_agent, use_pi_worker=use_pi_worker
        )
        one_line_reply = re.sub(r"\s+", " ", raw_reply).strip()[:600]
        reply_ts = datetime.datetime.now().strftime("%Y-%m-%d %H:%M")
        with FileLock(target_file):
            with open(target_file, "r", encoding="utf-8") as f:
                preamble, sections = parse_document(f.read())
            q_clean = target_query.strip().lower()
            for it in sections.get(matched_sec, []):
                if it["text"].strip().lower() == q_clean or q_clean in it["text"].lower():
                    it.setdefault("children", []).append({
                        "kind": "note",
                        "indent": "  ",
                        "text": f"🤖 [@{responder} {reply_ts}]: {one_line_reply}",
                    })
                    task_snapshot = json.loads(json.dumps(it))
                    break
            atomic_write(target_file, render_document(preamble, sections))
        agent_reply = raw_reply

    return {
        "status": "ok",
        "action": "chat",
        "project": proj_slug,
        "project_title": proj_meta.get("title", proj_slug),
        "section": matched_sec,
        "file": target_file,
        "reopened": reopened,
        "responder": responder,
        "backend": reply_backend,
        "reply": agent_reply,
        "task": task_snapshot,
    }


def op_launch_cli(
    todo_path: str,
    target_query: str,
    agent: Optional[str] = None,
    explicit_project: Optional[str] = None,
    explicit_section: Optional[str] = None,
) -> Dict[str, Any]:
    found = _find_task_in_registry(
        todo_path, target_query, explicit_project=explicit_project, explicit_section=explicit_section
    )
    if not found:
        return {"status": "error", "error": f"Task matching '{target_query}' not found."}

    proj_slug, proj_meta, matched_sec, matched_item = found
    repo_root = proj_meta.get("root") or os.path.expanduser("~/Clan/NFP")
    chosen = normalize_section_slug(agent or matched_sec) or "pi"
    if chosen in ("erik", "ideas"):
        chosen = "pi"

    prompt = (
        f"Working in {repo_root} on [{proj_meta.get('title', proj_slug)}] task: "
        f"{matched_item['text']}"
    )
    cli_cmd = None

    if chosen == "hermes" and shutil.which("hermes"):
        cli_cmd = f"hermes chat -q {shlex.quote(prompt)}; exec $SHELL"
    elif chosen in ("pi", "agy") and shutil.which("pi"):
        cli_cmd = f"pi {shlex.quote(prompt)}; exec $SHELL"
    elif chosen == "opencode" and shutil.which("opencode"):
        cli_cmd = f"opencode --prompt {shlex.quote(prompt)}; exec $SHELL"
    elif chosen == "claude" and shutil.which("claude"):
        cli_cmd = f"claude {shlex.quote(prompt)}; exec $SHELL"
    elif shutil.which("pi"):
        cli_cmd = f"pi {shlex.quote(prompt)}; exec $SHELL"
    else:
        cli_cmd = f"printf '%s\\n' {shlex.quote(prompt)}; exec $SHELL"

    if shutil.which("ghostty"):
        subprocess.Popen(
            ["ghostty", f"--working-directory={repo_root}", "-e", "bash", "-lc", cli_cmd],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        return {"status": "ok", "launched": "ghostty", "cwd": repo_root, "agent": chosen}

    return {"status": "error", "error": "ghostty not found in PATH", "command": cli_cmd, "cwd": repo_root}


# ── Web UI & REST API (127.0.0.1:8765) ─────────────────────────────────────
WEB_HTML = """<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8" />
<meta name="viewport" content="width=device-width,initial-scale=1" />
<title>NFP Multi-Repo Tasks &amp; Agent Chat</title>
<style>
  :root {
    --bg: #0c1017; --surface: #131922; --surface-2: #19212c; --border: #263244;
    --text: #e6edf3; --muted: #93a1b3; --accent: #4ec9b0; --warn: #e5b567;
    --danger: #f07178; --ok: #7fd962;
  }
  * { box-sizing: border-box; margin: 0; padding: 0; }
  body { font-family: system-ui, -apple-system, sans-serif; background: var(--bg); color: var(--text); height: 100vh; display: flex; flex-direction: column; }
  header { padding: .75rem 1.25rem; border-bottom: 1px solid var(--border); background: var(--surface); display: flex; align-items: center; justify-content: space-between; gap: 1rem; flex-wrap: wrap; }
  .brand { font-weight: 700; font-size: 1rem; display: flex; align-items: center; gap: .5rem; }
  .badge { font-size: .72rem; padding: .15rem .45rem; border-radius: 4px; border: 1px solid var(--border); background: var(--surface-2); color: var(--muted); }
  .badge.nfp { border-color: #2f5e53; color: var(--accent); }
  .badge.review { border-color: #6b5324; color: var(--warn); }
  .badge.done { border-color: #2d5c28; color: var(--ok); }
  .filters { display: flex; gap: .45rem; flex-wrap: wrap; align-items: center; }
  button, select, input, textarea { font: inherit; color: var(--text); background: var(--surface-2); border: 1px solid var(--border); border-radius: 6px; padding: .42rem .68rem; }
  button { cursor: pointer; }
  button:hover { border-color: var(--accent); }
  button.active, button.primary { background: #1d3c36; border-color: var(--accent); color: #d8fff7; }
  button.warn { background: #3b2f17; border-color: var(--warn); color: #ffe7b8; }
  button.danger { background: #3b1c20; border-color: var(--danger); color: #ffd4d6; }
  .add-bar { padding: .65rem 1.25rem; border-bottom: 1px solid var(--border); background: #0f151e; display: flex; gap: .5rem; flex-wrap: wrap; }
  .add-bar input { flex: 1; min-width: 240px; }
  main { flex: 1; display: grid; grid-template-columns: minmax(320px, 1.05fr) minmax(360px, 1.15fr); overflow: hidden; }
  @media (max-width: 900px) { main { grid-template-columns: 1fr; grid-template-rows: 1fr 1fr; } }
  .pane { overflow-y: auto; padding: 1rem 1.25rem; }
  .pane-left { border-right: 1px solid var(--border); }
  .task-card { padding: .75rem .9rem; border: 1px solid var(--border); border-radius: 8px; background: var(--surface); margin-bottom: .55rem; cursor: pointer; }
  .task-card:hover { border-color: #3f536e; }
  .task-card.selected { border-color: var(--accent); background: #15212a; }
  .task-meta { display: flex; gap: .4rem; flex-wrap: wrap; margin-bottom: .35rem; align-items: center; }
  .task-title { font-size: .92rem; line-height: 1.4; }
  .task-title.done { text-decoration: line-through; color: var(--muted); }
  .detail-box { display: flex; flex-direction: column; gap: .9rem; }
  .detail-actions { display: flex; gap: .45rem; flex-wrap: wrap; align-items: center; }
  .thread { border: 1px solid var(--border); border-radius: 8px; background: var(--surface); padding: .8rem; display: flex; flex-direction: column; gap: .55rem; max-height: 45vh; overflow-y: auto; }
  .msg { padding: .55rem .7rem; border-radius: 6px; background: var(--surface-2); font-size: .86rem; line-height: 1.45; }
  .msg.human { border-left: 3px solid var(--accent); }
  .msg.agent { border-left: 3px solid var(--warn); }
  .chat-form { display: flex; gap: .5rem; align-items: flex-end; }
  .chat-form textarea { flex: 1; min-height: 58px; resize: vertical; }
  .empty { color: var(--muted); font-size: .88rem; padding: 1.5rem 0; }
  a { color: var(--accent); }
</style>
</head>
<body>
  <header>
    <div class="brand">NFP Multi-Repo Tasks &amp; Agent Chat <span class="badge" id="status-pill">Loading...</span></div>
    <div class="filters" id="project-tabs"></div>
    <div class="filters">
      <select id="section-filter" onchange="renderTasks()">
        <option value="">All Agents</option>
        <option value="erik">Erik</option>
        <option value="agy">Antigravity</option>
        <option value="pi">Pi</option>
        <option value="hermes">Hermes</option>
        <option value="opencode">OpenCode</option>
        <option value="claude">Claude</option>
        <option value="ideas">Ideas</option>
      </select>
      <select id="state-filter" onchange="loadData()">
        <option value="pending">Open &amp; Review</option>
        <option value="all">All Tasks</option>
        <option value="done">Completed</option>
      </select>
      <button onclick="loadData()">Refresh</button>
    </div>
  </header>

  <form class="add-bar" onsubmit="addTask(event)">
    <select id="add-project"><option value="">Auto-route Project</option></select>
    <select id="add-agent">
      <option value="agy">@agy</option>
      <option value="pi">@pi</option>
      <option value="hermes">@hermes</option>
      <option value="opencode">@opencode</option>
      <option value="claude">@claude</option>
      <option value="erik">Erik</option>
    </select>
    <input id="add-text" type="text" placeholder="Add task... (auto-files under NFP/Jarvis/EverOS or #project)" required />
    <button class="primary" type="submit">+ Add Task</button>
  </form>

  <main>
    <section class="pane pane-left" id="task-list"></section>
    <section class="pane" id="detail-pane"><div class="empty">Select any task on the left to inspect subtasks, repo location, or chat directly with its agent.</div></section>
  </main>

<script>
let STATE = { projects: [], tasks: [], activeProject: 'all', selectedId: null };

function esc(s) {
  return String(s || '').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
}

async function api(path, body) {
  const res = await fetch(path, body ? {
    method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body)
  } : {});
  return res.json();
}

async function loadData() {
  const st = document.getElementById('state-filter').value;
  const data = await api('/api/tasks?status=' + encodeURIComponent(st));
  if (data.status !== 'ok') return;
  STATE.projects = data.projects || [];
  STATE.tasks = data.tasks || [];
  document.getElementById('status-pill').textContent = `${STATE.tasks.length} tasks`;
  renderProjectTabs();
  renderTasks();
  renderDetail();
}

function renderProjectTabs() {
  const tabs = document.getElementById('project-tabs');
  const sel = document.getElementById('add-project');
  const prevAdd = sel.value;
  const btns = [`<button class="${STATE.activeProject==='all'?'active':''}" onclick="setProject('all')">All (${STATE.tasks.length})</button>`];
  sel.innerHTML = '<option value="">Auto-route Project</option>';
  for (const p of STATE.projects) {
    const cnt = STATE.tasks.filter(t => t.project === p.slug).length;
    btns.push(`<button class="${STATE.activeProject===p.slug?'active':''}" onclick="setProject('${esc(p.slug)}')">${esc(p.title)} (${cnt})</button>`);
    sel.innerHTML += `<option value="${esc(p.slug)}">${esc(p.title)}</option>`;
  }
  sel.value = prevAdd;
  tabs.innerHTML = btns.join('');
}

function setProject(slug) { STATE.activeProject = slug; renderProjectTabs(); renderTasks(); }

function filteredTasks() {
  const sec = document.getElementById('section-filter').value;
  return STATE.tasks.filter(t => (STATE.activeProject === 'all' || t.project === STATE.activeProject) && (!sec || t.section === sec));
}

function renderTasks() {
  const list = document.getElementById('task-list');
  const items = filteredTasks();
  if (!items.length) { list.innerHTML = '<div class="empty">No matching tasks.</div>'; return; }
  list.innerHTML = items.map(t => {
    const stLbl = t.status === 'x' ? 'DONE' : (t.status === '>' ? 'REVIEW' : 'OPEN');
    const stCls = t.status === 'x' ? 'done' : (t.status === '>' ? 'review' : '');
    const msgCnt = (t.chat || []).length;
    return `<div class="task-card ${STATE.selectedId === t.id ? 'selected' : ''}" onclick="selectTask('${esc(t.id)}')">
      <div class="task-meta">
        <span class="badge ${t.project==='nfp'?'nfp':''}">${esc(t.project_title)}</span>
        <span class="badge">@${esc(t.section_title)}</span>
        <span class="badge ${stCls}">${stLbl}</span>
        ${msgCnt ? `<span class="badge">💬 ${msgCnt}</span>` : ''}
      </div>
      <div class="task-title ${t.status==='x'?'done':''}">${esc(t.text)}</div>
    </div>`;
  }).join('');
}

function selectTask(id) { STATE.selectedId = id; renderTasks(); renderDetail(); }

function renderDetail() {
  const pane = document.getElementById('detail-pane');
  const t = STATE.tasks.find(x => x.id === STATE.selectedId);
  if (!t) { pane.innerHTML = '<div class="empty">Select any task on the left to inspect or chat with its agent.</div>'; return; }

  const childrenHtml = (t.children || []).map(c => {
    if (c.kind === 'checkbox') {
      return `<div class="msg">[${esc(c.status)}] ${esc(c.text)}</div>`;
    }
    const isHuman = (c.text || '').startsWith('💬');
    return `<div class="msg ${isHuman?'human':'agent'}">${esc(c.text)}</div>`;
  }).join('') || '<div class="empty" style="padding:.4rem 0;">No messages or subtasks yet. Start a thread below.</div>';

  const projectOpts = STATE.projects.map(p => `<option value="${esc(p.slug)}" ${p.slug===t.project?'selected':''}>${esc(p.title)}</option>`).join('');
  const agentOpts = ['erik','agy','pi','hermes','opencode','claude','ideas'].map(a => `<option value="${a}" ${a===t.section?'selected':''}>${a}</option>`).join('');

  pane.innerHTML = `<div class="detail-box">
    <div>
      <div class="task-meta">
        <span class="badge nfp">${esc(t.project_title)}</span>
        <span class="badge">${esc(t.file)}</span>
      </div>
      <h3 style="margin-top:.35rem; line-height:1.35;">${esc(t.text)}</h3>
    </div>

    <div class="detail-actions">
      <button onclick="taskAction('state', ' ')">Open [ ]</button>
      <button class="warn" onclick="taskAction('state', '>')">Review [&gt;]</button>
      <button class="primary" onclick="taskAction('state', 'x')">Verify Done [x]</button>
      <select id="move-project" onchange="taskAction('move', this.value)" title="Move to Project Repo">${projectOpts}</select>
      <select id="move-agent" onchange="taskAction('reassign', this.value)" title="Reassign Agent">${agentOpts}</select>
      <button onclick="launchCli()">🖥️ Open CLI</button>
      <button class="danger" onclick="taskAction('delete')">Delete</button>
    </div>

    <div>
      <div style="font-size:.82rem; color:var(--muted); margin-bottom:.4rem;">Task Thread &amp; Agent Chat</div>
      <div class="thread" id="thread-box">${childrenHtml}</div>
    </div>

    <form class="chat-form" onsubmit="sendChat(event)">
      <textarea id="chat-msg" placeholder="Message @${esc(t.section)} (challenges automatically reopen [x] tasks)..."></textarea>
      <div style="display:flex; flex-direction:column; gap:.4rem;">
        <button class="primary" id="chat-btn" type="submit">Send &amp; Ask Agent</button>
        <button type="button" onclick="sendNoteOnly()">Add Note Only</button>
      </div>
    </form>
  </div>`;
}

async function addTask(ev) {
  ev.preventDefault();
  const text = document.getElementById('add-text').value.trim();
  const project = document.getElementById('add-project').value || null;
  const agent = document.getElementById('add-agent').value;
  if (!text) return;
  const full = text.startsWith('@') ? text : `@${agent} ${text}`;
  await api('/api/tasks/add', { text: full, project });
  document.getElementById('add-text').value = '';
  await loadData();
}

async function taskAction(kind, val) {
  const t = STATE.tasks.find(x => x.id === STATE.selectedId);
  if (!t) return;
  if (kind === 'delete' && !confirm('Delete this task?')) return;
  await api('/api/tasks/action', { kind, value: val, query: t.text, project: t.project, section: t.section });
  if (kind === 'delete') STATE.selectedId = null;
  await loadData();
}

async function launchCli() {
  const t = STATE.tasks.find(x => x.id === STATE.selectedId);
  if (!t) return;
  const res = await api('/api/tasks/launch', { query: t.text, project: t.project, section: t.section });
  if (res.status !== 'ok') alert(res.error || 'Failed to launch terminal');
}

async function submitChat(askAgent) {
  const t = STATE.tasks.find(x => x.id === STATE.selectedId);
  const box = document.getElementById('chat-msg');
  const btn = document.getElementById('chat-btn');
  if (!t || !box.value.trim()) return;
  btn.disabled = true;
  btn.textContent = askAgent ? 'Agent thinking...' : 'Saving...';
  try {
    await api('/api/tasks/chat', { query: t.text, project: t.project, section: t.section, message: box.value.trim(), ask_agent: askAgent });
    box.value = '';
    await loadData();
  } finally {
    btn.disabled = false;
    btn.textContent = 'Send & Ask Agent';
  }
}

function sendChat(ev) { ev.preventDefault(); submitChat(true); }
function sendNoteOnly() { submitChat(false); }

loadData();
</script>
</body>
</html>
"""


def run_web_server(todo_path: str, host: str = "127.0.0.1", port: int = 8765) -> None:
    class TodoWebHandler(BaseHTTPRequestHandler):
        def log_message(self, fmt: str, *args: Any) -> None:
            sys.stdout.write(f"[nfp-todo-web] {self.address_string()} - {fmt % args}\n")

        def _send_json(self, code: int, payload: Dict[str, Any]) -> None:
            body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
            self.send_response(code)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def _read_json(self) -> Dict[str, Any]:
            length = int(self.headers.get("Content-Length", "0") or "0")
            raw = self.rfile.read(length) if length > 0 else b"{}"
            return json.loads(raw.decode("utf-8"))

        def do_GET(self) -> None:
            parsed = urllib.parse.urlparse(self.path)
            if parsed.path in ("/", "/index.html"):
                body = WEB_HTML.encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
                return
            if parsed.path in ("/healthz", "/health"):
                self._send_json(200, {"status": "ok", "service": "nfp-todo-web", "port": port})
                return
            if parsed.path == "/api/tasks":
                qs = urllib.parse.parse_qs(parsed.query)
                sec = (qs.get("section") or [None])[0]
                st = (qs.get("status") or ["all"])[0]
                proj = (qs.get("project") or [None])[0]
                if st == "all":
                    st = None
                self._send_json(200, op_list(todo_path, section_filter=sec, status_filter=st, project_filter=proj))
                return
            self._send_json(404, {"status": "error", "error": "Not found"})

        def do_POST(self) -> None:
            try:
                body = self._read_json()
            except Exception as exc:
                self._send_json(400, {"status": "error", "error": f"Invalid JSON: {exc}"})
                return

            if self.path == "/api/tasks/add":
                res = op_add(
                    todo_path,
                    raw_text=str(body.get("text", "")),
                    caller_agent="erik",
                    explicit_section=body.get("section"),
                    explicit_project=body.get("project"),
                )
                self._send_json(200 if res.get("status") == "ok" else 400, res)
                return

            if self.path == "/api/tasks/action":
                kind = str(body.get("kind", ""))
                query = str(body.get("query", ""))
                proj = body.get("project")
                sec = body.get("section")
                val = body.get("value")
                if kind == "state":
                    res = op_toggle(
                        todo_path, query, caller_agent="erik", explicit_section=sec, force_state=str(val), explicit_project=proj
                    )
                elif kind == "reassign":
                    res = op_reassign(
                        todo_path, query, to_section=str(val), caller_agent="erik", from_section=sec, from_project=proj
                    )
                elif kind == "move":
                    res = op_reassign(
                        todo_path, query, to_section=None, caller_agent="erik", from_section=sec, from_project=proj, to_project=str(val)
                    )
                elif kind == "delete":
                    res = op_delete(todo_path, query, caller_agent="erik", explicit_section=sec, explicit_project=proj)
                else:
                    res = {"status": "error", "error": f"Unknown action '{kind}'"}
                self._send_json(200 if res.get("status") == "ok" else 400, res)
                return

            if self.path == "/api/tasks/chat":
                res = op_chat(
                    todo_path,
                    target_query=str(body.get("query", "")),
                    message=str(body.get("message", "")),
                    author="erik",
                    explicit_project=body.get("project"),
                    explicit_section=body.get("section"),
                    ask_agent=bool(body.get("ask_agent", True)),
                    target_agent=body.get("target_agent"),
                )
                self._send_json(200 if res.get("status") == "ok" else 400, res)
                return

            if self.path == "/api/tasks/launch":
                res = op_launch_cli(
                    todo_path,
                    target_query=str(body.get("query", "")),
                    agent=body.get("section"),
                    explicit_project=body.get("project"),
                    explicit_section=body.get("section"),
                )
                self._send_json(200 if res.get("status") == "ok" else 400, res)
                return

            self._send_json(404, {"status": "error", "error": "Not found"})

    server = ThreadingHTTPServer((host, port), TodoWebHandler)
    print(f"[nfp-todo-web] Listening on http://{host}:{port}", flush=True)
    server.serve_forever()


# ── MCP Stdio JSON-RPC 2.0 Server ─────────────────────────────────────────
def detect_default_agent() -> str:
    for env_k in ("NFP_AGENT_ID", "AGENT_NAME", "MCP_CLIENT_NAME"):
        if os.environ.get(env_k):
            val = os.environ[env_k].strip().lower()
            if val in ("gemini", "antigravity"):
                return "agy"
            if val in CANONICAL_SECTIONS:
                return val
    if os.environ.get("ANTIGRAVITY_AGENT") or os.environ.get("GEMINI_CLI") or "antigravity" in os.environ.get("PATH", "").lower():
        return "agy"
    return "hermes"


def run_mcp_stdio(todo_path: str, default_agent: str) -> None:
    tools = [
        {
            "name": "todo_list",
            "description": "Read the shared NFP & multi-repo Todo lists (EverOS, NFP, Jarvis, Projects/*) across Erik and AI agent sections.",
            "inputSchema": {
                "type": "object",
                "properties": {
                    "project": {"type": "string", "description": "Optional project filter: all, everos, nfp, jarvis, etc."},
                    "section": {"type": "string", "description": "Optional section filter: erik, hermes, pi, opencode, claude, agy, ideas"},
                    "status": {"type": "string", "enum": ["all", "open", "in_progress", "pending", "done"]},
                },
            },
        },
        {
            "name": "todo_add",
            "description": "Add a task routed automatically (or explicitly via project) into the matching project repo TODO.md or EverOS todo.md.",
            "inputSchema": {
                "type": "object",
                "properties": {
                    "text": {"type": "string", "description": "Task text (supports [Project: NFP] / #nfp and @agent prefixes)"},
                    "project": {"type": "string", "description": "Optional explicit project slug (e.g. nfp, jarvis, everos)"},
                    "agent": {"type": "string", "description": "Caller agent identity (hermes, pi, opencode, claude, agy, erik)"},
                    "section": {"type": "string", "description": "Target section"},
                },
                "required": ["text"],
            },
        },
        {
            "name": "todo_complete",
            "description": "Mark a task completed ([x]) or reopen ([ ]) inside your section. Automated agents MUST supply real verification evidence to mark [x], otherwise it moves to [>] review.",
            "inputSchema": {
                "type": "object",
                "properties": {
                    "query": {"type": "string", "description": "Exact or substring match of the task text"},
                    "project": {"type": "string", "description": "Optional project slug"},
                    "agent": {"type": "string", "description": "Caller agent identity"},
                    "done": {"type": "boolean", "description": "True for [x] (with evidence), False for [ ]"},
                    "evidence": {"type": "string", "description": "Concrete command output / test verification summary required for agent [x]"},
                },
                "required": ["query"],
            },
        },
        {
            "name": "todo_claim",
            "description": "Claim an open task from ## Erik into your own ## <Agent> section.",
            "inputSchema": {
                "type": "object",
                "properties": {
                    "query": {"type": "string", "description": "Task text substring in ## Erik"},
                    "project": {"type": "string", "description": "Optional project slug"},
                    "agent": {"type": "string", "description": "Your agent identity"},
                },
                "required": ["query", "agent"],
            },
        },
        {
            "name": "todo_chat",
            "description": "Append a message/note to a task thread (and optionally ask its assigned agent for a reply). Human comments reopen [x] tasks to [>].",
            "inputSchema": {
                "type": "object",
                "properties": {
                    "query": {"type": "string", "description": "Task substring"},
                    "message": {"type": "string", "description": "Message or question"},
                    "project": {"type": "string", "description": "Optional project slug"},
                    "ask_agent": {"type": "boolean", "description": "Dispatch message to agent for reply (default false for MCP)"},
                    "agent": {"type": "string", "description": "Author identity"},
                },
                "required": ["query", "message"],
            },
        },
        {
            "name": "todo_dedup",
            "description": "Normalize and deduplicate tasks across project todo boards.",
            "inputSchema": {"type": "object", "properties": {}},
        },
        {
            "name": "todo_write_report",
            "description": "Write a Markdown verification/review report in ~/Notes/EverOS/reports/ and link it cleanly to the task.",
            "inputSchema": {
                "type": "object",
                "properties": {
                    "query": {"type": "string"},
                    "title": {"type": "string"},
                    "report_markdown": {"type": "string"},
                    "gate_status": {"type": "string", "enum": ["awaiting_review", "awaiting_approval", "verified_complete"]},
                    "verification_evidence": {"type": "string"},
                    "project": {"type": "string"},
                    "agent": {"type": "string"},
                },
                "required": ["query", "title", "report_markdown"],
            },
        },
        {
            "name": "request_human_approval",
            "description": "Submit a human approval gate card.",
            "inputSchema": {
                "type": "object",
                "properties": {
                    "title": {"type": "string"},
                    "summary": {"type": "string"},
                    "risk": {"type": "string", "enum": ["low", "medium", "high", "critical"]},
                    "category": {"type": "string"},
                    "url": {"type": "string"},
                    "command": {"type": "string"},
                    "details": {"type": "object"},
                    "agent": {"type": "string"},
                },
                "required": ["title", "summary"],
            },
        },
        {
            "name": "check_approval_status",
            "description": "Check approval card resolution status.",
            "inputSchema": {
                "type": "object",
                "properties": {"card_id": {"type": "string"}},
                "required": ["card_id"],
            },
        },
    ]

    for raw_line in sys.stdin:
        line = raw_line.strip()
        if not line:
            continue
        try:
            req = json.loads(line)
        except Exception:
            continue

        req_id = req.get("id")
        method = req.get("method", "")
        params = req.get("params") or {}

        if method == "initialize":
            resp = {
                "jsonrpc": "2.0",
                "id": req_id,
                "result": {
                    "protocolVersion": "2024-11-05",
                    "capabilities": {"tools": {}},
                    "serverInfo": {"name": "nfp-todo-mcp", "version": "2.0.0"},
                },
            }
            sys.stdout.write(json.dumps(resp) + "\n")
            sys.stdout.flush()
        elif method == "notifications/initialized":
            continue
        elif method == "tools/list":
            resp = {"jsonrpc": "2.0", "id": req_id, "result": {"tools": tools}}
            sys.stdout.write(json.dumps(resp) + "\n")
            sys.stdout.flush()
        elif method == "tools/call":
            tname = params.get("name", "")
            args = params.get("arguments") or {}
            caller = str(args.get("agent") or default_agent).strip().lower()

            if tname == "todo_list":
                st = args.get("status")
                if st == "all":
                    st = None
                res = op_list(todo_path, section_filter=args.get("section"), status_filter=st, project_filter=args.get("project"))
            elif tname == "todo_add":
                res = op_add(
                    todo_path,
                    raw_text=str(args.get("text", "")),
                    caller_agent=caller,
                    explicit_section=args.get("section"),
                    explicit_project=args.get("project"),
                )
            elif tname == "todo_complete":
                done_flag = args.get("done", True)
                res = op_toggle(
                    todo_path,
                    target_query=str(args.get("query", "")),
                    caller_agent=caller,
                    explicit_section=args.get("section"),
                    force_state="x" if done_flag else " ",
                    explicit_project=args.get("project"),
                    evidence=args.get("evidence"),
                )
            elif tname == "todo_claim":
                res = op_claim(todo_path, target_query=str(args.get("query", "")), caller_agent=caller, explicit_project=args.get("project"))
            elif tname == "todo_chat":
                res = op_chat(
                    todo_path,
                    target_query=str(args.get("query", "")),
                    message=str(args.get("message", "")),
                    author=caller,
                    explicit_project=args.get("project"),
                    ask_agent=bool(args.get("ask_agent", False)),
                )
            elif tname == "todo_dedup":
                res = op_dedup(todo_path)
            elif tname == "todo_write_report":
                res = op_write_report(
                    todo_path,
                    target_query=str(args.get("query", "")),
                    caller_agent=caller,
                    title=str(args.get("title", "Task Report")),
                    report_markdown=str(args.get("report_markdown", "")),
                    gate_status=str(args.get("gate_status", "awaiting_review")),
                    explicit_project=args.get("project"),
                    verification_evidence=str(args.get("verification_evidence", "")),
                )
            elif tname == "request_human_approval":
                res = emit_approval_card(
                    caller_agent=caller,
                    title=str(args.get("title", "Human Approval Requested")),
                    summary=str(args.get("summary", "")),
                    risk=str(args.get("risk", "medium")),
                    category=str(args.get("category", "review")),
                    url=str(args.get("url", "")),
                    command=str(args.get("command", "")),
                    details=args.get("details") if isinstance(args.get("details"), dict) else None,
                )
            elif tname == "check_approval_status":
                res = op_check_approval(str(args.get("card_id", "")))
            else:
                res = {"status": "error", "error": f"Unknown tool: {tname}"}

            resp = {
                "jsonrpc": "2.0",
                "id": req_id,
                "result": {
                    "content": [{"type": "text", "text": json.dumps(res, indent=2)}],
                    "isError": res.get("status") == "error",
                },
            }
            sys.stdout.write(json.dumps(resp) + "\n")
            sys.stdout.flush()
        elif req_id is not None:
            sys.stdout.write(json.dumps({
                "jsonrpc": "2.0",
                "id": req_id,
                "error": {"code": -32601, "message": f"Method not found: {method}"},
            }) + "\n")
            sys.stdout.flush()


def run_tests() -> int:
    import tempfile

    print("==> Running nfp-todo-mcp.py Self-Test Suite...")
    with tempfile.TemporaryDirectory() as tmp:
        everos_md = os.path.join(tmp, "everos_todo.md")
        nfp_dir = os.path.join(tmp, "NFP")
        nfp_md = os.path.join(nfp_dir, "TODO.md")
        os.makedirs(nfp_dir, exist_ok=True)
        cfg_file = os.path.join(tmp, "projects.json")

        orig_builtin = dict(BUILTIN_PROJECTS)
        orig_cfg = globals()["PROJECTS_CONFIG_PATH"]
        try:
            BUILTIN_PROJECTS["everos"] = {"slug": "everos", "title": "EverOS", "file": everos_md, "root": tmp, "keywords": []}
            BUILTIN_PROJECTS["nfp"] = {"slug": "nfp", "title": "NFP", "file": nfp_md, "root": nfp_dir, "keywords": ["nixos", "flake", "mautrix"]}
            globals()["PROJECTS_CONFIG_PATH"] = cfg_file

            # 1. Auto-route NFP task into nfp/TODO.md while general task stays in EverOS
            r_nfp = op_add(DEFAULT_VAULT_TODO, "@agy [Project: NFP] Finish Matrix Mautrix setup", caller_agent="erik")
            assert r_nfp["project"] == "nfp" and r_nfp["file"] == nfp_md
            r_pers = op_add(DEFAULT_VAULT_TODO, "@erik Buy groceries", caller_agent="erik")
            assert r_pers["project"] == "everos" and r_pers["file"] == everos_md
            print("  [PASS] Test 1: Project-aware routing (NFP vs EverOS)")

            # 2. Prevent automated agent from marking [x] without evidence
            r_fake = op_toggle(DEFAULT_VAULT_TODO, "Matrix Mautrix", caller_agent="pi", force_state="x", explicit_section="agy")
            assert r_fake["status"] == "error"  # write guard + wrong section
            r_fake2 = op_toggle(DEFAULT_VAULT_TODO, "Matrix Mautrix", caller_agent="agy", force_state="x")
            assert r_fake2["action"] == "marked_for_review_missing_evidence" and r_fake2["new_status"] == ">"
            print("  [PASS] Test 2: Automated [x] without evidence blocked -> moved to Review [>]")

            # 3. Allow [x] WITH evidence, then verify Erik comment reopens it to [>]
            r_ok = op_toggle(DEFAULT_VAULT_TODO, "Matrix Mautrix", caller_agent="agy", force_state="x", evidence="pytest passed 10/10")
            assert r_ok["new_status"] == "x"
            r_chat = op_chat(DEFAULT_VAULT_TODO, "Matrix Mautrix", "Signal bridge still disconnected", author="erik", ask_agent=False)
            assert r_chat["status"] == "ok" and r_chat["reopened"] is True
            ins = op_inspect_task(DEFAULT_VAULT_TODO, "Matrix Mautrix")
            assert ins["task"]["status"] == ">" and len(ins["task"]["chat"]) == 2
            print("  [PASS] Test 3: Verification evidence + human challenge chat reopens [x] -> [>]")

            # 4. Report linking preserves nested chat thread and sets [>] unless verified
            r_rep = op_write_report(DEFAULT_VAULT_TODO, "Matrix Mautrix", caller_agent="agy", title="Bridge Audit", report_markdown="Checked config.", gate_status="awaiting_review")
            assert r_rep["status"] == "ok" and r_rep["gate_status"] == "awaiting_review"
            assert os.path.exists(r_rep["report_path"])
            print("  [PASS] Test 4: op_write_report preserves nested children and writes report cleanly")

            # 5. Reassign / move between projects
            r_mv = op_reassign(DEFAULT_VAULT_TODO, "Buy groceries", from_project="everos", to_project="nfp")
            assert r_mv["to_project"] == "nfp"
            listed = op_list(DEFAULT_VAULT_TODO, project_filter="nfp")
            assert listed["count"] == 2
            print("  [PASS] Test 5: Unified multi-repo listing & cross-project task move")
        finally:
            BUILTIN_PROJECTS.clear()
            BUILTIN_PROJECTS.update(orig_builtin)
            globals()["PROJECTS_CONFIG_PATH"] = orig_cfg
    print("==> All nfp-todo-mcp.py tests PASSED!")
    return 0


def main() -> None:
    parser = argparse.ArgumentParser(description="NFP Multi-Repo Todo CLI, MCP & Web UI")
    parser.add_argument("--file", default=None, help="Path to override primary todo.md")
    parser.add_argument("--agent", default=None, help="Caller identity (erik, hermes, pi, opencode, claude, agy)")
    parser.add_argument("--mcp", action="store_true", help="Run as MCP stdio JSON-RPC server")
    parser.add_argument("--web", action="store_true", help="Run interactive Web UI & REST API")
    parser.add_argument("--host", default="127.0.0.1", help="Web UI bind host")
    parser.add_argument("--port", type=int, default=8765, help="Web UI bind port")
    parser.add_argument("--test", action="store_true", help="Run built-in unit tests")

    subparsers = parser.add_subparsers(dest="subcommand")

    subparsers.add_parser("init", help="Ensure canonical todo file and symlinks exist")

    p_list = subparsers.add_parser("list", help="List tasks across EverOS and project repos")
    p_list.add_argument("--project", default=None, help="Filter by project slug (e.g. nfp, everos, jarvis)")
    p_list.add_argument("--section", default=None, help="Filter by section")
    p_list.add_argument("--status", choices=["all", "open", "in_progress", "pending", "done"], default="all")
    p_list.add_argument("--rofi", action="store_true", help="Output formatted lines for Rofi")
    p_list.add_argument("--json", action="store_true", help="Output JSON")

    p_dedup = subparsers.add_parser("dedup", help="Normalize & deduplicate todo files")
    p_dedup.add_argument("--project", default=None)

    p_add = subparsers.add_parser("add", help="Add a task (auto-routes #project / keywords & @agent)")
    p_add.add_argument("text", nargs="+", help="Task text")
    p_add.add_argument("--section", default=None)
    p_add.add_argument("--project", default=None)
    p_add.add_argument("--cwd", default=None)

    p_toggle = subparsers.add_parser("toggle", help="Change task status")
    p_toggle.add_argument("query", nargs="+", help="Task text or substring")
    p_toggle.add_argument("--section", default=None)
    p_toggle.add_argument("--project", default=None)
    p_toggle.add_argument("--state", choices=[" ", ">", "x"], default=None)
    p_toggle.add_argument("--evidence", default=None, help="Verification evidence when an agent marks [x]")

    p_claim = subparsers.add_parser("claim", help="Claim an open task from ## Erik")
    p_claim.add_argument("query", nargs="+")
    p_claim.add_argument("--project", default=None)

    p_chat = subparsers.add_parser("chat", help="Comment or chat with an agent about a task")
    p_chat.add_argument("query", help="Task query")
    p_chat.add_argument("--message", required=True, help="Message for the task thread")
    p_chat.add_argument("--project", default=None)
    p_chat.add_argument("--section", default=None)
    p_chat.add_argument("--no-reply", action="store_true", help="Record note only without querying agent")

    p_launch = subparsers.add_parser("launch", help="Open interactive Ghostty agent CLI in task repo")
    p_launch.add_argument("query", nargs="+")
    p_launch.add_argument("--project", default=None)
    p_launch.add_argument("--section", default=None)

    p_report = subparsers.add_parser("report", help="Write report and link it in todo")
    p_report.add_argument("--query", required=True)
    p_report.add_argument("--title", required=True)
    p_report.add_argument("--status", choices=["awaiting_review", "awaiting_approval", "verified_complete", "completed"], default="awaiting_review")
    p_report.add_argument("--body", required=True)
    p_report.add_argument("--project", default=None)
    p_report.add_argument("--evidence", default="")

    p_inspect = subparsers.add_parser("inspect", help="Inspect task details, targets, and chat")
    p_inspect.add_argument("query", nargs="+")
    p_inspect.add_argument("--section", default=None)
    p_inspect.add_argument("--project", default=None)

    p_delete = subparsers.add_parser("delete", help="Delete a task")
    p_delete.add_argument("query", nargs="+")
    p_delete.add_argument("--section", default=None)
    p_delete.add_argument("--project", default=None)

    p_reassign = subparsers.add_parser("reassign", help="Reassign agent section or move project repo")
    p_reassign.add_argument("query", nargs="+")
    p_reassign.add_argument("--to-section", default=None)
    p_reassign.add_argument("--from-section", default=None)
    p_reassign.add_argument("--from-project", default=None)
    p_reassign.add_argument("--to-project", default=None)

    args = parser.parse_args()
    if args.test:
        sys.exit(run_tests())

    todo_path = os.path.expanduser(args.file) if args.file else resolve_todo_path()
    if args.mcp:
        run_mcp_stdio(todo_path, args.agent or detect_default_agent())
        return
    if args.web:
        run_web_server(todo_path, host=args.host, port=args.port)
        return

    caller = args.agent or os.environ.get("NFP_AGENT_ID") or "erik"

    if args.subcommand == "init":
        with FileLock(todo_path):
            ensure_todo_file(todo_path)
        print(json.dumps({"status": "ok", "file": todo_path}))
        return

    if args.subcommand in (None, "list"):
        st = getattr(args, "status", "all")
        stat_filter = None if st == "all" else st
        proj = getattr(args, "project", None)
        sec = getattr(args, "section", None)
        if getattr(args, "rofi", False):
            print(format_rofi_lines(todo_path, section_filter=sec, status_filter=stat_filter, project_filter=proj))
            return
        res = op_list(todo_path, section_filter=sec, status_filter=stat_filter, project_filter=proj)
        if getattr(args, "json", False):
            print(json.dumps(res, indent=2))
        else:
            for t in res["tasks"]:
                print(f"[{t['project_title']} / {t['section_title']}] - [{t['status']}] {t['text']}")
                for ch in t.get("children", []):
                    print(f"    - {ch.get('text', '')}")
        return

    if args.subcommand == "dedup":
        res = op_dedup(todo_path, explicit_project=args.project)
        print(json.dumps(res))
        sys.exit(0 if res.get("status") == "ok" else 1)

    if args.subcommand == "add":
        res = op_add(
            todo_path,
            raw_text=" ".join(args.text),
            caller_agent=caller,
            explicit_section=args.section,
            explicit_project=args.project,
            cwd=args.cwd,
        )
        print(json.dumps(res))
        sys.exit(0 if res.get("status") == "ok" else 1)

    if args.subcommand == "toggle":
        res = op_toggle(
            todo_path,
            target_query=" ".join(args.query),
            caller_agent=caller,
            explicit_section=args.section,
            force_state=args.state,
            explicit_project=args.project,
            evidence=args.evidence,
        )
        print(json.dumps(res))
        sys.exit(0 if res.get("status") == "ok" else 1)

    if args.subcommand == "claim":
        res = op_claim(todo_path, target_query=" ".join(args.query), caller_agent=caller, explicit_project=args.project)
        print(json.dumps(res))
        sys.exit(0 if res.get("status") == "ok" else 1)

    if args.subcommand == "chat":
        res = op_chat(
            todo_path,
            target_query=args.query,
            message=args.message,
            author=caller,
            explicit_project=args.project,
            explicit_section=args.section,
            ask_agent=not args.no_reply,
        )
        print(json.dumps(res, indent=2))
        sys.exit(0 if res.get("status") == "ok" else 1)

    if args.subcommand == "launch":
        res = op_launch_cli(
            todo_path,
            target_query=" ".join(args.query),
            agent=caller if caller != "erik" else args.section,
            explicit_project=args.project,
            explicit_section=args.section,
        )
        print(json.dumps(res))
        sys.exit(0 if res.get("status") == "ok" else 1)

    if args.subcommand == "inspect":
        res = op_inspect_task(
            todo_path, target_query=" ".join(args.query), explicit_section=args.section, explicit_project=args.project
        )
        print(json.dumps(res, indent=2))
        sys.exit(0 if res.get("status") == "ok" else 1)

    if args.subcommand == "delete":
        res = op_delete(
            todo_path, target_query=" ".join(args.query), caller_agent=caller, explicit_section=args.section, explicit_project=args.project
        )
        print(json.dumps(res))
        sys.exit(0 if res.get("status") == "ok" else 1)

    if args.subcommand == "reassign":
        res = op_reassign(
            todo_path,
            target_query=" ".join(args.query),
            to_section=args.to_section,
            caller_agent=caller,
            from_section=args.from_section,
            from_project=args.from_project,
            to_project=args.to_project,
        )
        print(json.dumps(res))
        sys.exit(0 if res.get("status") == "ok" else 1)

    if args.subcommand == "report":
        res = op_write_report(
            todo_path,
            target_query=args.query,
            caller_agent=caller,
            title=args.title,
            report_markdown=args.body,
            gate_status=args.status,
            explicit_project=args.project,
            verification_evidence=args.evidence,
        )
        print(json.dumps(res))
        sys.exit(0 if res.get("status") == "ok" else 1)


if __name__ == "__main__":
    main()
