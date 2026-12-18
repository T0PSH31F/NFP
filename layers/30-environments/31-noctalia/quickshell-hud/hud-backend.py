#!/usr/bin/env python3
"""Telemetry aggregator, EverOS Todo/Notes planner, Wyoming dictation, and AI/Evals bridge for NFP Quickshell HUD."""

from __future__ import annotations

import argparse
import fcntl
import hashlib
import json
import os
import re
import shutil
import signal
import socket
import sqlite3
import subprocess
import time
import unicodedata
import urllib.error
import urllib.parse
import urllib.request
import uuid
import wave
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

COLOR_LINE_RE = re.compile(r"^\$([a-zA-Z0-9_]+)\s*=\s*(?:rgb|rgba)\(([0-9a-fA-F]{6,8})\)")
PROM_METRIC_RE = re.compile(r"^([a-zA-Z0-9_:]+)(?:\{([^}]*)\})?\s+([-+]?[0-9]*\.?[0-9]+)")
TASK_RE = re.compile(r"^(\s*)-\s+\[([ xX>~])\]\s+(.*)$")
BULLET_RE = re.compile(r"^(\s+)-\s+(.*)$")

EVEROS_DIR = Path.home() / "Notes/EverOS"
TODO_PATH = EVEROS_DIR / "todo.md"
INBOX_DIR = EVEROS_DIR / "inbox"
PROJECTS_DIR = EVEROS_DIR / "projects"
USAGE_CACHE_PATH = EVEROS_DIR / "scratch/.hud-usage-cache.json"
RAG_QUEUE_PATH = EVEROS_DIR / "scratch/.hud-rag-queue.json"
RAG_WORKERS_CACHE_PATH = EVEROS_DIR / "scratch/.hud-rag-workers.json"
TASK_META_PATH = EVEROS_DIR / "scratch/.hud-task-meta.json"
MATRIX_SESSION_PATH = EVEROS_DIR / "scratch/.hud-matrix-session.json"
MATRIX_CACHE_PATH = EVEROS_DIR / "scratch/.hud-matrix-cache.json"
MATRIX_ROOMS_CACHE_PATH = Path("/tmp/nfp_hud_matrix_rooms.json")
ALERTS_LOG_PATH = Path.home() / ".local/share/nfp-alerts/alerts.jsonl"

MATRIX_BRIDGES = [
    {"id": "whatsapp", "label": "WhatsApp", "tag": "WA", "unit": "mautrix-whatsapp.service", "port": 29318, "bot": "whatsappbot"},
    {"id": "signal", "label": "Signal", "tag": "SIG", "unit": "mautrix-signal.service", "port": 29328, "bot": "signalbot"},
    {"id": "telegram", "label": "Telegram", "tag": "TG", "unit": "mautrix-telegram.service", "port": 29317, "bot": "telegrambot"},
    {"id": "discord", "label": "Discord", "tag": "DC", "unit": "mautrix-discord.service", "port": 29334, "bot": "discordbot"},
    {"id": "instagram", "label": "Instagram", "tag": "IG", "unit": "mautrix-meta-instagram.service", "port": 29330, "bot": "instagrambot"},
    {"id": "facebook", "label": "Facebook", "tag": "FB", "unit": "mautrix-meta-facebook.service", "port": 29319, "bot": "facebookbot"},
]

HUD_DATA_DIR = Path.home() / ".config/quickshell/hud"
COLLAB_HISTORY_PATH = HUD_DATA_DIR / "collab_history.json"
AGY_CACHE_PATH = Path("/tmp/nfp_hud_agy_cache.json")
DICTATE_WAV_PATH = Path("/tmp/nfp_hud_dictation.wav")
DICTATE_PID_PATH = Path("/tmp/nfp_hud_dictation.pid")

AGY_USER_AGENT = "antigravity/hub/2.24.0 (aidev_client; os_type=linux; arch=amd64; cl=1000335682)"
AGY_QUOTA_URL = "https://daily-cloudcode-pa.googleapis.com/v1internal:retrieveUserQuotaSummary"
AGY_LOAD_URL = "https://cloudcode-pa.googleapis.com/v1internal:loadCodeAssist"


def _slug(text: str) -> str:
    norm = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode("ascii").lower()
    cleaned = re.sub(r"[^a-z0-9]+", "-", norm).strip("-")
    return (cleaned[:48] or "thought")


def http_probe(url: str, timeout: float = 0.45) -> dict[str, Any]:
    t0 = time.monotonic()
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "NFP-Quickshell-HUD/1.0"})
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            ms = int((time.monotonic() - t0) * 1000)
            body = resp.read(16384).decode("utf-8", errors="replace")
            return {"up": resp.status < 500, "status": resp.status, "ms": ms, "body": body}
    except (urllib.error.URLError, TimeoutError, OSError):
        return {"up": False, "status": 0, "ms": 0, "body": ""}


def _router_chat(
    messages: list[dict[str, str]],
    max_tokens: int = 600,
    temperature: float = 0.35,
    timeout: float = 24.0,
) -> tuple[bool, str]:
    xr_url = os.environ.get("EXTREME_ROUTER_URL", "http://127.0.0.1:20128").rstrip("/").removesuffix("/v1")
    payload = json.dumps(
        {
            "model": os.environ.get("HUD_CHAT_MODEL", "Free"),
            "messages": messages,
            "max_tokens": max_tokens,
            "temperature": temperature,
        }
    ).encode("utf-8")
    req = urllib.request.Request(
        f"{xr_url}/v1/chat/completions",
        data=payload,
        method="POST",
        headers={"Content-Type": "application/json"},
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            data = json.loads(resp.read().decode("utf-8"))
            reply = data.get("choices", [{}])[0].get("message", {}).get("content", "")
            return True, (reply or "").strip()
    except Exception as exc:
        return False, f"Router offline or unreachable: {exc}"


def read_noctalia_colors() -> dict[str, str]:
    defaults = {
        "primary": "#82aaff",
        "secondary": "#c792ea",
        "tertiary": "#7fdbca",
        "surface": "#12151c",
        "surface_lowest": "#0c0e13",
        "error": "#ff5370",
    }
    candidates = [
        Path.home() / ".config/hypr/noctalia/noctalia-colors.conf",
        Path.home() / ".config/hypr/noctalia.conf",
    ]
    existing = [p for p in candidates if p.exists()]
    if not existing:
        return defaults
    colors_path = max(existing, key=lambda p: p.stat().st_mtime)
    try:
        for line in colors_path.read_text(encoding="utf-8", errors="replace").splitlines():
            m = COLOR_LINE_RE.match(line.strip())
            if m:
                key, hex_val = m.groups()
                defaults[key] = f"#{hex_val[:6]}"
    except OSError:
        pass
    return defaults


def read_system_vitals() -> dict[str, Any]:
    cpu_pct = 0.0
    try:
        load1 = float(Path("/proc/loadavg").read_text(encoding="utf-8").split()[0])
        ncpu = max(1, os.cpu_count() or 1)
        cpu_pct = min(100.0, round((load1 / ncpu) * 100.0, 1))
    except (OSError, ValueError):
        pass

    ram_pct = 0.0
    ram_used_gb = 0.0
    ram_total_gb = 0.0
    try:
        info: dict[str, int] = {}
        for line in Path("/proc/meminfo").read_text(encoding="utf-8").splitlines():
            parts = line.split(":")
            if len(parts) == 2:
                val = parts[1].strip().split()[0]
                if val.isdigit():
                    info[parts[0]] = int(val)
        total = info.get("MemTotal", 0)
        avail = info.get("MemAvailable", 0)
        if total > 0:
            used = total - avail
            ram_pct = round((used / total) * 100.0, 1)
            ram_used_gb = round(used / (1024 * 1024), 1)
            ram_total_gb = round(total / (1024 * 1024), 1)
    except OSError:
        pass

    return {
        "cpuPct": cpu_pct,
        "ramPct": ram_pct,
        "ramUsedGb": ram_used_gb,
        "ramTotalGb": ram_total_gb,
    }


def read_disk_health() -> dict[str, Any]:
    prom_path = Path("/var/lib/node-exporter-textfile/disk-health.prom")
    alerts = 0
    max_temp = 0
    unhealthy: list[str] = []
    if prom_path.exists():
        try:
            for line in prom_path.read_text(encoding="utf-8", errors="replace").splitlines():
                if not line or line.startswith("#"):
                    continue
                m = PROM_METRIC_RE.match(line)
                if not m:
                    continue
                metric, labels, val_s = m.groups()
                val = float(val_s)
                if metric == "nfp_disk_health_alerts_active":
                    alerts = int(val)
                elif metric == "nfp_disk_temperature_celsius":
                    max_temp = max(max_temp, int(val))
                elif metric == "nfp_disk_smart_healthy" and val == 0 and labels:
                    unhealthy.append(labels)
        except OSError:
            pass
    return {"alerts": alerts, "maxTempC": max_temp, "unhealthy": unhealthy[:6]}


def _status_from_char(ch: str) -> str:
    if ch in ("x", "X"):
        return "done"
    if ch == "~":
        return "blocked"
    if ch == ">":
        return "active"
    return "open"


def _task_key(text: str) -> str:
    clean = re.sub(r"@(?:hermes|pi|opencode|claude|gemini|antigravity|agy|erik|me)\b", "", text, flags=re.I)
    clean = re.sub(r"\[(?:SAFE-AUTO|AUTONOMOUS-AFFILIATE-AGENT|⏳\s*AWAITING-APPROVAL|BLOCKED)\]", "", clean, flags=re.I)
    clean = re.sub(r"\(claimed by[^)]*\)", "", clean, flags=re.I)
    clean = re.sub(r"\(\[Report\]\([^)]+\)\)", "", clean, flags=re.I)
    clean = re.sub(r"\s+", " ", clean).strip().lower()
    return hashlib.sha1(clean.encode("utf-8")).hexdigest()[:12]


def _read_all_task_meta() -> dict[str, Any]:
    if not TASK_META_PATH.exists():
        return {}
    try:
        data = json.loads(TASK_META_PATH.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, json.JSONDecodeError):
        return {}


def _mutate_task_meta(task_key: str, fn) -> dict[str, Any]:
    TASK_META_PATH.parent.mkdir(parents=True, exist_ok=True)
    if not TASK_META_PATH.exists():
        TASK_META_PATH.write_text("{}", encoding="utf-8")
    with open(TASK_META_PATH, "r+", encoding="utf-8") as fh:
        fcntl.flock(fh, fcntl.LOCK_EX)
        try:
            meta = json.loads(fh.read().strip() or "{}")
            if not isinstance(meta, dict):
                meta = {}
        except json.JSONDecodeError:
            meta = {}
        entry = meta.get(task_key) if isinstance(meta.get(task_key), dict) else {}
        updated = fn(entry)
        meta[task_key] = updated
        fh.seek(0)
        fh.truncate()
        fh.write(json.dumps(meta, indent=2))
        fcntl.flock(fh, fcntl.LOCK_UN)
        return updated


def _extract_project_and_title(raw_text: str, section: str) -> dict[str, Any]:
    low = raw_text.lower()
    report_match = re.search(r"\(\[Report\]\(([^)]+)\)\)", raw_text)
    report_path = report_match.group(1) if report_match else ""
    approval_waiting = "AWAITING-APPROVAL" in raw_text or "BLOCKED" in raw_text.upper()

    tag_match = re.search(r"@(hermes|pi|opencode|claude|gemini|antigravity|agy|erik|me)\b", raw_text, flags=re.I)
    if tag_match:
        tg = tag_match.group(1).lower()
        assignee_map = {
            "hermes": "Hermes",
            "pi": "Pi",
            "opencode": "OpenCode",
            "claude": "Claude",
            "agy": "Antigravity",
            "antigravity": "Antigravity",
            "gemini": "Antigravity",
            "erik": "Erik",
            "me": "Erik",
        }
        assignee = assignee_map.get(tg, section)
    else:
        assignee = section

    # Derive crisp project folder name
    project = ""
    proj_tag = re.search(r"\[Project:\s*([^\]]+)\]", raw_text, flags=re.I)
    if proj_tag:
        project = proj_tag.group(1).strip()
    elif re.search(r"~/(?:Projects|Clan)/([A-Za-z0-9._-]+)", raw_text):
        project = re.search(r"~/(?:Projects|Clan)/([A-Za-z0-9._-]+)", raw_text).group(1).replace("_", "-")
    elif any(k in low for k in ("streaming liberation", "streaming_liberation", "usenetjunction", "newshosting", "partners.proton", "affiliate")):
        project = "Streaming-Liberation"
    elif any(k in low for k in ("flake", "nfp", "nix", "umbriel", "quickshell", "gateway", "extremerouter", "omniroute")):
        project = "NFP"
    elif any(k in low for k in ("crypto", "crypto-intel", "crypto-ledger", "pi-crypto")):
        project = "Crypto-Ops"
    elif any(k in low for k in ("autonomous_income", "dq-service", "survival_horizons", "payhip")):
        project = "Autonomous-Income"
    elif "glados" in low:
        project = "GLaDOS"
    elif any(k in low for k in ("brain", "rag", "everos", "honcho")):
        project = "Brain-RAG"
    elif section.lower() == "erik":
        project = "Personal"
    else:
        project = section

    # Build simplified human-friendly title
    clean = raw_text
    clean = re.sub(r"\[(?:SAFE-AUTO|AUTONOMOUS-AFFILIATE-AGENT|⏳\s*AWAITING-APPROVAL|BLOCKED)\]", "", clean, flags=re.I)
    clean = re.sub(r"\[Project:\s*[^\]]+\]", "", clean, flags=re.I)
    clean = re.sub(r"@(?:hermes|pi|opencode|claude|gemini|antigravity|agy|erik|me)\b", "", clean, flags=re.I)
    clean = re.sub(r"\(claimed by[^)]*\)", "", clean, flags=re.I)
    clean = re.sub(r"\(\[Report\]\([^)]+\)\)", "", clean, flags=re.I)
    clean = re.sub(r"See mission specification:.*$", "", clean, flags=re.I)
    clean = re.sub(r"\s+", " ", clean).strip(" .;-")
    # If long semicolon clause, keep the core first clause for the card
    if len(clean) > 64 and ";" in clean:
        clean = clean.split(";", 1)[0].strip()
    if len(clean) > 64:
        clean = clean[:61].rstrip() + "..."

    return {
        "displayTitle": clean or raw_text[:60],
        "project": project,
        "assignee": assignee,
        "reportPath": report_path,
        "approvalWaiting": approval_waiting,
    }


def read_todos() -> tuple[list[dict[str, Any]], list[str]]:
    canonical_default = ["Erik", "Hermes", "Pi", "OpenCode", "Claude", "Antigravity", "Ideas"]
    if not TODO_PATH.exists():
        return [], canonical_default
    all_meta = _read_all_task_meta()
    items: list[dict[str, Any]] = []
    sections: list[str] = []
    section = "Erik"
    current_parent: dict[str, Any] | None = None
    try:
        for idx, raw in enumerate(TODO_PATH.read_text(encoding="utf-8", errors="replace").splitlines()):
            stripped = raw.strip()
            if stripped.startswith("## "):
                section = stripped[3:].strip()
                if section and section not in sections:
                    sections.append(section)
                current_parent = None
                continue
            tm = TASK_RE.match(raw)
            if tm:
                indent, ch, text = tm.groups()
                st = _status_from_char(ch)
                if len(indent) == 0:
                    tkey = _task_key(text)
                    meta = all_meta.get(tkey, {}) if isinstance(all_meta.get(tkey), dict) else {}
                    info = _extract_project_and_title(text, section)
                    is_blocked = st == "blocked" or bool(meta.get("blocked")) or bool(info["approvalWaiting"])
                    eff_status = "blocked" if (is_blocked and st != "done") else st
                    parent: dict[str, Any] = {
                        "line": idx,
                        "taskKey": tkey,
                        "section": section,
                        "assignee": info["assignee"],
                        "project": meta.get("project") or info["project"],
                        "status": eff_status,
                        "done": st == "done",
                        "blocked": is_blocked and st != "done",
                        "blockerReason": str(meta.get("blockerReason") or ("Awaiting human approval gate" if info["approvalWaiting"] else "")),
                        "unblockAction": str(meta.get("unblockAction") or ("Review approval gate or click Unblock & Resume" if info["approvalWaiting"] else "")),
                        "displayTitle": info["displayTitle"],
                        "text": text.strip(),
                        "reportPath": info["reportPath"],
                        "comments": meta.get("comments", []) if isinstance(meta.get("comments"), list) else [],
                        "taskChat": meta.get("chat", []) if isinstance(meta.get("chat"), list) else [],
                        "reminder": meta.get("reminder") if isinstance(meta.get("reminder"), dict) else None,
                        "subtasks": [],
                        "notes": [],
                        "doneCount": 0,
                        "totalCount": 0,
                    }
                    items.append(parent)
                    current_parent = parent
                elif current_parent is not None:
                    sub = {
                        "line": idx,
                        "status": st,
                        "done": st == "done",
                        "text": text.strip(),
                    }
                    current_parent["subtasks"].append(sub)
                    current_parent["totalCount"] += 1
                    if st == "done":
                        current_parent["doneCount"] += 1
                continue
            if current_parent is not None:
                bm = BULLET_RE.match(raw)
                if bm:
                    current_parent["notes"].append(bm.group(2).strip())
    except OSError:
        pass
    for s in canonical_default:
        if s not in sections:
            sections.append(s)
    return items[:80], sections


def read_timers() -> list[dict[str, str]]:
    timers: list[dict[str, str]] = []
    for scope in (["--user"], []):
        try:
            res = subprocess.run(
                ["systemctl", *scope, "list-timers", "--all", "--output=json", "--no-pager"],
                capture_output=True,
                text=True,
                timeout=1.5,
                check=False,
            )
            if res.returncode != 0 or not res.stdout.strip():
                continue
            rows = json.loads(res.stdout)
            for row in rows:
                unit = row.get("activates") or row.get("unit") or ""
                if not unit:
                    continue
                timers.append(
                    {
                        "unit": unit.removesuffix(".service").removesuffix(".timer"),
                        "scope": "user" if scope else "sys",
                        "next": str(row.get("next") or "scheduled"),
                    }
                )
        except (OSError, subprocess.TimeoutExpired, json.JSONDecodeError):
            continue
    interesting = [
        t
        for t in timers
        if any(
            k in t["unit"]
            for k in ("disk-health", "btrfs", "fleet", "jarvis", "hermes", "email", "backup", "quickshell")
        )
    ]
    return (interesting or timers)[:12]


def read_ntfy_feed(ntfy_base: str) -> list[dict[str, Any]]:
    messages: list[dict[str, Any]] = []
    for topic in ("disk-health", "prometheus-alerts", "ops-leads"):
        probe = http_probe(f"{ntfy_base.rstrip('/')}/{topic}/json?poll=1&since=12h", timeout=0.4)
        if not probe["up"] or not probe["body"]:
            continue
        for line in probe["body"].splitlines():
            line = line.strip()
            if not line:
                continue
            try:
                ev = json.loads(line)
            except json.JSONDecodeError:
                continue
            if ev.get("event") != "message":
                continue
            messages.append(
                {
                    "topic": topic,
                    "title": ev.get("title") or topic,
                    "message": ev.get("message") or "",
                    "priority": int(ev.get("priority") or 3),
                    "time": int(ev.get("time") or 0),
                }
            )
    messages.sort(key=lambda m: m["time"], reverse=True)
    return messages[:15]


def _format_reset_in(iso_str: str | None) -> str:
    if not iso_str:
        return ""
    try:
        dt = datetime.fromisoformat(iso_str.replace("Z", "+00:00"))
        secs = int((dt - datetime.now(timezone.utc)).total_seconds())
        if secs <= 0:
            return "soon"
        days, rem = divmod(secs, 86400)
        hrs, rem = divmod(rem, 3600)
        mins = rem // 60
        if days > 0:
            return f"{days}d {hrs}h"
        if hrs > 0:
            return f"{hrs}h {mins}m"
        return f"{mins}m"
    except ValueError:
        return ""


def read_agy_quota() -> dict[str, Any]:
    now = time.time()
    if AGY_CACHE_PATH.exists():
        try:
            cached = json.loads(AGY_CACHE_PATH.read_text(encoding="utf-8"))
            if now - cached.get("fetchedAt", 0) < 90:
                return cached
        except (OSError, json.JSONDecodeError):
            pass

    result: dict[str, Any] = {"ok": False, "plan": "", "buckets": [], "fetchedAt": now}
    access_token = None
    try:
        raw = subprocess.check_output(
            ["secret-tool", "lookup", "service", "gemini", "username", "antigravity"],
            text=True,
            timeout=1.5,
            stderr=subprocess.DEVNULL,
        ).strip()
        if raw:
            tok = json.loads(raw)
            access_token = (tok.get("token") or tok).get("access_token") or (tok.get("token") or tok).get("accessToken")
    except Exception:
        pass

    if not access_token:
        tok_file = Path.home() / ".gemini/antigravity-cli/antigravity-oauth-token"
        if tok_file.exists():
            try:
                tok = json.loads(tok_file.read_text(encoding="utf-8"))
                access_token = (tok.get("token") or tok).get("access_token")
            except (OSError, json.JSONDecodeError):
                pass

    if not access_token:
        return result

    headers = {
        "Authorization": f"Bearer {access_token}",
        "User-Agent": AGY_USER_AGENT,
        "Content-Type": "application/json",
    }
    try:
        req = urllib.request.Request(AGY_QUOTA_URL, data=b"{}", method="POST", headers=headers)
        with urllib.request.urlopen(req, timeout=2.5) as resp:
            payload = json.loads(resp.read().decode("utf-8"))
        body = payload.get("response", payload)
        buckets: list[dict[str, Any]] = []
        for grp in body.get("groups", []):
            gname = str(grp.get("displayName") or "AGY")
            if gname.lower() == "gemini models":
                glabel = "Gemini"
            elif "claude" in gname.lower() or "gpt" in gname.lower():
                glabel = "Claude/GPT"
            else:
                glabel = gname
            for b in grp.get("buckets", []):
                rem = b.get("remainingFraction")
                if rem is None:
                    continue
                rem_f = max(0.0, min(1.0, float(rem)))
                win = str(b.get("window") or "")
                bid = str(b.get("bucketId") or "")
                kind = "weekly" if (win == "weekly" or bid.endswith("weekly")) else "5h"
                buckets.append(
                    {
                        "id": bid or f"{glabel}:{kind}",
                        "label": f"{glabel} · {kind}",
                        "usedPct": round((1.0 - rem_f) * 100.0, 1),
                        "remPct": round(rem_f * 100.0, 1),
                        "resetIn": _format_reset_in(b.get("resetTime")),
                    }
                )
        plan = ""
        try:
            preq = urllib.request.Request(
                AGY_LOAD_URL,
                data=b'{"metadata":{"ideType":"ANTIGRAVITY","platform":"PLATFORM_UNSPECIFIED","pluginType":"GEMINI"}}',
                method="POST",
                headers=headers,
            )
            with urllib.request.urlopen(preq, timeout=2.0) as presp:
                pdata = json.loads(presp.read().decode("utf-8"))
                tier = pdata.get("paidTier") or pdata.get("currentTier") or {}
                plan = str(tier.get("name") or "")
        except Exception:
            pass
        result = {"ok": True, "plan": plan or "Antigravity", "buckets": buckets, "fetchedAt": now}
        try:
            AGY_CACHE_PATH.write_text(json.dumps(result), encoding="utf-8")
        except OSError:
            pass
    except Exception as exc:
        result["error"] = str(exc)
    return result


def read_router_usage() -> dict[str, Any]:
    xr_dir = Path("/var/lib/extreme-router")
    now = time.time()
    if xr_dir.exists():
        # Run on router host (luffy): refresh cache at most every 20s
        if USAGE_CACHE_PATH.exists():
            try:
                cached = json.loads(USAGE_CACHE_PATH.read_text(encoding="utf-8"))
                if now - cached.get("fetchedAt", 0) < 20:
                    return cached
            except (OSError, json.JSONDecodeError):
                pass
        summary: dict[str, Any] = {
            "fetchedAt": now,
            "requests": 0,
            "promptTokens": 0,
            "completionTokens": 0,
            "cachedTokens": 0,
            "costUsd": 0.0,
            "providers": [],
            "omniCalls": 0,
            "omniTokensIn": 0,
            "omniTokensOut": 0,
        }
        try:
            mid = (xr_dir / "machine-id").read_text(encoding="utf-8").strip()
            sec = (xr_dir / "auth/cli-secret").read_text(encoding="utf-8").strip()
            import hashlib

            tok = hashlib.sha256(f"{mid}9r-cli-auth{sec}".encode("utf-8")).hexdigest()[:16]
            xr_url = os.environ.get("EXTREME_ROUTER_URL", "http://127.0.0.1:20128").rstrip("/").removesuffix("/v1")
            req = urllib.request.Request(
                f"{xr_url}/api/usage/history?range=7d",
                headers={"x-9r-cli-token": tok, "User-Agent": "NFP-Quickshell-HUD/1.0"},
            )
            with urllib.request.urlopen(req, timeout=1.5) as resp:
                data = json.loads(resp.read().decode("utf-8"))
            summary["requests"] = int(data.get("totalRequests") or 0)
            summary["promptTokens"] = int(data.get("totalPromptTokens") or 0)
            summary["completionTokens"] = int(data.get("totalCompletionTokens") or 0)
            summary["cachedTokens"] = int(data.get("totalCachedTokens") or 0)
            summary["costUsd"] = round(float(data.get("totalCost") or 0.0), 4)
            provs = []
            for pname, pval in (data.get("byProvider") or {}).items():
                provs.append(
                    {
                        "name": pname,
                        "requests": int(pval.get("requests") or 0),
                        "tokens": int(pval.get("promptTokens") or 0) + int(pval.get("completionTokens") or 0),
                        "costUsd": round(float(pval.get("cost") or 0.0), 4),
                    }
                )
            provs.sort(key=lambda x: x["requests"], reverse=True)
            summary["providers"] = provs[:6]
        except Exception:
            pass

        omni_db = Path("/var/lib/omniroute/storage.sqlite")
        if omni_db.exists():
            try:
                conn = sqlite3.connect(f"file:{omni_db}?mode=ro", uri=True, timeout=0.5)
                row = conn.execute(
                    "SELECT COUNT(*), COALESCE(SUM(tokens_in),0), COALESCE(SUM(tokens_out),0) FROM call_logs"
                ).fetchone()
                if row:
                    summary["omniCalls"] = int(row[0] or 0)
                    summary["omniTokensIn"] = int(row[1] or 0)
                    summary["omniTokensOut"] = int(row[2] or 0)
                conn.close()
            except Exception:
                pass
        try:
            USAGE_CACHE_PATH.parent.mkdir(parents=True, exist_ok=True)
            USAGE_CACHE_PATH.write_text(json.dumps(summary), encoding="utf-8")
        except OSError:
            pass
        return summary

    # Fallback for satellite nodes (sanji): read Syncthing-synced cache from luffy
    if USAGE_CACHE_PATH.exists():
        try:
            return json.loads(USAGE_CACHE_PATH.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            pass
    return {"requests": 0, "promptTokens": 0, "completionTokens": 0, "cachedTokens": 0, "costUsd": 0.0, "providers": [], "omniCalls": 0}


def read_langfuse_metrics(langfuse_url: str) -> dict[str, Any]:
    metrics_url = os.environ.get("LANGFUSE_METRICS_URL")
    if not metrics_url:
        # Derive port 9898 exporter on same host as LANGFUSE_URL
        base = langfuse_url.rstrip("/")
        host_part = re.sub(r":\d+$", "", base)
        metrics_url = f"{host_part}:9898/metrics"
    res: dict[str, Any] = {
        "up": False,
        "url": langfuse_url.rstrip("/"),
        "traces": 0,
        "observations": 0,
        "tokens": 0,
        "costUsd": 0.0,
    }
    probe = http_probe(metrics_url, timeout=0.6)
    if probe["up"] and probe["body"]:
        for line in probe["body"].splitlines():
            if line.startswith("#") or not line.strip():
                continue
            parts = line.split()
            if len(parts) < 2:
                continue
            k, v = parts[0], parts[1]
            try:
                num = float(v)
            except ValueError:
                continue
            if k == "langfuse_up":
                res["up"] = num >= 1
            elif k == "langfuse_traces_total":
                res["traces"] = int(num)
            elif k == "langfuse_observations_total":
                res["observations"] = int(num)
            elif k == "langfuse_tokens_total":
                res["tokens"] = int(num)
            elif k == "langfuse_cost_dollars":
                res["costUsd"] = round(num, 4)
    else:
        hp = http_probe(f"{langfuse_url.rstrip('/')}/api/public/health", timeout=0.5)
        res["up"] = hp["up"]
    return res


def read_evals() -> dict[str, Any]:
    nfp_dir = Path.home() / "Clan/NFP"
    fl_path = nfp_dir / "feature_list.json"
    scores_path = nfp_dir / "harness-scores.md"
    passing = 0
    in_progress = 0
    failing = 0
    items: list[dict[str, str]] = []
    if fl_path.exists():
        try:
            data = json.loads(fl_path.read_text(encoding="utf-8"))
            for feat in data.get("features", []):
                st = str(feat.get("state") or "unknown")
                if st == "passing":
                    passing += 1
                elif st == "in-progress":
                    in_progress += 1
                else:
                    failing += 1
                items.append(
                    {
                        "id": str(feat.get("id") or feat.get("name") or "feature"),
                        "name": str(feat.get("name") or feat.get("description") or feat.get("id") or ""),
                        "state": st,
                    }
                )
        except (OSError, json.JSONDecodeError):
            pass

    latest_score = ""
    if scores_path.exists():
        try:
            lines = scores_path.read_text(encoding="utf-8", errors="replace").splitlines()
            for line in reversed(lines):
                if line.startswith("## Evaluation Run:") or "Feature progress:" in line:
                    latest_score = line.lstrip("# ").strip()
                    break
        except OSError:
            pass

    return {
        "passing": passing,
        "inProgress": in_progress,
        "failing": failing,
        "total": passing + in_progress + failing,
        "items": items[:12],
        "latestScore": latest_score,
    }


def read_collab_history() -> list[dict[str, str]]:
    if not COLLAB_HISTORY_PATH.exists():
        return []
    try:
        data = json.loads(COLLAB_HISTORY_PATH.read_text(encoding="utf-8"))
        if isinstance(data, list):
            return data[-16:]
    except (OSError, json.JSONDecodeError):
        pass
    return []


def read_project_notes() -> list[str]:
    names: list[str] = []
    if PROJECTS_DIR.exists():
        for p in sorted(PROJECTS_DIR.glob("*.md"))[:10]:
            names.append(p.name)
    return names


def default_brain_url() -> str:
    env_url = os.environ.get("BRAIN_URL", "").strip()
    if env_url:
        return env_url.rstrip("/")
    if Path("/storage/brain_db").exists() or Path("/var/lib/extreme-router").exists():
        return "http://127.0.0.1:8010"
    return "http://luffy.nfp.nix:8010"


def _http_json(
    url: str,
    method: str = "GET",
    payload: dict[str, Any] | None = None,
    timeout: float = 2.0,
    extra_headers: dict[str, str] | None = None,
) -> tuple[bool, Any, str]:
    headers = {"User-Agent": "NFP-Quickshell-HUD/1.0"}
    if extra_headers:
        headers.update(extra_headers)
    data_bytes = None
    if payload is not None:
        headers["Content-Type"] = "application/json"
        data_bytes = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(url, data=data_bytes, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read().decode("utf-8", errors="replace")
            try:
                return True, json.loads(raw), ""
            except json.JSONDecodeError:
                return True, raw, ""
    except urllib.error.HTTPError as exc:
        body = exc.read().decode("utf-8", errors="replace")[:240]
        return False, None, f"HTTP {exc.code}: {body or exc.reason}"
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        return False, None, str(exc)


def _read_rag_queue() -> list[dict[str, Any]]:
    if not RAG_QUEUE_PATH.exists():
        return []
    try:
        data = json.loads(RAG_QUEUE_PATH.read_text(encoding="utf-8"))
        if isinstance(data, list):
            return data[-10:]
    except (OSError, json.JSONDecodeError):
        pass
    return []


def _upsert_rag_job(job: dict[str, Any]) -> None:
    RAG_QUEUE_PATH.parent.mkdir(parents=True, exist_ok=True)
    if not RAG_QUEUE_PATH.exists():
        RAG_QUEUE_PATH.write_text("[]", encoding="utf-8")
    try:
        with open(RAG_QUEUE_PATH, "r+", encoding="utf-8") as fh:
            fcntl.flock(fh, fcntl.LOCK_EX)
            raw = fh.read().strip()
            items: list[dict[str, Any]] = json.loads(raw) if raw else []
            if not isinstance(items, list):
                items = []
            replaced = False
            for idx, existing in enumerate(items):
                if existing.get("id") == job.get("id"):
                    items[idx] = job
                    replaced = True
                    break
            if not replaced:
                items.append(job)
            items = items[-10:]
            fh.seek(0)
            fh.truncate()
            fh.write(json.dumps(items))
            fcntl.flock(fh, fcntl.LOCK_UN)
    except (OSError, json.JSONDecodeError):
        pass


def _read_rag_workers(brain_url: str, health_up: bool) -> dict[str, Any]:
    is_local = "127.0.0.1" in brain_url or "localhost" in brain_url or Path("/storage/brain_db").exists()
    if is_local:
        def _svc_state(unit: str) -> str:
            try:
                res = subprocess.run(
                    ["systemctl", "is-active", unit],
                    capture_output=True,
                    text=True,
                    timeout=0.7,
                )
                return res.stdout.strip() or ("active" if res.returncode == 0 else "inactive")
            except (OSError, subprocess.SubprocessError):
                return "unknown"

        watcher_state = _svc_state("brain-watcher.service")
        deriver_state = _svc_state("podman-honcho-deriver.service")
        brain_state = _svc_state("brain-service.service")
        recent_events: list[str] = []
        watcher_activity = "Idle · Watching BooksDir" if watcher_state == "active" else f"Watcher {watcher_state}"
        try:
            j = subprocess.run(
                ["journalctl", "-u", "brain-watcher.service", "-n", "6", "--no-pager", "-o", "cat"],
                capture_output=True,
                text=True,
                timeout=0.9,
            )
            for line in reversed(j.stdout.splitlines()):
                clean = line.strip()
                if not clean:
                    continue
                if any(tok in clean for tok in ("Ingest", "New file", "watcher", "Watcher", "Error", "ERROR", "Skipped")):
                    recent_events.append(clean[:110])
                    if len(recent_events) == 1 and any(tok in clean for tok in ("New file", "Ingesting")):
                        watcher_activity = clean[:80]
                    if len(recent_events) >= 4:
                        break
        except (OSError, subprocess.SubprocessError):
            pass
        payload = {
            "updatedAt": int(time.time()),
            "brainService": brain_state if brain_state != "unknown" else ("active" if health_up else "inactive"),
            "brainWatcher": watcher_state,
            "honchoDeriver": deriver_state,
            "watcherActivity": watcher_activity,
            "recentEvents": list(reversed(recent_events)),
        }
        try:
            RAG_WORKERS_CACHE_PATH.parent.mkdir(parents=True, exist_ok=True)
            RAG_WORKERS_CACHE_PATH.write_text(json.dumps(payload), encoding="utf-8")
        except OSError:
            pass
        return payload

    if RAG_WORKERS_CACHE_PATH.exists():
        try:
            cached = json.loads(RAG_WORKERS_CACHE_PATH.read_text(encoding="utf-8"))
            if isinstance(cached, dict):
                cached["brainService"] = "active" if health_up else cached.get("brainService", "unknown")
                return cached
        except (OSError, json.JSONDecodeError):
            pass

    return {
        "brainService": "active" if health_up else "inactive",
        "brainWatcher": "remote",
        "honchoDeriver": "remote",
        "watcherActivity": "Connected via Tailnet to luffy:8010" if health_up else "Brain offline",
        "recentEvents": [],
    }


def read_rag_status(brain_url: str) -> dict[str, Any]:
    ok_h, health_data, err_h = _http_json(f"{brain_url}/health", timeout=0.65)
    health_up = ok_h and isinstance(health_data, dict) and health_data.get("status") == "healthy"
    workers = _read_rag_workers(brain_url, health_up)
    queue = _read_rag_queue()

    if not health_up:
        return {
            "up": False,
            "url": brain_url,
            "embedModel": "",
            "embedDim": 0,
            "docCount": 0,
            "chunkCount": 0,
            "documents": [],
            "tags": [],
            "frequentQueries": [],
            "workers": workers,
            "queue": queue,
            "activeJobCount": sum(1 for q in queue if q.get("state") in ("queued", "ingesting")),
            "error": err_h or "Brain service unreachable",
        }

    ok_docs, docs_data, _ = _http_json(f"{brain_url}/documents", timeout=1.0)
    raw_docs = docs_data.get("documents", []) if (ok_docs and isinstance(docs_data, dict)) else []
    documents: list[dict[str, Any]] = []
    total_chunks = 0
    for d in raw_docs:
        chunks = int(d.get("docs") or 0)
        total_chunks += chunks
        src = str(d.get("source") or Path(str(d.get("path") or "doc")).name)
        documents.append({
            "source": src,
            "path": str(d.get("path") or ""),
            "format": str(d.get("format") or "txt"),
            "chunks": chunks,
            "tags": d.get("tags") if isinstance(d.get("tags"), list) else [],
        })

    ok_tags, tags_data, _ = _http_json(f"{brain_url}/tags", timeout=0.7)
    tags = tags_data.get("tags", []) if (ok_tags and isinstance(tags_data, dict)) else []

    ok_fq, fq_data, _ = _http_json(f"{brain_url}/frequent-queries", timeout=0.7)
    freq_queries: list[str] = []
    if ok_fq and isinstance(fq_data, dict):
        for item in fq_data.get("queries", [])[:5]:
            if isinstance(item, dict) and item.get("query"):
                freq_queries.append(str(item["query"]))
            elif isinstance(item, str):
                freq_queries.append(item)

    return {
        "up": True,
        "url": brain_url,
        "embedModel": str(health_data.get("embed_model", "")),
        "embedDim": int(health_data.get("embed_dim", 0) or 0),
        "docCount": len(documents),
        "chunkCount": total_chunks,
        "documents": documents[:40],
        "tags": tags[:24],
        "frequentQueries": freq_queries,
        "workers": workers,
        "queue": queue,
        "activeJobCount": sum(1 for q in queue if q.get("state") in ("queued", "ingesting")),
    }


def rag_ask(question: str, brain_url: str) -> dict[str, Any]:
    clean = question.strip()
    if not clean:
        return {"ok": False, "error": "Question is empty"}

    ok_r, r_data, err_r = _http_json(
        f"{brain_url}/retrieve",
        method="POST",
        payload={"question": clean, "user": "erik"},
        timeout=12.0,
    )
    sources: list[dict[str, Any]] = []
    if ok_r and isinstance(r_data, dict):
        for s in r_data.get("sources", [])[:6]:
            meta = s.get("metadata") if isinstance(s.get("metadata"), dict) else {}
            src_name = meta.get("source") or Path(str(meta.get("file_path") or "chunk")).name
            sources.append({
                "source": str(src_name),
                "score": round(float(s.get("score") or 0.0), 3),
                "text": str(s.get("text") or "").strip()[:320],
            })

    answer = ""
    if sources:
        ctx_block = "\n\n".join(
            f"[{i + 1}] ({s['source']}, score={s['score']})\n{s['text']}"
            for i, s in enumerate(sources[:4])
        )
        ok_syn, syn = _router_chat(
            [
                {
                    "role": "system",
                    "content": "Answer concisely using ONLY the retrieved Brain RAG excerpts below. Cite sources in brackets like [1].",
                },
                {"role": "user", "content": f"Question: {clean}\n\nRetrieved Context:\n{ctx_block}"},
            ],
            max_tokens=450,
            temperature=0.2,
            timeout=20.0,
        )
        if ok_syn and syn.strip():
            answer = syn.strip()

    if not answer:
        ok_q, q_data, err_q = _http_json(
            f"{brain_url}/query",
            method="POST",
            payload={"question": clean, "user": "erik"},
            timeout=18.0,
        )
        if ok_q and isinstance(q_data, dict):
            answer = str(q_data.get("answer") or q_data.get("response") or "")
        elif not sources:
            err_msg = err_r or err_q or "RAG query timed out"
            return {"ok": False, "error": err_msg, "answer": f"Brain RAG error: {err_msg}", "sources": []}

    return {"ok": True, "answer": answer or "(retrieved chunks, no synthesis)", "sources": sources}


def rag_remember(text: str, source: str, project: str, tags_csv: str, brain_url: str) -> dict[str, Any]:
    clean = text.strip()
    if not clean:
        return {"ok": False, "error": "Note text is empty"}
    job_id = str(uuid.uuid4())[:8]
    label = (source or clean[:36]).strip()
    job = {
        "id": job_id,
        "target": label,
        "kind": "note",
        "state": "ingesting",
        "startedAt": datetime.now(timezone.utc).strftime("%H:%M:%S"),
        "detail": "Embedding note into Brain...",
    }
    _upsert_rag_job(job)

    tags = [t.strip() for t in tags_csv.split(",") if t.strip()] if tags_csv else []
    payload: dict[str, Any] = {
        "text": clean,
        "source": source.strip() or f"hud-note-{datetime.now().strftime('%Y%m%d-%H%M%S')}",
        "user": "erik",
        "project": project.strip() or "general",
    }
    if tags:
        payload["tags"] = tags
    ok, data, err = _http_json(f"{brain_url}/remember", method="POST", payload=payload, timeout=30.0)
    if ok:
        job["state"] = "done"
        job["detail"] = "Indexed note chunk"
        _upsert_rag_job(job)
        return {"ok": True, "message": "Ingested note into Brain", "job": job, "raw": data}
    job["state"] = "error"
    job["detail"] = err[:90]
    _upsert_rag_job(job)
    return {"ok": False, "error": err or "Remember failed", "job": job}


def _upload_multipart_file(url: str, file_path: Path, timeout: float = 90.0) -> tuple[bool, Any, str]:
    boundary = f"----NFPHudBoundary{uuid.uuid4().hex}"
    filename = file_path.name
    file_bytes = file_path.read_bytes()
    body = (
        f"--{boundary}\r\n"
        f'Content-Disposition: form-data; name="file"; filename="{filename}"\r\n'
        f"Content-Type: application/octet-stream\r\n\r\n"
    ).encode("utf-8") + file_bytes + f"\r\n--{boundary}--\r\n".encode("utf-8")
    req = urllib.request.Request(
        url,
        data=body,
        headers={
            "User-Agent": "NFP-Quickshell-HUD/1.0",
            "Content-Type": f"multipart/form-data; boundary={boundary}",
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read().decode("utf-8", errors="replace")
            try:
                return True, json.loads(raw), ""
            except json.JSONDecodeError:
                return True, raw, ""
    except urllib.error.HTTPError as exc:
        err_body = exc.read().decode("utf-8", errors="replace")[:240]
        return False, None, f"HTTP {exc.code}: {err_body or exc.reason}"
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        return False, None, str(exc)


def rag_ingest(target: str, brain_url: str) -> dict[str, Any]:
    clean = os.path.expanduser(target.strip())
    if not clean:
        return {"ok": False, "error": "Path is empty"}

    p = Path(clean)
    is_local_brain = "127.0.0.1" in brain_url or "localhost" in brain_url
    kind = "directory" if p.is_dir() else "file"
    job_id = str(uuid.uuid4())[:8]
    job = {
        "id": job_id,
        "target": p.name or clean,
        "kind": kind,
        "state": "ingesting",
        "startedAt": datetime.now(timezone.utc).strftime("%H:%M:%S"),
        "detail": f"Ingesting {clean}...",
    }
    _upsert_rag_job(job)

    if kind == "directory":
        qs = urllib.parse.urlencode({"directory": clean})
        ok, data, err = _http_json(f"{brain_url}/ingest/directory?{qs}", method="POST", timeout=120.0)
    elif p.is_file() and not is_local_brain:
        ok, data, err = _upload_multipart_file(f"{brain_url}/ingest", p, timeout=120.0)
    else:
        qs = urllib.parse.urlencode({"path": clean})
        ok, data, err = _http_json(f"{brain_url}/ingest/path?{qs}", method="POST", timeout=120.0)

    if ok and isinstance(data, dict):
        count = data.get("count") or data.get("total_chunks") or data.get("files_ingested") or ""
        job["state"] = "done"
        job["detail"] = f"Indexed ({count})" if count != "" else "Indexed"
        _upsert_rag_job(job)
        return {"ok": True, "job": job, "data": data}

    job["state"] = "error"
    job["detail"] = (err or "Ingest failed")[:90]
    _upsert_rag_job(job)
    return {"ok": False, "error": err or "Ingest failed", "job": job}


def default_matrix_url() -> str:
    env_url = os.environ.get("MATRIX_URL", "").strip()
    if env_url:
        return env_url.rstrip("/")
    if Path("/var/lib/matrix-synapse").exists() or Path("/var/lib/extreme-router").exists():
        return "http://127.0.0.1:8008"
    return "http://luffy.nfp.nix:8008"


def _matrix_domain() -> str:
    return os.environ.get("MATRIX_DOMAIN", "matrix.lovelain.lol").strip() or "matrix.lovelain.lol"


def _load_matrix_session() -> dict[str, str]:
    env_tok = os.environ.get("MATRIX_ACCESS_TOKEN", "").strip()
    if env_tok:
        return {
            "homeserver": default_matrix_url(),
            "userId": os.environ.get("MATRIX_USER_ID", f"@t0psh31f:{_matrix_domain()}"),
            "accessToken": env_tok,
        }
    if MATRIX_SESSION_PATH.exists():
        try:
            data = json.loads(MATRIX_SESSION_PATH.read_text(encoding="utf-8"))
            if isinstance(data, dict) and data.get("accessToken"):
                return data
        except (OSError, json.JSONDecodeError):
            pass
    return {}


def _save_matrix_session(data: dict[str, str]) -> None:
    MATRIX_SESSION_PATH.parent.mkdir(parents=True, exist_ok=True)
    MATRIX_SESSION_PATH.write_text(json.dumps(data, indent=2), encoding="utf-8")
    try:
        os.chmod(MATRIX_SESSION_PATH, 0o600)
    except OSError:
        pass


def _probe_matrix_bridges(matrix_url: str, synapse_up: bool) -> list[dict[str, Any]]:
    is_local = "127.0.0.1" in matrix_url or "localhost" in matrix_url or Path("/var/lib/matrix-synapse").exists()
    if is_local:
        results: list[dict[str, Any]] = []
        for b in MATRIX_BRIDGES:
            active = False
            try:
                r = subprocess.run(
                    ["systemctl", "is-active", b["unit"]],
                    capture_output=True,
                    text=True,
                    timeout=0.5,
                )
                active = r.returncode == 0 and r.stdout.strip() == "active"
            except (OSError, subprocess.SubprocessError):
                pass
            if not active:
                try:
                    with socket.create_connection(("127.0.0.1", b["port"]), timeout=0.2):
                        active = True
                except OSError:
                    pass
            results.append({
                "id": b["id"],
                "label": b["label"],
                "tag": b["tag"],
                "bot": f"@{b['bot']}:{_matrix_domain()}",
                "active": active,
                "roomCount": 0,
                "unreadCount": 0,
            })
        try:
            MATRIX_CACHE_PATH.parent.mkdir(parents=True, exist_ok=True)
            MATRIX_CACHE_PATH.write_text(json.dumps({"updatedAt": int(time.time()), "bridges": results}), encoding="utf-8")
        except OSError:
            pass
        return results

    if MATRIX_CACHE_PATH.exists():
        try:
            cached = json.loads(MATRIX_CACHE_PATH.read_text(encoding="utf-8"))
            if isinstance(cached, dict) and isinstance(cached.get("bridges"), list):
                return cached["bridges"]
        except (OSError, json.JSONDecodeError):
            pass

    return [
        {
            "id": b["id"],
            "label": b["label"],
            "tag": b["tag"],
            "bot": f"@{b['bot']}:{_matrix_domain()}",
            "active": synapse_up,
            "roomCount": 0,
            "unreadCount": 0,
        }
        for b in MATRIX_BRIDGES
    ]


def _classify_room_platform(senders: list[str], alias_or_name: str, is_bridge_state: str = "") -> str:
    joined = (" ".join(senders) + " " + alias_or_name + " " + is_bridge_state).lower()
    for b in MATRIX_BRIDGES:
        bid = b["id"]
        if f"@{bid}" in joined or f"_{bid}" in joined or f"{bid}bot" in joined or f"[{b['tag'].lower()}]" in joined or f"({bid})" in joined or bid in is_bridge_state.lower():
            return bid
    if "whatsapp" in joined:
        return "whatsapp"
    if "signal" in joined:
        return "signal"
    if "telegram" in joined:
        return "telegram"
    if "discord" in joined:
        return "discord"
    if "instagram" in joined:
        return "instagram"
    if "facebook" in joined or "messenger" in joined:
        return "facebook"
    return "matrix"


def _sync_matrix_rooms(matrix_url: str, token: str, my_user: str, force: bool = False) -> list[dict[str, Any]]:
    now = time.time()
    if not force and MATRIX_ROOMS_CACHE_PATH.exists():
        try:
            cached = json.loads(MATRIX_ROOMS_CACHE_PATH.read_text(encoding="utf-8"))
            if now - float(cached.get("fetchedAt", 0)) < 7.0 and isinstance(cached.get("rooms"), list):
                return cached["rooms"]
        except (OSError, json.JSONDecodeError, ValueError):
            pass

    sync_filter = json.dumps({
        "presence": {"types": []},
        "account_data": {"types": []},
        "room": {
            "ephemeral": {"types": []},
            "state": {"types": ["m.room.name", "m.room.canonical_alias", "m.room.member", "m.bridge", "uk.half-shot.bridge"]},
            "timeline": {"limit": 10, "types": ["m.room.message", "m.room.encrypted"]},
        },
    })
    qs = urllib.parse.urlencode({"timeout": "0", "filter": sync_filter})
    ok, data, _ = _http_json(
        f"{matrix_url}/_matrix/client/v3/sync?{qs}",
        timeout=3.0,
        extra_headers={"Authorization": f"Bearer {token}"},
    )
    if not ok or not isinstance(data, dict):
        return []

    rooms_out: list[dict[str, Any]] = []
    joined = (data.get("rooms") or {}).get("join") or {}
    for room_id, rdata in joined.items():
        state_events = (rdata.get("state") or {}).get("events") or []
        timeline_events = (rdata.get("timeline") or {}).get("events") or []
        room_name = ""
        canonical_alias = ""
        bridge_proto = ""
        senders: list[str] = []
        member_names: list[str] = []
        for ev in state_events:
            etype = ev.get("type", "")
            content = ev.get("content") or {}
            sk = str(ev.get("state_key") or "")
            if sk:
                senders.append(sk)
            if etype == "m.room.name" and content.get("name"):
                room_name = str(content["name"])
            elif etype == "m.room.canonical_alias" and content.get("alias"):
                canonical_alias = str(content["alias"])
            elif etype in ("m.bridge", "uk.half-shot.bridge"):
                bridge_proto = json.dumps(content)
            elif etype == "m.room.member" and content.get("membership") == "join" and sk != my_user:
                disp = str(content.get("displayname") or sk.split(":")[0].lstrip("@"))
                if disp and disp not in member_names:
                    member_names.append(disp)

        last_msg = ""
        last_sender = ""
        last_ts = 0
        for ev in timeline_events:
            s = str(ev.get("sender") or "")
            if s:
                senders.append(s)
            etype = ev.get("type", "")
            content = ev.get("content") or {}
            if etype == "m.room.message":
                last_msg = str(content.get("body") or "")[:140]
                last_sender = s.split(":")[0].lstrip("@")
                last_ts = int(ev.get("origin_server_ts") or 0)
            elif etype == "m.room.encrypted" and not last_msg:
                last_msg = "(Encrypted message)"
                last_sender = s.split(":")[0].lstrip("@")
                last_ts = int(ev.get("origin_server_ts") or 0)

        display_name = room_name or canonical_alias or (", ".join(member_names[:2]) if member_names else room_id)
        platform = _classify_room_platform(senders, display_name + " " + canonical_alias, bridge_proto)
        unread_info = rdata.get("unread_notifications") or {}
        unread = int(unread_info.get("notification_count") or 0)
        is_bot = any(s.lstrip("@").split(":")[0].endswith("bot") for s in senders if s != my_user)

        rooms_out.append({
            "roomId": room_id,
            "name": display_name,
            "platform": platform,
            "unreadCount": unread,
            "lastSender": last_sender,
            "lastMessage": last_msg,
            "lastTs": last_ts,
            "isBridgeBot": is_bot,
        })

    rooms_out.sort(key=lambda r: (r["unreadCount"] > 0, r["lastTs"]), reverse=True)
    rooms_out = rooms_out[:50]
    try:
        MATRIX_ROOMS_CACHE_PATH.write_text(json.dumps({"fetchedAt": now, "rooms": rooms_out}), encoding="utf-8")
    except OSError:
        pass
    return rooms_out


def read_matrix_status(force_sync: bool = False) -> dict[str, Any]:
    matrix_url = default_matrix_url()
    element_url = os.environ.get("ELEMENT_URL", "https://element.lovelain.lol").strip()
    ok_ver, ver_data, _ = _http_json(f"{matrix_url}/_matrix/client/versions", timeout=0.6)
    synapse_up = ok_ver and isinstance(ver_data, dict) and "versions" in ver_data
    bridges = _probe_matrix_bridges(matrix_url, synapse_up)
    sess = _load_matrix_session()
    token = sess.get("accessToken", "")
    user_id = sess.get("userId", "")

    rooms: list[dict[str, Any]] = []
    logged_in = False
    if synapse_up and token:
        ok_me, me_data, _ = _http_json(
            f"{matrix_url}/_matrix/client/v3/account/whoami",
            timeout=0.9,
            extra_headers={"Authorization": f"Bearer {token}"},
        )
        if ok_me and isinstance(me_data, dict) and me_data.get("user_id"):
            logged_in = True
            user_id = str(me_data["user_id"])
            rooms = _sync_matrix_rooms(matrix_url, token, user_id, force=force_sync)

    by_plat_rooms: dict[str, int] = {}
    by_plat_unread: dict[str, int] = {}
    total_unread = 0
    for r in rooms:
        p = r["platform"]
        by_plat_rooms[p] = by_plat_rooms.get(p, 0) + 1
        by_plat_unread[p] = by_plat_unread.get(p, 0) + int(r.get("unreadCount") or 0)
        total_unread += int(r.get("unreadCount") or 0)

    for b in bridges:
        bid = b["id"]
        b["roomCount"] = by_plat_rooms.get(bid, 0)
        b["unreadCount"] = by_plat_unread.get(bid, 0)

    return {
        "up": synapse_up,
        "url": matrix_url,
        "domain": _matrix_domain(),
        "elementUrl": element_url,
        "loggedIn": logged_in,
        "userId": user_id or f"@t0psh31f:{_matrix_domain()}",
        "activeBridgeCount": sum(1 for b in bridges if b["active"]),
        "bridges": bridges,
        "rooms": rooms,
        "roomCount": len(rooms),
        "unreadCount": total_unread,
    }


def matrix_login(username: str, secret: str) -> dict[str, Any]:
    matrix_url = default_matrix_url()
    user_clean = username.strip() or "t0psh31f"
    sec_clean = secret.strip()
    if not sec_clean:
        return {"ok": False, "error": "Password or access token is required"}

    # Allow pasting an existing Synapse syt_ / mda_ access token directly
    if sec_clean.startswith(("syt_", "mda_")):
        ok_me, me_data, err_me = _http_json(
            f"{matrix_url}/_matrix/client/v3/account/whoami",
            timeout=2.0,
            extra_headers={"Authorization": f"Bearer {sec_clean}"},
        )
        if ok_me and isinstance(me_data, dict) and me_data.get("user_id"):
            sess = {"homeserver": matrix_url, "userId": str(me_data["user_id"]), "accessToken": sec_clean}
            _save_matrix_session(sess)
            MATRIX_ROOMS_CACHE_PATH.unlink(missing_ok=True)
            return {"ok": True, "userId": sess["userId"]}
        return {"ok": False, "error": err_me or "Invalid access token"}

    localpart = user_clean.lstrip("@").split(":")[0]
    ok, data, err = _http_json(
        f"{matrix_url}/_matrix/client/v3/login",
        method="POST",
        payload={
            "type": "m.login.password",
            "identifier": {"type": "m.id.user", "user": localpart},
            "password": sec_clean,
            "initial_device_display_name": "NFP Quickshell HUD",
        },
        timeout=5.0,
    )
    if ok and isinstance(data, dict) and data.get("access_token"):
        sess = {
            "homeserver": matrix_url,
            "userId": str(data.get("user_id") or f"@{localpart}:{_matrix_domain()}"),
            "accessToken": str(data["access_token"]),
        }
        _save_matrix_session(sess)
        MATRIX_ROOMS_CACHE_PATH.unlink(missing_ok=True)
        return {"ok": True, "userId": sess["userId"]}
    return {"ok": False, "error": err or "Matrix login failed"}


def matrix_logout() -> dict[str, Any]:
    MATRIX_SESSION_PATH.unlink(missing_ok=True)
    MATRIX_ROOMS_CACHE_PATH.unlink(missing_ok=True)
    return {"ok": True}


def matrix_room_messages(room_id: str) -> dict[str, Any]:
    sess = _load_matrix_session()
    token = sess.get("accessToken", "")
    if not token:
        return {"ok": False, "error": "Not logged into Matrix", "messages": []}
    matrix_url = default_matrix_url()
    enc_room = urllib.parse.quote(room_id, safe="")
    ok, data, err = _http_json(
        f"{matrix_url}/_matrix/client/v3/rooms/{enc_room}/messages?dir=b&limit=25",
        timeout=4.0,
        extra_headers={"Authorization": f"Bearer {token}"},
    )
    if not ok or not isinstance(data, dict):
        return {"ok": False, "error": err or "Failed reading messages", "messages": []}
    msgs: list[dict[str, Any]] = []
    my_user = sess.get("userId", "")
    for ev in reversed(data.get("chunk", [])):
        etype = ev.get("type", "")
        if etype not in ("m.room.message", "m.room.encrypted"):
            continue
        content = ev.get("content") or {}
        sender = str(ev.get("sender") or "")
        body = str(content.get("body") or ("(Encrypted event)" if etype == "m.room.encrypted" else ""))
        if not body:
            continue
        ts_ms = int(ev.get("origin_server_ts") or 0)
        t_str = datetime.fromtimestamp(ts_ms / 1000.0).strftime("%H:%M") if ts_ms else ""
        msgs.append({
            "sender": sender.split(":")[0].lstrip("@"),
            "mine": sender == my_user,
            "body": body,
            "time": t_str,
        })
    return {"ok": True, "roomId": room_id, "messages": msgs[-20:]}


def matrix_send_message(room_id: str, text: str) -> dict[str, Any]:
    clean = text.strip()
    if not clean:
        return {"ok": False, "error": "Message is empty"}
    sess = _load_matrix_session()
    token = sess.get("accessToken", "")
    if not token:
        return {"ok": False, "error": "Not logged into Matrix"}
    matrix_url = default_matrix_url()
    enc_room = urllib.parse.quote(room_id, safe="")
    txn = f"hud{int(time.time() * 1000)}_{uuid.uuid4().hex[:6]}"
    ok, data, err = _http_json(
        f"{matrix_url}/_matrix/client/v3/rooms/{enc_room}/send/m.room.message/{txn}",
        method="PUT",
        payload={"msgtype": "m.text", "body": clean},
        timeout=5.0,
        extra_headers={"Authorization": f"Bearer {token}"},
    )
    if ok and isinstance(data, dict) and data.get("event_id"):
        MATRIX_ROOMS_CACHE_PATH.unlink(missing_ok=True)
        return {"ok": True, "eventId": data["event_id"], "roomId": room_id}
    return {"ok": False, "error": err or "Send failed"}


def matrix_open_bridge_dm(bridge_id: str) -> dict[str, Any]:
    sess = _load_matrix_session()
    token = sess.get("accessToken", "")
    if not token:
        return {"ok": False, "error": "Sign into Matrix first to manage bridge DMs"}
    b = next((x for x in MATRIX_BRIDGES if x["id"] == bridge_id.strip().lower()), None)
    if not b:
        return {"ok": False, "error": f"Unknown bridge: {bridge_id}"}
    matrix_url = default_matrix_url()
    bot_mxid = f"@{b['bot']}:{_matrix_domain()}"
    rooms = _sync_matrix_rooms(matrix_url, token, sess.get("userId", ""), force=True)
    for r in rooms:
        if r["platform"] == b["id"] and r.get("isBridgeBot"):
            return {"ok": True, "roomId": r["roomId"], "name": r["name"], "platform": b["id"]}
    ok, data, err = _http_json(
        f"{matrix_url}/_matrix/client/v3/createRoom",
        method="POST",
        payload={
            "is_direct": True,
            "invite": [bot_mxid],
            "preset": "trusted_private_chat",
            "name": f"{b['label']} Bridge Control",
        },
        timeout=5.0,
        extra_headers={"Authorization": f"Bearer {token}"},
    )
    if ok and isinstance(data, dict) and data.get("room_id"):
        MATRIX_ROOMS_CACHE_PATH.unlink(missing_ok=True)
        return {"ok": True, "roomId": data["room_id"], "name": f"{b['label']} Bridge Control", "platform": b["id"]}
    return {"ok": False, "error": err or f"Failed creating DM with {bot_mxid}"}


def read_glados_alerts() -> list[dict[str, Any]]:
    if not ALERTS_LOG_PATH.exists():
        return []
    out: list[dict[str, Any]] = []
    try:
        lines = ALERTS_LOG_PATH.read_text(encoding="utf-8", errors="replace").splitlines()[-15:]
        for ln in reversed(lines):
            if not ln.strip():
                continue
            try:
                ev = json.loads(ln)
                out.append({
                    "title": str(ev.get("title") or "Agent Alert"),
                    "issue": str(ev.get("issue") or ""),
                    "action": str(ev.get("action") or ""),
                    "agent": str(ev.get("agent") or "agent"),
                    "risk": str(ev.get("risk") or "medium"),
                    "timestamp": str(ev.get("timestamp") or ""),
                })
            except json.JSONDecodeError:
                pass
    except OSError:
        pass
    return out


def build_snapshot() -> dict[str, Any]:
    colors = read_noctalia_colors()
    vitals = read_system_vitals()
    disk = read_disk_health()

    ntfy_base = os.environ.get("NTFY_BASE_URL", "http://127.0.0.1:8099")
    hermes_url = os.environ.get("HERMES_URL", "http://127.0.0.1:8085")
    pi_url = os.environ.get("PI_URL", "http://127.0.0.1:8089")
    jarvis_url = os.environ.get("JARVIS_URL", "http://127.0.0.1:8096")
    xr_url = os.environ.get("EXTREME_ROUTER_URL", "http://127.0.0.1:20128").rstrip("/").removesuffix("/v1")
    omni_url = os.environ.get("OMNIROUTE_URL", "http://127.0.0.1:20129").rstrip("/").removesuffix("/v1")
    jev_url = os.environ.get("JEV_URL", "http://127.0.0.1:20127")
    email_jev_url = os.environ.get("JEV_EMAIL_URL", "http://127.0.0.1:20130")
    langfuse_url = os.environ.get("LANGFUSE_URL", "http://127.0.0.1:3005")
    brain_url = default_brain_url()
    matrix_url = default_matrix_url()

    services = [
        {"name": "Hermes", "port": 8085, **http_probe(f"{hermes_url}/health")},
        {"name": "Pi Daemon", "port": 8089, **http_probe(f"{pi_url}/health")},
        {"name": "Jarvis PWA", "port": 8096, **http_probe(f"{jarvis_url}/health")},
        {"name": "Brain RAG", "port": 8010, **http_probe(f"{brain_url}/health")},
        {"name": "Matrix Synapse", "port": 8008, **http_probe(f"{matrix_url}/_matrix/client/versions")},
        {"name": "ExtremeRouter", "port": 20128, **http_probe(f"{xr_url}/api/health")},
        {"name": "OmniRoute", "port": 20129, **http_probe(f"{omni_url}/api/health")},
        {"name": "Jev Proxy", "port": 20127, **http_probe(f"{jev_url}/health")},
        {"name": "Email Triage", "port": 20130, **http_probe(f"{email_jev_url}/health")},
        {"name": "Langfuse", "port": 3005, **http_probe(f"{langfuse_url}/api/public/health")},
    ]
    for s in services:
        s.pop("body", None)

    approvals: list[dict[str, Any]] = []
    ap_probe = http_probe(f"{jarvis_url}/api/approvals", timeout=0.4)
    if ap_probe["up"] and ap_probe["body"]:
        try:
            parsed = json.loads(ap_probe["body"])
            if isinstance(parsed, list):
                approvals = [a for a in parsed if a.get("status", "pending") == "pending"][:10]
            elif isinstance(parsed, dict):
                approvals = parsed.get("pending", [])[:10]
        except json.JSONDecodeError:
            pass

    ntfy_feed = read_ntfy_feed(ntfy_base)
    todos, todo_sections = read_todos()
    open_todos = [t for t in todos if t["status"] != "done"]
    active_todos = [t for t in todos if t["status"] == "active"]
    blocked_todos = [t for t in todos if t.get("blocked")]
    timers = read_timers()

    nostr_file = HUD_DATA_DIR / "nostr_cache.json"
    nostr_notes: list[dict[str, Any]] = []
    if nostr_file.exists():
        try:
            raw_nostr = json.loads(nostr_file.read_text(encoding="utf-8"))
            if isinstance(raw_nostr, list):
                nostr_notes = raw_nostr[:8]
        except (OSError, json.JSONDecodeError):
            pass

    is_recording = _dictation_pid_alive() is not None
    agy = read_agy_quota()
    router_usage = read_router_usage()
    langfuse = read_langfuse_metrics(langfuse_url)
    evals = read_evals()
    collab_history = read_collab_history()
    project_notes = read_project_notes()
    rag = read_rag_status(brain_url)
    glados_alerts = read_glados_alerts()
    matrix = read_matrix_status()

    active_agents = sum(1 for s in services[:3] if s["up"])
    request_count = len(approvals) + int(matrix.get("unreadCount") or 0) + sum(1 for n in ntfy_feed if int(n.get("priority") or 0) >= 4)
    cpu_factor = vitals["cpuPct"] / 100.0
    if is_recording:
        mode = "busy"
        rpm = 1.9
        fx = 1.45
        primary_hex = colors.get("tertiary", "#7fdbca")
        secondary_hex = colors.get("secondary", "#c792ea")
    elif disk["alerts"] > 0:
        mode = "critical"
        rpm = 2.6 + cpu_factor * 0.6
        fx = 1.65
        primary_hex = "#ff4d5a"
        secondary_hex = "#ff9f43"
    elif len(approvals) > 0:
        mode = "approval"
        rpm = 2.1 + cpu_factor * 0.5
        fx = 1.45
        primary_hex = "#ffb300"
        secondary_hex = "#ffe082"
    elif active_agents > 0 or vitals["cpuPct"] > 35.0:
        mode = "busy"
        rpm = 1.15 + cpu_factor * 0.9
        fx = 1.05 + cpu_factor * 0.35
        primary_hex = colors.get("primary", "#82aaff")
        secondary_hex = colors.get("tertiary", "#7fdbca")
    else:
        mode = "nominal"
        rpm = 0.55 + cpu_factor * 0.45
        fx = 0.72 + cpu_factor * 0.25
        primary_hex = colors.get("primary", "#82aaff")
        secondary_hex = colors.get("secondary", "#c792ea")

    return {
        "timestamp": int(time.time()),
        "colors": colors,
        "vitals": vitals,
        "disk": disk,
        "services": services,
        "approvals": approvals,
        "todos": todos,
        "todoSections": todo_sections,
        "openTodoCount": len(open_todos),
        "activeTodoCount": len(active_todos),
        "blockedTodoCount": len(blocked_todos),
        "activeAgentCount": active_agents,
        "requestCount": request_count,
        "timers": timers,
        "ntfyFeed": ntfy_feed,
        "gladosAlerts": glados_alerts,
        "matrix": matrix,
        "nostrNotes": nostr_notes,
        "recording": is_recording,
        "agy": agy,
        "routerUsage": router_usage,
        "langfuse": langfuse,
        "evals": evals,
        "collabHistory": collab_history,
        "projectNotes": project_notes,
        "rag": rag,
        "orb": {
            "mode": mode,
            "rpmSpeed": round(rpm, 3),
            "fxIntensity": round(fx, 3),
            "primaryHex": primary_hex,
            "secondaryHex": secondary_hex,
            "label": (
                "LISTENING..."
                if is_recording
                else f"CRITICAL ({disk['alerts']} disk)"
                if mode == "critical"
                else f"APPROVAL ({len(approvals)})"
                if mode == "approval"
                else f"ACTIVE ({active_agents} agents)"
                if mode == "busy"
                else "NOMINAL"
            ),
        },
    }


def _mutate_todo_lines(fn) -> Any:
    TODO_PATH.parent.mkdir(parents=True, exist_ok=True)
    if not TODO_PATH.exists():
        TODO_PATH.write_text("# NFP Shared Todo List\n\n## Erik\n\n## Ideas\n", encoding="utf-8")
    with open(TODO_PATH, "r+", encoding="utf-8") as fh:
        fcntl.flock(fh, fcntl.LOCK_EX)
        lines = fh.read().splitlines()
        res, new_lines = fn(lines)
        if new_lines is not None:
            fh.seek(0)
            fh.truncate()
            fh.write("\n".join(new_lines) + "\n")
        fcntl.flock(fh, fcntl.LOCK_UN)
    return res


def toggle_todo(line_idx: int, cycle: bool = False) -> dict[str, Any]:
    def _do(lines: list[str]) -> tuple[dict[str, Any], list[str] | None]:
        if not (0 <= line_idx < len(lines)):
            return {"ok": False, "error": "line out of range"}, None
        line = lines[line_idx]
        m = TASK_RE.match(line)
        if not m:
            return {"ok": False, "error": "not a task line"}, None
        indent, ch, text = m.groups()
        if cycle:
            next_ch = ">" if ch == " " else ("x" if ch == ">" else " ")
        else:
            next_ch = " " if ch in ("x", "X") else "x"
        lines[line_idx] = f"{indent}- [{next_ch}] {text}"
        return {"ok": True, "status": _status_from_char(next_ch), "line": line_idx, "text": text.strip()}, lines

    return _mutate_todo_lines(_do)


def set_todo_status(line_idx: int, target_status: str) -> dict[str, Any]:
    char_map = {"open": " ", "active": ">", "blocked": "~", "done": "x"}
    next_ch = char_map.get(target_status.strip().lower(), " ")
    target_text = ""

    def _do(lines: list[str]) -> tuple[dict[str, Any], list[str] | None]:
        nonlocal target_text
        if not (0 <= line_idx < len(lines)):
            return {"ok": False, "error": "line out of range"}, None
        m = TASK_RE.match(lines[line_idx])
        if not m:
            return {"ok": False, "error": "not a task line"}, None
        indent, _, text = m.groups()
        target_text = text.strip()
        lines[line_idx] = f"{indent}- [{next_ch}] {target_text}"
        return {"ok": True, "status": _status_from_char(next_ch), "taskKey": _task_key(target_text)}, lines

    res = _mutate_todo_lines(_do)
    if res.get("ok") and target_text:
        tkey = _task_key(target_text)
        def _up(entry: dict[str, Any]) -> dict[str, Any]:
            entry["blocked"] = (next_ch == "~")
            if next_ch != "~":
                entry["blockerReason"] = ""
                entry["unblockAction"] = ""
            return entry
        _mutate_task_meta(tkey, _up)
    return res


def reassign_todo(line_idx: int, to_section: str) -> dict[str, Any]:
    sec_norm = to_section.strip() or "Erik"
    tag_map = {
        "erik": "",
        "hermes": "@hermes",
        "pi": "@pi",
        "opencode": "@opencode",
        "claude": "@claude",
        "antigravity": "@agy",
        "agy": "@agy",
        "ideas": "",
    }
    sec_display_map = {
        "erik": "Erik",
        "hermes": "Hermes",
        "pi": "Pi",
        "opencode": "OpenCode",
        "claude": "Claude",
        "antigravity": "Antigravity",
        "agy": "Antigravity",
        "ideas": "Ideas",
    }
    dest_heading = sec_display_map.get(sec_norm.lower(), sec_norm)
    new_tag = tag_map.get(sec_norm.lower(), f"@{sec_norm.lower()}")

    def _do(lines: list[str]) -> tuple[dict[str, Any], list[str] | None]:
        if not (0 <= line_idx < len(lines)):
            return {"ok": False, "error": "line out of range"}, None
        pm = TASK_RE.match(lines[line_idx])
        if not pm:
            return {"ok": False, "error": "not a parent task"}, None
        base_indent = len(pm.group(1))
        ch = pm.group(2)
        body = pm.group(3).strip()
        body = re.sub(r"@(?:hermes|pi|opencode|claude|gemini|antigravity|agy|erik|me)\b", "", body).strip()
        body = re.sub(r"\(claimed by[^)]*\)", "", body, flags=re.I).strip()
        if new_tag:
            body = f"{new_tag} {body}".strip()
        end_idx = line_idx + 1
        while end_idx < len(lines):
            raw = lines[end_idx]
            if not raw.strip() or raw.strip().startswith("## "):
                break
            m = TASK_RE.match(raw) or BULLET_RE.match(raw)
            if m and len(m.group(1)) > base_indent:
                end_idx += 1
                continue
            break

        moved_block = [f"- [{ch}] {body}"] + lines[line_idx + 1 : end_idx]
        del lines[line_idx:end_idx]

        hdr = f"## {dest_heading}"
        sec_idx = None
        for idx, raw in enumerate(lines):
            if raw.strip().lower() == hdr.lower():
                sec_idx = idx
                break
        if sec_idx is None:
            if lines and lines[-1].strip():
                lines.append("")
            lines.append(hdr)
            lines.extend(moved_block)
        else:
            ins = sec_idx + 1
            while ins < len(lines) and not lines[ins].strip().startswith("## "):
                ins += 1
            while ins > sec_idx + 1 and not lines[ins - 1].strip():
                ins -= 1
            lines[ins:ins] = moved_block
        return {"ok": True, "section": dest_heading, "taskKey": _task_key(body)}, lines

    return _mutate_todo_lines(_do)


def edit_todo_item(line_idx: int, new_text: str, new_project: str = "") -> dict[str, Any]:
    clean = new_text.strip()
    if not clean:
        return {"ok": False, "error": "empty text"}
    old_key = ""

    def _do(lines: list[str]) -> tuple[dict[str, Any], list[str] | None]:
        nonlocal old_key
        if not (0 <= line_idx < len(lines)):
            return {"ok": False, "error": "line out of range"}, None
        pm = TASK_RE.match(lines[line_idx])
        if not pm:
            return {"ok": False, "error": "not a task line"}, None
        indent, ch, old_text = pm.groups()
        old_key = _task_key(old_text)
        lines[line_idx] = f"{indent}- [{ch}] {clean}"
        return {"ok": True, "taskKey": _task_key(clean)}, lines

    res = _mutate_todo_lines(_do)
    if res.get("ok"):
        new_key = res["taskKey"]
        old_meta = _read_all_task_meta().get(old_key, {}) if old_key else {}
        def _migrate(entry: dict[str, Any]) -> dict[str, Any]:
            merged = dict(old_meta) if isinstance(old_meta, dict) else {}
            merged.update(entry)
            if new_project.strip():
                merged["project"] = new_project.strip()
            return merged
        _mutate_task_meta(new_key, _migrate)
    return res


def comment_todo(
    line_idx: int,
    comment: str,
    author: str = "erik",
    blocked: bool | None = None,
    blocker_reason: str = "",
    unblock_action: str = "",
) -> dict[str, Any]:
    task_text = ""

    def _do(lines: list[str]) -> tuple[dict[str, Any], list[str] | None]:
        nonlocal task_text
        if not (0 <= line_idx < len(lines)):
            return {"ok": False, "error": "line out of range"}, None
        pm = TASK_RE.match(lines[line_idx])
        if not pm:
            return {"ok": False, "error": "not a task line"}, None
        indent, ch, body = pm.groups()
        task_text = body.strip()
        if blocked is True and ch != "~":
            lines[line_idx] = f"{indent}- [~] {task_text}"
            return {"ok": True}, lines
        if blocked is False and ch in ("~", " "):
            lines[line_idx] = f"{indent}- [>] {task_text}"
            return {"ok": True}, lines
        return {"ok": True}, None

    res = _mutate_todo_lines(_do)
    if not res.get("ok"):
        return res
    tkey = _task_key(task_text)
    now_str = datetime.now().strftime("%Y-%m-%d %H:%M")

    def _up(entry: dict[str, Any]) -> dict[str, Any]:
        comments = entry.get("comments") if isinstance(entry.get("comments"), list) else []
        txt = comment.strip() or blocker_reason.strip()
        if txt:
            comments.append({
                "author": author,
                "text": txt + (f" -> Action: {unblock_action.strip()}" if unblock_action.strip() else ""),
                "time": now_str,
                "kind": "blocker" if blocked else ("resolved" if blocked is False else "comment"),
            })
            entry["comments"] = comments[-25:]
        if blocked is True:
            entry["blocked"] = True
            if blocker_reason.strip():
                entry["blockerReason"] = blocker_reason.strip()
            if unblock_action.strip():
                entry["unblockAction"] = unblock_action.strip()
        elif blocked is False:
            entry["blocked"] = False
            entry["blockerReason"] = ""
            entry["unblockAction"] = ""
            comments.append({
                "author": author,
                "text": "Marked unblocked & resumed",
                "time": now_str,
                "kind": "resolved",
            })
            entry["comments"] = comments[-25:]
        return entry

    updated = _mutate_task_meta(tkey, _up)
    return {"ok": True, "taskKey": tkey, "blocked": updated.get("blocked", False)}


def task_chat_turn(line_idx: int, prompt: str) -> dict[str, Any]:
    clean = prompt.strip()
    if not clean:
        return {"ok": False, "error": "empty prompt"}
    todos, _ = read_todos()
    target = next((t for t in todos if t["line"] == line_idx), None)
    if not target:
        return {"ok": False, "error": "task not found"}

    sub_txt = "\n".join(f"  - [{'x' if s['done'] else ' '}] {s['text']}" for s in target["subtasks"])
    cmt_txt = "\n".join(f"  * {c['author']}: {c['text']}" for c in target.get("comments", [])[-5:])
    blocker_txt = ""
    if target.get("blocked"):
        blocker_txt = f"\nBLOCKER: {target.get('blockerReason', '')}\nUNBLOCK ACTION: {target.get('unblockAction', '')}"

    system_msg = (
        "You are assisting Erik directly on one specific NFP/EverOS task. Give crisp practical next steps, "
        "clarify blockers, or help rewrite/update the plan.\n"
        f"Project: {target['project']} | Owner: {target['assignee']} | Status: {target['status']}\n"
        f"Task: {target['text']}\n"
        f"Subtasks:\n{sub_txt or '(none)'}\n"
        f"Recent Comments:\n{cmt_txt or '(none)'}{blocker_txt}"
    )
    history = target.get("taskChat", [])
    messages = [{"role": "system", "content": system_msg}]
    for h in history[-6:]:
        messages.append({"role": h["role"], "content": h["content"]})
    messages.append({"role": "user", "content": clean})

    ok, reply = _router_chat(messages, max_tokens=550, temperature=0.35)
    if ok:
        def _up(entry: dict[str, Any]) -> dict[str, Any]:
            ch = entry.get("chat") if isinstance(entry.get("chat"), list) else []
            ch.append({"role": "user", "content": clean})
            ch.append({"role": "assistant", "content": reply})
            entry["chat"] = ch[-12:]
            return entry
        _mutate_task_meta(target["taskKey"], _up)
    return {"ok": ok, "reply": reply, "taskKey": target["taskKey"]}


def dispatch_glados_alert(
    title: str,
    issue: str,
    action: str = "",
    line_idx: int | None = None,
    blocker: bool = False,
) -> dict[str, Any]:
    task_text = ""
    if line_idx is not None:
        todos, _ = read_todos()
        match = next((t for t in todos if t["line"] == line_idx), None)
        if match:
            task_text = match["text"]
    glados_py = shutil.which("GladOS-alert.py") or str(Path.home() / ".local/bin/GladOS-alert.py")
    if Path(glados_py).exists():
        argv = [glados_py, "--title", title, "--issue", issue, "--agent", "hud", "--risk", "high" if blocker else "medium"]
        if action:
            argv.extend(["--action", action])
        if task_text:
            argv.extend(["--task", task_text])
        if blocker:
            argv.append("--blocker")
        subprocess.Popen(argv, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
        return {"ok": True, "dispatched": True}
    glados_sh = Path("/home/t0psh31f/.local/bin/glados-alert.sh")
    if glados_sh.exists():
        msg = issue + (f" Required action: {action}" if action else "")
        subprocess.Popen([str(glados_sh), "--title", title, "--source", "hud", msg], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
        return {"ok": True, "dispatched": True}
    if shutil.which("notify-send"):
        subprocess.Popen(["notify-send", title, issue], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
        return {"ok": True, "dispatched": True}
    return {"ok": False, "error": "No alert dispatcher found"}


def schedule_todo_reminder(line_idx: int, when_str: str) -> dict[str, Any]:
    clean_when = when_str.strip() or "15m"
    todos, _ = read_todos()
    target = next((t for t in todos if t["line"] == line_idx), None)
    if not target:
        return {"ok": False, "error": "task not found"}
    title = f"Erik Reminder: {target['project']}"
    issue = target["displayTitle"]
    action = "Check your Personal / Erik task in the HUD."
    glados_bin = shutil.which("GladOS-alert.py") or str(Path.home() / ".local/bin/GladOS-alert.py")
    unit = f"nfp-reminder-{target['taskKey']}-{int(time.time()) % 10000}"
    if Path(glados_bin).exists() and shutil.which("systemd-run"):
        res = subprocess.run(
            [
                "systemd-run",
                "--user",
                f"--unit={unit}",
                f"--on-active={clean_when}",
                glados_bin,
                "--title",
                title,
                "--issue",
                issue,
                "--action",
                action,
                "--agent",
                "erik-reminder",
            ],
            capture_output=True,
            text=True,
            timeout=5.0,
        )
        if res.returncode != 0:
            return {"ok": False, "error": res.stderr.strip() or "systemd-run failed"}
    else:
        return {"ok": False, "error": "systemd-run or GladOS-alert.py unavailable"}

    def _up(entry: dict[str, Any]) -> dict[str, Any]:
        entry["reminder"] = {
            "in": clean_when,
            "setAt": datetime.now().strftime("%H:%M"),
            "unit": unit,
        }
        comments = entry.get("comments") if isinstance(entry.get("comments"), list) else []
        comments.append({
            "author": "erik",
            "text": f"Scheduled GLaDOS reminder in {clean_when}",
            "time": datetime.now().strftime("%Y-%m-%d %H:%M"),
            "kind": "comment",
        })
        entry["comments"] = comments[-25:]
        return entry

    _mutate_task_meta(target["taskKey"], _up)
    return {"ok": True, "in": clean_when, "taskKey": target["taskKey"]}


def _insert_task_block(section: str, title: str, steps: list[str] | None = None) -> dict[str, Any]:
    clean_title = title.strip()
    if not clean_title:
        return {"ok": False, "error": "empty task"}
    clean_steps = [s.strip() for s in (steps or []) if s.strip()]

    def _do(lines: list[str]) -> tuple[dict[str, Any], list[str] | None]:
        hdr = f"## {section}"
        sec_idx = None
        for idx, raw in enumerate(lines):
            if raw.strip().lower() == hdr.lower():
                sec_idx = idx
                break
        block = [f"- [ ] {clean_title}"] + [f"  - [ ] {st}" for st in clean_steps]
        if sec_idx is None:
            if lines and lines[-1].strip():
                lines.append("")
            lines.append(hdr)
            insert_at = len(lines)
            lines.extend(block)
        else:
            insert_at = sec_idx + 1
            while insert_at < len(lines) and not lines[insert_at].strip().startswith("## "):
                insert_at += 1
            # Back up over trailing blank lines before next section
            while insert_at > sec_idx + 1 and not lines[insert_at - 1].strip():
                insert_at -= 1
            lines[insert_at:insert_at] = block
        return {"ok": True, "line": insert_at, "steps": len(clean_steps)}, lines

    return _mutate_todo_lines(_do)


def add_subtask(parent_line: int, text: str) -> dict[str, Any]:
    clean = text.strip()
    if not clean:
        return {"ok": False, "error": "empty step"}

    def _do(lines: list[str]) -> tuple[dict[str, Any], list[str] | None]:
        if not (0 <= parent_line < len(lines)):
            return {"ok": False, "error": "parent line out of range"}, None
        pm = TASK_RE.match(lines[parent_line])
        if not pm:
            return {"ok": False, "error": "parent is not a task"}, None
        base_indent = len(pm.group(1))
        insert_at = parent_line + 1
        while insert_at < len(lines):
            raw = lines[insert_at]
            if not raw.strip():
                break
            if raw.strip().startswith("## "):
                break
            m = TASK_RE.match(raw) or BULLET_RE.match(raw)
            if m and len(m.group(1)) > base_indent:
                insert_at += 1
                continue
            break
        step_indent = " " * (base_indent + 2)
        lines.insert(insert_at, f"{step_indent}- [ ] {clean}")
        return {"ok": True, "line": insert_at}, lines

    return _mutate_todo_lines(_do)


def _extract_json_obj(raw: str) -> dict[str, Any] | None:
    raw = raw.strip()
    fence = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", raw, flags=re.S)
    if fence:
        raw = fence.group(1)
    else:
        brace = re.search(r"(\{.*\})", raw, flags=re.S)
        if brace:
            raw = brace.group(1)
    try:
        obj = json.loads(raw)
        return obj if isinstance(obj, dict) else None
    except json.JSONDecodeError:
        return None


def break_down_task(parent_line: int) -> dict[str, Any]:
    if not TODO_PATH.exists():
        return {"ok": False, "error": "todo.md missing"}
    lines = TODO_PATH.read_text(encoding="utf-8", errors="replace").splitlines()
    if not (0 <= parent_line < len(lines)):
        return {"ok": False, "error": "line out of range"}
    pm = TASK_RE.match(lines[parent_line])
    if not pm:
        return {"ok": False, "error": "not a task line"}
    task_text = pm.group(3).strip()

    ok, reply = _router_chat(
        [
            {
                "role": "system",
                "content": (
                    "Break down a task into 3 to 5 crisp, concrete, actionable engineering/execution steps. "
                    'Return ONLY JSON: {"steps": ["step 1", "step 2", ...]}'
                ),
            },
            {"role": "user", "content": f"Task: {task_text}"},
        ],
        max_tokens=320,
    )
    steps: list[str] = []
    if ok:
        parsed = _extract_json_obj(reply)
        if parsed and isinstance(parsed.get("steps"), list):
            steps = [str(s).strip() for s in parsed["steps"] if str(s).strip()][:6]
    if not steps:
        steps = [
            f"Scope requirements & dependencies for: {task_text[:60]}",
            "Implement & test core changes",
            "Verify outcome & update notes/status",
        ]
    added = 0
    for st in steps:
        res = add_subtask(parent_line, st)
        if res.get("ok"):
            added += 1
    return {"ok": True, "added": added, "steps": steps}


def _save_everos_note(title: str, body: str, folder: str = "inbox") -> Path:
    target_dir = PROJECTS_DIR if folder == "projects" else INBOX_DIR
    target_dir.mkdir(parents=True, exist_ok=True)
    ts = datetime.now().strftime("%Y%m%d-%H%M%S")
    fname = f"{ts}-{_slug(title)}.md"
    out = target_dir / fname
    content = f"# {title}\n_Captured {datetime.now().strftime('%Y-%m-%d %H:%M')}_\n\n{body.strip()}\n"
    out.write_text(content, encoding="utf-8")
    return out


def breakdown_thought(thought: str, section: str, mode: str) -> dict[str, Any]:
    clean = thought.strip()
    if not clean:
        return {"ok": False, "error": "empty thought"}

    ok, reply = _router_chat(
        [
            {
                "role": "system",
                "content": (
                    "You convert stream-of-consciousness thoughts into structured notes and actionable plans. "
                    "Return ONLY valid JSON with this schema:\n"
                    '{"title": "short title", "summary": "concise structured markdown note", '
                    '"tasks": [{"title": "actionable parent task", "steps": ["step 1", "step 2", "step 3"]}]}'
                ),
            },
            {"role": "user", "content": clean},
        ],
        max_tokens=700,
    )
    parsed = _extract_json_obj(reply) if ok else None
    if not parsed:
        title = clean.splitlines()[0][:64]
        summary = clean
        tasks = [{"title": title, "steps": ["Clarify scope and next concrete step", "Execute and review"]}]
    else:
        title = str(parsed.get("title") or clean[:48]).strip()
        summary = str(parsed.get("summary") or clean).strip()
        tasks = parsed.get("tasks") if isinstance(parsed.get("tasks"), list) else []

    note_lines = [summary]
    if tasks:
        note_lines.append("\n## Actionable Plan")
        for t in tasks:
            if not isinstance(t, dict):
                continue
            tt = str(t.get("title") or "").strip()
            if not tt:
                continue
            note_lines.append(f"- [ ] {tt}")
            for st in t.get("steps") or []:
                note_lines.append(f"  - [ ] {str(st).strip()}")

    note_path = _save_everos_note(title, "\n".join(note_lines), folder="inbox")

    created_tasks = 0
    if mode == "todos":
        for t in tasks[:4]:
            if not isinstance(t, dict):
                continue
            tt = str(t.get("title") or "").strip()
            if not tt:
                continue
            steps = [str(s).strip() for s in (t.get("steps") or []) if str(s).strip()][:5]
            res = _insert_task_block(section, f"{tt} (note: {note_path.name})", steps)
            if res.get("ok"):
                created_tasks += 1

    return {
        "ok": True,
        "title": title,
        "notePath": str(note_path),
        "createdTasks": created_tasks,
        "summary": summary,
    }


def _dictation_pid_alive() -> int | None:
    if not DICTATE_PID_PATH.exists():
        return None
    try:
        pid = int(DICTATE_PID_PATH.read_text(encoding="utf-8").strip())
        os.kill(pid, 0)
        return pid
    except (OSError, ValueError):
        DICTATE_PID_PATH.unlink(missing_ok=True)
        return None


def dictate_start() -> dict[str, Any]:
    existing = _dictation_pid_alive()
    if existing is not None:
        return {"ok": True, "recording": True, "pid": existing}
    DICTATE_WAV_PATH.unlink(missing_ok=True)
    proc = subprocess.Popen(
        ["pw-record", "--rate=16000", "--channels=1", "--format=s16", str(DICTATE_WAV_PATH)],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        start_new_session=True,
    )
    DICTATE_PID_PATH.write_text(str(proc.pid), encoding="utf-8")
    return {"ok": True, "recording": True, "pid": proc.pid}


def _wyoming_transcribe_wav(wav_path: Path) -> str:
    host = os.environ.get("WYOMING_WHISPER_HOST")
    if not host:
        # Local on luffy, remote luffy.nfp.nix when running on sanji
        host = "127.0.0.1" if Path("/var/lib/extreme-router").exists() else "luffy.nfp.nix"
    port = int(os.environ.get("WYOMING_WHISPER_PORT", "10300"))

    with wave.open(str(wav_path), "rb") as wf:
        rate = wf.getframerate()
        width = wf.getsampwidth()
        channels = wf.getnchannels()
        pcm = wf.readframes(wf.getnframes())

    if not pcm:
        return ""

    def send_evt(sock: socket.socket, evt_type: str, data: dict[str, Any] | None = None, payload: bytes = b"") -> None:
        hdr: dict[str, Any] = {"type": evt_type}
        if data:
            hdr["data"] = data
        if payload:
            hdr["payload_length"] = len(payload)
        sock.sendall((json.dumps(hdr) + "\n").encode("utf-8") + payload)

    def recv_evt(sock: socket.socket) -> dict[str, Any]:
        buf = b""
        while b"\n" not in buf:
            chunk = sock.recv(4096)
            if not chunk:
                return {}
            buf += chunk
        line, rest = buf.split(b"\n", 1)
        hdr = json.loads(line.decode("utf-8"))
        dlen = int(hdr.get("data_length") or 0)
        plen = int(hdr.get("payload_length") or 0)
        need = dlen + plen
        while len(rest) < need:
            chunk = sock.recv(4096)
            if not chunk:
                break
            rest += chunk
        data = json.loads(rest[:dlen].decode("utf-8")) if dlen else (hdr.get("data") or {})
        return {"type": hdr.get("type"), "data": data}

    with socket.create_connection((host, port), timeout=15) as sock:
        send_evt(sock, "transcribe", {"language": "en"})
        send_evt(sock, "audio-start", {"rate": rate, "width": width, "channels": channels})
        chunk_sz = 4096
        for off in range(0, len(pcm), chunk_sz):
            send_evt(sock, "audio-chunk", {"rate": rate, "width": width, "channels": channels}, pcm[off : off + chunk_sz])
        send_evt(sock, "audio-stop")
        evt = recv_evt(sock)
        return str((evt.get("data") or {}).get("text") or "").strip()


def dictate_stop() -> dict[str, Any]:
    pid = _dictation_pid_alive()
    if pid is not None:
        try:
            os.kill(pid, signal.SIGINT)
        except OSError:
            pass
        for _ in range(25):
            if _dictation_pid_alive() is None:
                break
            time.sleep(0.06)
        else:
            try:
                os.kill(pid, signal.SIGTERM)
            except OSError:
                pass
        DICTATE_PID_PATH.unlink(missing_ok=True)

    if not DICTATE_WAV_PATH.exists() or DICTATE_WAV_PATH.stat().st_size < 100:
        return {"ok": False, "recording": False, "text": "", "error": "No audio captured"}

    try:
        text = _wyoming_transcribe_wav(DICTATE_WAV_PATH)
        return {"ok": True, "recording": False, "text": text}
    except Exception as exc:
        return {"ok": False, "recording": False, "text": "", "error": f"STT error: {exc}"}


def collab_turn(prompt: str, context_task_line: int | None = None, reset: bool = False) -> dict[str, Any]:
    HUD_DATA_DIR.mkdir(parents=True, exist_ok=True)
    if reset:
        COLLAB_HISTORY_PATH.write_text("[]", encoding="utf-8")
        return {"ok": True, "history": [], "reply": "Started fresh collaboration session."}

    clean = prompt.strip()
    if not clean:
        return {"ok": False, "reply": "Empty prompt", "history": read_collab_history()}

    history = read_collab_history()
    todos, _ = read_todos()
    open_summary = "\n".join(
        f"- [{t['section']}] {t['text']}" for t in todos if t["status"] != "done"
    )[:1200]

    focus_ctx = ""
    if context_task_line is not None:
        for t in todos:
            if t["line"] == context_task_line:
                sub_txt = "\n".join(f"  - [{'x' if s['done'] else ' '}] {s['text']}" for s in t["subtasks"])
                focus_ctx = f"\nFocused Task:\n{t['text']}\n{sub_txt}"
                break

    system_msg = (
        "You are Erik's concise engineering & project collaborator inside his desktop HUD. "
        "Help think through projects, break messy thoughts into concrete plans/checklists, "
        "and propose sharp next actions.\n"
        f"Current open EverOS todos:\n{open_summary}{focus_ctx}"
    )

    messages: list[dict[str, str]] = [{"role": "system", "content": system_msg}]
    for h in history[-8:]:
        messages.append({"role": h["role"], "content": h["content"]})
    messages.append({"role": "user", "content": clean})

    ok, reply = _router_chat(messages, max_tokens=700, temperature=0.4)
    if ok:
        history.append({"role": "user", "content": clean})
        history.append({"role": "assistant", "content": reply})
        history = history[-16:]
        try:
            COLLAB_HISTORY_PATH.write_text(json.dumps(history), encoding="utf-8")
        except OSError:
            pass
    return {"ok": ok, "reply": reply, "history": history}


def send_chat(prompt: str) -> dict[str, Any]:
    ok, reply = _router_chat([{"role": "user", "content": prompt}], max_tokens=350)
    return {"ok": ok, "reply": reply or "(empty response)"}


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--toggle-todo", type=int, default=None)
    parser.add_argument("--cycle-todo", type=int, default=None)
    parser.add_argument("--set-status", nargs=2, metavar=("LINE", "STATUS"), default=None)
    parser.add_argument("--reassign-todo", type=int, default=None)
    parser.add_argument("--to-section", type=str, default="Erik")
    parser.add_argument("--edit-todo", type=int, default=None)
    parser.add_argument("--text", type=str, default=None)
    parser.add_argument("--project", type=str, default="")
    parser.add_argument("--comment-todo", type=int, default=None)
    parser.add_argument("--comment", type=str, default="")
    parser.add_argument("--author", type=str, default="erik")
    parser.add_argument("--blocked", action="store_true")
    parser.add_argument("--unblock-now", action="store_true")
    parser.add_argument("--reason", type=str, default="")
    parser.add_argument("--unblock-action", type=str, default="")
    parser.add_argument("--task-chat", type=int, default=None)
    parser.add_argument("--prompt", type=str, default="")
    parser.add_argument("--remind-todo", type=int, default=None)
    parser.add_argument("--when", type=str, default="15m")
    parser.add_argument("--glados-alert", action="store_true")
    parser.add_argument("--alert-title", type=str, default="HUD Alert")
    parser.add_argument("--alert-issue", type=str, default="")
    parser.add_argument("--alert-action", type=str, default="")
    parser.add_argument("--alert-line", type=int, default=None)
    parser.add_argument("--add-todo", type=str, default=None)
    parser.add_argument("--section", type=str, default="Erik")
    parser.add_argument("--auto-break", action="store_true")
    parser.add_argument("--add-subtask", type=str, default=None)
    parser.add_argument("--parent-line", type=int, default=None)
    parser.add_argument("--break-down", type=int, default=None)
    parser.add_argument("--breakdown-thought", type=str, default=None)
    parser.add_argument("--mode", type=str, default="todos")
    parser.add_argument("--dictate-start", action="store_true")
    parser.add_argument("--dictate-stop", action="store_true")
    parser.add_argument("--collab", type=str, default=None)
    parser.add_argument("--collab-reset", action="store_true")
    parser.add_argument("--context-line", type=int, default=None)
    parser.add_argument("--save-note", type=str, default=None)
    parser.add_argument("--note-title", type=str, default="HUD Collab Note")
    parser.add_argument("--chat", type=str, default=None)
    parser.add_argument("--rag-ask", type=str, default=None)
    parser.add_argument("--rag-remember", type=str, default=None)
    parser.add_argument("--rag-source", type=str, default="")
    parser.add_argument("--rag-project", type=str, default="general")
    parser.add_argument("--rag-tags", type=str, default="")
    parser.add_argument("--rag-ingest", type=str, default=None)
    parser.add_argument("--matrix-login", nargs=2, metavar=("USER", "SECRET"), default=None)
    parser.add_argument("--matrix-logout", action="store_true")
    parser.add_argument("--matrix-sync", action="store_true")
    parser.add_argument("--matrix-room", type=str, default=None)
    parser.add_argument("--matrix-send", type=str, default=None)
    parser.add_argument("--message", type=str, default="")
    parser.add_argument("--matrix-dm-bridge", type=str, default=None)
    parser.add_argument("--open-url", type=str, default=None)
    parser.add_argument("--run-eval", action="store_true")
    args = parser.parse_args()

    if args.toggle_todo is not None:
        print(json.dumps(toggle_todo(args.toggle_todo, cycle=False)))
        return 0
    if args.cycle_todo is not None:
        print(json.dumps(toggle_todo(args.cycle_todo, cycle=True)))
        return 0
    if args.set_status is not None:
        print(json.dumps(set_todo_status(int(args.set_status[0]), args.set_status[1])))
        return 0
    if args.reassign_todo is not None:
        print(json.dumps(reassign_todo(args.reassign_todo, args.to_section)))
        return 0
    if args.edit_todo is not None and args.text is not None:
        print(json.dumps(edit_todo_item(args.edit_todo, args.text, args.project)))
        return 0
    if args.comment_todo is not None:
        blk_val = True if args.blocked else (False if args.unblock_now else None)
        print(json.dumps(comment_todo(args.comment_todo, args.comment, args.author, blk_val, args.reason, args.unblock_action)))
        return 0
    if args.task_chat is not None:
        print(json.dumps(task_chat_turn(args.task_chat, args.prompt)))
        return 0
    if args.remind_todo is not None:
        print(json.dumps(schedule_todo_reminder(args.remind_todo, args.when)))
        return 0
    if args.glados_alert:
        print(json.dumps(dispatch_glados_alert(args.alert_title, args.alert_issue, args.alert_action, args.alert_line, args.blocked)))
        return 0
    if args.add_todo is not None:
        res = _insert_task_block(args.section, args.add_todo)
        if res.get("ok") and args.auto_break and isinstance(res.get("line"), int):
            bd = break_down_task(res["line"])
            res["breakdown"] = bd
        print(json.dumps(res))
        return 0
    if args.add_subtask is not None and args.parent_line is not None:
        print(json.dumps(add_subtask(args.parent_line, args.add_subtask)))
        return 0
    if args.break_down is not None:
        print(json.dumps(break_down_task(args.break_down)))
        return 0
    if args.breakdown_thought is not None:
        print(json.dumps(breakdown_thought(args.breakdown_thought, args.section, args.mode)))
        return 0
    if args.dictate_start:
        print(json.dumps(dictate_start()))
        return 0
    if args.dictate_stop:
        print(json.dumps(dictate_stop()))
        return 0
    if args.collab_reset:
        print(json.dumps(collab_turn("", reset=True)))
        return 0
    if args.collab is not None:
        print(json.dumps(collab_turn(args.collab, context_task_line=args.context_line)))
        return 0
    if args.save_note is not None:
        p = _save_everos_note(args.note_title, args.save_note, folder="inbox")
        print(json.dumps({"ok": True, "path": str(p)}))
        return 0
    if args.chat is not None:
        print(json.dumps(send_chat(args.chat)))
        return 0
    if args.rag_ask is not None:
        print(json.dumps(rag_ask(args.rag_ask, default_brain_url())))
        return 0
    if args.rag_remember is not None:
        print(json.dumps(rag_remember(args.rag_remember, args.rag_source, args.rag_project, args.rag_tags, default_brain_url())))
        return 0
    if args.rag_ingest is not None:
        print(json.dumps(rag_ingest(args.rag_ingest, default_brain_url())))
        return 0
    if args.matrix_login is not None:
        print(json.dumps(matrix_login(args.matrix_login[0], args.matrix_login[1])))
        return 0
    if args.matrix_logout:
        print(json.dumps(matrix_logout()))
        return 0
    if args.matrix_sync:
        print(json.dumps(read_matrix_status(force_sync=True)))
        return 0
    if args.matrix_room is not None:
        print(json.dumps(matrix_room_messages(args.matrix_room)))
        return 0
    if args.matrix_send is not None:
        print(json.dumps(matrix_send_message(args.matrix_send, args.message)))
        return 0
    if args.matrix_dm_bridge is not None:
        print(json.dumps(matrix_open_bridge_dm(args.matrix_dm_bridge)))
        return 0
    if args.open_url is not None:
        subprocess.Popen(["xdg-open", args.open_url], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
        print(json.dumps({"ok": True}))
        return 0
    if args.run_eval:
        try:
            subprocess.Popen(["hermes-evaluator-harness"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
            print(json.dumps({"ok": True}))
        except OSError as exc:
            print(json.dumps({"ok": False, "error": str(exc)}))
        return 0

    print(json.dumps(build_snapshot()))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
