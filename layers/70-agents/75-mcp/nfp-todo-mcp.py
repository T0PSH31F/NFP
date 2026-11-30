#!/usr/bin/env python3
"""
NFP Shared Multi-Agent Todo System (CLI + MCP Stdio Server)
Canonical file: ~/Notes/EverOS/todo.md (symlinked to ~/Notes/todo.md)

Features:
- Single canonical Markdown file with fenced per-owner sections:
  ## Erik, ## Hermes, ## Pi, ## OpenCode, ## Claude, ## Gemini, ## Ideas
- Exclusive file locking via fcntl.flock (/tmp/nfp-todo.lock)
- Section-scoped write guard:
  * Human ('erik') can write/toggle across all sections and route via @agent tags.
  * AI Agents ('hermes', 'pi', 'opencode', 'claude', 'gemini') can read all sections,
    write/toggle/update ONLY inside their own `## <Agent>` section, and claim tasks
    from `## Erik` that are tagged `@<agent>`.
- Dual interface:
  * CLI (`nfp-todo list|add|toggle|claim|init`)
  * MCP stdio JSON-RPC server (`nfp-todo --mcp [--agent <id>]`)
"""

import argparse
import datetime
import fcntl
import json
import os
import re
import subprocess
import sys
import uuid
from typing import Any, Dict, List, Optional, Tuple

DEFAULT_VAULT_TODO = os.path.expanduser("~/Notes/EverOS/todo.md")
DEFAULT_LEGACY_TODO = os.path.expanduser("~/Notes/todo.md")
LOCK_PATH = "/tmp/nfp-todo.lock"
ALERT_DIR = os.path.expanduser(os.environ.get("NFP_ALERT_DIR", "~/.local/share/nfp-alerts"))
PENDING_APPROVAL_DIR = os.path.join(ALERT_DIR, "pending_approvals")
RESOLVED_APPROVAL_DIR = os.path.join(ALERT_DIR, "resolved")

# Canonical section registry: slug -> Markdown heading title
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

HEADING_RE = re.compile(r"^#{1,2}\s+(.+?)\s*$")
TASK_RE = re.compile(r"^(\s*)-\s+\[([ xX>~])\]\s+(.+?)\s*$")


def resolve_todo_path() -> str:
    env_path = os.environ.get("TODO_FILE")
    if env_path:
        return os.path.expanduser(env_path)
    return DEFAULT_VAULT_TODO


def normalize_section_slug(raw_heading: str) -> Optional[str]:
    clean = raw_heading.strip().lower()
    # Map legacy '# Tasks' to 'erik'
    if clean in ("tasks", "erik", "inbox", "erik / inbox"):
        return "erik"
    if clean in ("gemini", "antigravity", "agy", "antigravity (agy)"):
        return "agy"
    for slug, title in CANONICAL_SECTIONS.items():
        if clean == slug or clean == title.lower():
            return slug
    return None


def default_template() -> str:
    return (
        "# NFP Shared Todo List\n\n"
        "> Shared between Erik and NFP AI Agents. Tag tasks with `@hermes`, `@pi`, `@opencode`, `@claude`, or `@agy`.\n\n"
        "## Erik\n"
        "- [ ] Review agent progress and daily priorities\n\n"
        "## Hermes\n\n"
        "## Pi\n\n"
        "## OpenCode\n\n"
        "## Claude\n\n"
        "## Antigravity\n\n"
        "## Ideas\n"
    )


def ensure_todo_file(todo_path: str) -> None:
    os.makedirs(os.path.dirname(todo_path), exist_ok=True)
    # Migrate existing ~/Notes/todo.md if ~/Notes/EverOS/todo.md does not exist yet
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
            f.write(default_template())

    # Ensure ~/Notes/todo.md points to ~/Notes/EverOS/todo.md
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
    def __init__(self, lock_path: str = LOCK_PATH) -> None:
        self.lock_path = lock_path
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


def parse_document(content: str) -> Tuple[List[str], Dict[str, List[Dict[str, Any]]]]:
    """
    Parse markdown into preamble lines and a dict mapping canonical section slugs
    to lists of task items `{status, text, raw_indent}`.
    """
    sections: Dict[str, List[Dict[str, Any]]] = {k: [] for k in CANONICAL_SECTIONS}
    preamble: List[str] = []
    current_section: Optional[str] = None

    for raw_line in content.splitlines():
        m_head = HEADING_RE.match(raw_line)
        if m_head:
            heading_text = m_head.group(1)
            slug = normalize_section_slug(heading_text)
            if slug is not None:
                current_section = slug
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

            # Deduplicate within the section (case-insensitive task text):
            existing_idx: Optional[int] = None
            clean_lower = clean_text.lower()
            for idx, existing in enumerate(sections[current_section]):
                if existing["text"].strip().lower() == clean_lower:
                    existing_idx = idx
                    break

            if existing_idx is not None:
                # If existing task has same text, preserve whichever status is more progressed (x > > > ' ')
                existing = sections[current_section][existing_idx]
                if existing["status"] == " " and norm_status in (">", "x"):
                    existing["status"] = norm_status
                elif existing["status"] == ">" and norm_status == "x":
                    existing["status"] = "x"
            else:
                sections[current_section].append({
                    "status": norm_status,
                    "text": clean_text,
                    "indent": indent,
                })

    if not preamble:
        preamble = [
            "# NFP Shared Todo List",
            "",
            "> Shared between Erik and NFP AI Agents. Tag tasks with `@hermes`, `@pi`, `@opencode`, `@claude`, or `@gemini`.",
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
        lines.append("")

    return "\n".join(lines).rstrip() + "\n"


def check_write_permission(caller_agent: str, target_section: str) -> Tuple[bool, str]:
    """
    Enforce section-scoped write guard:
    - 'erik' (human / rofi keybind) can modify any section.
    - An AI agent ('hermes', 'pi', 'opencode', 'claude', 'agy') can ONLY modify
      its own matching section (and 'ideas' if adding an idea).
    """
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
        f"Write guard violation: agent '{caller}' is only permitted to modify section '## {CANONICAL_SECTIONS.get(caller, caller)}' (attempted '## {CANONICAL_SECTIONS.get(target, target)}'). Use 'todo_claim' to claim a task tagged @{caller} from ## Erik.",
    )


def extract_section_tag(raw_text: str, default_section: str) -> Tuple[str, str]:
    """
    If raw_text starts with `@hermes `, `@pi `, etc. (or `add:`), route to that section.
    """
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


def op_list(
    todo_path: str,
    section_filter: Optional[str] = None,
    status_filter: Optional[str] = None,
) -> Dict[str, Any]:
    with FileLock():
        ensure_todo_file(todo_path)
        with open(todo_path, "r", encoding="utf-8") as f:
            _, sections = parse_document(f.read())

    out_sections: Dict[str, List[Dict[str, Any]]] = {}
    flat_tasks: List[Dict[str, Any]] = []

    for slug, items in sections.items():
        if section_filter and slug != section_filter.lower():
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
                "section": slug,
                "section_title": CANONICAL_SECTIONS[slug],
                "index": idx,
                "status": it["status"],
                "done": is_done,
                "text": it["text"],
            }
            filtered_items.append(entry)
            flat_tasks.append(entry)
        out_sections[slug] = filtered_items

    return {
        "status": "ok",
        "file": todo_path,
        "count": len(flat_tasks),
        "tasks": flat_tasks,
        "sections": out_sections,
    }


def op_add(
    todo_path: str,
    raw_text: str,
    caller_agent: str = "erik",
    explicit_section: Optional[str] = None,
) -> Dict[str, Any]:
    caller = caller_agent.strip().lower()
    default_sec = explicit_section.lower() if explicit_section else (caller if caller in CANONICAL_SECTIONS else "erik")
    target_sec, clean_text = extract_section_tag(raw_text, default_sec)
    if explicit_section:
        target_sec = explicit_section.lower()

    if target_sec not in CANONICAL_SECTIONS:
        return {"status": "error", "error": f"Unknown section '{target_sec}'. Valid: {list(CANONICAL_SECTIONS.keys())}"}

    allowed, reason = check_write_permission(caller, target_sec)
    if not allowed:
        return {"status": "error", "error": reason}

    if not clean_text:
        return {"status": "error", "error": "Task text cannot be empty."}

    with FileLock():
        ensure_todo_file(todo_path)
        with open(todo_path, "r", encoding="utf-8") as f:
            preamble, sections = parse_document(f.read())

        clean_lower = clean_text.lower()
        for it in sections[target_sec]:
            if it["text"].strip().lower() == clean_lower:
                return {
                    "status": "ok",
                    "action": "noop_already_exists",
                    "caller": caller,
                    "section": target_sec,
                    "section_title": CANONICAL_SECTIONS[target_sec],
                    "text": clean_text,
                }

        sections[target_sec].append({
            "status": " ",
            "text": clean_text,
            "indent": "",
        })
        rendered = render_document(preamble, sections)
        with open(todo_path, "w", encoding="utf-8") as f:
            f.write(rendered)

    return {
        "status": "ok",
        "action": "added",
        "caller": caller,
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
) -> Dict[str, Any]:
    caller = caller_agent.strip().lower()
    with FileLock():
        ensure_todo_file(todo_path)
        with open(todo_path, "r", encoding="utf-8") as f:
            preamble, sections = parse_document(f.read())

        search_Order = (
            [explicit_section.lower()]
            if explicit_section and explicit_section.lower() in CANONICAL_SECTIONS
            else ([caller] if caller in CANONICAL_SECTIONS and caller != "erik" else list(CANONICAL_SECTIONS.keys()))
        )

        matched_sec: Optional[str] = None
        matched_item: Optional[Dict[str, Any]] = None
        q_clean = target_query.strip()

        for sec in search_Order:
            for item in sections.get(sec, []):
                if item["text"] == q_clean or q_clean.lower() in item["text"].lower():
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

        if force_state is not None:
            new_status = force_state
        else:
            new_status = " " if matched_item["status"] == "x" else "x"
        matched_item["status"] = new_status

        rendered = render_document(preamble, sections)
        with open(todo_path, "w", encoding="utf-8") as f:
            f.write(rendered)

    return {
        "status": "ok",
        "action": "toggled",
        "caller": caller,
        "section": matched_sec,
        "section_title": CANONICAL_SECTIONS[matched_sec],
        "new_status": new_status,
        "done": new_status == "x",
        "text": matched_item["text"],
    }


def op_claim(
    todo_path: str,
    target_query: str,
    caller_agent: str,
) -> Dict[str, Any]:
    """
    Allow an AI agent (`hermes`, `pi`, `opencode`, `claude`, `agy`) to claim an open task
    from `## Erik` (especially one tagged `@<agent>`) and copy it into `## <Agent>`.
    """
    caller = caller_agent.strip().lower()
    if caller in ("gemini", "antigravity"):
        caller = "agy"
    if caller not in CANONICAL_SECTIONS or caller in ("erik", "ideas"):
        return {"status": "error", "error": f"Agent '{caller}' cannot claim tasks into a dedicated agent section."}

    with FileLock():
        ensure_todo_file(todo_path)
        with open(todo_path, "r", encoding="utf-8") as f:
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

        # Idempotence: if already claimed and present in caller section, noop without file write
        if is_already_claimed and has_in_caller_section:
            return {
                "status": "ok",
                "action": "already_claimed",
                "agent": caller,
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
            })

        rendered = render_document(preamble, sections)
        with open(todo_path, "w", encoding="utf-8") as f:
            f.write(rendered)

    return {
        "status": "ok",
        "action": "claimed",
        "agent": caller,
        "section": caller,
        "text": orig_text,
    }


def op_dedup(todo_path: str) -> Dict[str, Any]:
    """Deduplicate all tasks across all sections in the todo list."""
    with FileLock():
        ensure_todo_file(todo_path)
        with open(todo_path, "r", encoding="utf-8") as f:
            raw_content = f.read()

        preamble, sections = parse_document(raw_content)
        rendered = render_document(preamble, sections)
        changed = (rendered != raw_content)
        if changed:
            with open(todo_path, "w", encoding="utf-8") as f:
                f.write(rendered)

    return {
        "status": "ok",
        "action": "dedup",
        "file": todo_path,
        "modified": changed,
    }


def extract_actionable_targets(text: str) -> List[Dict[str, str]]:
    actions: List[Dict[str, str]] = []
    seen = set()

    # 1. Markdown links [label](target)
    for m in re.finditer(r"\[([^\]]+)\]\(([^)]+)\)", text):
        lbl, target = m.group(1), m.group(2)
        if target.startswith("file://"):
            target = target[7:]
        if target not in seen:
            seen.add(target)
            t = "file" if not target.startswith("http") else "url"
            icon = "🌐" if t == "url" else "📄"
            actions.append({"label": f"{icon} Open: {lbl}", "type": t, "target": target})

    # 2. Web URLs
    for m in re.finditer(r"https?://[a-zA-Z0-9_.:/=?&%#~-]+", text):
        url = m.group(0).rstrip(").,;`")
        if url not in seen:
            seen.add(url)
            actions.append({"label": f"🌐 Open URL: {url}", "type": "url", "target": url})

    # 3. Known web domains
    for m in re.finditer(r"\b([a-zA-Z0-9-]+\.(?:proton\.me|usenetjunction\.com|github\.com|google\.com|windscribe\.com|ultra\.cc|whatbox\.ca)[a-zA-Z0-9_./=?&%#~-]*)\b", text):
        dom = m.group(1).rstrip(").,;`")
        url = "https://" + dom
        if url not in seen and dom not in seen:
            seen.add(url)
            actions.append({"label": f"🌐 Open: {dom}", "type": "url", "target": url})

    # 4. Absolute paths
    for m in re.finditer(r"(?:file://)?(/[a-zA-Z0-9_.-]+(?:/[a-zA-Z0-9_.-]+)+)", text):
        path = m.group(1).rstrip(").,;`")
        if os.path.exists(path) and path not in seen:
            seen.add(path)
            is_dir = os.path.isdir(path)
            t = "dir" if is_dir else "file"
            icon = "📁" if is_dir else "📄"
            actions.append({"label": f"{icon} Open {t.capitalize()}: {os.path.basename(path)}", "type": t, "target": path})

    # 5. Relative paths (from home, workspace, or notes)
    for m in re.finditer(r"\b(Projects/[a-zA-Z0-9_.-]+(?:/[a-zA-Z0-9_.-]+)*|scripts/[a-zA-Z0-9_.-]+|layers/[a-zA-Z0-9_.-]+(?:/[a-zA-Z0-9_.-]+)*|machines/[a-zA-Z0-9_.-]+(?:/[a-zA-Z0-9_.-]+)*)\b", text):
        rel = m.group(1).rstrip(").,;`")
        for base in ["/home/t0psh31f", "/home/t0psh31f/Clan/NFP", "/home/t0psh31f/Projects/Streaming_Liberation", "/home/t0psh31f/Notes"]:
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
) -> Dict[str, Any]:
    with FileLock():
        ensure_todo_file(todo_path)
        with open(todo_path, "r", encoding="utf-8") as f:
            _, sections = parse_document(f.read())

    target_sec = normalize_section_slug(explicit_section) if explicit_section else None
    matched_item = None
    matched_sec = None
    q_clean = target_query.strip().lower()

    for sec, items in sections.items():
        if target_sec and sec != target_sec:
            continue
        for it in items:
            if q_clean in it["text"].lower():
                matched_item = it
                matched_sec = sec
                break
        if matched_item:
            break

    if not matched_item:
        return {"status": "error", "error": f"Task matching '{target_query}' not found."}

    text = matched_item["text"]
    actions = extract_actionable_targets(text)

    return {
        "status": "ok",
        "task": {
            "section": matched_sec,
            "section_title": CANONICAL_SECTIONS.get(matched_sec, matched_sec),
            "text": text,
            "status": matched_item["status"],
            "done": matched_item["status"] == "x",
        },
        "actions": actions,
    }


def op_delete(
    todo_path: str,
    target_query: str,
    caller_agent: str = "erik",
    explicit_section: Optional[str] = None,
) -> Dict[str, Any]:
    with FileLock():
        ensure_todo_file(todo_path)
        with open(todo_path, "r", encoding="utf-8") as f:
            preamble, sections = parse_document(f.read())

        target_sec = normalize_section_slug(explicit_section) if explicit_section else None
        deleted_item = None
        q_clean = target_query.strip().lower()

        for sec, items in sections.items():
            if target_sec and sec != target_sec:
                continue
            for idx, it in enumerate(items):
                if q_clean in it["text"].lower():
                    deleted_item = items.pop(idx)
                    break
            if deleted_item:
                break

        if not deleted_item:
            return {"status": "error", "error": f"Task matching '{target_query}' not found."}

        rendered = render_document(preamble, sections)
        with open(todo_path, "w", encoding="utf-8") as f:
            f.write(rendered)

    return {"status": "ok", "action": "deleted", "task": deleted_item}


def op_reassign(
    todo_path: str,
    target_query: str,
    to_section: str,
    caller_agent: str = "erik",
    from_section: Optional[str] = None,
) -> Dict[str, Any]:
    to_sec = normalize_section_slug(to_section)
    if not to_sec or to_sec not in CANONICAL_SECTIONS:
        return {"status": "error", "error": f"Invalid destination section: '{to_section}'"}

    with FileLock():
        ensure_todo_file(todo_path)
        with open(todo_path, "r", encoding="utf-8") as f:
            preamble, sections = parse_document(f.read())

        from_sec = normalize_section_slug(from_section) if from_section else None
        moved_item = None
        q_clean = target_query.strip().lower()

        for sec, items in sections.items():
            if from_sec and sec != from_sec:
                continue
            for idx, it in enumerate(items):
                if q_clean in it["text"].lower():
                    moved_item = items.pop(idx)
                    break
            if moved_item:
                break

        if not moved_item:
            return {"status": "error", "error": f"Task matching '{target_query}' not found."}

        text = moved_item["text"]
        text = re.sub(r"@(?:hermes|pi|opencode|claude|gemini|antigravity|agy|erik)\b", "", text).strip()
        if to_sec != "erik":
            text = f"@{to_sec} {text}"

        sections[to_sec].append({
            "status": moved_item["status"],
            "text": text,
            "indent": moved_item.get("indent", ""),
        })

        rendered = render_document(preamble, sections)
        with open(todo_path, "w", encoding="utf-8") as f:
            f.write(rendered)

    return {"status": "ok", "action": "reassigned", "to_section": to_sec, "text": text}


def format_rofi_lines(
    todo_path: str,
    section_filter: Optional[str] = None,
    status_filter: Optional[str] = None,
) -> str:
    data = op_list(todo_path, section_filter=section_filter, status_filter=status_filter)
    lines: List[str] = []
    for t in data["tasks"]:
        mark = "✓" if t["done"] else ("▶" if t["status"] == ">" else "☐")
        sec_badge = f"[{t['section_title']}]"
        lines.append(f"{mark} {sec_badge:<10} {t['text']}")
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
    """Atomically write an approval gate card for :8108 + zenity watcher and announce via GLaDOS."""
    os.makedirs(PENDING_APPROVAL_DIR, exist_ok=True)
    cid = f"card-{uuid.uuid4().hex[:12]}"
    ts = datetime.datetime.now(datetime.timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")
    risk_norm = risk.lower() if risk.lower() in ("low", "medium", "high", "critical") else "medium"
    card: Dict[str, Any] = {
        "card_id": cid,
        "timestamp": ts,
        "source_agent": caller_agent,
        "target_persona": "glados-auditor",
        "title": title,
        "summary": summary,
        "risk_level": risk_norm,
        "category": category,
        "verdict": "DISPATCH_AGENT",
        "actionability": True,
        "actions": [
            {
                "id": "approve",
                "label": "Approve",
                "style": "success",
                "action_type": "approve",
                "payload": {"command": command} if command else {},
            },
            {"id": "reject", "label": "Reject", "style": "danger", "action_type": "reject", "payload": {}},
            {"id": "dismiss", "label": "Defer", "style": "outline", "action_type": "dismiss", "payload": {}},
        ],
        "status": "pending",
    }
    if url:
        card["url"] = url
    if command:
        card["command"] = command
    if details:
        card["details"] = details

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
    return {"status": "ok", "card_id": cid, "card_path": final_path, "dashboard_url": "http://127.0.0.1:8108"}


def op_check_approval(card_id: str) -> Dict[str, Any]:
    """Check whether an approval card is pending or resolved."""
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
    gate_status: str = "completed",
) -> Dict[str, Any]:
    """Write a structured Markdown report in ~/Notes/EverOS/reports/ and link it to the task in todo.md."""
    caller = normalize_section_slug(caller_agent) or "pi"
    base_dir = os.path.dirname(os.path.abspath(todo_path))
    reports_dir = os.path.join(base_dir, "reports")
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
    with open(report_path, "w", encoding="utf-8") as rf:
        rf.write(header + report_markdown.strip() + "\n")

    # Link the report on the task in todo.md inside caller's section
    with FileLock():
        ensure_todo_file(todo_path)
        with open(todo_path, "r", encoding="utf-8") as f:
            content = f.read()
        preamble, sec_map = parse_document(content)
        target_lines = sec_map.get(caller, [])
        q_low = target_query.strip().lower()
        updated_task = None
        for idx, line in enumerate(target_lines):
            m = TASK_RE.match(line)
            if not m:
                continue
            indent, status_ch, item_text = m.group(1), m.group(2), m.group(3)
            if q_low and q_low in item_text.lower():
                clean_text = re.sub(r"\s*\(\[Report\]\([^)]+\)\)", "", item_text).strip()
                clean_text = re.sub(r"\s*\[⏳ AWAITING-APPROVAL\]", "", clean_text).strip()
                new_status = "x" if gate_status.lower() == "completed" else ">"
                suffix = f" [⏳ AWAITING-APPROVAL] ([Report](reports/{filename}))" if gate_status.lower() != "completed" else f" ([Report](reports/{filename}))"
                target_lines[idx] = f"{indent}- [{new_status}] {clean_text}{suffix}"
                updated_task = target_lines[idx]
                break
        sec_map[caller] = target_lines
        atomic_write(todo_path, serialize_document(preamble, sec_map))

    res: Dict[str, Any] = {
        "status": "ok",
        "agent": caller,
        "gate_status": gate_status,
        "report_path": report_path,
        "relative_link": f"reports/{filename}",
        "updated_task": updated_task,
    }
    if gate_status.lower() == "awaiting_approval":
        card_info = emit_approval_card(
            caller_agent=caller,
            title=title,
            summary=report_markdown.strip()[:1200],
            risk="medium",
            category="approval_gate",
            url=f"file://{report_path}",
            details={"todo_query": target_query, "report_path": report_path},
        )
        res["approval_card"] = card_info
    return res


# ── MCP Stdio JSON-RPC 2.0 Server ─────────────────────────────────────────
def detect_default_agent() -> str:
    for env_k in ("NFP_AGENT_ID", "AGENT_NAME", "MCP_CLIENT_NAME"):
        if os.environ.get(env_k):
            val = os.environ[env_k].strip().lower()
            if val in ("gemini", "antigravity"):
                return "agy"
            if val in CANONICAL_SECTIONS:
                return val
    # If running under Antigravity CLI / IDE
    if os.environ.get("ANTIGRAVITY_AGENT") or os.environ.get("GEMINI_CLI") or "antigravity" in os.environ.get("PATH", "").lower():
        return "agy"
    return "hermes"


def run_mcp_stdio(todo_path: str, default_agent: str) -> None:
    tools = [
        {
            "name": "todo_list",
            "description": "Read the shared NFP Todo list across Erik and all AI agent sections (## Erik, ## Hermes, ## Pi, ## OpenCode, ## Claude, ## Antigravity, ## Ideas).",
            "inputSchema": {
                "type": "object",
                "properties": {
                    "section": {
                        "type": "string",
                        "description": "Optional section slug filter: erik, hermes, pi, opencode, claude, agy, ideas",
                    },
                    "status": {
                        "type": "string",
                        "enum": ["all", "open", "done"],
                        "description": "Filter by task completion status (default: all)",
                    },
                },
            },
        },
        {
            "name": "todo_add",
            "description": "Add a task to your own agent section in the shared NFP Todo list. Write guard enforces that each AI agent only writes to its own `## <Agent>` section.",
            "inputSchema": {
                "type": "object",
                "properties": {
                    "text": {"type": "string", "description": "Task description to add"},
                    "agent": {
                        "type": "string",
                        "description": "Your agent identity (hermes, pi, opencode, claude, agy, or erik)",
                    },
                    "section": {
                        "type": "string",
                        "description": "Target section (must match your agent identity unless caller is erik)",
                    },
                },
                "required": ["text"],
            },
        },
        {
            "name": "todo_complete",
            "description": "Mark a task completed ([x]) or reopen ([ ]) inside your own agent section.",
            "inputSchema": {
                "type": "object",
                "properties": {
                    "query": {"type": "string", "description": "Exact or substring match of the task text"},
                    "agent": {
                        "type": "string",
                        "description": "Your agent identity (hermes, pi, opencode, claude, agy, or erik)",
                    },
                    "done": {"type": "boolean", "description": "True to mark [x], False to reopen [ ] (default: True)"},
                },
                "required": ["query"],
            },
        },
        {
            "name": "todo_claim",
            "description": "Claim an open task from `## Erik` into your own `## <Agent>` section.",
            "inputSchema": {
                "type": "object",
                "properties": {
                    "query": {"type": "string", "description": "Task text substring in ## Erik to claim"},
                    "agent": {
                        "type": "string",
                        "description": "Your agent identity (hermes, pi, opencode, claude, agy)",
                    },
                },
                "required": ["query", "agent"],
            },
        },
        {
            "name": "todo_dedup",
            "description": "Deduplicate all tasks across all sections in the shared NFP Todo list and clean up redundant entries.",
            "inputSchema": {
                "type": "object",
                "properties": {},
            },
        },
        {
            "name": "todo_write_report",
            "description": "Write a Markdown completion or approval-gate readiness report in ~/Notes/EverOS/reports/ and link it to your task in todo.md.",
            "inputSchema": {
                "type": "object",
                "properties": {
                    "query": {"type": "string", "description": "Task text substring in your ## <Agent> section"},
                    "title": {"type": "string", "description": "Report title"},
                    "report_markdown": {
                        "type": "string",
                        "description": "Detailed Markdown report (sub-steps completed, verification evidence, remaining approval-gate actions)",
                    },
                    "gate_status": {
                        "type": "string",
                        "enum": ["completed", "awaiting_approval"],
                        "description": "Whether the task is fully completed or paused at an Erik approval gate",
                    },
                    "agent": {
                        "type": "string",
                        "description": "Your agent identity (hermes, pi, opencode, claude, gemini)",
                    },
                },
                "required": ["query", "title", "report_markdown"],
            },
        },
        {
            "name": "request_human_approval",
            "description": "Submit a human approval, KYC verification, account sign-up, or sign-off gate to the Aperture Approval Gate Center (:8108) and desktop pop-up watcher.",
            "inputSchema": {
                "type": "object",
                "properties": {
                    "title": {"type": "string", "description": "Short clear title (e.g. 'KYC Required: Coinbase Earn')"},
                    "summary": {"type": "string", "description": "Full explanation of what is needed from the human, steps already completed, and expected outcome"},
                    "risk": {"type": "string", "enum": ["low", "medium", "high", "critical"], "description": "Risk level (default: medium)"},
                    "category": {"type": "string", "description": "Category such as kyc, signup, financial, review, deploy, security"},
                    "url": {"type": "string", "description": "Optional URL or file:// report path for the human to open"},
                    "command": {"type": "string", "description": "Optional shell command to run upon approval"},
                    "details": {"type": "object", "description": "Optional structured metadata (platform, reward, wallet, etc.)"},
                    "agent": {"type": "string", "description": "Your agent identity (hermes, pi, opencode, claude, agy)"},
                },
                "required": ["title", "summary"],
            },
        },
        {
            "name": "check_approval_status",
            "description": "Check whether a previously submitted approval card_id is still pending or has been approved/rejected/dismissed.",
            "inputSchema": {
                "type": "object",
                "properties": {
                    "card_id": {"type": "string", "description": "Card ID returned by request_human_approval or todo_write_report"},
                },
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
                    "serverInfo": {"name": "nfp-todo-mcp", "version": "1.0.0"},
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
                sec = args.get("section")
                st = args.get("status")
                if st == "all":
                    st = None
                res = op_list(todo_path, section_filter=sec, status_filter=st)
            elif tname == "todo_add":
                res = op_add(
                    todo_path,
                    raw_text=str(args.get("text", "")),
                    caller_agent=caller,
                    explicit_section=args.get("section"),
                )
            elif tname == "todo_complete":
                done_flag = args.get("done", True)
                res = op_toggle(
                    todo_path,
                    target_query=str(args.get("query", "")),
                    caller_agent=caller,
                    explicit_section=args.get("section"),
                    force_state="x" if done_flag else " ",
                )
            elif tname == "todo_claim":
                res = op_claim(
                    todo_path,
                    target_query=str(args.get("query", "")),
                    caller_agent=caller,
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
                    gate_status=str(args.get("gate_status", "completed")),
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

            is_err = res.get("status") == "error"
            resp = {
                "jsonrpc": "2.0",
                "id": req_id,
                "result": {
                    "content": [{"type": "text", "text": json.dumps(res, indent=2)}],
                    "isError": is_err,
                },
            }
            sys.stdout.write(json.dumps(resp) + "\n")
            sys.stdout.flush()
        elif req_id is not None:
            resp = {
                "jsonrpc": "2.0",
                "id": req_id,
                "error": {"code": -32601, "message": f"Method not found: {method}"},
            }
            sys.stdout.write(json.dumps(resp) + "\n")
            sys.stdout.flush()


def main() -> None:
    parser = argparse.ArgumentParser(description="NFP Shared Multi-Agent Todo CLI & MCP Server")
    parser.add_argument("--file", default=None, help="Path to todo.md (default: ~/Notes/EverOS/todo.md)")
    parser.add_argument("--agent", default=None, help="Caller identity (erik, hermes, pi, opencode, claude, agy)")
    parser.add_argument("--mcp", action="store_true", help="Run as MCP stdio JSON-RPC server")

    subparsers = parser.add_subparsers(dest="subcommand")

    p_init = subparsers.add_parser("init", help="Ensure canonical todo file and symlinks exist")

    p_list = subparsers.add_parser("list", help="List tasks")
    p_list.add_argument("--section", default=None, help="Filter by section")
    p_list.add_argument("--status", choices=["all", "open", "in_progress", "pending", "done"], default="all")
    p_list.add_argument("--rofi", action="store_true", help="Output formatted lines for Rofi")
    p_list.add_argument("--json", action="store_true", help="Output JSON")

    p_dedup = subparsers.add_parser("dedup", help="Deduplicate all sections and normalize todo.md")

    p_add = subparsers.add_parser("add", help="Add a task (supports @hermes, @pi, @opencode, @claude, @agy tags)")
    p_add.add_argument("text", nargs="+", help="Task text")
    p_add.add_argument("--section", default=None, help="Explicit section override")

    p_toggle = subparsers.add_parser("toggle", help="Toggle completion of a task")
    p_toggle.add_argument("query", nargs="+", help="Task text or substring")
    p_toggle.add_argument("--section", default=None, help="Section filter")
    p_toggle.add_argument("--state", choices=[" ", ">", "x"], default=None, help="Explicit target state (' ', '>', 'x')")

    p_claim = subparsers.add_parser("claim", help="Claim an open task from ## Erik into an agent section")
    p_claim.add_argument("query", nargs="+", help="Task text substring in ## Erik")

    p_report = subparsers.add_parser("report", help="Write a completion or approval-gate report and link it in todo.md")
    p_report.add_argument("--query", required=True, help="Task substring in your section")
    p_report.add_argument("--title", required=True, help="Report title")
    p_report.add_argument("--status", choices=["completed", "awaiting_approval"], default="completed")
    p_report.add_argument("--body", required=True, help="Markdown body content")

    p_inspect = subparsers.add_parser("inspect", help="Inspect a task and extract targets (URLs, files)")
    p_inspect.add_argument("query", nargs="+", help="Task query")
    p_inspect.add_argument("--section", default=None, help="Section filter")

    p_delete = subparsers.add_parser("delete", help="Delete a task")
    p_delete.add_argument("query", nargs="+", help="Task query")
    p_delete.add_argument("--section", default=None, help="Section filter")

    p_reassign = subparsers.add_parser("reassign", help="Reassign a task to another agent section")
    p_reassign.add_argument("query", nargs="+", help="Task query")
    p_reassign.add_argument("--to-section", required=True, help="Destination section (e.g. hermes, pi, opencode, erik)")
    p_reassign.add_argument("--from-section", default=None, help="Source section filter")

    args = parser.parse_args()
    todo_path = os.path.expanduser(args.file) if args.file else resolve_todo_path()

    if args.mcp:
        caller = args.agent or detect_default_agent()
        run_mcp_stdio(todo_path, caller)
        return

    caller = args.agent or os.environ.get("NFP_AGENT_ID") or "erik"

    if args.subcommand == "init":
        with FileLock():
            ensure_todo_file(todo_path)
        print(json.dumps({"status": "ok", "file": todo_path}))
        return

    if args.subcommand in (None, "list"):
        rofi_mode = getattr(args, "rofi", False)
        sec = getattr(args, "section", None)
        st = getattr(args, "status", "all")
        stat_filter = None if st == "all" else st
        if rofi_mode:
            print(format_rofi_lines(todo_path, section_filter=sec, status_filter=stat_filter))
            return
        res = op_list(todo_path, section_filter=sec, status_filter=stat_filter)
        if getattr(args, "json", False):
            print(json.dumps(res, indent=2))
        else:
            for slug, items in res["sections"].items():
                print(f"## {CANONICAL_SECTIONS[slug]}")
                for it in items:
                    print(f"  - [{it['status']}] {it['text']}")
                print()
        return

    if args.subcommand == "dedup":
        res = op_dedup(todo_path)
        print(json.dumps(res))
        sys.exit(0 if res.get("status") == "ok" else 1)

    if args.subcommand == "add":
        raw_text = " ".join(args.text)
        res = op_add(todo_path, raw_text=raw_text, caller_agent=caller, explicit_section=args.section)
        print(json.dumps(res))
        sys.exit(0 if res.get("status") == "ok" else 1)

    if args.subcommand == "toggle":
        q = " ".join(args.query)
        res = op_toggle(
            todo_path,
            target_query=q,
            caller_agent=caller,
            explicit_section=args.section,
            force_state=getattr(args, "state", None),
        )
        print(json.dumps(res))
        sys.exit(0 if res.get("status") == "ok" else 1)

    if args.subcommand == "claim":
        q = " ".join(args.query)
        res = op_claim(todo_path, target_query=q, caller_agent=caller)
        print(json.dumps(res))
        sys.exit(0 if res.get("status") == "ok" else 1)

    if args.subcommand == "inspect":
        q = " ".join(args.query)
        res = op_inspect_task(todo_path, target_query=q, explicit_section=args.section)
        print(json.dumps(res))
        sys.exit(0 if res.get("status") == "ok" else 1)

    if args.subcommand == "delete":
        q = " ".join(args.query)
        res = op_delete(todo_path, target_query=q, caller_agent=caller, explicit_section=args.section)
        print(json.dumps(res))
        sys.exit(0 if res.get("status") == "ok" else 1)

    if args.subcommand == "reassign":
        q = " ".join(args.query)
        res = op_reassign(todo_path, target_query=q, to_section=args.to_section, caller_agent=caller, from_section=args.from_section)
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
        )
        print(json.dumps(res))
        sys.exit(0 if res.get("status") == "ok" else 1)


if __name__ == "__main__":
    main()
