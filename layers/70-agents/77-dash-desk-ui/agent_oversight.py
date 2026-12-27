#!/usr/bin/env python3
"""NFP Agent Control Plane, Work-Stealing Orchestrator & Token Economy Console (Layer 77).

Serves on :3102 and provides:
1. Industry-standard AI Agent Control Plane UI (Sidebar + Mobile Drawer, Command Center,
   Work-Stealing Kanban Board, Token Economy & Runtime Circuit Breakers, Hermes Human Bridge,
   Pi Session Bloat Watchdog, Live Evals Scorecard, Books Factory, and Append-Only Audit Trail).
2. Non-blocking Yield-on-Block & Work-Stealing scheduler: dispatches queued tasks to
   Pi Durable Daemon (:8089), yields & escalates via Hermes + Voice + ntfy when a task
   hits a human blocker, and immediately advances the next queued task.
3. Runtime budget guardrail endpoint (/api/guardrails) consumed by hermes-ratchet and
   pi-durable-daemon so daily token/USD caps actually enforce at runtime.
"""

from __future__ import annotations

import argparse
import datetime
import json
import os
import re
import shutil
import socket
import sqlite3
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
import uuid
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

for _d in (str(Path(__file__).parent), str(Path(__file__).resolve().parent)):
    if _d not in sys.path:
        sys.path.insert(0, _d)

import oversight_summary as osum

DEFAULT_HOST = os.environ.get("OVERSIGHT_HOST", "0.0.0.0")
DEFAULT_PORT = int(os.environ.get("OVERSIGHT_PORT", "3102"))
DATA_DIR = Path(os.environ.get("OVERSIGHT_DATA_DIR", "/var/lib/agent-oversight"))
ER_DB_PATH = Path(os.environ.get("EXTREMEROUTER_DB", "/var/lib/extreme-router/db/data.sqlite"))
ER_EVAL_STATUS = Path(os.environ.get("EXTREMEROUTER_EVAL_STATUS", "/var/lib/extreme-router/eval-status.json"))
ER_API_KEY_FILE = Path(os.environ.get("EXTREMEROUTER_API_KEY_FILE", "/home/t0psh31f/.config/sops-nix/secrets/extremerouter_api_key"))
PI_SESSIONS_DIR = Path(os.environ.get("PI_SESSIONS_DIR", "/persist/var/lib/pi-agent/sessions"))
PI_DELEGATE_URL = os.environ.get("PI_A2A_URL", "http://127.0.0.1:8089/v1/delegate")
NTFY_URL = os.environ.get("NTFY_OVERSIGHT_URL", "http://127.0.0.1:8099/nfp-oversight")
HERMES_ESCALATION_LOG = Path(os.environ.get("HERMES_ESCALATION_LOG", "/home/t0psh31f/.hermes/pending_escalations.jsonl"))
GLADOS_TTS_BIN = Path(os.environ.get("GLADOS_TTS_BIN", "/home/t0psh31f/.local/bin/glados-tts-cli"))
GLADOS_ALERT_BIN = Path(os.environ.get("GLADOS_ALERT_BIN", "/home/t0psh31f/.local/bin/glados-alert.sh"))

HERMES_DBS = [
    ("system", Path("/var/lib/hermes/.hermes/state.db")),
    ("user", Path("/home/t0psh31f/.hermes/state.db")),
]
TODO_PATH = Path(os.environ.get("NFP_TODO_FILE", "/home/t0psh31f/Notes/EverOS/todo.md"))
NFP_ROOT = Path(os.environ.get("NFP_REPO_ROOT", "/home/t0psh31f/Clan/NFP"))
BOOKS_ROOT = Path(os.environ.get("BOOKS_ROOT", "/home/t0psh31f/Projects/Autonomous_Income/Books"))

DEFAULT_BUDGET: dict[str, Any] = {
    "daily_usd_cap": 2.0,
    "daily_token_cap": 8_400_000,
    "max_session_mb": 2.0,
    "max_prompt_completion_ratio": 500.0,
    "enforce_budget_cap": False,
    "auto_dispatch": True,
    "updated_at": None,
}

WATCHED_UNITS = [
    ("podman-extreme-router.service", "ExtremeRouter (:20128)", "router", "Erik", "act_within_limits"),
    ("hermes-agent.service", "Hermes Gateway (:8085)", "orchestrator", "Erik", "approve_gate"),
    ("hermes-ratchet.service", "Hermes Ratchet Daemon", "agent", "Hermes", "act_within_limits"),
    ("hermes-dashboard.service", "Hermes Dashboard (:9119)", "ui", "Hermes", "observe"),
    ("hermes-live-gateway.service", "Hermes Live Voice (:8880)", "voice", "Hermes", "approve_gate"),
    ("pi-durable-daemon.service", "Pi Durable Worker (:8089)", "worker", "Hermes", "act_within_limits"),
    ("agentaflow-books-mcp.service", "AgentaFlow Books FastMCP (:8766)", "books", "Pi", "act_within_limits"),
    ("nfp-jev-classifier.service", "Jev Classifier (:20127)", "guardrail", "System", "autonomous_audit"),
    ("jev-engine.service", "Jev System-1 Engine (:20130)", "guardrail", "System", "autonomous_audit"),
    ("paperclip.service", "Paperclip Orchestrator (:3101)", "orchestrator", "Erik", "approve_gate"),
    ("n8n.service", "n8n Automation (:5678)", "automation", "Erik", "act_within_limits"),
    ("podman-langfuse.service", "Langfuse Tracing (:3005)", "observability", "System", "observe"),
]

_EVAL_LOCK = threading.Lock()
_TASK_LOCK = threading.Lock()
_EVAL_STATE: dict[str, Any] = {
    "running": False,
    "started_at": None,
    "finished_at": None,
    "last_error": None,
    "current_step": None,
}
_DISPATCH_STATE: dict[str, Any] = {
    "active_task_id": None,
    "active_task_title": None,
    "started_at": None,
    "last_finish_ts": 0.0,
    "last_cycle_at": None,
    "last_event": "Scheduler ready",
}
_MISSION_RUNNING: set[str] = set()


def utc_now_iso() -> str:
    return datetime.datetime.now(datetime.timezone.utc).isoformat()


def ensure_data_dir() -> Path:
    for candidate in (DATA_DIR, Path.home() / ".local/share/agent-oversight"):
        try:
            candidate.mkdir(parents=True, exist_ok=True)
            if os.access(candidate, os.W_OK):
                return candidate
        except OSError:
            continue
    return Path("/tmp/agent-oversight")


def atomic_write_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(f".tmp.{os.getpid()}.{int(time.time() * 1000)}")
    tmp.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    os.replace(tmp, path)


def append_audit(event: str, actor: str, summary: str, detail: dict[str, Any] | None = None) -> None:
    try:
        rec = {
            "ts": utc_now_iso(),
            "event": event,
            "actor": actor,
            "summary": summary,
            "detail": detail or {},
        }
        with (ensure_data_dir() / "audit.jsonl").open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(rec) + "\n")
    except OSError:
        pass


def load_audit(limit: int = 40) -> list[dict[str, Any]]:
    p = ensure_data_dir() / "audit.jsonl"
    if not p.exists():
        return []
    out: list[dict[str, Any]] = []
    try:
        for ln in reversed(p.read_text(encoding="utf-8").splitlines()[-limit:]):
            if ln.strip():
                out.append(json.loads(ln))
    except Exception:
        pass
    return out


def load_budget() -> dict[str, Any]:
    p = ensure_data_dir() / "budget.json"
    out = dict(DEFAULT_BUDGET)
    if p.exists():
        try:
            saved = json.loads(p.read_text(encoding="utf-8"))
            if isinstance(saved, dict):
                out.update(saved)
        except Exception:
            pass
    return out


def save_budget(updates: dict[str, Any]) -> dict[str, Any]:
    cur = load_budget()
    for key, typ, lo, hi in [
        ("daily_usd_cap", float, 0.01, 1000.0),
        ("daily_token_cap", int, 100_000, 10_000_000_000),
        ("max_session_mb", float, 0.2, 100.0),
        ("max_prompt_completion_ratio", float, 10.0, 50_000.0),
    ]:
        if key in updates and updates[key] is not None:
            cur[key] = max(lo, min(hi, typ(updates[key])))
    for bkey in ("enforce_budget_cap", "auto_dispatch"):
        if bkey in updates and updates[bkey] is not None:
            cur[bkey] = bool(updates[bkey])
    cur["updated_at"] = utc_now_iso()
    atomic_write_json(ensure_data_dir() / "budget.json", cur)
    append_audit("budget_updated", "erik", f"Token cap={cur['daily_token_cap']:,}, USD cap=${cur['daily_usd_cap']:.2f}, enforce={cur['enforce_budget_cap']}, auto_dispatch={cur['auto_dispatch']}")
    return cur


def _open_ro_sqlite(path: Path) -> sqlite3.Connection | None:
    if not path.exists() or not os.access(path, os.R_OK):
        return None
    try:
        return sqlite3.connect(f"file:{path}?mode=ro", uri=True, timeout=3.0)
    except Exception:
        return None


def escalate_via_hermes(title: str, message: str, risk: str = "high", task_id: str = "", speak: bool = True) -> dict[str, Any]:
    """Bridge human-in-the-loop blockers out through Hermes log, ntfy-sh (chopper), desktop alert, and GLaDOS voice."""
    channels: list[str] = []

    # 1. Hermes pending escalations ledger (picked up by Hermes gateway/chat bridge)
    try:
        HERMES_ESCALATION_LOG.parent.mkdir(parents=True, exist_ok=True)
        with HERMES_ESCALATION_LOG.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps({
                "timestamp": utc_now_iso(),
                "task_id": task_id,
                "title": title,
                "message": message,
                "risk": risk,
                "dashboard_url": "http://agent-oversight.nfp.nix",
                "status": "pending",
            }) + "\n")
        channels.append("hermes-bridge")
    except OSError:
        pass

    # 2. ntfy-sh push to chopper mobile + desktop subscribers
    try:
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        prio = "high" if risk in ("high", "critical") else "default"
        req = urllib.request.Request(
            NTFY_URL,
            data=f"{message}\n\nUnblock in Oversight: http://agent-oversight.nfp.nix".encode("utf-8"),
            headers={
                "Title": f"[Hermes Bridge] {title}",
                "Priority": prio,
                "Tags": "robot,warning" if risk in ("high", "critical") else "robot",
            },
            method="POST",
        )
        with opener.open(req, timeout=3) as r:
            if 200 <= r.status < 300:
                channels.append("ntfy-chopper")
    except Exception:
        pass

    # 3. Voice Alert via Starvox-64 (:8880 active fleet persona) with GLaDOS fallback
    if speak:
        spoken = re.sub(r"\s+", " ", f"Hermes escalation. {title}. {message}").strip()[:260]
        vres = osum.speak_starvox(spoken, blocking=False)
        if vres.get("ok"):
            channels.append(vres.get("engine", "starvox-64"))
        elif GLADOS_ALERT_BIN.exists() and os.access(GLADOS_ALERT_BIN, os.X_OK):
            try:
                subprocess.Popen(
                    [str(GLADOS_ALERT_BIN), "--title", title, "--source", "hermes-bridge", "--risk", risk, message],
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                )
                channels.append("glados-alert")
            except Exception:
                pass

    append_audit("hermes_escalation", "hermes", f"{title} -> {', '.join(channels) or 'logged'}", {"task_id": task_id, "risk": risk, "channels": channels})
    return {"ok": True, "channels": channels}


# ==============================================================================
# Durable Work-Stealing Task Queue (Yield-on-Block & Resume)
# ==============================================================================
def _seed_initial_tasks() -> list[dict[str, Any]]:
    now = utc_now_iso()
    return [
        {
            "id": "tsk-affiliate-wait",
            "title": "Streaming Liberation Affiliate Approvals (Surfshark, ProtonVPN, PIA, TorGuard)",
            "description": "RapidSeedbox (aff=2347) is already integrated into v1.2. Waiting on external partner approvals before final link swap.",
            "owner": "hermes",
            "priority": "P2",
            "autonomy": "approve_gate",
            "state": "waiting_human",
            "blocker_question": "Reply with any newly approved affiliate URLs (Surfshark / Proton / PIA / TorGuard), or click Unblock once an approval email arrives so Hermes can harvest & recompile.",
            "human_resolution": "",
            "cwd": "/home/t0psh31f/Projects/Autonomous_Income/Books/Streaming_Liberation",
            "last_output": "RapidSeedbox aff=2347 live in v1.2; awaiting external partner replies.",
            "attempts": 0,
            "created_at": now,
            "updated_at": now,
        },
        {
            "id": "tsk-x402-wallet",
            "title": "Configure X402_PAY_TO_ADDRESS for AgentaFlow Gateway (:8402)",
            "description": "agentaflow-gateway.service requires your USDC payout wallet address in /var/lib/agentaflow/bootstrap.env before starting.",
            "owner": "pi",
            "priority": "P1",
            "autonomy": "approve_gate",
            "state": "waiting_human",
            "blocker_question": "Provide your Base/USDC X402_PAY_TO_ADDRESS (0x...) or confirm if agentaflow-gateway should remain paused until launch.",
            "human_resolution": "",
            "cwd": "/home/t0psh31f/Projects/agentaflow-gateway",
            "last_output": "RuntimeError: X402_PAY_TO_ADDRESS must be set in environment.",
            "attempts": 0,
            "created_at": now,
            "updated_at": now,
        },
        {
            "id": "tsk-crypto-intel",
            "title": "Zero-Capital Crypto Strategy & Ledger Refresh",
            "description": "Ingest ~/Notes/EverOS/crypto-intel.md, vet ROI/risk, and update ~/Notes/EverOS/crypto-ledger.md per ~/Notes/EverOS/pi-crypto-mission.md.",
            "owner": "pi",
            "priority": "P2",
            "autonomy": "act_within_limits",
            "state": "queued",
            "blocker_question": "",
            "human_resolution": "",
            "cwd": "/home/t0psh31f/Notes/EverOS",
            "last_output": "",
            "attempts": 0,
            "created_at": now,
            "updated_at": now,
        },
        {
            "id": "tsk-books-outbox",
            "title": "Review & Approve Stealth Market Odds Pack Listings (Gumroad + agentaflow.space)",
            "description": "Two outbox items in Books/harness/state/outbox/listings/ are staged at $29 USD waiting for human HITL approval.",
            "owner": "hermes",
            "priority": "P1",
            "autonomy": "approve_gate",
            "state": "waiting_human",
            "blocker_question": "Approve Gumroad & agentaflow.space listing publication for Stealth Market & Odds Intelligence Pack ($29)?",
            "human_resolution": "",
            "cwd": "/home/t0psh31f/Projects/Autonomous_Income/Books",
            "last_output": "2 pending_approval items staged in harness/state/outbox/listings/",
            "attempts": 0,
            "created_at": now,
            "updated_at": now,
        },
    ]


def load_tasks() -> list[dict[str, Any]]:
    p = ensure_data_dir() / "tasks.json"
    with _TASK_LOCK:
        if not p.exists():
            seeded = _seed_initial_tasks()
            atomic_write_json(p, seeded)
            return seeded
        try:
            data = json.loads(p.read_text(encoding="utf-8"))
            return data if isinstance(data, list) else []
        except Exception:
            return []


def save_tasks(tasks: list[dict[str, Any]]) -> None:
    p = ensure_data_dir() / "tasks.json"
    with _TASK_LOCK:
        atomic_write_json(p, tasks)


def create_task(payload: dict[str, Any]) -> dict[str, Any]:
    title = str(payload.get("title", "")).strip()
    if not title:
        raise ValueError("Task title is required.")
    now = utc_now_iso()
    task = {
        "id": f"tsk-{uuid.uuid4().hex[:8]}",
        "title": title[:160],
        "description": str(payload.get("description", "")).strip()[:2000],
        "owner": str(payload.get("owner", "pi")).lower() if str(payload.get("owner", "pi")).lower() in ("pi", "hermes", "jev", "auto") else "pi",
        "priority": str(payload.get("priority", "P1")).upper() if str(payload.get("priority", "P1")).upper() in ("P0", "P1", "P2", "P3") else "P1",
        "autonomy": str(payload.get("autonomy", "approve_gate")),
        "state": "queued",
        "blocker_question": "",
        "human_resolution": "",
        "cwd": str(payload.get("cwd", str(NFP_ROOT))).strip() or str(NFP_ROOT),
        "last_output": "",
        "attempts": 0,
        "created_at": now,
        "updated_at": now,
    }
    tasks = load_tasks()
    tasks.insert(0, task)
    save_tasks(tasks)
    append_audit("task_created", "erik", f"[{task['priority']} @{task['owner']}] {task['title']}", {"task_id": task["id"]})
    return task


def update_task_state(task_id: str, action: str, payload: dict[str, Any]) -> dict[str, Any]:
    tasks = load_tasks()
    target = next((t for t in tasks if t["id"] == task_id), None)
    if not target:
        return {"ok": False, "error": f"Task '{task_id}' not found."}
    now = utc_now_iso()

    if action == "block":
        q = str(payload.get("question") or payload.get("blocker_question") or "Human input needed to proceed.").strip()
        target["state"] = "waiting_human"
        target["blocker_question"] = q
        target["updated_at"] = now
        save_tasks(tasks)
        esc = escalate_via_hermes(target["title"], q, risk="high", task_id=task_id, speak=bool(payload.get("speak", True)))
        return {"ok": True, "task": target, "escalation": esc}

    if action == "unblock":
        resolution = str(payload.get("resolution", "")).strip()
        target["state"] = "queued"
        target["priority"] = "P0"
        target["human_resolution"] = resolution
        target["blocker_question"] = ""
        target["updated_at"] = now
        save_tasks(tasks)
        append_audit("task_unblocked", "erik", f"Unblocked '{target['title']}' -> queued (P0)", {"task_id": task_id, "resolution": resolution[:200]})
        if payload.get("dispatch_now", True):
            dispatch_task_async(task_id)
        return {"ok": True, "task": target}

    if action == "hermes_clear":
        note = str(payload.get("note") or payload.get("resolution") or "Cleared by Hermes bridge; logged for next 6h review.").strip()
        target["state"] = "done" if payload.get("mark_done", True) else "queued"
        target["human_resolution"] = note
        target["blocker_question"] = ""
        target["updated_at"] = now
        save_tasks(tasks)
        try:
            HERMES_ESCALATION_LOG.parent.mkdir(parents=True, exist_ok=True)
            with HERMES_ESCALATION_LOG.open("a", encoding="utf-8") as fh:
                fh.write(json.dumps({
                    "timestamp": now,
                    "task_id": task_id,
                    "title": target["title"],
                    "message": note,
                    "status": "cleared_by_hermes",
                }) + "\n")
        except OSError:
            pass
        append_audit("hermes_blocker_cleared", "hermes", f"Cleared blocker '{target['title']}': {note[:140]}", {"task_id": task_id})
        return {"ok": True, "task": target}

    if action == "complete":
        target["state"] = "done"
        target["blocker_question"] = ""
        target["updated_at"] = now
        save_tasks(tasks)
        append_audit("task_completed", "erik", f"Marked done: '{target['title']}'", {"task_id": task_id})
        return {"ok": True, "task": target}

    if action == "requeue":
        target["state"] = "queued"
        target["updated_at"] = now
        save_tasks(tasks)
        append_audit("task_requeued", "erik", f"Re-queued: '{target['title']}'", {"task_id": task_id})
        return {"ok": True, "task": target}

    if action == "ping":
        q = target.get("blocker_question") or target.get("description") or target["title"]
        esc = escalate_via_hermes(target["title"], q, risk="high", task_id=task_id, speak=True)
        return {"ok": True, "task": target, "escalation": esc}

    if action == "delete":
        tasks = [t for t in tasks if t["id"] != task_id]
        save_tasks(tasks)
        append_audit("task_deleted", "erik", f"Deleted: '{target['title']}'", {"task_id": task_id})
        return {"ok": True, "deleted": task_id}

    return {"ok": False, "error": f"Unknown action '{action}'"}


def _norm_escalation_key(title: str) -> str:
    """Normalize escalation titles so near-duplicates (e.g. slight wording changes) collapse into one card."""
    s = re.sub(r"https?://\S+", "", str(title or "").lower())
    s = re.sub(r"[^a-z0-9]+", " ", s).strip()
    return " ".join(s.split()[:8])


def register_external_escalation(payload: dict[str, Any]) -> dict[str, Any]:
    """Called by pi-durable-daemon or hermes-ratchet when an autonomous worker hits a roadblock."""
    title = str(payload.get("title", "Agent Blocker")).strip()[:160]
    question = str(payload.get("question") or payload.get("reason") or "Human decision required.").strip()
    owner = str(payload.get("owner", "hermes")).lower()
    cwd = str(payload.get("cwd", str(NFP_ROOT)))
    # Reject unrendered template placeholder strings (e.g. "<Offer Name — $<deposit>...>")
    if re.search(r"<[a-zA-Z][^>]{2,}>", title) or re.search(r"<offer name|\$<deposit>", f"{title} {question}", re.I):
        return {"ok": False, "ignored": "template_placeholder"}
    tasks = load_tasks()
    norm_key = _norm_escalation_key(title)
    existing = next(
        (t for t in tasks if t["state"] != "done" and (t["title"].lower() == title.lower() or (norm_key and _norm_escalation_key(t["title"]) == norm_key))),
        None,
    )
    now = utc_now_iso()
    if existing:
        existing["state"] = "waiting_human"
        existing["blocker_question"] = question
        existing["updated_at"] = now
        task_id = existing["id"]
        save_tasks(tasks)
        return {"ok": True, "task_id": task_id, "deduped": True}
    else:
        task_id = f"tsk-{uuid.uuid4().hex[:8]}"
        tasks.insert(0, {
            "id": task_id,
            "title": title,
            "description": str(payload.get("description", ""))[:1000],
            "owner": owner if owner in ("pi", "hermes", "jev") else "hermes",
            "priority": "P1",
            "autonomy": "approve_gate",
            "state": "waiting_human",
            "blocker_question": question,
            "human_resolution": "",
            "cwd": cwd,
            "last_output": str(payload.get("output", ""))[:800],
            "attempts": 1,
            "created_at": now,
            "updated_at": now,
        })
    save_tasks(tasks)
    esc = escalate_via_hermes(title, question, risk=str(payload.get("risk", "high")), task_id=task_id, speak=bool(payload.get("speak", True)))
    return {"ok": True, "task_id": task_id, "escalation": esc}


def evaluate_guardrails(router: dict[str, Any] | None = None, budget: dict[str, Any] | None = None) -> dict[str, Any]:
    b = budget or load_budget()
    r = router or collect_router_telemetry()
    w24 = r.get("windows", {}).get("24h", {})
    w1 = r.get("windows", {}).get("1h", {})
    marginal_24 = float(w24.get("marginal_cost_usd", w24.get("cost_usd", 0.0)))
    notional_24 = float(w24.get("cost_usd", 0.0))
    tok_24 = int(w24.get("total_tokens", 0))
    ratio_1h = float(w1.get("prompt_completion_ratio", 0.0))

    reasons: list[str] = []
    if marginal_24 >= float(b["daily_usd_cap"]):
        reasons.append(f"24h out-of-pocket spend ${marginal_24:.3f} >= ${float(b['daily_usd_cap']):.2f} cap")
    if tok_24 >= int(b["daily_token_cap"]):
        reasons.append(f"24h tokens {tok_24:,} >= {int(b['daily_token_cap']):,} cap")
    if ratio_1h > float(b["max_prompt_completion_ratio"]):
        reasons.append(f"1h prompt:completion ratio {ratio_1h:.0f}:1 > {float(b['max_prompt_completion_ratio']):.0f}:1")

    pause = bool(b.get("enforce_budget_cap", False)) and len(reasons) > 0
    return {
        "pause_background_workers": pause,
        "enforce_budget_cap": bool(b.get("enforce_budget_cap", False)),
        "auto_dispatch": bool(b.get("auto_dispatch", True)),
        "tripped": len(reasons) > 0,
        "reasons": reasons,
        "daily_usd_used": round(marginal_24, 4),
        "daily_notional_usd": round(notional_24, 4),
        "daily_usd_cap": float(b["daily_usd_cap"]),
        "daily_tokens_used": tok_24,
        "daily_token_cap": int(b["daily_token_cap"]),
        "checked_at": utc_now_iso(),
    }


def dispatch_task_async(task_id: str) -> dict[str, Any]:
    """Dispatch a single task to Pi Durable Worker (:8089) with non-blocking yield-on-block semantics."""
    if _DISPATCH_STATE["active_task_id"]:
        return {"ok": False, "error": f"Worker already executing '{_DISPATCH_STATE['active_task_title']}'."}

    tasks = load_tasks()
    task = next((t for t in tasks if t["id"] == task_id), None)
    if not task:
        return {"ok": False, "error": f"Task '{task_id}' not found."}

    task["state"] = "in_progress"
    task["attempts"] = int(task.get("attempts", 0)) + 1
    task["updated_at"] = utc_now_iso()
    save_tasks(tasks)

    _DISPATCH_STATE["active_task_id"] = task_id
    _DISPATCH_STATE["active_task_title"] = task["title"]
    _DISPATCH_STATE["started_at"] = utc_now_iso()
    _DISPATCH_STATE["last_event"] = f"Dispatched '{task['title']}' to Pi Durable (:8089)"
    append_audit("task_dispatched", "oversight-scheduler", f"Dispatched '{task['title']}' (attempt #{task['attempts']})", {"task_id": task_id})

    def _run() -> None:
        try:
            resolution_ctx = f"\nHUMAN UNBLOCK GUIDANCE FROM ERIK:\n{task['human_resolution']}\n" if task.get("human_resolution") else ""
            prompt = (
                f"NFP CONTROL PLANE TASK [{task['id']} | {task['priority']} | autonomy={task['autonomy']}]\n"
                f"Title: {task['title']}\n"
                f"Working Directory: {task.get('cwd') or NFP_ROOT}\n"
                f"Description: {task.get('description') or task['title']}\n"
                f"{resolution_ctx}\n"
                "NON-BLOCKING EXECUTION RULES:\n"
                "1. Stay strictly scoped and token-efficient (read targeted slices, concise output).\n"
                "2. Execute all safe verification/preparation/editing steps within your autonomy tier.\n"
                "3. If you hit ANY blocker requiring human credentials, approval, external confirmation, or decision, "
                "DO NOT spin. Print a single line starting with `BLOCKER_NEEDED: <clear question for Erik>` and stop cleanly "
                "so Hermes can alert Erik and you can immediately work-steal the next queued task.\n"
                "4. Otherwise, end with `TASK_RESULT: DONE` and a brief evidence summary."
            )
            day = time.strftime("%Y%m%d", time.gmtime())
            payload = json.dumps({
                "task": prompt,
                "session_id": f"oversight-{task['id']}-{day}",
                "cwd": task.get("cwd") or str(NFP_ROOT),
                "notify_voice": False,
            }).encode("utf-8")
            opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
            req = urllib.request.Request(
                PI_DELEGATE_URL,
                data=payload,
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            with opener.open(req, timeout=260) as resp:
                res = json.loads(resp.read().decode("utf-8", "replace"))

            output = str(res.get("output") or res.get("stderr") or res.get("error") or "").strip()
            blocker_m = re.search(r"BLOCKER_NEEDED:\s*(.+)", output)
            awaiting_m = ("GATE_STATUS: AWAITING_APPROVAL" in output) or ("[APPROVAL-GATE]" in output and "TASK_RESULT: DONE" not in output)

            cur_tasks = load_tasks()
            t = next((x for x in cur_tasks if x["id"] == task_id), None)
            if t:
                t["last_output"] = output[-1200:]
                t["updated_at"] = utc_now_iso()
                if blocker_m or awaiting_m:
                    q = blocker_m.group(1).strip() if blocker_m else "Worker reached an approval gate and needs your sign-off."
                    t["state"] = "waiting_human"
                    t["blocker_question"] = q
                    save_tasks(cur_tasks)
                    if t.get("project_id") and t.get("subtask_id"):
                        osum.complete_subtask_with_receipt(
                            ensure_data_dir(),
                            t["project_id"],
                            t["subtask_id"],
                            by="pi",
                            summary=f"Yielded for human input: {q}",
                            state="waiting_human",
                        )
                    escalate_via_hermes(t["title"], q, risk="high", task_id=task_id, speak=True)
                    _DISPATCH_STATE["last_event"] = f"Yielded '{t['title']}' to human (Hermes escalated); ready to work-steal next task."
                elif res.get("status") == "completed":
                    t["state"] = "done"
                    t["blocker_question"] = ""
                    save_tasks(cur_tasks)
                    if t.get("project_id") and t.get("subtask_id"):
                        osum.complete_subtask_with_receipt(
                            ensure_data_dir(),
                            t["project_id"],
                            t["subtask_id"],
                            by="pi",
                            summary=(output[-420:] if output else "Completed by Pi Durable Worker."),
                            artifacts=[f"pi-session:oversight-{t['id']}"],
                            state="done",
                        )
                    append_audit("task_completed", "pi", f"Completed '{t['title']}'", {"task_id": task_id, "ms": res.get("elapsed_ms")})
                    _DISPATCH_STATE["last_event"] = f"Completed '{t['title']}'"
                else:
                    err_blob = f"{output or ''} {res.get('status') or ''}".lower()
                    is_transient = any(
                        tok in err_blob
                        for tok in ("stream ended without finish_reason", "rate_limit", "rate limit", "http 429", "429:", "413:", "http 503", "503:", "http 502", "timeout")
                    )
                    max_attempts = 5 if is_transient else 2
                    if int(t.get("attempts", 0)) >= max_attempts:
                        q = f"Worker failed {t.get('attempts', 0)}x on '{t['title']}': {(output or res.get('status') or 'error')[:180]}"
                        t["state"] = "waiting_human"
                        t["blocker_question"] = q
                        save_tasks(cur_tasks)
                        escalate_via_hermes(t["title"], q, risk="high", task_id=task_id, speak=True)
                    else:
                        t["state"] = "queued"
                        save_tasks(cur_tasks)
                    _DISPATCH_STATE["last_event"] = f"Worker error ({'auto-retry' if t['state'] == 'queued' else 'escalated'}) on '{t['title']}': {res.get('status')}"
        except Exception as exc:
            cur_tasks = load_tasks()
            t = next((x for x in cur_tasks if x["id"] == task_id), None)
            if t:
                t["state"] = "waiting_human"
                t["blocker_question"] = f"Dispatch exception: {exc}"
                t["updated_at"] = utc_now_iso()
                save_tasks(cur_tasks)
            _DISPATCH_STATE["last_event"] = f"Dispatch error: {exc}"
        finally:
            _DISPATCH_STATE["active_task_id"] = None
            _DISPATCH_STATE["active_task_title"] = None
            _DISPATCH_STATE["started_at"] = None
            _DISPATCH_STATE["last_finish_ts"] = time.time()

    threading.Thread(target=_run, daemon=True).start()
    return {"ok": True, "dispatched": task_id}


def work_steal_scheduler_loop() -> None:
    """Continuous non-blocking work-stealing loop:
    1. Immediately dispatches P0/P1 or newly unblocked tasks from tasks.json.
    2. After 90s idle, auto-steals queued subtasks from Projects & Receipts (writing receipts on completion).
    3. After 180s idle, drains P2 backlog tasks from tasks.json so workers stay productive within budget.
    """
    prio_rank = {"P0": 0, "P1": 1, "P2": 2, "P3": 3}
    while True:
        time.sleep(30)
        try:
            _DISPATCH_STATE["last_cycle_at"] = utc_now_iso()
            if _DISPATCH_STATE["active_task_id"]:
                continue
            budget = load_budget()
            if not budget.get("auto_dispatch", True):
                _DISPATCH_STATE["last_event"] = "Auto-dispatch paused by operator"
                continue
            guard = evaluate_guardrails(budget=budget)
            if guard["pause_background_workers"]:
                _DISPATCH_STATE["last_event"] = f"Paused by runtime circuit breaker ({'; '.join(guard['reasons'])})"
                continue

            idle_secs = time.time() - float(_DISPATCH_STATE.get("last_finish_ts") or 0.0)
            tasks = load_tasks()
            queued = [t for t in tasks if t.get("state") == "queued" and t.get("owner") in ("pi", "auto", "hermes")]
            queued.sort(key=lambda t: (prio_rank.get(t.get("priority", "P2"), 2), t.get("created_at", "")))

            # Tier 1: Urgent P0/P1 or freshly unblocked human-guided tasks
            nxt = next((t for t in queued if t.get("priority") in ("P0", "P1") or t.get("human_resolution")), None)
            if nxt:
                dispatch_task_async(nxt["id"])
                continue

            # Tier 2: Auto-steal queued subtasks directly from Projects & Receipts (90s pacing cooldown)
            if idle_secs >= 90:
                projects = osum.load_projects(ensure_data_dir())
                candidates: list[tuple[int, str, str, str]] = []
                for p in projects:
                    if p.get("status") != "active":
                        continue
                    for s in p.get("subtasks", []):
                        if s.get("state") == "queued" and s.get("owner") in ("pi", "auto", "hermes"):
                            candidates.append((prio_rank.get(s.get("priority", "P1"), 1), s.get("updated_at", ""), p["id"], s["id"]))
                if candidates:
                    candidates.sort()
                    _, _, pid, sid = candidates[0]
                    dispatch_project_subtask(pid, sid)
                    continue

            # Tier 3: Drain P2 queued backlog tasks after 180s idle
            if idle_secs >= 180:
                p2 = next((t for t in queued if t.get("priority") == "P2"), None)
                if p2:
                    dispatch_task_async(p2["id"])
                    continue
        except Exception as exc:
            _DISPATCH_STATE["last_event"] = f"Scheduler error: {exc}"


# ==============================================================================
# Telemetry Collectors
# ==============================================================================
def collect_router_telemetry() -> dict[str, Any]:
    result: dict[str, Any] = {
        "available": False,
        "windows": {},
        "providers_24h": [],
        "models_24h": [],
        "hourly_24h": [],
        "recent_calls": [],
        "provider_names": {},
    }
    con = _open_ro_sqlite(ER_DB_PATH)
    if not con:
        return result

    try:
        name_map: dict[str, str] = {}
        try:
            for nid, name, data_raw in con.execute("SELECT id, name, data FROM providerNodes").fetchall():
                d = json.loads(data_raw or "{}")
                prefix = d.get("prefix") or ""
                name_map[nid] = f"{name}" + (f" ({prefix})" if prefix and prefix.lower() != name.lower() else "")
        except Exception:
            pass
        result["provider_names"] = name_map

        def label_provider(raw: str) -> str:
            return name_map.get(raw, raw) if raw else "unknown"

        def is_zero_marginal(provider_raw: str, model_raw: str, cost: float) -> bool:
            p = (provider_raw or "").lower()
            m = (model_raw or "").lower()
            lbl = label_provider(provider_raw).lower()
            if cost <= 0.0:
                return True
            if any(k in lbl for k in ("nanogpt", "llamacpp", "magnitude")) or "ollama" in p:
                return True
            if ":free" in m or p in ("nvidia", "cloudflare-ai", "groq", "cerebras", "github", "mistral"):
                return True
            return False

        for wkey, sql_offset in [("1h", "-1 hours"), ("24h", "-24 hours"), ("7d", "-7 days")]:
            rows = con.execute(
                """
                SELECT provider, model, COALESCE(promptTokens, 0), COALESCE(completionTokens, 0),
                       COALESCE(cost, 0.0), COALESCE(status, ''), COALESCE(latencyTotalMs, 0)
                FROM usageHistory
                WHERE timestamp >= strftime('%Y-%m-%dT%H:%M:%SZ', 'now', ?)
                """,
                (sql_offset,),
            ).fetchall()
            calls = len(rows)
            p_tok = sum(r[2] for r in rows)
            c_tok = sum(r[3] for r in rows)
            usd = sum(r[4] for r in rows)
            marginal_usd = sum(0.0 if is_zero_marginal(r[0], r[1], r[4]) else r[4] for r in rows)
            ok_cnt = sum(1 for r in rows if str(r[5]).lower() in ("ok", "200", "success"))
            err_cnt = calls - ok_cnt
            zero_cnt = sum(1 for r in rows if is_zero_marginal(r[0], r[1], r[4]))
            latencies = [r[6] for r in rows if r[6] and r[6] > 0]
            avg_ms = round(sum(latencies) / len(latencies)) if latencies else 0
            ratio = round(p_tok / max(1, c_tok), 1) if p_tok else 0.0
            result["windows"][wkey] = {
                "calls": calls,
                "prompt_tokens": p_tok,
                "completion_tokens": c_tok,
                "total_tokens": p_tok + c_tok,
                "cost_usd": round(usd, 4),
                "marginal_cost_usd": round(marginal_usd, 4),
                "saved_usd": round(max(0.0, usd - marginal_usd), 4),
                "ok_calls": ok_cnt,
                "error_calls": err_cnt,
                "error_rate_pct": round((err_cnt / calls) * 100.0, 1) if calls else 0.0,
                "zero_marginal_pct": round((zero_cnt / calls) * 100.0, 1) if calls else 100.0,
                "avg_latency_ms": avg_ms,
                "prompt_completion_ratio": ratio,
            }

        for r in con.execute(
            """
            SELECT provider, count(*) as cnt,
                   sum(COALESCE(promptTokens, 0)), sum(COALESCE(completionTokens, 0)),
                   sum(COALESCE(cost, 0.0)),
                   avg(CASE WHEN latencyTotalMs > 0 THEN latencyTotalMs END),
                   sum(CASE WHEN lower(COALESCE(status,'')) IN ('ok','200','success') THEN 1 ELSE 0 END)
            FROM usageHistory
            WHERE timestamp >= datetime('now', '-24 hours')
            GROUP BY provider ORDER BY cnt DESC LIMIT 20
            """
        ).fetchall():
            cnt, ok_c, pt, ct = r[1] or 0, r[6] or 0, r[2] or 0, r[3] or 0
            result["providers_24h"].append({
                "provider_id": r[0],
                "provider": label_provider(r[0]),
                "calls": cnt,
                "prompt_tokens": pt,
                "completion_tokens": ct,
                "total_tokens": pt + ct,
                "cost_usd": round(r[4] or 0.0, 4),
                "avg_latency_ms": round(r[5] or 0),
                "ok_rate_pct": round((ok_c / cnt) * 100.0, 1) if cnt else 0.0,
                "ratio": round(pt / max(1, ct), 1) if pt else 0.0,
            })

        for r in con.execute(
            """
            SELECT provider, model, count(*) as cnt,
                   sum(COALESCE(promptTokens, 0)), sum(COALESCE(completionTokens, 0)),
                   sum(COALESCE(cost, 0.0)),
                   avg(CASE WHEN latencyTotalMs > 0 THEN latencyTotalMs END),
                   sum(CASE WHEN lower(COALESCE(status,'')) IN ('ok','200','success') THEN 1 ELSE 0 END)
            FROM usageHistory
            WHERE timestamp >= datetime('now', '-24 hours')
            GROUP BY provider, model ORDER BY cnt DESC LIMIT 25
            """
        ).fetchall():
            cnt, ok_c, pt, ct, usd = r[2] or 0, r[7] or 0, r[3] or 0, r[4] or 0, float(r[5] or 0.0)
            cost_per_1k_out = round((usd / max(1, ct)) * 1000.0, 4) if usd > 0 else 0.0
            result["models_24h"].append({
                "provider": label_provider(r[0]),
                "model": r[1] or "unknown",
                "calls": cnt,
                "prompt_tokens": pt,
                "completion_tokens": ct,
                "cost_usd": round(usd, 4),
                "cost_per_1k_out": cost_per_1k_out,
                "avg_latency_ms": round(r[6] or 0),
                "ok_rate_pct": round((ok_c / cnt) * 100.0, 1) if cnt else 0.0,
            })

        for r in con.execute(
            """
            SELECT strftime('%Y-%m-%dT%H:00Z', timestamp) as hr,
                   count(*), sum(COALESCE(promptTokens, 0) + COALESCE(completionTokens, 0)),
                   sum(COALESCE(cost, 0.0))
            FROM usageHistory
            WHERE timestamp >= datetime('now', '-24 hours')
            GROUP BY hr ORDER BY hr ASC
            """
        ).fetchall():
            result["hourly_24h"].append({
                "hour": r[0],
                "calls": r[1] or 0,
                "tokens": r[2] or 0,
                "cost_usd": round(r[3] or 0.0, 4),
            })

        for r in con.execute(
            """
            SELECT timestamp, provider, model, COALESCE(promptTokens, 0),
                   COALESCE(completionTokens, 0), COALESCE(cost, 0.0),
                   COALESCE(status, ''), COALESCE(latencyTtftMs, 0), COALESCE(latencyTotalMs, 0)
            FROM usageHistory ORDER BY id DESC LIMIT 50
            """
        ).fetchall():
            result["recent_calls"].append({
                "timestamp": r[0],
                "provider": label_provider(r[1]),
                "model": r[2] or "unknown",
                "prompt_tokens": r[3],
                "completion_tokens": r[4],
                "cost_usd": round(r[5], 5),
                "status": str(r[6]),
                "ttft_ms": r[7] or 0,
                "total_ms": r[8] or 0,
            })

        result["available"] = True
    finally:
        con.close()

    return result


def collect_systemd_units() -> list[dict[str, Any]]:
    units_out: list[dict[str, Any]] = []
    unit_names = [u[0] for u in WATCHED_UNITS]
    meta = {u[0]: (u[1], u[2], u[3], u[4]) for u in WATCHED_UNITS}
    try:
        proc = subprocess.run(
            [
                "systemctl",
                "show",
                *unit_names,
                "--property=Id,ActiveState,SubState,MemoryCurrent,NRestarts,ActiveEnterTimestamp",
                "--no-pager",
            ],
            capture_output=True,
            text=True,
            timeout=5,
        )
        blocks = proc.stdout.strip().split("\n\n") if proc.stdout.strip() else []
        for blk in blocks:
            kv = dict(line.split("=", 1) for line in blk.splitlines() if "=" in line)
            uid = kv.get("Id", "")
            if not uid:
                continue
            label, role, owner, autonomy = meta.get(uid, (uid, "service", "System", "observe"))
            mem_raw = kv.get("MemoryCurrent", "")
            mem_mb = round(int(mem_raw) / (1024 * 1024), 1) if mem_raw.isdigit() else None
            units_out.append({
                "unit": uid,
                "label": label,
                "role": role,
                "owner": owner,
                "autonomy": autonomy,
                "active": kv.get("ActiveState", "unknown"),
                "sub": kv.get("SubState", "unknown"),
                "memory_mb": mem_mb,
                "restarts": int(kv.get("NRestarts", "0")) if kv.get("NRestarts", "0").isdigit() else 0,
                "since": kv.get("ActiveEnterTimestamp", ""),
            })
    except Exception:
        pass
    return units_out


def collect_pi_status(max_session_mb: float) -> dict[str, Any]:
    out: dict[str, Any] = {"daemon": None, "sessions": [], "bloated_count": 0}
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    try:
        with opener.open("http://127.0.0.1:8089/healthz", timeout=2) as r:
            out["daemon"] = json.loads(r.read().decode("utf-8", "replace"))
    except Exception as exc:
        out["daemon"] = {"status": "unreachable", "error": str(exc)}

    if PI_SESSIONS_DIR.is_dir():
        files = sorted(
            (p for p in PI_SESSIONS_DIR.glob("*.jsonl") if p.is_file()),
            key=lambda p: p.stat().st_size,
            reverse=True,
        )
        for p in files[:30]:
            st = p.stat()
            size_mb = round(st.st_size / (1024 * 1024), 2)
            bloated = size_mb >= max_session_mb
            if bloated:
                out["bloated_count"] += 1
            out["sessions"].append({
                "name": p.name,
                "size_mb": size_mb,
                "size_bytes": st.st_size,
                "modified": datetime.datetime.fromtimestamp(st.st_mtime, tz=datetime.timezone.utc).isoformat(),
                "bloated": bloated,
            })
    return out


def collect_hermes_sessions() -> list[dict[str, Any]]:
    sessions: list[dict[str, Any]] = []
    for scope, db_path in HERMES_DBS:
        con = _open_ro_sqlite(db_path)
        if not con:
            continue
        try:
            rows = con.execute(
                """
                SELECT id, COALESCE(title, display_name, session_key, id), COALESCE(model, ''),
                       COALESCE(message_count, 0), COALESCE(tool_call_count, 0),
                       COALESCE(input_tokens, 0), COALESCE(output_tokens, 0),
                       COALESCE(cache_read_tokens, 0),
                       COALESCE(actual_cost_usd, estimated_cost_usd, 0.0),
                       COALESCE(last_activity_at, started_at, ''),
                       COALESCE(last_activity_description, '')
                FROM sessions
                ORDER BY COALESCE(last_activity_at, started_at) DESC
                LIMIT 15
                """
            ).fetchall()
            for r in rows:
                sessions.append({
                    "scope": scope,
                    "id": r[0],
                    "title": str(r[1])[:90],
                    "model": r[2],
                    "messages": r[3],
                    "tool_calls": r[4],
                    "input_tokens": r[5],
                    "output_tokens": r[6],
                    "cache_read_tokens": r[7],
                    "cost_usd": round(float(r[8] or 0.0), 4),
                    "last_activity": str(r[9]),
                    "activity_desc": str(r[10])[:120],
                })
        except Exception:
            pass
        finally:
            con.close()
    sessions.sort(key=lambda s: s["last_activity"], reverse=True)
    return sessions[:20]


def collect_tasks_and_books() -> dict[str, Any]:
    out: dict[str, Any] = {"queue": load_tasks(), "todos": {}, "features": [], "books": [], "outbox_pending": []}

    if TODO_PATH.exists():
        section = "General"
        for raw in TODO_PATH.read_text(encoding="utf-8", errors="replace").splitlines():
            line = raw.strip()
            if line.startswith("## "):
                section = line[3:].strip()
                out["todos"].setdefault(section, [])
                continue
            m = re.match(r"^- \[( |x|>|!)\] (.+)$", line)
            if m:
                code, text = m.group(1), m.group(2)
                state = {" ": "open", "x": "done", ">": "in-progress", "!": "blocked"}.get(code, "open")
                out["todos"].setdefault(section, []).append({"state": state, "text": text})

    fl = NFP_ROOT / "feature_list.json"
    if fl.exists():
        try:
            data = json.loads(fl.read_text(encoding="utf-8"))
            for feat in data.get("features", []):
                out["features"].append({
                    "id": feat.get("id", ""),
                    "name": feat.get("name", ""),
                    "state": feat.get("state", "untried"),
                    "claimedBy": feat.get("claimedBy"),
                    "blockedReason": feat.get("blockedReason"),
                })
        except Exception:
            pass

    kanban_p = BOOKS_ROOT / "harness" / "state" / "portfolio_kanban.json"
    if kanban_p.exists():
        try:
            kb = json.loads(kanban_p.read_text(encoding="utf-8"))
            for slug, info in kb.get("books", {}).items():
                book_dir = BOOKS_ROOT / slug
                dist_files = sorted(p.name for p in (book_dir / "dist").glob("*") if p.is_file()) if (book_dir / "dist").is_dir() else []
                out["books"].append({
                    "slug": slug,
                    "title": info.get("title", slug),
                    "state": info.get("state", "unknown"),
                    "chapters": len(info.get("chapters", {})),
                    "artifacts": dist_files,
                    "updated_at": info.get("last_synced_at", ""),
                })
        except Exception:
            pass

    sl_build = BOOKS_ROOT / "Streaming_Liberation" / "build"
    if sl_build.is_dir():
        sl_arts = sorted(
            p.name for p in sl_build.glob("Streaming-Liberation*")
            if p.is_file() and p.suffix in (".pdf", ".epub", ".zip")
        )
        out["books"].append({
            "slug": "Streaming_Liberation",
            "title": "Streaming Liberation Suite 2026",
            "state": "v1.2-compiled",
            "chapters": 32,
            "artifacts": sl_arts[-4:],
            "updated_at": utc_now_iso(),
        })

    outbox_dir = BOOKS_ROOT / "harness" / "state" / "outbox" / "listings"
    if outbox_dir.is_dir():
        for f in sorted(outbox_dir.glob("*.json")):
            try:
                item = json.loads(f.read_text(encoding="utf-8"))
                out["outbox_pending"].append({
                    "item_id": item.get("item_id", f.stem),
                    "book_slug": item.get("book_slug", ""),
                    "channel": item.get("channel", ""),
                    "status": item.get("status", "unknown"),
                    "created_at": item.get("created_at", ""),
                })
            except Exception:
                pass

    return out


def collect_evals() -> dict[str, Any]:
    router_eval = None
    if ER_EVAL_STATUS.exists():
        try:
            router_eval = json.loads(ER_EVAL_STATUS.read_text(encoding="utf-8"))
        except Exception:
            pass

    suite_latest = None
    latest_p = ensure_data_dir() / "eval-latest.json"
    if latest_p.exists():
        try:
            suite_latest = json.loads(latest_p.read_text(encoding="utf-8"))
        except Exception:
            pass

    history: list[dict[str, Any]] = []
    hist_p = ensure_data_dir() / "eval-history.jsonl"
    if hist_p.exists():
        try:
            for ln in reversed(hist_p.read_text(encoding="utf-8").splitlines()[-15:]):
                if ln.strip():
                    history.append(json.loads(ln))
        except Exception:
            pass

    return {
        "state": dict(_EVAL_STATE),
        "router_eval": router_eval,
        "suite_latest": suite_latest,
        "history": history,
    }


def compute_anomalies(
    router: dict[str, Any],
    pi: dict[str, Any],
    units: list[dict[str, Any]],
    evals: dict[str, Any],
    budget: dict[str, Any],
    guard: dict[str, Any],
) -> list[dict[str, str]]:
    alerts: list[dict[str, str]] = []
    w24 = router.get("windows", {}).get("24h", {})
    w1 = router.get("windows", {}).get("1h", {})

    if guard.get("pause_background_workers"):
        alerts.append({
            "severity": "critical",
            "source": "circuit-breaker",
            "title": "Runtime Budget Circuit Breaker ACTIVE — background workers paused",
            "detail": "; ".join(guard.get("reasons", [])),
        })
    elif guard.get("tripped"):
        alerts.append({
            "severity": "warn",
            "source": "budget",
            "title": f"Budget / efficiency threshold exceeded (Advisory mode)",
            "detail": "; ".join(guard.get("reasons", [])) + f" · Last 1h burn: {w1.get('total_tokens', 0):,} tokens (${w1.get('cost_usd', 0):.4f})",
        })

    bloated = [s for s in pi.get("sessions", []) if s.get("bloated")]
    if bloated:
        biggest = bloated[0]
        alerts.append({
            "severity": "warn",
            "source": "pi-sessions",
            "title": f"{len(bloated)} oversized Pi session(s) detected (largest: {biggest['size_mb']} MB)",
            "detail": f"'{biggest['name']}' exceeds your {budget.get('max_session_mb')} MB cap. Archive in Agents & Sessions to eliminate replay risk.",
        })

    down_units = [u for u in units if u.get("active") != "active"]
    if down_units:
        alerts.append({
            "severity": "critical",
            "source": "systemd",
            "title": f"{len(down_units)} fleet service(s) inactive",
            "detail": "Down: " + ", ".join(u["label"] for u in down_units[:4]),
        })

    re_data = evals.get("router_eval") or {}
    for cname, cdata in (re_data.get("combos") or {}).items():
        if not cdata.get("ok") or not cdata.get("tool_ok"):
            alerts.append({
                "severity": "warn",
                "source": "evals",
                "title": f"Combo '{cname}' degraded ({cdata.get('status')}, tool_ok={cdata.get('tool_ok')})",
                "detail": f"Routed to {cdata.get('routed') or 'none'}.",
            })

    return alerts


def run_oversight_eval_suite() -> dict[str, Any]:
    t0 = time.perf_counter()
    checks: list[dict[str, Any]] = []
    clean_env = {k: v for k, v in os.environ.items() if k.lower() not in ("http_proxy", "https_proxy", "all_proxy")}

    def record(name: str, category: str, passed: bool, score: int, detail: str, ms: int) -> None:
        checks.append({"name": name, "category": category, "passed": passed, "score": score, "detail": detail, "ms": ms})

    _EVAL_STATE["current_step"] = "Running nfp-llm-doctor.sh"
    s0 = time.perf_counter()
    doc_script = NFP_ROOT / "layers/00-cyberia/06-scripts/nfp-llm-doctor.sh"
    if doc_script.exists():
        try:
            proc = subprocess.run(["bash", str(doc_script)], capture_output=True, text=True, timeout=45, env=clean_env)
            summary = next((ln.strip() for ln in reversed(proc.stdout.splitlines()) if "Summary:" in ln), proc.stdout[-140:].strip())
            record("LLM Router & Harness Discovery", "routing", proc.returncode == 0, 100 if proc.returncode == 0 else 40, summary, round((time.perf_counter() - s0) * 1000))
        except Exception as exc:
            record("LLM Router & Harness Discovery", "routing", False, 0, str(exc), round((time.perf_counter() - s0) * 1000))

    _EVAL_STATE["current_step"] = "Probing ExtremeRouter combos & NanoGPT legs"
    s0 = time.perf_counter()
    opt_script = NFP_ROOT / "layers/70-agents/78-llm-routers/fleet-eval-optimizer.py"
    if opt_script.exists() and ER_API_KEY_FILE.exists():
        try:
            proc = subprocess.run(
                [sys.executable, str(opt_script), "--base-url", "http://127.0.0.1:20128", "--api-key-file", str(ER_API_KEY_FILE), "--db", str(ER_DB_PATH), "--status-out", str(ER_EVAL_STATUS), "--no-heal"],
                capture_output=True, text=True, timeout=90, env=clean_env,
            )
            if ER_EVAL_STATUS.exists():
                er_data = json.loads(ER_EVAL_STATUS.read_text(encoding="utf-8"))
                combos, legs = er_data.get("combos", {}), er_data.get("legs", {})
                combo_ok = sum(1 for v in combos.values() if v.get("ok") and v.get("tool_ok"))
                leg_ok = sum(1 for v in legs.values() if v.get("ok") and v.get("tool_ok"))
                passed = combo_ok == len(combos) and len(combos) > 0
                score = round(((combo_ok / max(1, len(combos))) * 0.7 + (leg_ok / max(1, len(legs))) * 0.3) * 100)
                record("Fleet Combos & NanoGPT Tool-Calling", "models", passed, score, f"Combos {combo_ok}/{len(combos)} tool-verified; Legs {leg_ok}/{len(legs)} tool-verified", round((time.perf_counter() - s0) * 1000))
            else:
                record("Fleet Combos & NanoGPT Tool-Calling", "models", False, 0, proc.stderr[:160], round((time.perf_counter() - s0) * 1000))
        except Exception as exc:
            record("Fleet Combos & NanoGPT Tool-Calling", "models", False, 0, str(exc), round((time.perf_counter() - s0) * 1000))

    _EVAL_STATE["current_step"] = "Checking Pi A2A, Jev, and Books MCP endpoints"
    s0 = time.perf_counter()
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    ep_results, ep_ok = [], 0
    for label, url in [("pi-durable :8089", "http://127.0.0.1:8089/healthz"), ("jev :20127", "http://127.0.0.1:20127/health"), ("extreme-router :20128", "http://127.0.0.1:20128/api/health")]:
        try:
            with opener.open(url, timeout=4) as r:
                if r.status == 200:
                    ep_ok += 1
                    ep_results.append(f"{label}=OK")
                else:
                    ep_results.append(f"{label}=HTTP {r.status}")
        except Exception:
            ep_results.append(f"{label}=DOWN")
    try:
        with socket.create_connection(("127.0.0.1", 8766), timeout=2):
            ep_ok += 1
            ep_results.append("books-mcp :8766=OK")
    except OSError:
        ep_results.append("books-mcp :8766=DOWN")
    record("Core Agent Endpoints", "agents", ep_ok == 4, round((ep_ok / 4) * 100), ", ".join(ep_results), round((time.perf_counter() - s0) * 1000))

    _EVAL_STATE["current_step"] = "Auditing token spend efficiency & session hygiene"
    s0 = time.perf_counter()
    budget = load_budget()
    router = collect_router_telemetry()
    pi = collect_pi_status(float(budget.get("max_session_mb", 2.0)))
    w1, w24 = router.get("windows", {}).get("1h", {}), router.get("windows", {}).get("24h", {})
    usd24, ratio1h, zero_pct = float(w24.get("cost_usd", 0.0)), float(w1.get("prompt_completion_ratio", 0.0)), float(w24.get("zero_marginal_pct", 100.0))
    eff_score, notes = 100, []
    if usd24 > float(budget["daily_usd_cap"]):
        eff_score -= 35
        notes.append(f"24h USD ${usd24:.2f} > cap")
    if ratio1h > float(budget["max_prompt_completion_ratio"]):
        eff_score -= 30
        notes.append(f"1h ratio {ratio1h:.0f}:1")
    if pi["bloated_count"] > 0:
        eff_score -= min(25, pi["bloated_count"] * 15)
        notes.append(f"{pi['bloated_count']} oversized Pi session(s)")
    if zero_pct < 70.0:
        eff_score -= 15
        notes.append(f"zero-cost {zero_pct:.0f}%")
    eff_score = max(0, eff_score)
    record("Token Economy & Session Hygiene", "efficiency", eff_score >= 75, eff_score, f"24h=${usd24:.4f}, 1h_ratio={ratio1h:.1f}:1, zero_cost={zero_pct:.1f}%, bloated={pi['bloated_count']}" + (f" ({'; '.join(notes)})" if notes else ""), round((time.perf_counter() - s0) * 1000))

    _EVAL_STATE["current_step"] = "Verifying Books publishing factory test suite"
    s0 = time.perf_counter()
    pytest_bin = BOOKS_ROOT / ".venv/bin/pytest"
    if pytest_bin.exists():
        try:
            proc = subprocess.run([str(pytest_bin), "harness/tests/", "-q"], cwd=str(BOOKS_ROOT), capture_output=True, text=True, timeout=30)
            last_ln = proc.stdout.strip().splitlines()[-1] if proc.stdout.strip() else proc.stderr[:120]
            record("Books Factory Verification Suite", "books", proc.returncode == 0, 100 if proc.returncode == 0 else 0, last_ln, round((time.perf_counter() - s0) * 1000))
        except Exception as exc:
            record("Books Factory Verification Suite", "books", False, 0, str(exc), round((time.perf_counter() - s0) * 1000))

    overall_score = round(sum(c["score"] for c in checks) / max(1, len(checks)))
    passed_cnt = sum(1 for c in checks if c["passed"])
    grade = "A" if overall_score >= 90 else ("B" if overall_score >= 80 else ("C" if overall_score >= 70 else ("D" if overall_score >= 60 else "F")))
    report = {
        "timestamp": utc_now_iso(),
        "duration_ms": round((time.perf_counter() - t0) * 1000),
        "overall_score": overall_score,
        "grade": grade,
        "passed": passed_cnt,
        "total": len(checks),
        "checks": checks,
    }
    base = ensure_data_dir()
    atomic_write_json(base / "eval-latest.json", report)
    with (base / "eval-history.jsonl").open("a", encoding="utf-8") as fh:
        fh.write(json.dumps({"timestamp": report["timestamp"], "overall_score": overall_score, "grade": grade, "passed": passed_cnt, "total": len(checks), "duration_ms": report["duration_ms"]}) + "\n")
    append_audit("eval_suite_run", "oversight", f"Grade {grade} ({overall_score}/100, {passed_cnt}/{len(checks)} passed)", {"duration_ms": report["duration_ms"]})
    return report


def trigger_eval_background() -> bool:
    with _EVAL_LOCK:
        if _EVAL_STATE["running"]:
            return False
        _EVAL_STATE["running"] = True
        _EVAL_STATE["started_at"] = utc_now_iso()
        _EVAL_STATE["last_error"] = None
        _EVAL_STATE["current_step"] = "Initializing"

    def _worker() -> None:
        try:
            run_oversight_eval_suite()
        except Exception as exc:
            _EVAL_STATE["last_error"] = str(exc)
        finally:
            with _EVAL_LOCK:
                _EVAL_STATE["running"] = False
                _EVAL_STATE["finished_at"] = utc_now_iso()
                _EVAL_STATE["current_step"] = None

    threading.Thread(target=_worker, daemon=True).start()
    return True


def archive_pi_session(filename: str) -> dict[str, Any]:
    if filename == "__ALL_BLOATED__":
        budget = load_budget()
        max_mb = float(budget.get("max_session_mb", 2.0))
        archived = []
        if PI_SESSIONS_DIR.is_dir():
            arch_dir = PI_SESSIONS_DIR / "archive"
            arch_dir.mkdir(parents=True, exist_ok=True)
            for p in PI_SESSIONS_DIR.glob("*.jsonl"):
                if p.is_file() and (p.stat().st_size / (1024 * 1024)) >= max_mb:
                    shutil.move(str(p), str(arch_dir / p.name))
                    archived.append(p.name)
        append_audit("sessions_archived", "erik", f"Archived {len(archived)} bloated Pi session(s)", {"files": archived})
        return {"ok": True, "archived": archived}

    if not filename or "/" in filename or "\\" in filename or ".." in filename or not filename.endswith(".jsonl"):
        return {"ok": False, "error": "Invalid session filename."}
    src = PI_SESSIONS_DIR / filename
    if not src.exists() or not src.is_file():
        return {"ok": False, "error": f"Session '{filename}' not found."}
    arch_dir = PI_SESSIONS_DIR / "archive"
    arch_dir.mkdir(parents=True, exist_ok=True)
    dst = arch_dir / filename
    shutil.move(str(src), str(dst))
    append_audit("session_archived", "erik", f"Archived Pi session '{filename}'", {"dst": str(dst)})
    return {"ok": True, "archived_to": str(dst)}


def dispatch_project_subtask(project_id: str, subtask_id: str) -> dict[str, Any]:
    """Queue and dispatch a project subtask to Pi Durable Worker (:8089), linking receipt writeback."""
    data_dir = ensure_data_dir()
    projects = osum.load_projects(data_dir)
    proj = next((p for p in projects if p["id"] == project_id), None)
    if not proj:
        return {"ok": False, "error": f"Project '{project_id}' not found."}
    st = next((s for s in proj.get("subtasks", []) if s["id"] == subtask_id), None)
    if not st:
        return {"ok": False, "error": f"Subtask '{subtask_id}' not found."}

    st["state"] = "in_progress"
    st["updated_at"] = utc_now_iso()
    osum.save_projects(data_dir, projects)

    now = utc_now_iso()
    task_id = f"tsk-{uuid.uuid4().hex[:8]}"
    notes_dir = proj.get("notes_dir") or proj.get("repo_path") or ""
    task = {
        "id": task_id,
        "title": f"[{proj['name']}] {st['title']}"[:160],
        "description": f"Project Goal: {proj['goal']}\nDedicated Agent Project Folder (notes/work/updates/progress.md): {notes_dir}\nSubtask: {st['title']}",
        "owner": st.get("owner", "pi"),
        "priority": st.get("priority", "P1"),
        "autonomy": "act_within_limits",
        "state": "queued",
        "blocker_question": "",
        "human_resolution": "",
        "cwd": proj.get("repo_path") or str(NFP_ROOT),
        "project_id": project_id,
        "subtask_id": subtask_id,
        "last_output": "",
        "attempts": 0,
        "created_at": now,
        "updated_at": now,
    }
    tasks = load_tasks()
    tasks.insert(0, task)
    save_tasks(tasks)
    append_audit("subtask_dispatched", "erik", f"Dispatched [{proj['name']}] {st['title']} -> Pi", {"project_id": project_id, "subtask_id": subtask_id, "task_id": task_id})
    return dispatch_task_async(task_id)


def collect_active_work(
    units: list[dict[str, Any]],
    pi: dict[str, Any],
    hermes_sessions: list[dict[str, Any]],
    guard: dict[str, Any],
    starvox: dict[str, Any],
) -> list[dict[str, Any]]:
    """Build real-time 'Who Is Working Right Now' pulse strip across core fleet agents."""
    unit_map = {u["unit"]: u["active"] == "active" for u in units}
    now_ts = time.time()
    workers: list[dict[str, Any]] = []

    # 1. Pi Durable Worker
    pi_daemon = pi.get("daemon") or {}
    pi_jobs = int(pi_daemon.get("active_jobs") or 0)
    if _DISPATCH_STATE.get("active_task_id"):
        workers.append({
            "agent": "Pi Durable",
            "role": "Worker (:8089)",
            "status": "working",
            "detail": f"Running: {_DISPATCH_STATE.get('active_task_title', 'task')}",
            "since": _DISPATCH_STATE.get("started_at"),
        })
    elif pi_jobs > 0:
        workers.append({
            "agent": "Pi Durable",
            "role": "Worker (:8089)",
            "status": "working",
            "detail": f"{pi_jobs} active job(s) in daemon",
            "since": None,
        })
    else:
        workers.append({
            "agent": "Pi Durable",
            "role": "Worker (:8089)",
            "status": "idle" if unit_map.get("pi-durable-daemon.service") else "down",
            "detail": f"Ready ({pi_daemon.get('tasks_completed', 0)} done) · Work-Steal ready" if unit_map.get("pi-durable-daemon.service") else "Daemon offline",
            "since": None,
        })

    # 2. Hermes Orchestrator + Starvox-64 Voice
    hermes_working = False
    hermes_detail = f"Bridging · Starvox: {starvox.get('name', 'Starvox-64')}"
    if hermes_sessions:
        top = hermes_sessions[0]
        raw_ts = str(top.get("last_activity") or "")
        try:
            dt = datetime.datetime.fromisoformat(raw_ts.replace("Z", "+00:00"))
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=datetime.timezone.utc)
            if (now_ts - dt.timestamp()) < 300:
                hermes_working = True
                hermes_detail = f"{top.get('activity_desc') or top.get('title')} ({starvox.get('name', 'Starvox-64')})"
        except Exception:
            pass
    workers.append({
        "agent": "Hermes",
        "role": f"Orchestrator & Voice ({starvox.get('name', 'Starvox-64')})",
        "status": "working" if hermes_working else ("idle" if unit_map.get("hermes-agent.service") else "down"),
        "detail": hermes_detail if unit_map.get("hermes-agent.service") else "Gateway offline",
        "since": hermes_sessions[0].get("last_activity") if hermes_working and hermes_sessions else None,
    })

    # 3. Hermes Ratchet
    ratchet_up = unit_map.get("hermes-ratchet.service", False)
    if guard.get("pause_background_workers"):
        r_status, r_detail = "paused", "Paused by daily budget circuit breaker"
    elif ratchet_up:
        r_status, r_detail = "idle", "Watching feature_list.json (cooldown-guarded)"
    else:
        r_status, r_detail = "down", "Service inactive"
    workers.append({
        "agent": "Ratchet",
        "role": "Auto-Loop Daemon",
        "status": r_status,
        "detail": r_detail,
        "since": None,
    })

    # 4. Jev System-1 Guardrail
    jev_up = unit_map.get("nfp-jev-classifier.service", False)
    workers.append({
        "agent": "Jev System-1",
        "role": "Tier-0 Guardrail (:20127)",
        "status": "working" if (jev_up and guard.get("enforce_budget_cap")) else ("idle" if jev_up else "down"),
        "detail": f"{'Enforcing' if guard.get('enforce_budget_cap') else 'Advisory'} · {guard.get('daily_tokens_used', 0):,}/{guard.get('daily_token_cap', 8400000):,} tok",
        "since": None,
    })

    return workers


def _enrich_projects(raw_projects: list[dict[str, Any]]) -> list[dict[str, Any]]:
    enriched = []
    for p in raw_projects:
        sts = p.get("subtasks") or []
        total = len(sts)
        done = sum(1 for s in sts if s.get("state") == "done")
        waiting = sum(1 for s in sts if s.get("state") == "waiting_human")
        active = sum(1 for s in sts if s.get("state") == "in_progress")
        history = []
        for s in sts:
            if s.get("receipt"):
                history.append({
                    "project_id": p["id"],
                    "project_name": p["name"],
                    "subtask_id": s["id"],
                    "subtask_title": s["title"],
                    "state": s.get("state", "done"),
                    **s["receipt"],
                })
        history.sort(key=lambda r: r.get("at", ""), reverse=True)
        enriched.append({
            **p,
            "total_count": total,
            "done_count": done,
            "waiting_count": waiting,
            "active_count": active,
            "progress_pct": round((done / total) * 100) if total else 0,
            "history": history,
        })
    return enriched


STANDING_TIMERS = [
    ("pi-crypto-cycle.timer", "crypto-cycle", "Agent 1: Zero-Capital Crypto & Compounding", "Every 2h (:30)", "pi"),
    ("hermes-promo-hunter.timer", "promo-hunter", "Agent 2: Promo, Intro-Offer & Bankroll Ladder", "Every 3h (:15)", "hermes"),
    ("hermes-freelance-hunter.timer", "freelance-hunter", "Agent 3: Freelance Automation Lead Hunter", "Every 4h (:45)", "hermes"),
    ("pi-web-builder.timer", "web-builder", "Agent 4: agentaflow.space & lovelain.lol Builder", "Every 4h (:05)", "pi"),
    ("hermes-affiliate-hunter.timer", "affiliate-hunter", "Hermes Affiliate Inbox Hunter", "Every 6h (02/08/14/20)", "hermes"),
    ("books-pipeline-cycle.timer", "books-pipeline", "Books Factory QA & Bundle Audit", "Every 6h (04/10/16/22)", "pi"),
    ("hermes-6h-summary.timer", "summary-6h", "Hermes Executive Summary + Voice", "00/08/12/16/20 + urgent", "hermes"),
    ("fleet-eval-optimizer.timer", "eval-opt", "ExtremeRouter & NanoGPT Optimizer", "Every 30m", "router"),
]


def collect_standing_missions() -> list[dict[str, Any]]:
    units = [t[0] for t in STANDING_TIMERS]
    meta = {t[0]: t for t in STANDING_TIMERS}
    by_unit: dict[str, dict[str, str]] = {}
    try:
        proc = subprocess.run(
            ["systemctl", "show", *units, "--property=Id,ActiveState,NextElapseUSecRealtime,LastTriggerUSec", "--no-pager"],
            capture_output=True, text=True, timeout=4,
        )
        for blk in (proc.stdout.strip().split("\n\n") if proc.stdout.strip() else []):
            kv = dict(line.split("=", 1) for line in blk.splitlines() if "=" in line)
            if kv.get("Id"):
                by_unit[kv["Id"]] = kv
    except Exception:
        pass
    out = []
    for unit, key, label, cadence, owner in STANDING_TIMERS:
        kv = by_unit.get(unit, {})
        out.append({
            "unit": unit,
            "key": key,
            "label": label,
            "cadence": cadence,
            "owner": owner,
            "active": kv.get("ActiveState", "inactive"),
            "next_run": kv.get("NextElapseUSecRealtime", ""),
            "last_run": kv.get("LastTriggerUSec", ""),
            "running": key in _MISSION_RUNNING,
            "triggerable": key in ("crypto-cycle", "promo-hunter", "freelance-hunter", "web-builder", "affiliate-hunter", "books-pipeline", "summary-6h"),
        })
    return out


def trigger_mission_async(mission_key: str) -> dict[str, Any]:
    if mission_key in _MISSION_RUNNING:
        return {"ok": False, "error": f"Mission '{mission_key}' is already running."}
    if mission_key not in ("crypto-cycle", "promo-hunter", "freelance-hunter", "web-builder", "affiliate-hunter", "books-pipeline", "summary-6h"):
        return {"ok": False, "error": f"Mission '{mission_key}' is not triggerable via API."}
    _MISSION_RUNNING.add(mission_key)
    append_audit("mission_triggered", "erik", f"Triggered standing mission '{mission_key}'", {"mission": mission_key})

    def _run() -> None:
        try:
            if mission_key == "summary-6h":
                res = osum.generate_6h_summary(ensure_data_dir(), ER_DB_PATH, build_overview_payload(), speak=True)
                append_audit("summary_generated", "hermes", f"Saved {res.get('filename')}", {"mission": mission_key})
            else:
                res = osum.run_standing_mission(mission_key, ensure_data_dir())
                append_audit("mission_completed", "standing-mission", f"{mission_key}: ok={res.get('ok')} {str(res.get('summary') or res.get('status') or res.get('error') or '')[:120]}", {"mission": mission_key})
        finally:
            _MISSION_RUNNING.discard(mission_key)

    threading.Thread(target=_run, daemon=True).start()
    return {"ok": True, "started": mission_key}


def build_overview_payload() -> dict[str, Any]:
    data_dir = ensure_data_dir()
    budget = load_budget()
    router = collect_router_telemetry()
    units = collect_systemd_units()
    pi = collect_pi_status(float(budget.get("max_session_mb", 2.0)))
    hermes = collect_hermes_sessions()
    tasks = collect_tasks_and_books()
    evals = collect_evals()
    guard = evaluate_guardrails(router=router, budget=budget)
    alerts = compute_anomalies(router, pi, units, evals, budget, guard)
    starvox = osum.get_active_starvox_persona()
    projects = _enrich_projects(osum.load_projects(data_dir))
    decisions = osum.load_decisions(data_dir)
    summaries = osum.list_summaries(20)
    active_work = collect_active_work(units, pi, hermes, guard, starvox)
    missions = collect_standing_missions()
    return {
        "generated_at": utc_now_iso(),
        "host": os.uname().nodename,
        "budget": budget,
        "guardrails": guard,
        "scheduler": dict(_DISPATCH_STATE),
        "starvox_persona": starvox,
        "active_work": active_work,
        "standing_missions": missions,
        "alerts": alerts,
        "router": router,
        "units": units,
        "pi": pi,
        "hermes_sessions": hermes,
        "tasks": tasks,
        "projects": projects,
        "decisions": decisions,
        "summaries": summaries,
        "evals": evals,
        "audit": load_audit(50),
    }


INDEX_HTML = r"""<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <meta name="color-scheme" content="dark light">
  <title>NFP Agent Control Plane &amp; Oversight</title>
  <style>
    :root {
      --bg-light: #f4f6f9;
      --bg-dark: #0c0f14;
      --surface-light: #ffffff;
      --surface-dark: #131820;
      --surface-2-light: #ebeff5;
      --surface-2-dark: #1a212c;
      --border-light: #d2dae5;
      --border-dark: #252f3f;
      --text-light: #101828;
      --text-dark: #e6edf3;
      --muted-light: #4b5565;
      --muted-dark: #8b99ab;
      --accent-light: #0f62fe;
      --accent-dark: #58a6ff;
      --ok-light: #116b36;
      --ok-dark: #3fb950;
      --warn-light: #9a5b00;
      --warn-dark: #d29922;
      --bad-light: #b42318;
      --bad-dark: #f85149;

      --bg: var(--bg-dark);
      --surface: var(--surface-dark);
      --surface-2: var(--surface-2-dark);
      --border: var(--border-dark);
      --text: var(--text-dark);
      --muted: var(--muted-dark);
      --accent: var(--accent-dark);
      --ok: var(--ok-dark);
      --warn: var(--warn-dark);
      --bad: var(--bad-dark);

      @media (prefers-color-scheme: light) {
        --bg: var(--bg-light);
        --surface: var(--surface-light);
        --surface-2: var(--surface-2-light);
        --border: var(--border-light);
        --text: var(--text-light);
        --muted: var(--muted-light);
        --accent: var(--accent-light);
        --ok: var(--ok-light);
        --warn: var(--warn-light);
        --bad: var(--bad-light);
      }
      @supports (color: light-dark(white, black)) {
        --bg: light-dark(var(--bg-light), var(--bg-dark));
        --surface: light-dark(var(--surface-light), var(--surface-dark));
        --surface-2: light-dark(var(--surface-2-light), var(--surface-2-dark));
        --border: light-dark(var(--border-light), var(--border-dark));
        --text: light-dark(var(--text-light), var(--text-dark));
        --muted: light-dark(var(--muted-light), var(--muted-dark));
        --accent: light-dark(var(--accent-light), var(--accent-dark));
        --ok: light-dark(var(--ok-light), var(--ok-dark));
        --warn: light-dark(var(--warn-light), var(--warn-dark));
        --bad: light-dark(var(--bad-light), var(--bad-dark));
      }

      color-scheme: dark light;
      accent-color: var(--accent);
      scrollbar-color: var(--border) var(--bg);
      --mono: ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace;
      --sans: system-ui, -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
    }

    * { box-sizing: border-box; }
    body {
      margin: 0;
      font-family: var(--sans);
      background: var(--bg);
      color: var(--text);
      line-height: 1.45;
      font-size: 14px;
    }
    .mono { font-family: var(--mono); font-variant-numeric: tabular-nums; }

    /* App Shell: Left Sidebar + Main Workspace */
    .shell {
      display: grid;
      grid-template-columns: 248px minmax(0, 1fr);
      min-height: 100svh;
    }
    @media (max-width: 960px) {
      .shell { grid-template-columns: minmax(0, 1fr); }
      aside.sidebar { display: none; }
      #btn-menu { display: inline-flex !important; }
    }

    aside.sidebar {
      background: var(--surface);
      border-inline-end: 1px solid var(--border);
      padding: 16px 12px;
      display: flex;
      flex-direction: column;
      gap: 16px;
      position: sticky;
      inset-block-start: 0;
      height: 100svh;
      overflow-y: auto;
    }
    .side-brand {
      padding: 4px 8px 12px;
      border-block-end: 1px solid var(--border);
    }
    .side-brand h1 { margin: 0; font-size: 15px; font-weight: 700; letter-spacing: -0.01em; }
    .side-brand .sub { font-size: 11px; color: var(--muted); margin-block-start: 2px; }

    .nav-list {
      display: flex;
      flex-direction: column;
      gap: 4px;
    }
    .nav-btn {
      width: 100%;
      justify-content: space-between;
      text-align: start;
      background: transparent;
      border: 1px solid transparent;
      padding: 9px 10px;
      border-radius: 6px;
      color: var(--muted);
      font-weight: 550;
      position: relative;
    }
    .nav-btn:hover { background: var(--surface-2); color: var(--text); }
    .nav-btn[aria-selected="true"] {
      background: var(--surface-2);
      color: var(--text);
      border-color: var(--border);
    }
    .nav-btn[aria-selected="true"]::before {
      content: "";
      position: absolute;
      inset: 6px auto 6px 0;
      border-inline-start: 3px solid var(--accent);
    }
    .side-footer {
      margin-block-start: auto;
      padding-block-start: 12px;
      border-block-start: 1px solid var(--border);
      display: flex;
      flex-direction: column;
      gap: 8px;
      font-size: 12px;
      color: var(--muted);
    }

    /* Top Command Bar */
    .workspace { display: flex; flex-direction: column; min-width: 0; }
    header.topbar {
      display: flex;
      flex-wrap: wrap;
      align-items: center;
      justify-content: space-between;
      gap: 10px;
      padding: 12px 20px;
      background: var(--surface);
      border-block-end: 1px solid var(--border);
      position: sticky;
      inset-block-start: 0;
      z-index: 10;
    }
    .top-left { display: flex; align-items: center; gap: 10px; }
    #btn-menu { display: none; }
    .actions { display: flex; flex-wrap: wrap; align-items: center; gap: 8px; }

    button {
      font: inherit;
      font-size: 13px;
      font-weight: 550;
      padding: 6px 11px;
      border-radius: 6px;
      border: 1px solid var(--border);
      background: var(--surface-2);
      color: var(--text);
      cursor: pointer;
      display: inline-flex;
      align-items: center;
      gap: 6px;
    }
    button:hover { border-color: var(--accent); }
    button.primary { background: var(--accent); color: #0b0f14; border-color: var(--accent); font-weight: 650; }
    @media (prefers-color-scheme: light) { button.primary { color: #ffffff; } }
    button.ok { border-color: var(--ok); color: var(--ok); background: transparent; }
    button.danger { border-color: var(--bad); color: var(--bad); background: transparent; }
    button.sm { padding: 4px 8px; font-size: 12px; }
    button:disabled { opacity: 0.55; cursor: wait; }

    .toggle-lbl { display: inline-flex; align-items: center; gap: 5px; font-size: 12px; color: var(--muted); }

    main {
      padding: 18px 20px 56px;
      max-inline-size: 1520px;
      width: 100%;
      margin-inline: auto;
    }
    .panel-inner { display: flex; flex-direction: column; gap: 16px; }

    /* Alerts */
    .alerts { display: flex; flex-direction: column; gap: 8px; margin-block-end: 14px; }
    .alert {
      padding: 10px 14px;
      border-radius: 6px;
      border: 1px solid var(--border);
      border-inline-start: 4px solid var(--warn);
      background: var(--surface);
      display: flex;
      justify-content: space-between;
      align-items: baseline;
      gap: 12px;
      flex-wrap: wrap;
    }
    .alert.critical { border-inline-start-color: var(--bad); }
    .alert strong { font-size: 13px; }
    .alert span { font-size: 12px; color: var(--muted); }

    /* Cards & Grids */
    .kpi-grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(215px, 1fr)); gap: 12px; }
    .two-col { display: grid; grid-template-columns: repeat(auto-fit, minmax(380px, 1fr)); gap: 14px; }
    .card {
      background: var(--surface);
      border: 1px solid var(--border);
      border-radius: 8px;
      padding: 14px 16px;
    }
    .card h2 {
      margin: 0 0 10px;
      font-size: 12px;
      font-weight: 700;
      text-transform: uppercase;
      letter-spacing: 0.05em;
      color: var(--muted);
      display: flex;
      justify-content: space-between;
      align-items: center;
      gap: 8px;
      flex-wrap: wrap;
    }
    .kpi-label { font-size: 12px; color: var(--muted); margin-block-end: 4px; }
    .kpi-val { font-size: 23px; font-weight: 700; line-height: 1.2; }
    .kpi-sub { font-size: 12px; color: var(--muted); margin-block-start: 6px; }
    .meter { height: 6px; border-radius: 3px; background: var(--surface-2); overflow: hidden; margin-block-start: 8px; }
    .meter > div { height: 100%; background: var(--accent); transition: width 0.25s ease; }
    .meter > div.ok { background: var(--ok); }
    .meter > div.warn { background: var(--warn); }
    .meter > div.bad { background: var(--bad); }

    /* Pills */
    .pill {
      display: inline-block;
      padding: 2px 7px;
      border-radius: 999px;
      font-size: 11px;
      font-weight: 600;
      border: 1px solid var(--border);
      background: var(--surface-2);
      white-space: nowrap;
    }
    .pill.ok { color: var(--ok); border-color: color-mix(in srgb, var(--ok) 45%, transparent); }
    .pill.warn { color: var(--warn); border-color: color-mix(in srgb, var(--warn) 45%, transparent); }
    .pill.bad { color: var(--bad); border-color: color-mix(in srgb, var(--bad) 45%, transparent); }

    /* Agent Topology Flow Strip */
    .topology {
      display: grid;
      grid-template-columns: repeat(auto-fit, minmax(175px, 1fr));
      gap: 10px;
    }
    .topo-node {
      background: var(--surface-2);
      border: 1px solid var(--border);
      border-radius: 7px;
      padding: 10px 12px;
      display: flex;
      flex-direction: column;
      gap: 4px;
    }
    .topo-node .t-role { font-size: 11px; text-transform: uppercase; letter-spacing: 0.04em; color: var(--muted); }
    .topo-node .t-name { font-size: 14px; font-weight: 650; }
    .topo-node .t-meta { font-size: 12px; color: var(--muted); }

    /* HITL Escalation Cards */
    .hitl-grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(320px, 1fr)); gap: 12px; }
    .hitl-card {
      background: var(--surface-2);
      border: 1px solid var(--border);
      border-inline-start: 4px solid var(--warn);
      border-radius: 7px;
      padding: 12px 14px;
      display: flex;
      flex-direction: column;
      gap: 8px;
    }
    .hitl-card h3 { margin: 0; font-size: 14px; font-weight: 650; }
    .hitl-q { font-size: 13px; color: var(--text); margin: 0; }
    .hitl-actions { display: flex; flex-wrap: wrap; gap: 6px; margin-block-start: 4px; }

    /* 4-Column Work-Stealing Kanban */
    .kanban {
      display: grid;
      grid-template-columns: repeat(4, minmax(240px, 1fr));
      gap: 12px;
      overflow-x: auto;
      padding-block-end: 6px;
    }
    .k-col {
      background: var(--surface);
      border: 1px solid var(--border);
      border-radius: 8px;
      padding: 10px;
      display: flex;
      flex-direction: column;
      gap: 8px;
      min-height: 280px;
    }
    .k-col-head {
      display: flex;
      justify-content: space-between;
      align-items: center;
      font-size: 12px;
      font-weight: 700;
      text-transform: uppercase;
      letter-spacing: 0.04em;
      color: var(--muted);
      padding-block-end: 6px;
      border-block-end: 1px solid var(--border);
    }
    .k-card {
      background: var(--surface-2);
      border: 1px solid var(--border);
      border-radius: 6px;
      padding: 10px;
      display: flex;
      flex-direction: column;
      gap: 6px;
    }
    .k-card.waiting { border-inline-start: 3px solid var(--warn); }
    .k-card.active { border-inline-start: 3px solid var(--accent); }
    .k-card.done { border-inline-start: 3px solid var(--ok); opacity: 0.85; }
    .k-title { font-size: 13px; font-weight: 600; }
    .k-desc { font-size: 12px; color: var(--muted); }
    .k-meta { display: flex; flex-wrap: wrap; gap: 5px; align-items: center; }
    .k-btns { display: flex; flex-wrap: wrap; gap: 5px; margin-block-start: 4px; }

    /* Responsive semantic tables (modern-web-guidance) */
    .table-wrapper {
      overflow: auto;
      max-inline-size: 100%;
      max-block-size: min(460px, 68vh);
      container-type: inline-size;
      border: 1px solid var(--border);
      border-radius: 6px;
    }
    table { width: 100%; border-collapse: separate; border-spacing: 0; font-size: 13px; }
    caption { text-align: start; padding: 8px 12px; font-size: 12px; color: var(--muted); background: var(--surface-2); border-block-end: 1px solid var(--border); }
    thead { position: sticky; inset-block-start: 0; z-index: 2; background: var(--surface-2); }
    th, td { padding: 8px 10px; text-align: start; border-block-end: 1px solid var(--border); vertical-align: middle; }
    th { font-weight: 600; color: var(--muted); font-size: 12px; white-space: nowrap; }
    tbody th { position: sticky; inset-inline-start: 0; background: var(--surface); color: var(--text); font-weight: 600; z-index: 1; }
    tbody tr:hover td, tbody tr:hover th { background: var(--surface-2); }
    .num { text-align: end; font-family: var(--mono); font-variant-numeric: tabular-nums; white-space: nowrap; }

    @container (width < 580px) {
      table, thead, tbody, tr, th, td { display: block; }
      thead { display: none; }
      tr { border-block-end: 2px solid var(--border); padding: 6px 0; }
      tbody th { position: static; background: var(--surface-2); }
      td { display: flex; justify-content: space-between; gap: 10px; border-block-end: 0; padding: 4px 10px; }
      td::before { content: attr(data-label) ": "; color: var(--muted); font-weight: 500; }
    }

    .chart-box { width: 100%; min-height: 145px; display: flex; align-items: center; justify-content: center; }
    .chart-box svg { width: 100%; height: 145px; display: block; }

    /* Native Modal Dialogs (modern-web-guidance) */
    dialog:modal {
      overscroll-behavior: contain;
      background: var(--surface);
      color: var(--text);
      border: 1px solid var(--border);
      border-radius: 10px;
      padding: 20px;
      max-inline-size: min(490px, 92vw);
      width: 100%;
    }
    dialog::backdrop {
      background: rgba(0, 0, 0, 0.62);
      overflow: hidden;
      overscroll-behavior: contain;
    }
    dialog h1 { margin: 0 0 12px; font-size: 16px; }
    .field { display: flex; flex-direction: column; gap: 4px; margin-block-end: 12px; }
    .field label { font-size: 12px; color: var(--muted); font-weight: 550; }
    .field input, .field textarea, .field select {
      font: inherit;
      padding: 7px 10px;
      border-radius: 6px;
      border: 1px solid var(--border);
      background: var(--surface-2);
      color: var(--text);
    }
    .field .hint { font-size: 12px; color: var(--accent); font-family: var(--mono); }
    .check-field { display: flex; align-items: center; gap: 8px; margin-block: 10px; font-size: 13px; }
    .dialog-actions { display: flex; justify-content: flex-end; gap: 8px; margin-block-start: 16px; }
    .filter-row { display: flex; gap: 8px; flex-wrap: wrap; margin-block-end: 10px; }
    .filter-row input, .filter-row select {
      font: inherit; font-size: 13px; padding: 6px 10px; border-radius: 6px;
      border: 1px solid var(--border); background: var(--surface-2); color: var(--text);
    }

    /* Mobile Navigation Drawer (<dialog>) */
    dialog.drawer-dlg {
      max-inline-size: min(290px, 84vw);
      height: 100svh;
      margin: 0;
      border-radius: 0;
      padding: 16px 12px;
    }

    /* Persistent Toast Region (modern-web-guidance) */
    #toast-region {
      position: fixed;
      inset: auto 16px 16px auto;
      z-index: 40;
      display: flex;
      flex-direction: column;
      gap: 8px;
      max-inline-size: min(360px, 90vw);
    }
    .toast {
      background: var(--surface);
      border: 1px solid var(--accent);
      border-radius: 8px;
      padding: 10px 12px;
      display: flex;
      align-items: center;
      justify-content: space-between;
      gap: 10px;
      font-size: 13px;
    }

    /* Live "Who Is Working Right Now" Activity Pulse Strip */
    .live-pulse {
      display: flex;
      flex-wrap: wrap;
      align-items: center;
      gap: 8px;
      padding: 8px 20px;
      background: var(--surface-2);
      border-block-end: 1px solid var(--border);
      font-size: 12px;
    }
    .pulse-chip {
      display: inline-flex;
      align-items: center;
      gap: 7px;
      padding: 4px 10px;
      border-radius: 999px;
      border: 1px solid var(--border);
      background: var(--surface);
      max-inline-size: 100%;
    }
    .pulse-chip.working { border-color: var(--accent); }
    .pulse-chip.down { border-color: var(--bad); }
    .pulse-dot {
      width: 8px;
      height: 8px;
      border-radius: 50%;
      flex-shrink: 0;
      background: var(--muted);
    }
    .pulse-dot.working { background: var(--ok); animation: pulse-anim 1.6s ease-in-out infinite; }
    .pulse-dot.idle { background: var(--accent); opacity: 0.7; }
    .pulse-dot.paused { background: var(--warn); }
    .pulse-dot.down { background: var(--bad); }
    @keyframes pulse-anim {
      0%, 100% { transform: scale(1); opacity: 1; }
      50% { transform: scale(1.35); opacity: 0.55; }
    }
    @media (prefers-reduced-motion: reduce) {
      .pulse-dot.working { animation: none; }
    }
    .pulse-text { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; max-inline-size: 320px; color: var(--muted); }

    /* Unified Quick Box: Grill-Me Interviews & Stacked Blockers */
    .inbox-split { display: grid; grid-template-columns: repeat(auto-fit, minmax(360px, 1fr)); gap: 14px; }
    .dec-card {
      background: var(--surface-2);
      border: 1px solid var(--border);
      border-inline-start: 4px solid var(--accent);
      border-radius: 7px;
      padding: 12px 14px;
      display: flex;
      flex-direction: column;
      gap: 8px;
    }
    .dec-card h3 { margin: 0; font-size: 14px; font-weight: 650; }
    .dec-opts { display: flex; flex-direction: column; gap: 6px; margin-block: 4px; }
    .dec-opt {
      display: flex;
      align-items: flex-start;
      gap: 8px;
      padding: 6px 8px;
      border-radius: 6px;
      border: 1px solid var(--border);
      background: var(--surface);
      font-size: 13px;
      cursor: pointer;
    }
    .dec-opt:hover { border-color: var(--accent); }
    .dec-note {
      width: 100%;
      font: inherit;
      font-size: 12px;
      padding: 6px 8px;
      border-radius: 6px;
      border: 1px solid var(--border);
      background: var(--surface);
      color: var(--text);
    }

    /* Projects & Receipts View */
    .proj-tabs { display: flex; flex-wrap: wrap; gap: 8px; align-items: center; }
    .proj-pill {
      padding: 6px 12px;
      border-radius: 999px;
      border: 1px solid var(--border);
      background: var(--surface);
      font-size: 13px;
      font-weight: 550;
    }
    .proj-pill[aria-pressed="true"] {
      background: var(--accent);
      color: #0b0f14;
      border-color: var(--accent);
      font-weight: 650;
    }
    @media (prefers-color-scheme: light) { .proj-pill[aria-pressed="true"] { color: #ffffff; } }
    .proj-banner {
      display: flex;
      flex-direction: column;
      gap: 8px;
      padding: 14px 16px;
      border-radius: 8px;
      border: 1px solid var(--border);
      background: var(--surface-2);
    }
    .proj-goal { font-size: 14px; color: var(--text); margin: 0; }
    .seg-toggle { display: inline-flex; border: 1px solid var(--border); border-radius: 6px; overflow: hidden; }
    .seg-toggle button { border: 0; border-radius: 0; padding: 5px 12px; background: var(--surface); }
    .seg-toggle button[aria-pressed="true"] { background: var(--accent); color: #0b0f14; font-weight: 650; }
    @media (prefers-color-scheme: light) { .seg-toggle button[aria-pressed="true"] { color: #ffffff; } }
    .checklist { display: flex; flex-direction: column; gap: 8px; }
    .check-row {
      background: var(--surface-2);
      border: 1px solid var(--border);
      border-radius: 7px;
      padding: 10px 12px;
      display: flex;
      flex-direction: column;
      gap: 6px;
    }
    .check-row.done { border-inline-start: 3px solid var(--ok); }
    .check-row.waiting { border-inline-start: 3px solid var(--warn); }
    .check-row.active { border-inline-start: 3px solid var(--accent); }
    .check-top { display: flex; justify-content: space-between; align-items: center; gap: 10px; flex-wrap: wrap; }
    .receipt-box {
      margin-block-start: 4px;
      padding: 8px 10px;
      border-radius: 6px;
      border: 1px solid var(--border);
      background: var(--surface);
      font-size: 12px;
    }
    .receipt-box summary { cursor: pointer; font-weight: 600; color: var(--ok); }
    .receipt-meta { margin-block-start: 6px; display: flex; flex-direction: column; gap: 4px; color: var(--muted); }
    .history-list { display: flex; flex-direction: column; gap: 8px; }
    .history-item {
      padding: 10px 12px;
      border-radius: 7px;
      border: 1px solid var(--border);
      border-inline-start: 3px solid var(--ok);
      background: var(--surface-2);
      display: flex;
      flex-direction: column;
      gap: 4px;
      font-size: 13px;
    }

    /* 6h Hermes Summaries Split Viewer */
    .summary-grid { display: grid; grid-template-columns: minmax(250px, 320px) minmax(0, 1fr); gap: 14px; }
    @media (max-width: 820px) { .summary-grid { grid-template-columns: minmax(0, 1fr); } }
    .summary-list { display: flex; flex-direction: column; gap: 6px; max-block-size: 620px; overflow-y: auto; }
    .summary-item {
      text-align: start;
      width: 100%;
      flex-direction: column;
      align-items: flex-start;
      padding: 9px 11px;
      background: var(--surface-2);
    }
    .summary-item[aria-selected="true"] { border-color: var(--accent); background: var(--surface); }
    .md-view {
      background: var(--surface-2);
      border: 1px solid var(--border);
      border-radius: 7px;
      padding: 14px 16px;
      max-block-size: 620px;
      overflow-y: auto;
      font-size: 13px;
      line-height: 1.55;
      white-space: pre-wrap;
      font-family: var(--mono);
    }
  </style>
</head>
<body>
  <div class="shell">
    <!-- Left Control Plane Navigation Sidebar -->
    <aside class="sidebar" aria-label="Primary control plane navigation">
      <div class="side-brand">
        <h1>NFP Control Plane</h1>
        <div class="sub mono" id="side-host">luffy &middot; initializing...</div>
      </div>
      <nav class="nav-list" role="tablist" aria-label="Oversight views" aria-orientation="vertical">
        <button type="button" role="tab" class="nav-btn" id="tab-command" aria-selected="true">
          <span>1. Command Center</span><span class="pill warn" id="badge-hitl">0</span>
        </button>
        <button type="button" role="tab" class="nav-btn" id="tab-projects" aria-selected="false">
          <span>2. Projects &amp; Receipts</span><span class="pill ok" id="badge-projects">0/0</span>
        </button>
        <button type="button" role="tab" class="nav-btn" id="tab-kanban" aria-selected="false">
          <span>3. Work-Steal Board</span><span class="pill" id="badge-queue">0</span>
        </button>
        <button type="button" role="tab" class="nav-btn" id="tab-economy" aria-selected="false">
          <span>4. Token Economy</span><span class="pill" id="badge-usd">$0</span>
        </button>
        <button type="button" role="tab" class="nav-btn" id="tab-fleet" aria-selected="false">
          <span>5. Agents &amp; Hermes</span><span class="pill ok" id="badge-units">0/0</span>
        </button>
        <button type="button" role="tab" class="nav-btn" id="tab-summaries" aria-selected="false">
          <span>6. 6h Hermes Reviews</span><span class="pill" id="badge-summaries">0</span>
        </button>
        <button type="button" role="tab" class="nav-btn" id="tab-evals" aria-selected="false">
          <span>7. Evals, Books &amp; Audit</span><span class="pill ok" id="badge-eval">—</span>
        </button>
      </nav>
      <div class="side-footer">
        <div><strong>Scheduler:</strong> <span class="mono" id="side-sched">ready</span></div>
        <div><strong>Guardrail:</strong> <span class="mono" id="side-guard">advisory</span></div>
        <div><strong>Starvox-64:</strong> <span class="mono" id="side-voice">detecting...</span></div>
        <button type="button" class="sm" id="btn-test-hermes">Ping Hermes + Starvox-64</button>
      </div>
    </aside>

    <!-- Main Workspace -->
    <div class="workspace">
      <header class="topbar">
        <div class="top-left">
          <button type="button" id="btn-menu" aria-label="Open navigation">Menu</button>
          <span class="mono" style="font-size:12px;color:var(--muted)" id="meta-updated">Connecting...</span>
        </div>
        <div class="actions">
          <label class="toggle-lbl"><input type="checkbox" id="auto-refresh" checked> Auto 15s</label>
          <button type="button" id="btn-gen-summary-top">6h Summary + Voice</button>
          <button type="button" id="btn-new-task">+ New Task</button>
          <button type="button" id="btn-budget" command="show-modal" commandfor="budget-dialog">Budget &amp; Caps</button>
          <button type="button" class="primary" id="btn-eval">Run Eval Suite</button>
          <button type="button" id="btn-refresh">Refresh</button>
        </div>
      </header>

      <!-- Always-Visible Live "Who Is Working Right Now" Activity Pulse -->
      <section class="live-pulse" id="live-pulse" aria-label="Live agent activity"></section>

      <main>
        <section class="alerts" id="alerts-container" aria-live="polite"></section>

        <!-- VIEW 1: Command Center -->
        <div role="tabpanel" id="panel-command" aria-labelledby="tab-command">
          <div class="panel-inner">
            <div class="kpi-grid" id="kpi-grid"></div>

            <!-- Unified Quick Box: Grill-Me Preference Interviews, Approvals & Stacked Human Blockers -->
            <div class="card">
              <h2>
                <span>Quick Action Box — Agent Queries, Grill-Me Interviews &amp; Stacked Blockers</span>
                <div style="display:flex;gap:8px;align-items:center;flex-wrap:wrap">
                  <span class="mono" id="hitl-meta" style="font-size:12px;color:var(--muted)"></span>
                  <button type="button" class="sm" id="btn-new-decision">+ Grill-Me Question</button>
                  <button type="button" class="sm" id="btn-jump-summaries">View 6h Reviews</button>
                </div>
              </h2>
              <div class="inbox-split">
                <div>
                  <div style="font-size:12px;font-weight:700;text-transform:uppercase;color:var(--muted);margin-block-end:8px">
                    Quick Preference Interviews &amp; Approvals (Grill-Me)
                  </div>
                  <div id="decisions-box" style="display:flex;flex-direction:column;gap:10px"></div>
                </div>
                <div>
                  <div style="font-size:12px;font-weight:700;text-transform:uppercase;color:var(--muted);margin-block-end:8px">
                    Stacked Human-Decision / Hands Blockers (Hermes Escalates &amp; Clears)
                  </div>
                  <div class="hitl-grid" id="hitl-queue" style="grid-template-columns:1fr"></div>
                </div>
              </div>
            </div>

            <div class="card">
              <h2>
                <span>Recurring Standing Missions (Auto-Refilling 24/7 Loops)</span>
                <span class="mono" id="missions-meta">Feeds Projects &amp; Receipts automatically under daily budget caps</span>
              </h2>
              <div class="topology" id="missions-strip"></div>
            </div>

            <div class="card">
              <h2>
                <span>Non-Blocking Multi-Agent Control Plane Topology</span>
                <span class="mono" id="topo-meta">Yield-on-Block &rarr; Hermes Escalate &rarr; Work-Steal Next</span>
              </h2>
              <div class="topology" id="topology-strip"></div>
            </div>

            <div class="card">
              <h2>
                <span>24-Hour Token Burn &amp; Call Velocity</span>
                <span class="mono" id="chart-meta"></span>
              </h2>
              <div class="chart-box" id="burn-chart"></div>
            </div>
          </div>
        </div>

        <!-- VIEW 2: Projects, Goals, Checklist/Kanban & Work Receipts History -->
        <div role="tabpanel" id="panel-projects" aria-labelledby="tab-projects" hidden="until-found">
          <div class="panel-inner">
            <div class="card">
              <h2>
                <span>Active Projects &amp; Subtask Roadmaps</span>
                <div style="display:flex;gap:8px;align-items:center;flex-wrap:wrap">
                  <div class="seg-toggle" role="group" aria-label="Project display mode">
                    <button type="button" id="btn-mode-checklist" aria-pressed="true">Checklist</button>
                    <button type="button" id="btn-mode-kanban" aria-pressed="false">Kanban</button>
                  </div>
                  <button type="button" class="sm" id="btn-add-subtask">+ Subtask</button>
                  <button type="button" class="sm primary" id="btn-new-project">+ New Project</button>
                </div>
              </h2>
              <div class="proj-tabs" id="proj-tabs"></div>
              <div id="proj-banner-box" style="margin-block:12px"></div>
              <div id="proj-work-area"></div>
            </div>

            <div class="card">
              <h2>
                <span>Completed Work History &amp; Receipts Timeline</span>
                <span class="mono" id="history-meta" style="font-size:12px;color:var(--muted)"></span>
              </h2>
              <div class="history-list" id="proj-history"></div>
            </div>
          </div>
        </div>

        <!-- VIEW 2: Work-Stealing Kanban Board -->
        <div role="tabpanel" id="panel-kanban" aria-labelledby="tab-kanban" hidden="until-found">
          <div class="panel-inner">
            <div class="card">
              <h2>
                <span>Autonomous Work-Stealing Task Queue</span>
                <div style="display:flex;gap:8px;align-items:center">
                  <span class="mono" id="sched-banner" style="font-size:12px;color:var(--muted)"></span>
                  <button type="button" class="sm primary" id="btn-new-task-2">+ Add Task</button>
                </div>
              </h2>
              <div class="kanban" id="kanban-board"></div>
            </div>
            <div class="card">
              <h2><span>EverOS Shared Blackboard (~/Notes/EverOS/todo.md)</span></h2>
              <div id="todos-box"></div>
            </div>
          </div>
        </div>

        <!-- VIEW 3: Token Economy & Live Feed -->
        <div role="tabpanel" id="panel-economy" aria-labelledby="tab-economy" hidden="until-found">
          <div class="panel-inner">
            <div class="two-col">
              <div class="card">
                <h2><span>Spend &amp; Efficiency by Provider (24h)</span></h2>
                <div tabindex="0" role="region" aria-labelledby="cap-prov" class="table-wrapper">
                  <table>
                    <caption id="cap-prov">ExtremeRouter 24h provider usage</caption>
                    <thead>
                      <tr><th>Provider</th><th class="num">Calls</th><th class="num">Prompt</th><th class="num">Output</th><th class="num">P:C Ratio</th><th class="num">OK %</th><th class="num">Est. USD</th></tr>
                    </thead>
                    <tbody id="tbl-providers"></tbody>
                  </table>
                </div>
              </div>
              <div class="card">
                <h2><span>Model Efficiency Ranking (24h)</span></h2>
                <div tabindex="0" role="region" aria-labelledby="cap-models" class="table-wrapper">
                  <table>
                    <caption id="cap-models">Latency, success rate, and cost per 1k output tokens</caption>
                    <thead>
                      <tr><th>Model</th><th>Provider</th><th class="num">Calls</th><th class="num">Avg ms</th><th class="num">$/1k Out</th><th class="num">OK %</th></tr>
                    </thead>
                    <tbody id="tbl-models"></tbody>
                  </table>
                </div>
              </div>
            </div>
            <div class="card">
              <h2><span>Live Router Call Ledger (Last 50)</span></h2>
              <div class="filter-row">
                <input type="search" id="feed-search" placeholder="Filter model or provider..." aria-label="Filter calls">
                <select id="feed-status" aria-label="Filter status">
                  <option value="all">All statuses</option>
                  <option value="ok">OK only</option>
                  <option value="err">Errors only</option>
                </select>
              </div>
              <div tabindex="0" role="region" aria-labelledby="cap-feed" class="table-wrapper">
                <table>
                  <caption id="cap-feed">ExtremeRouter SQLite usageHistory</caption>
                  <thead>
                    <tr><th>UTC</th><th>Provider</th><th>Model</th><th class="num">Prompt</th><th class="num">Output</th><th class="num">TTFT / Total</th><th>Status</th><th class="num">USD</th></tr>
                  </thead>
                  <tbody id="tbl-feed"></tbody>
                </table>
              </div>
            </div>
          </div>
        </div>

        <!-- VIEW 4: Agents, Hermes Bridge & Sessions -->
        <div role="tabpanel" id="panel-fleet" aria-labelledby="tab-fleet" hidden="until-found">
          <div class="panel-inner">
            <div class="card">
              <h2><span>Unified Agent &amp; Service Inventory</span><span class="mono" id="units-summary"></span></h2>
              <div tabindex="0" role="region" aria-labelledby="cap-units" class="table-wrapper">
                <table>
                  <caption id="cap-units">Ownership, autonomy tier, live state, and memory footprint</caption>
                  <thead>
                    <tr><th>Service</th><th>Role</th><th>Owner</th><th>Autonomy</th><th>State</th><th class="num">RAM (MB)</th><th class="num">Restarts</th></tr>
                  </thead>
                  <tbody id="tbl-units"></tbody>
                </table>
              </div>
            </div>
            <div class="two-col">
              <div class="card">
                <h2>
                  <span>Pi Durable Sessions (Bloat Watchdog)</span>
                  <div style="display:flex;gap:6px;align-items:center">
                    <span class="mono" id="pi-summary"></span>
                    <button type="button" class="sm danger" id="btn-archive-all">Archive All Bloated</button>
                  </div>
                </h2>
                <div tabindex="0" role="region" aria-labelledby="cap-pi" class="table-wrapper">
                  <table>
                    <caption id="cap-pi">/persist/var/lib/pi-agent/sessions</caption>
                    <thead>
                      <tr><th>Session File</th><th class="num">Size (MB)</th><th>Status</th><th>Action</th></tr>
                    </thead>
                    <tbody id="tbl-pi"></tbody>
                  </table>
                </div>
              </div>
              <div class="card">
                <h2><span>Hermes Omnichannel Sessions &amp; Spend</span></h2>
                <div tabindex="0" role="region" aria-labelledby="cap-hermes" class="table-wrapper">
                  <table>
                    <caption id="cap-hermes">Hermes state.db sessions</caption>
                    <thead>
                      <tr><th>Session</th><th>Model</th><th class="num">Msgs/Tools</th><th class="num">In/Out Tok</th><th class="num">USD</th></tr>
                    </thead>
                    <tbody id="tbl-hermes"></tbody>
                  </table>
                </div>
              </div>
            </div>
          </div>
        </div>

        <!-- VIEW 6: 6-Hour Quarterly Hermes Summaries -->
        <div role="tabpanel" id="panel-summaries" aria-labelledby="tab-summaries" hidden="until-found">
          <div class="panel-inner">
            <div class="card">
              <h2>
                <span>Routine 6-Hour Hermes Executive Reviews (00:00 · 06:00 · 12:00 · 18:00)</span>
                <div style="display:flex;gap:8px;align-items:center;flex-wrap:wrap">
                  <span class="mono" style="font-size:12px;color:var(--muted)">Saved in ~/Notes/EverOS/summaries/</span>
                  <button type="button" class="sm" id="btn-gen-summary-quiet">Generate (Silent)</button>
                  <button type="button" class="sm primary" id="btn-gen-summary-voice">Generate Now + Starvox-64</button>
                </div>
              </h2>
              <div class="summary-grid">
                <div class="summary-list" id="summaries-list"></div>
                <div>
                  <div style="display:flex;justify-content:space-between;align-items:center;margin-block-end:8px;gap:8px;flex-wrap:wrap">
                    <strong class="mono" id="summary-active-title" style="font-size:12px;color:var(--muted)">Select a summary or click Generate Now</strong>
                    <span class="mono" id="summary-active-path" style="font-size:11px;color:var(--muted)"></span>
                  </div>
                  <div class="md-view" id="summary-viewer">No 6-hour Hermes summary saved yet. Click "Generate Now + Starvox-64" to create your first quarterly review in ~/Notes/EverOS/summaries/.</div>
                </div>
              </div>
            </div>
          </div>
        </div>

        <!-- VIEW 7: Evals, Routing, Books & Tamper-Evident Audit Trail -->
        <div role="tabpanel" id="panel-evals" aria-labelledby="tab-evals" hidden="until-found">
          <div class="panel-inner">
            <div class="two-col">
              <div class="card">
                <h2><span>Oversight Eval Suite Scorecard</span><span class="mono" id="eval-grade"></span></h2>
                <div tabindex="0" role="region" aria-labelledby="cap-suite" class="table-wrapper">
                  <table>
                    <caption id="cap-suite">5-track live fleet verification</caption>
                    <thead>
                      <tr><th>Check</th><th>Status</th><th class="num">Score</th><th class="num">ms</th><th>Evidence</th></tr>
                    </thead>
                    <tbody id="tbl-suite"></tbody>
                  </table>
                </div>
              </div>
              <div class="card">
                <h2><span>ExtremeRouter Fleet Combos</span><span class="mono" id="combo-ts"></span></h2>
                <div tabindex="0" role="region" aria-labelledby="cap-combos" class="table-wrapper">
                  <table>
                    <caption id="cap-combos">Live tool-calling &amp; latency verification</caption>
                    <thead>
                      <tr><th>Combo</th><th>Routed Model</th><th>Status</th><th>Tools</th><th class="num">Latency</th></tr>
                    </thead>
                    <tbody id="tbl-combos"></tbody>
                  </table>
                </div>
              </div>
            </div>
            <div class="card">
              <h2><span>Individual Model Legs (NanoGPT Subscription &amp; Free Cascade)</span></h2>
              <div tabindex="0" role="region" aria-labelledby="cap-legs" class="table-wrapper">
                <table>
                  <caption id="cap-legs">Per-leg tool-calling probe results</caption>
                  <thead>
                    <tr><th>Leg</th><th>Status</th><th>Tools</th><th class="num">Latency (ms)</th><th>Resolved Route</th></tr>
                  </thead>
                  <tbody id="tbl-legs"></tbody>
                </table>
              </div>
            </div>
            <div class="two-col">
              <div class="card">
                <h2><span>Books Publishing Factory Deliverables</span></h2>
                <div tabindex="0" role="region" aria-labelledby="cap-books" class="table-wrapper">
                  <table>
                    <caption id="cap-books">Compiled books &amp; release status</caption>
                    <thead>
                      <tr><th>Book</th><th>State</th><th class="num">Ch</th><th>Artifacts</th></tr>
                    </thead>
                    <tbody id="tbl-books"></tbody>
                  </table>
                </div>
              </div>
              <div class="card">
                <h2><span>NFP Feature Queue (feature_list.json)</span></h2>
                <div tabindex="0" role="region" aria-labelledby="cap-feats" class="table-wrapper">
                  <table>
                    <caption id="cap-feats">Recent NFP features</caption>
                    <thead>
                      <tr><th>Feature</th><th>Owner</th><th>State</th></tr>
                    </thead>
                    <tbody id="tbl-features"></tbody>
                  </table>
                </div>
              </div>
            </div>
            <div class="card">
              <h2><span>Append-Only Control Plane Audit Trail</span></h2>
              <div tabindex="0" role="region" aria-labelledby="cap-audit" class="table-wrapper">
                <table>
                  <caption id="cap-audit">Every dispatch, escalation, human unblock, decision, receipt, summary, and eval run</caption>
                  <thead>
                    <tr><th>Timestamp (UTC)</th><th>Event</th><th>Actor</th><th>Summary</th></tr>
                  </thead>
                  <tbody id="tbl-audit"></tbody>
                </table>
              </div>
            </div>
          </div>
        </div>
      </main>
    </div>
  </div>

  <!-- Mobile Navigation Drawer -->
  <dialog class="drawer-dlg" id="mobile-drawer" closedby="any" aria-label="Mobile navigation">
    <div style="display:flex;justify-content:space-between;align-items:center;margin-block-end:12px">
      <strong>NFP Control Plane</strong>
      <button type="button" class="sm" id="btn-drawer-close" autofocus>Close</button>
    </div>
    <div class="nav-list" id="mobile-nav-clone"></div>
  </dialog>

  <!-- Native Budget & Runtime Circuit Breaker Dialog -->
  <dialog id="budget-dialog" closedby="any" aria-labelledby="budget-title">
    <h1 id="budget-title">Token Budget &amp; Runtime Circuit Breakers</h1>
    <form method="dialog" id="budget-form">
      <div class="field">
        <label for="in-tok">Daily Token Volume Cap (millions — decimals supported, e.g. 8.4)</label>
        <input id="in-tok" type="number" step="0.1" min="0.1" required autofocus>
        <span class="hint" id="tok-preview">= 8,400,000 tokens / 24h</span>
      </div>
      <div class="field">
        <label for="in-usd">Daily Soft Spend Cap (USD)</label>
        <input id="in-usd" type="number" step="0.1" min="0.05" required>
      </div>
      <div class="field">
        <label for="in-mb">Pi Session Bloat Threshold (MB)</label>
        <input id="in-mb" type="number" step="0.5" min="0.5" required>
      </div>
      <div class="field">
        <label for="in-ratio">Max Prompt:Completion Ratio Warning</label>
        <input id="in-ratio" type="number" step="25" min="20" required>
      </div>
      <label class="check-field">
        <input type="checkbox" id="in-enforce">
        <span><strong>Enforce Hard Circuit Breaker:</strong> Auto-pause background workers when daily cap is exceeded</span>
      </label>
      <label class="check-field">
        <input type="checkbox" id="in-autodispatch">
        <span><strong>Enable Work-Stealing Scheduler:</strong> Automatically dispatch P0/P1 queued tasks when Pi is idle</span>
      </label>
      <div class="dialog-actions">
        <button type="submit" value="cancel">Cancel</button>
        <button type="submit" value="save" class="primary">Save Guardrails</button>
      </div>
    </form>
  </dialog>

  <!-- Native New Task Dialog -->
  <dialog id="task-dialog" closedby="any" aria-labelledby="task-title">
    <h1 id="task-title">Queue New Agent Task</h1>
    <form method="dialog" id="task-form">
      <div class="field">
        <label for="t-title">Task Title</label>
        <input id="t-title" type="text" required autofocus placeholder="e.g. Fix aria2 media user in download-clients.nix">
      </div>
      <div class="field">
        <label for="t-desc">Instructions / Acceptance Criteria</label>
        <textarea id="t-desc" rows="3" placeholder="Exact scope, files, and verification command..."></textarea>
      </div>
      <div class="two-col" style="grid-template-columns:1fr 1fr;gap:8px">
        <div class="field">
          <label for="t-owner">Worker / Orchestrator</label>
          <select id="t-owner">
            <option value="pi">Pi Durable (:8089)</option>
            <option value="hermes">Hermes Bridge</option>
            <option value="jev">Jev Tier-0</option>
          </select>
        </div>
        <div class="field">
          <label for="t-prio">Priority</label>
          <select id="t-prio">
            <option value="P0">P0 (Urgent — auto-steal)</option>
            <option value="P1" selected>P1 (High — auto-steal)</option>
            <option value="P2">P2 (Normal)</option>
            <option value="P3">P3 (Backlog)</option>
          </select>
        </div>
      </div>
      <div class="field">
        <label for="t-cwd">Working Directory</label>
        <input id="t-cwd" type="text" value="/home/t0psh31f/Clan/NFP">
      </div>
      <div class="dialog-actions">
        <button type="submit" value="cancel">Cancel</button>
        <button type="submit" value="create" class="primary">Queue Task</button>
      </div>
    </form>
  </dialog>

  <!-- Native Unblock Human-in-the-Loop Dialog -->
  <dialog id="unblock-dialog" closedby="any" aria-labelledby="unblock-title">
    <h1 id="unblock-title">Unblock &amp; Resume Task</h1>
    <p id="unblock-question" style="font-size:13px;color:var(--muted);margin:0 0 12px;"></p>
    <form method="dialog">
      <div class="field">
        <label for="u-resolution">Your Answer / Approval / Credentials Pointer</label>
        <textarea id="u-resolution" rows="3" required autofocus placeholder="Provide guidance, decision, or approved value..."></textarea>
      </div>
      <div class="dialog-actions">
        <button type="submit" value="cancel">Cancel</button>
        <button type="submit" value="unblock" class="primary">Unblock &amp; Dispatch Now</button>
      </div>
    </form>
  </dialog>

  <!-- Native Archive Confirmation Dialog -->
  <dialog id="archive-dialog" closedby="any" aria-labelledby="archive-title">
    <h1 id="archive-title">Archive Oversized Pi Session?</h1>
    <p id="archive-msg" style="font-size:13px;color:var(--muted);margin:0 0 12px;"></p>
    <form method="dialog">
      <div class="dialog-actions">
        <button type="submit" value="cancel" autofocus>Cancel</button>
        <button type="submit" value="confirm" class="danger">Move to archive/</button>
      </div>
    </form>
  </dialog>

  <!-- Native New Project Dialog -->
  <dialog id="project-dialog" closedby="any" aria-labelledby="proj-dlg-title">
    <h1 id="proj-dlg-title">Create New Project</h1>
    <form method="dialog">
      <div class="field">
        <label for="p-name">Project Name</label>
        <input id="p-name" type="text" required autofocus placeholder="e.g. AgentaFlow x402 Launch">
      </div>
      <div class="field">
        <label for="p-goal">Overall Goal</label>
        <textarea id="p-goal" rows="3" required placeholder="What does complete success look like?"></textarea>
      </div>
      <div class="field">
        <label for="p-repo">Repository / Workspace Path</label>
        <input id="p-repo" type="text" value="/home/t0psh31f/Clan/NFP">
      </div>
      <div class="dialog-actions">
        <button type="submit" value="cancel">Cancel</button>
        <button type="submit" value="create" class="primary">Create Project</button>
      </div>
    </form>
  </dialog>

  <!-- Native Add Subtask Dialog -->
  <dialog id="subtask-dialog" closedby="any" aria-labelledby="sub-dlg-title">
    <h1 id="sub-dlg-title">Add Project Subtask</h1>
    <form method="dialog">
      <div class="field">
        <label for="s-project">Project</label>
        <select id="s-project"></select>
      </div>
      <div class="field">
        <label for="s-title">Subtask Title</label>
        <input id="s-title" type="text" required autofocus placeholder="e.g. Publish Gumroad listing for Promo Chain Guide">
      </div>
      <div class="two-col" style="grid-template-columns:1fr 1fr;gap:8px">
        <div class="field">
          <label for="s-owner">Owner</label>
          <select id="s-owner">
            <option value="pi">Pi Durable</option>
            <option value="hermes">Hermes</option>
            <option value="agy">Antigravity</option>
            <option value="erik">Erik</option>
          </select>
        </div>
        <div class="field">
          <label for="s-prio">Priority</label>
          <select id="s-prio">
            <option value="P0">P0</option>
            <option value="P1" selected>P1</option>
            <option value="P2">P2</option>
          </select>
        </div>
      </div>
      <div class="dialog-actions">
        <button type="submit" value="cancel">Cancel</button>
        <button type="submit" value="create" class="primary">Add Subtask</button>
      </div>
    </form>
  </dialog>

  <!-- Native Log Work Receipt Dialog -->
  <dialog id="receipt-dialog" closedby="any" aria-labelledby="rec-dlg-title">
    <h1 id="rec-dlg-title">Log Work Receipt</h1>
    <p id="rec-sub-label" style="font-size:13px;color:var(--muted);margin:0 0 12px;"></p>
    <form method="dialog">
      <div class="two-col" style="grid-template-columns:1fr 1fr;gap:8px">
        <div class="field">
          <label for="r-by">Completed By</label>
          <input id="r-by" type="text" value="erik" required>
        </div>
        <div class="field">
          <label for="r-state">New State</label>
          <select id="r-state">
            <option value="done" selected>Done (with receipt)</option>
            <option value="in_progress">In Progress</option>
            <option value="waiting_human">Waiting Human</option>
            <option value="queued">Queued</option>
          </select>
        </div>
      </div>
      <div class="field">
        <label for="r-summary">What Was Accomplished / Changed</label>
        <textarea id="r-summary" rows="3" required autofocus placeholder="Concise receipt of changes, verification, and outcome..."></textarea>
      </div>
      <div class="field">
        <label for="r-files">Files Changed (comma-separated, optional)</label>
        <input id="r-files" type="text" placeholder="e.g. layers/.../foo.nix, README.md">
      </div>
      <div class="field">
        <label for="r-arts">Artifacts / Outputs (comma-separated, optional)</label>
        <input id="r-arts" type="text" placeholder="e.g. dist/book.pdf, pytest 10/10">
      </div>
      <div class="dialog-actions">
        <button type="submit" value="cancel">Cancel</button>
        <button type="submit" value="save" class="primary">Save Receipt</button>
      </div>
    </form>
  </dialog>

  <!-- Native New Grill-Me Preference Interview Dialog -->
  <dialog id="decision-dialog" closedby="any" aria-labelledby="dec-dlg-title">
    <h1 id="dec-dlg-title">Queue Grill-Me Preference Interview</h1>
    <form method="dialog">
      <div class="field">
        <label for="d-title">Short Title</label>
        <input id="d-title" type="text" required autofocus placeholder="e.g. Next Book Topic Direction">
      </div>
      <div class="field">
        <label for="d-question">Question for Erik</label>
        <textarea id="d-question" rows="2" required placeholder="What decision or preference is needed to steer the project?"></textarea>
      </div>
      <div class="field">
        <label for="d-options">Multiple-Choice Options (one per line)</label>
        <textarea id="d-options" rows="4" required placeholder="Option A&#10;Option B&#10;Option C"></textarea>
      </div>
      <div class="field">
        <label for="d-agent">Asking Agent</label>
        <select id="d-agent">
          <option value="hermes">Hermes</option>
          <option value="pi">Pi</option>
          <option value="jev">Jev</option>
          <option value="antigravity">Antigravity</option>
        </select>
      </div>
      <div class="dialog-actions">
        <button type="submit" value="cancel">Cancel</button>
        <button type="submit" value="create" class="primary">Add to Quick Box</button>
      </div>
    </form>
  </dialog>

  <div id="toast-region" role="region" aria-label="Notifications" aria-live="polite"></div>

  <script>
    const $ = (s) => document.querySelector(s);
    const $$ = (s) => Array.from(document.querySelectorAll(s));
    let LATEST = null;
    let PENDING_ARCHIVE = null;
    let PENDING_UNBLOCK = null;
    let PENDING_RECEIPT = null;
    let ACTIVE_PROJECT_ID = "ALL";
    let PROJECT_MODE = "checklist";
    let ACTIVE_SUMMARY = null;

    const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;" }[c]));
    const linkify = (s) => esc(s).replace(/https?:\/\/[^\s<>"'`)]+/g, (m) => {
      const url = m.replace(/[.,;:]+$/, "");
      const trail = m.slice(url.length);
      return `<a href="${url}" target="_blank" rel="noopener noreferrer" style="color:#60a5fa;text-decoration:underline">${url}</a>${trail}`;
    });
    async function previewOversightFile(path, cardId) {
      const el = document.getElementById("fp-" + cardId);
      if (!el) return;
      if (el.style.display === "block" && el.dataset.path === path) { el.style.display = "none"; return; }
      el.style.display = "block"; el.dataset.path = path; el.textContent = "Loading " + path + "...";
      try {
        const r = await fetch("/api/file-preview?path=" + encodeURIComponent(path));
        const d = await r.json();
        el.textContent = d.ok ? (d.content || "(empty file)") : ("Error: " + (d.error || "unavailable"));
      } catch (e) { el.textContent = "Error: " + e; }
    }
    const fmtNum = (n) => {
      n = Number(n || 0);
      if (n >= 1e9) return (n / 1e9).toFixed(2) + "B";
      if (n >= 1e6) return (n / 1e6).toFixed(2) + "M";
      if (n >= 1e3) return (n / 1e3).toFixed(1) + "k";
      return String(Math.round(n));
    };

    function showToast(msg) {
      const region = $("#toast-region");
      const el = document.createElement("div");
      el.className = "toast";
      el.innerHTML = `<span>${esc(msg)}</span><button type="button" class="sm" aria-label="Close notification">&times;</button>`;
      el.querySelector("button").addEventListener("click", () => el.remove());
      region.appendChild(el);
      setTimeout(() => el.remove(), 5500);
    }

    // Tabs + Sidebar Switching
    const tabs = $$('aside.sidebar [role="tab"]');
    const panels = $$('[role="tabpanel"]');
    function selectTab(tabId) {
      tabs.forEach((t) => t.setAttribute("aria-selected", String(t.id === tabId)));
      panels.forEach((p) => {
        if (p.getAttribute("aria-labelledby") === tabId) p.removeAttribute("hidden");
        else p.setAttribute("hidden", "until-found");
      });
    }
    tabs.forEach((t) => t.addEventListener("click", () => selectTab(t.id)));
    panels.forEach((p) => p.addEventListener("beforematch", () => selectTab(p.getAttribute("aria-labelledby"))));

    // Mobile drawer
    $("#btn-menu").addEventListener("click", () => {
      const clone = $("#mobile-nav-clone");
      clone.innerHTML = "";
      tabs.forEach((t) => {
        const b = document.createElement("button");
        b.type = "button";
        b.className = "nav-btn";
        b.setAttribute("aria-selected", t.getAttribute("aria-selected"));
        b.innerHTML = t.innerHTML;
        b.addEventListener("click", () => { selectTab(t.id); $("#mobile-drawer").close(); });
        clone.appendChild(b);
      });
      $("#mobile-drawer").showModal();
    });
    $("#btn-drawer-close").addEventListener("click", () => $("#mobile-drawer").close());

    // Progressive light-dismiss fallback for <dialog closedby="any">
    if (!("closedBy" in HTMLDialogElement.prototype)) {
      const outside = (e, d) => { const r = d.getBoundingClientRect(); return e.clientX < r.left || e.clientX > r.right || e.clientY < r.top || e.clientY > r.bottom; };
      for (const d of $$('dialog[closedby="any"]')) {
        let downOut = false;
        d.addEventListener("pointerdown", (e) => { downOut = outside(e, d); });
        d.addEventListener("pointerup", (e) => { if (downOut && outside(e, d)) d.close(); });
      }
    }
    if (!("commandForElement" in HTMLButtonElement.prototype)) {
      $("#btn-budget").addEventListener("click", () => $("#budget-dialog").showModal());
    }

    // Live decimal-million token preview (8.4 => 8,400,000 tokens)
    function updateTokPreview() {
      const val = parseFloat($("#in-tok").value);
      $("#tok-preview").textContent = Number.isFinite(val) ? `= ${Math.round(val * 1e6).toLocaleString()} tokens / 24h` : "Enter a number in millions (e.g. 8.4)";
    }
    $("#in-tok").addEventListener("input", updateTokPreview);

    $("#btn-budget").addEventListener("click", () => {
      if (!LATEST) return;
      const b = LATEST.budget;
      $("#in-tok").value = +(b.daily_token_cap / 1e6).toFixed(2);
      $("#in-usd").value = b.daily_usd_cap;
      $("#in-mb").value = b.max_session_mb;
      $("#in-ratio").value = b.max_prompt_completion_ratio;
      $("#in-enforce").checked = Boolean(b.enforce_budget_cap);
      $("#in-autodispatch").checked = Boolean(b.auto_dispatch);
      updateTokPreview();
    });

    $("#budget-dialog").addEventListener("close", async () => {
      const d = $("#budget-dialog"); const v = d.returnValue; d.returnValue = "";
      if (v !== "save") return;
      const payload = {
        daily_token_cap: Math.round(parseFloat($("#in-tok").value) * 1e6),
        daily_usd_cap: parseFloat($("#in-usd").value),
        max_session_mb: parseFloat($("#in-mb").value),
        max_prompt_completion_ratio: parseFloat($("#in-ratio").value),
        enforce_budget_cap: $("#in-enforce").checked,
        auto_dispatch: $("#in-autodispatch").checked,
      };
      await fetch("/api/budget", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(payload) });
      showToast(`Guardrails saved: ${payload.daily_token_cap.toLocaleString()} tok/24h cap`);
      await loadOverview();
    });

    const openNewTask = () => { $("#t-title").value = ""; $("#t-desc").value = ""; $("#task-dialog").showModal(); };
    $("#btn-new-task").addEventListener("click", openNewTask);
    $("#btn-new-task-2").addEventListener("click", openNewTask);
    $("#task-dialog").addEventListener("close", async () => {
      const d = $("#task-dialog"); const v = d.returnValue; d.returnValue = "";
      if (v !== "create") return;
      await fetch("/api/tasks", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          title: $("#t-title").value,
          description: $("#t-desc").value,
          owner: $("#t-owner").value,
          priority: $("#t-prio").value,
          cwd: $("#t-cwd").value,
        }),
      });
      showToast("Task queued for non-blocking execution.");
      await loadOverview();
    });

    function openUnblock(id, title, q) {
      PENDING_UNBLOCK = id;
      $("#unblock-title").textContent = `Unblock: ${title}`;
      $("#unblock-question").textContent = q || "Provide resolution to resume this task.";
      $("#u-resolution").value = "";
      $("#unblock-dialog").showModal();
    }
    $("#unblock-dialog").addEventListener("close", async () => {
      const d = $("#unblock-dialog"); const v = d.returnValue; d.returnValue = "";
      const id = PENDING_UNBLOCK; PENDING_UNBLOCK = null;
      if (v !== "unblock" || !id) return;
      await fetch("/api/tasks/action", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ task_id: id, action: "unblock", resolution: $("#u-resolution").value, dispatch_now: true }),
      });
      showToast("Task unblocked and dispatched to Pi.");
      await loadOverview();
    });

    async function taskAction(id, action, extra = {}) {
      if (action === "dispatch") {
        await fetch("/api/tasks/dispatch", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ task_id: id }) });
        showToast("Dispatched to Pi Durable Worker (:8089).");
      } else {
        await fetch("/api/tasks/action", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ task_id: id, action, ...extra }) });
        showToast(`Task updated (${action}).`);
      }
      await loadOverview();
    }

    function openArchiveModal(fname, mb) {
      PENDING_ARCHIVE = fname;
      $("#archive-msg").textContent = fname === "__ALL_BLOATED__"
        ? "Move ALL Pi sessions exceeding your MB threshold into sessions/archive/?"
        : `Move '${fname}' (${mb} MB) into sessions/archive/ so Pi starts a clean compact session?`;
      $("#archive-dialog").showModal();
    }
    $("#btn-archive-all").addEventListener("click", () => openArchiveModal("__ALL_BLOATED__", 0));
    $("#archive-dialog").addEventListener("close", async () => {
      const d = $("#archive-dialog"); const v = d.returnValue; d.returnValue = "";
      const fn = PENDING_ARCHIVE; PENDING_ARCHIVE = null;
      if (v !== "confirm" || !fn) return;
      await fetch("/api/sessions/archive", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ filename: fn }) });
      showToast("Session(s) archived safely.");
      await loadOverview();
    });

    $("#btn-test-hermes").addEventListener("click", async () => {
      const r = await fetch("/api/hermes/ping", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({}) });
      const d = await r.json();
      showToast(`Hermes + Starvox-64 pinged: ${(d.channels || []).join(", ") || "logged"}`);
      await loadOverview();
    });

    $("#btn-jump-summaries").addEventListener("click", () => selectTab("tab-summaries"));

    // 6-Hour Summary Generation (+ Starvox-64)
    async function generateSummary(speak) {
      showToast(speak ? "Generating 6h Hermes summary & triggering Starvox-64..." : "Generating silent 6h Hermes summary...");
      const r = await fetch("/api/summaries/generate", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ speak }),
      });
      const d = await r.json();
      if (d.ok) {
        ACTIVE_SUMMARY = d.filename;
        showToast(`Saved ${d.filename} (voice: ${d.voice?.engine || "off"})`);
        await loadOverview();
      } else {
        showToast("Summary generation failed.");
      }
    }
    $("#btn-gen-summary-top").addEventListener("click", () => generateSummary(true));
    $("#btn-gen-summary-voice").addEventListener("click", () => generateSummary(true));
    $("#btn-gen-summary-quiet").addEventListener("click", () => generateSummary(false));

    // Projects & Receipts modals & controls
    $("#btn-mode-checklist").addEventListener("click", () => { PROJECT_MODE = "checklist"; if (LATEST) renderProjects(LATEST); });
    $("#btn-mode-kanban").addEventListener("click", () => { PROJECT_MODE = "kanban"; if (LATEST) renderProjects(LATEST); });

    $("#btn-new-project").addEventListener("click", () => {
      $("#p-name").value = ""; $("#p-goal").value = ""; $("#p-repo").value = "/home/t0psh31f/Clan/NFP";
      $("#project-dialog").showModal();
    });
    $("#project-dialog").addEventListener("close", async () => {
      const d = $("#project-dialog"); const v = d.returnValue; d.returnValue = "";
      if (v !== "create") return;
      const r = await fetch("/api/projects", {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ name: $("#p-name").value, goal: $("#p-goal").value, repo_path: $("#p-repo").value }),
      });
      const res = await r.json();
      if (res.ok) { ACTIVE_PROJECT_ID = res.project.id; showToast(`Created project '${res.project.name}'`); }
      await loadOverview();
    });

    $("#btn-add-subtask").addEventListener("click", () => {
      if (!LATEST) return;
      const sel = $("#s-project");
      sel.innerHTML = (LATEST.projects || []).map((p) => `<option value="${esc(p.id)}" ${p.id === ACTIVE_PROJECT_ID ? "selected" : ""}>${esc(p.name)}</option>`).join("");
      $("#s-title").value = "";
      $("#subtask-dialog").showModal();
    });
    $("#subtask-dialog").addEventListener("close", async () => {
      const d = $("#subtask-dialog"); const v = d.returnValue; d.returnValue = "";
      if (v !== "create") return;
      await fetch("/api/projects/subtask", {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          project_id: $("#s-project").value,
          title: $("#s-title").value,
          owner: $("#s-owner").value,
          priority: $("#s-prio").value,
        }),
      });
      showToast("Subtask added to project.");
      await loadOverview();
    });

    function openReceiptDialog(projectId, subtaskId, title, owner) {
      PENDING_RECEIPT = { projectId, subtaskId };
      $("#rec-sub-label").textContent = title;
      $("#r-by").value = owner || "erik";
      $("#r-state").value = "done";
      $("#r-summary").value = "";
      $("#r-files").value = "";
      $("#r-arts").value = "";
      $("#receipt-dialog").showModal();
    }
    $("#receipt-dialog").addEventListener("close", async () => {
      const d = $("#receipt-dialog"); const v = d.returnValue; d.returnValue = "";
      const ref = PENDING_RECEIPT; PENDING_RECEIPT = null;
      if (v !== "save" || !ref) return;
      await fetch("/api/projects/receipt", {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          project_id: ref.projectId,
          subtask_id: ref.subtaskId,
          by: $("#r-by").value,
          state: $("#r-state").value,
          summary: $("#r-summary").value,
          files_changed: $("#r-files").value,
          artifacts: $("#r-arts").value,
        }),
      });
      showToast("Work receipt saved.");
      await loadOverview();
    });

    async function triggerMission(key) {
      const r = await fetch("/api/missions/run", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ mission: key }) });
      const d = await r.json();
      showToast(d.ok ? `Triggered standing mission '${key}'.` : (d.error || "Already running."));
      await loadOverview();
    }

    async function dispatchSubtask(projectId, subtaskId) {
      const r = await fetch("/api/projects/dispatch", {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ project_id: projectId, subtask_id: subtaskId }),
      });
      const d = await r.json();
      showToast(d.ok ? "Subtask dispatched to Pi Durable (:8089)." : (d.error || "Dispatch busy."));
      await loadOverview();
    }

    // Grill-Me Preference Interviews
    $("#btn-new-decision").addEventListener("click", () => {
      $("#d-title").value = ""; $("#d-question").value = ""; $("#d-options").value = "";
      $("#decision-dialog").showModal();
    });
    $("#decision-dialog").addEventListener("close", async () => {
      const d = $("#decision-dialog"); const v = d.returnValue; d.returnValue = "";
      if (v !== "create") return;
      const opts = $("#d-options").value.split("\n").map((s) => s.trim()).filter(Boolean);
      await fetch("/api/decisions", {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          title: $("#d-title").value,
          question: $("#d-question").value,
          options: opts,
          from_agent: $("#d-agent").value,
        }),
      });
      showToast("Grill-me interview added to Quick Box.");
      await loadOverview();
    });

    async function submitDecision(decisionId) {
      const sel = document.querySelector(`input[name="dec-${CSS.escape(decisionId)}"]:checked`);
      if (!sel) { showToast("Select a preference option first."); return; }
      const noteEl = document.querySelector(`#dec-note-${CSS.escape(decisionId)}`);
      await fetch("/api/decisions/answer", {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ decision_id: decisionId, chosen: sel.value, note: noteEl ? noteEl.value : "" }),
      });
      showToast("Preference saved to ~/Notes/EverOS/decisions/.");
      await loadOverview();
    }

    function selectProject(pid) {
      ACTIVE_PROJECT_ID = pid;
      if (LATEST) renderProjects(LATEST);
    }

    function renderProjects(data) {
      const projects = data.projects || [];
      $("#btn-mode-checklist").setAttribute("aria-pressed", String(PROJECT_MODE === "checklist"));
      $("#btn-mode-kanban").setAttribute("aria-pressed", String(PROJECT_MODE === "kanban"));

      if (ACTIVE_PROJECT_ID !== "ALL" && !projects.some((p) => p.id === ACTIVE_PROJECT_ID)) {
        ACTIVE_PROJECT_ID = "ALL";
      }

      const allDone = projects.reduce((a, p) => a + (p.done_count || 0), 0);
      const allTot = projects.reduce((a, p) => a + (p.total_count || 0), 0);
      $("#proj-tabs").innerHTML = [
        `<button type="button" class="proj-pill" aria-pressed="${ACTIVE_PROJECT_ID === "ALL"}" onclick='selectProject("ALL")'>All Projects (${allDone}/${allTot})</button>`,
        ...projects.map((p) => `<button type="button" class="proj-pill" aria-pressed="${ACTIVE_PROJECT_ID === p.id}" onclick='selectProject(${JSON.stringify(p.id)})'>${esc(p.name)} (${p.done_count}/${p.total_count})</button>`),
      ].join("");

      const selected = ACTIVE_PROJECT_ID === "ALL" ? projects : projects.filter((p) => p.id === ACTIVE_PROJECT_ID);
      if (ACTIVE_PROJECT_ID === "ALL") {
        const pct = allTot ? Math.round((allDone / allTot) * 100) : 0;
        $("#proj-banner-box").innerHTML = `
          <div class="proj-banner">
            <div style="display:flex;justify-content:space-between;align-items:center;gap:8px;flex-wrap:wrap">
              <strong>Portfolio Overview — ${projects.length} Active Projects</strong>
              <span class="mono">${allDone}/${allTot} subtasks done (${pct}%)</span>
            </div>
            <p class="proj-goal">Track every overall goal, subtask progress, receipts of what was changed by who, and persistent completed history.</p>
            <div class="meter"><div class="ok" style="width:${pct}%"></div></div>
          </div>`;
      } else {
        const p = selected[0];
        $("#proj-banner-box").innerHTML = `
          <div class="proj-banner">
            <div style="display:flex;justify-content:space-between;align-items:center;gap:8px;flex-wrap:wrap">
              <strong>${esc(p.name)}</strong>
              <span class="mono">${p.done_count}/${p.total_count} done (${p.progress_pct}%) &middot; ${esc(p.repo_path)}</span>
            </div>
            <p class="proj-goal"><strong>Overall Goal:</strong> ${esc(p.goal)}</p>
            ${p.notes_dir ? `<div class="mono" style="font-size:11px;color:var(--muted)"><strong>Agent Project Folder:</strong> ${esc(p.notes_dir)} (mission.md · progress.md · notes/ · work/ · updates/)</div>` : ""}
            <div class="meter"><div class="ok" style="width:${p.progress_pct}%"></div></div>
          </div>`;
      }

      const flatSubtasks = selected.flatMap((p) => (p.subtasks || []).map((s) => ({ ...s, project_id: p.id, project_name: p.name })));

      if (PROJECT_MODE === "checklist") {
        $("#proj-work-area").innerHTML = `<div class="checklist">${flatSubtasks.map((s) => {
          const stCls = s.state === "done" ? "done" : (s.state === "waiting_human" ? "waiting" : (s.state === "in_progress" ? "active" : ""));
          const pillCls = s.state === "done" ? "ok" : (s.state === "waiting_human" ? "warn" : "");
          const rec = s.receipt;
          return `
            <div class="check-row ${stCls}">
              <div class="check-top">
                <div style="display:flex;gap:6px;align-items:center;flex-wrap:wrap">
                  <span class="pill ${pillCls}">${esc(s.state)}</span>
                  <span class="pill">${esc(s.priority)}</span>
                  <span class="pill">@${esc(s.owner)}</span>
                  ${ACTIVE_PROJECT_ID === "ALL" ? `<span class="pill">${esc(s.project_name)}</span>` : ""}
                  <strong>${esc(s.title)}</strong>
                </div>
                <div style="display:flex;gap:6px;flex-wrap:wrap">
                  ${s.state !== "done" ? `<button type="button" class="sm primary" onclick='dispatchSubtask(${JSON.stringify(s.project_id)}, ${JSON.stringify(s.id)})'>Dispatch to Pi</button>` : ""}
                  <button type="button" class="sm ok" onclick='openReceiptDialog(${JSON.stringify(s.project_id)}, ${JSON.stringify(s.id)}, ${JSON.stringify(s.title)}, ${JSON.stringify(s.owner)})'>${rec ? "Update Receipt" : "+ Receipt / Done"}</button>
                </div>
              </div>
              ${rec ? `
                <details class="receipt-box">
                  <summary>Work Receipt &middot; by @${esc(rec.by)} &middot; ${esc((rec.at || "").slice(0, 16))}Z</summary>
                  <div class="receipt-meta">
                    <div><strong style="color:var(--text)">Accomplished:</strong> ${linkify(rec.summary)}</div>
                    ${(rec.files_changed || []).length ? `<div class="mono"><strong>Files:</strong> ${linkify(rec.files_changed.join(", "))}</div>` : ""}
                    ${(rec.artifacts || []).length ? `<div class="mono"><strong>Artifacts:</strong> ${linkify(rec.artifacts.join(", "))}</div>` : ""}
                  </div>
                </details>` : ""}
            </div>`;
        }).join("") || '<div style="color:var(--muted)">No subtasks yet.</div>'}</div>`;
      } else {
        const pcols = [
          { key: "queued", label: "Queued", cls: "" },
          { key: "in_progress", label: "Active", cls: "active" },
          { key: "waiting_human", label: "Waiting Human", cls: "waiting" },
          { key: "done", label: "Done (With Receipts)", cls: "done" },
        ];
        $("#proj-work-area").innerHTML = `<div class="kanban">${pcols.map((c) => {
          const items = flatSubtasks.filter((s) => s.state === c.key);
          return `
            <div class="k-col">
              <div class="k-col-head"><span>${esc(c.label)}</span><span class="pill">${items.length}</span></div>
              ${items.map((s) => `
                <div class="k-card ${c.cls}">
                  <div class="k-meta">
                    <span class="pill">${esc(s.priority)}</span>
                    <span class="pill">@${esc(s.owner)}</span>
                    ${s.receipt ? `<span class="pill ok">receipt</span>` : ""}
                  </div>
                  <div class="k-title">${esc(s.title)}</div>
                  ${s.receipt ? `<div class="k-desc">${esc((s.receipt.summary || "").slice(0, 130))}</div>` : ""}
                  <div class="k-btns">
                    ${c.key === "queued" ? `<button type="button" class="sm primary" onclick='dispatchSubtask(${JSON.stringify(s.project_id)}, ${JSON.stringify(s.id)})'>Dispatch</button>` : ""}
                    <button type="button" class="sm ok" onclick='openReceiptDialog(${JSON.stringify(s.project_id)}, ${JSON.stringify(s.id)}, ${JSON.stringify(s.title)}, ${JSON.stringify(s.owner)})'>${s.receipt ? "Receipt" : "Done"}</button>
                  </div>
                </div>`).join("") || '<div style="font-size:12px;color:var(--muted);padding:8px 2px">Empty</div>'}
            </div>`;
        }).join("")}</div>`;
      }

      // Completed Work History & Receipts Timeline (always visible!)
      const hist = selected.flatMap((p) => p.history || []).sort((a, b) => (b.at || "").localeCompare(a.at || ""));
      $("#history-meta").textContent = `${hist.length} recorded receipt(s)`;
      $("#proj-history").innerHTML = hist.map((h) => `
        <div class="history-item">
          <div style="display:flex;justify-content:space-between;gap:8px;flex-wrap:wrap">
            <div>
              <span class="pill ok">@${esc(h.by)}</span>
              <span class="pill">${esc(h.project_name)}</span>
              <strong>${esc(h.subtask_title)}</strong>
            </div>
            <span class="mono" style="font-size:11px;color:var(--muted)">${esc((h.at || "").slice(0, 19))}Z</span>
          </div>
          <div>${esc(h.summary)}</div>
          ${(h.files_changed || []).length ? `<div class="mono" style="font-size:11px;color:var(--muted)">Files: ${esc(h.files_changed.join(" · "))}</div>` : ""}
          ${(h.artifacts || []).length ? `<div class="mono" style="font-size:11px;color:var(--accent)">Artifacts: ${esc(h.artifacts.join(" · "))}</div>` : ""}
        </div>
      `).join("") || '<div style="color:var(--muted);font-size:13px">No completed work receipts logged yet.</div>';
    }

    function selectSummary(fname) {
      ACTIVE_SUMMARY = fname;
      if (LATEST) renderSummaries(LATEST);
    }

    function renderSummaries(data) {
      const sums = data.summaries || [];
      if (!sums.length) {
        $("#summaries-list").innerHTML = '<div style="color:var(--muted);font-size:13px">No summaries saved yet.</div>';
        return;
      }
      if (!ACTIVE_SUMMARY || !sums.some((s) => s.filename === ACTIVE_SUMMARY)) {
        ACTIVE_SUMMARY = sums[0].filename;
      }
      $("#summaries-list").innerHTML = sums.map((s) => `
        <button type="button" class="summary-item" aria-selected="${s.filename === ACTIVE_SUMMARY}" onclick='selectSummary(${JSON.stringify(s.filename)})'>
          <strong class="mono" style="font-size:12px">${esc(s.filename.replace("_hermes-6h-summary.md", ""))}</strong>
          <span style="font-size:11px;color:var(--muted)">${(s.size_bytes / 1024).toFixed(1)} KB &middot; ${esc((s.modified || "").slice(0, 16))}Z</span>
        </button>
      `).join("");
      const cur = sums.find((s) => s.filename === ACTIVE_SUMMARY) || sums[0];
      $("#summary-active-title").textContent = cur.filename;
      $("#summary-active-path").textContent = cur.path;
      $("#summary-viewer").textContent = cur.content || cur.preview || "";
    }

    function renderBurnChart(hourly) {
      if (!hourly || !hourly.length) {
        $("#burn-chart").innerHTML = '<span style="color:var(--muted)">No router usage in last 24h.</span>';
        return;
      }
      const w = 960, h = 140, pad = 22;
      const maxTok = Math.max(...hourly.map((x) => x.tokens), 1);
      const bw = Math.max(8, Math.floor((w - pad * 2) / hourly.length) - 4);
      const bars = hourly.map((x, i) => {
        const bh = Math.max(3, Math.round((x.tokens / maxTok) * (h - pad * 2)));
        const bx = pad + i * ((w - pad * 2) / hourly.length);
        const by = h - pad - bh;
        const hrLbl = (x.hour || "").slice(11, 16);
        const fill = x.tokens > 8_400_000 ? "var(--warn)" : "var(--accent)";
        return `<g>
          <rect x="${bx.toFixed(1)}" y="${by}" width="${bw}" height="${bh}" rx="2" fill="${fill}" opacity="0.88">
            <title>${esc(x.hour)}: ${x.tokens.toLocaleString()} tokens, ${x.calls} calls, $${x.cost_usd.toFixed(4)}</title>
          </rect>
          ${i % Math.max(1, Math.ceil(hourly.length / 8)) === 0 ? `<text x="${(bx + bw/2).toFixed(1)}" y="${h - 4}" text-anchor="middle" fill="var(--muted)" font-size="10" font-family="var(--mono)">${esc(hrLbl)}</text>` : ""}
        </g>`;
      }).join("");
      $("#burn-chart").innerHTML = `<svg viewBox="0 0 ${w} ${h}" role="img" aria-label="24-hour token burn bar chart">${bars}</svg>`;
      $("#chart-meta").textContent = `Peak: ${fmtNum(maxTok)} tok/hr across ${hourly.length} active hour(s)`;
    }

    function renderFeed() {
      if (!LATEST) return;
      const q = ($("#feed-search").value || "").toLowerCase();
      const st = $("#feed-status").value;
      const rows = (LATEST.router.recent_calls || []).filter((c) => {
        const isOk = ["ok", "200", "success"].includes((c.status || "").toLowerCase());
        if (st === "ok" && !isOk) return false;
        if (st === "err" && isOk) return false;
        if (q && !(c.model.toLowerCase().includes(q) || c.provider.toLowerCase().includes(q))) return false;
        return true;
      });
      $("#tbl-feed").innerHTML = rows.map((c) => {
        const isOk = ["ok", "200", "success"].includes((c.status || "").toLowerCase());
        return `<tr>
          <th class="mono">${esc((c.timestamp || "").slice(11, 19))}</th>
          <td data-label="Provider">${esc(c.provider)}</td>
          <td data-label="Model" class="mono">${esc(c.model)}</td>
          <td data-label="Prompt" class="num">${fmtNum(c.prompt_tokens)}</td>
          <td data-label="Output" class="num">${fmtNum(c.completion_tokens)}</td>
          <td data-label="Latency" class="num">${c.ttft_ms}/${c.total_ms}ms</td>
          <td data-label="Status"><span class="pill ${isOk ? "ok" : "bad"}">${esc(c.status || "err")}</span></td>
          <td data-label="USD" class="num">$${Number(c.cost_usd || 0).toFixed(4)}</td>
        </tr>`;
      }).join("") || '<tr><td colspan="8" style="color:var(--muted)">No matching calls.</td></tr>';
    }
    $("#feed-search").addEventListener("input", renderFeed);
    $("#feed-status").addEventListener("change", renderFeed);

    function renderAll(data) {
      LATEST = data;
      const w1 = data.router.windows["1h"] || {};
      const w24 = data.router.windows["24h"] || {};
      const w7 = data.router.windows["7d"] || {};
      const b = data.budget;
      const g = data.guardrails;
      const queue = data.tasks.queue || [];
      const waiting = queue.filter((t) => t.state === "waiting_human");
      const queued = queue.filter((t) => t.state === "queued");
      const active = queue.filter((t) => t.state === "in_progress");
      const done = queue.filter((t) => t.state === "done");
      const activeUnits = (data.units || []).filter((u) => u.active === "active").length;
      const totalUnits = (data.units || []).length;
      const suite = data.evals.suite_latest;
      const projects = data.projects || [];
      const allDone = projects.reduce((a, p) => a + (p.done_count || 0), 0);
      const allTot = projects.reduce((a, p) => a + (p.total_count || 0), 0);
      const decisions = data.decisions || [];
      const pendingDecs = decisions.filter((d) => d.status === "pending");
      const resolvedDecs = decisions.filter((d) => d.status === "resolved");
      const totalAttention = waiting.length + pendingDecs.length;

      $("#side-host").textContent = `${data.host} · :3102`;
      $("#meta-updated").textContent = `Updated ${data.generated_at.slice(11, 19)} UTC · ${data.scheduler.last_event || ""}`;
      $("#side-sched").textContent = data.scheduler.active_task_id ? `working (${data.scheduler.active_task_id})` : (b.auto_dispatch ? "idle / stealing" : "paused");
      $("#side-guard").textContent = b.enforce_budget_cap ? (g.pause_background_workers ? "TRIPPED" : "enforcing") : "advisory";
      $("#side-voice").textContent = (data.starvox_persona && data.starvox_persona.name) ? data.starvox_persona.name : "Starvox-64";

      // Sidebar badges
      $("#badge-hitl").textContent = String(totalAttention);
      $("#badge-hitl").className = `pill ${totalAttention ? "warn" : "ok"}`;
      $("#badge-projects").textContent = `${allDone}/${allTot}`;
      $("#badge-queue").textContent = `${queued.length + active.length}`;
      $("#badge-usd").textContent = `$${(w24.cost_usd || 0).toFixed(2)}`;
      $("#badge-units").textContent = `${activeUnits}/${totalUnits}`;
      $("#badge-units").className = `pill ${activeUnits === totalUnits ? "ok" : "warn"}`;
      $("#badge-summaries").textContent = String((data.summaries || []).length);
      $("#badge-eval").textContent = suite ? `${suite.grade} ${suite.overall_score}%` : "—";

      // Always-Visible Live Activity Pulse ("Who Is Working Right Now")
      const aw = data.active_work || [];
      const workingCount = aw.filter((w) => w.status === "working").length;
      $("#live-pulse").innerHTML = `
        <strong style="font-size:11px;text-transform:uppercase;letter-spacing:0.04em;color:var(--muted)">
          Live Pulse (${workingCount} working):
        </strong>
        ${aw.map((w) => `
          <div class="pulse-chip ${esc(w.status)}" title="${esc(w.role)}: ${esc(w.detail)}">
            <span class="pulse-dot ${esc(w.status)}"></span>
            <strong>${esc(w.agent)}</strong>
            <span class="pill ${w.status === "working" ? "ok" : (w.status === "down" ? "bad" : (w.status === "paused" ? "warn" : ""))}">${esc(w.status)}</span>
            <span class="pulse-text mono">${esc(w.detail)}</span>
          </div>
        `).join("")}
      `;

      // Eval button
      const evBtn = $("#btn-eval");
      evBtn.disabled = Boolean(data.evals.state.running);
      evBtn.textContent = data.evals.state.running ? `Running: ${data.evals.state.current_step || "..."}` : "Run Eval Suite";

      // Alerts
      $("#alerts-container").innerHTML = (data.alerts || []).map((a) => `
        <div class="alert ${esc(a.severity)}"><strong>${esc(a.title)}</strong><span>${esc(a.detail)}</span></div>
      `).join("");

      // KPIs
      const tokPct = Math.min(100, Math.round(((w1.total_tokens || 0) / Math.max(1, b.daily_token_cap)) * 100));
      const tok24Pct = Math.min(100, Math.round(((w24.total_tokens || 0) / Math.max(1, b.daily_token_cap)) * 100));
      const marg24 = w24.marginal_cost_usd ?? w24.cost_usd ?? 0;
      const saved24 = w24.saved_usd ?? 0;
      const usdPct = Math.min(100, Math.round((marg24 / Math.max(0.01, b.daily_usd_cap)) * 100));
      const usdCls = usdPct >= 90 ? "bad" : (usdPct >= 70 ? "warn" : "ok");
      const tokCls = tok24Pct >= 100 ? "warn" : "ok";
      $("#badge-usd").textContent = `$${marg24.toFixed(2)}`;

      $("#kpi-grid").innerHTML = `
        <div class="card">
          <div class="kpi-label">Daily Token Cap (${(b.daily_token_cap/1e6).toFixed(1)}M = ${b.daily_token_cap.toLocaleString()})</div>
          <div class="kpi-val mono">${fmtNum(w1.total_tokens || 0)} <span style="font-size:13px;color:var(--muted)">/ 1h</span></div>
          <div class="meter"><div class="${tokCls}" style="width:${tok24Pct}%"></div></div>
          <div class="kpi-sub mono">24h: ${fmtNum(w24.total_tokens || 0)} (${tok24Pct}% of cap) · 1h: ${tokPct}%</div>
        </div>
        <div class="card">
          <div class="kpi-label">24h Out-of-Pocket Marginal Spend</div>
          <div class="kpi-val mono">$${marg24.toFixed(3)} <span style="font-size:13px;color:var(--muted)">/ $${b.daily_usd_cap.toFixed(2)}</span></div>
          <div class="meter"><div class="${usdCls}" style="width:${usdPct}%"></div></div>
          <div class="kpi-sub mono">Saved via NanoGPT/Free: $${saved24.toFixed(2)} (list $${(w24.cost_usd || 0).toFixed(2)})</div>
        </div>
        <div class="card">
          <div class="kpi-label">Zero-Marginal-Cost Routing (24h)</div>
          <div class="kpi-val mono">${(w24.zero_marginal_pct ?? 100).toFixed(1)}%</div>
          <div class="meter"><div class="ok" style="width:${Math.min(100, w24.zero_marginal_pct ?? 100)}%"></div></div>
          <div class="kpi-sub mono">${fmtNum(w24.calls || 0)} calls · ${w24.error_rate_pct || 0}% err</div>
        </div>
        <div class="card">
          <div class="kpi-label">Context Efficiency (P:C Ratio)</div>
          <div class="kpi-val mono">${(w1.prompt_completion_ratio || 0).toFixed(1)}:1 <span style="font-size:13px;color:var(--muted)">(1h)</span></div>
          <div class="kpi-sub mono">24h: ${(w24.prompt_completion_ratio || 0).toFixed(0)}:1 · cap ${b.max_prompt_completion_ratio}:1</div>
        </div>
        <div class="card">
          <div class="kpi-label">Waiting Human / Queued</div>
          <div class="kpi-val mono">${waiting.length} <span style="font-size:13px;color:var(--muted)">blocked</span> · ${queued.length} <span style="font-size:13px;color:var(--muted)">queued</span></div>
          <div class="kpi-sub mono">${active.length} active · ${done.length} done</div>
        </div>
        <div class="card">
          <div class="kpi-label">Oversight Eval Grade</div>
          <div class="kpi-val mono">${suite ? `${suite.grade} (${suite.overall_score}%)` : "—"}</div>
          <div class="kpi-sub mono">${suite ? `${suite.passed}/${suite.total} checks · ${suite.timestamp.slice(11,19)}Z` : "Run Eval Suite"}</div>
        </div>
      `;

      // Standing Missions strip
      $("#missions-strip").innerHTML = (data.standing_missions || []).map((m) => `
        <div class="topo-node">
          <div class="t-role">${esc(m.cadence)} &middot; @${esc(m.owner)}</div>
          <div class="t-name">${esc(m.label)} <span class="pill ${m.running ? "warn" : (m.active === "active" ? "ok" : "bad")}">${m.running ? "RUNNING" : esc(m.active)}</span></div>
          <div class="t-meta mono">${m.next_run ? `Next: ${esc(m.next_run)}` : "Timer pending deploy"}</div>
          ${m.triggerable ? `<div style="margin-block-start:4px"><button type="button" class="sm" ${m.running ? "disabled" : ""} onclick='triggerMission(${JSON.stringify(m.key)})'>${m.running ? "Running..." : "Run Now"}</button></div>` : ""}
        </div>
      `).join("");

      // Topology strip
      const unitMap = Object.fromEntries((data.units || []).map((u) => [u.unit, u.active === "active"]));
      $("#topology-strip").innerHTML = [
        { role: "Human Operator", name: "Erik (You)", meta: `${waiting.length} item(s) awaiting unblock`, ok: true },
        { role: "Omnichannel Bridge", name: "Hermes + Voice + ntfy", meta: "Matrix · Voice :8880 · Dashboard :9119", ok: unitMap["hermes-agent.service"] },
        { role: "Tier-0 Guardrail", name: "Jev System-1", meta: "Pre-flight :20127 · Engine :20130", ok: unitMap["nfp-jev-classifier.service"] },
        { role: "Durable Execution", name: "Pi Durable Worker", meta: `Worker :8089 · Books MCP :8766`, ok: unitMap["pi-durable-daemon.service"] },
        { role: "Token Economy Router", name: "ExtremeRouter + NanoGPT", meta: `${(w24.zero_marginal_pct ?? 100).toFixed(1)}% zero-cost · :20128`, ok: unitMap["podman-extreme-router.service"] },
      ].map((n) => `
        <div class="topo-node">
          <div class="t-role">${esc(n.role)}</div>
          <div class="t-name">${esc(n.name)} <span class="pill ${n.ok ? "ok" : "bad"}">${n.ok ? "UP" : "DOWN"}</span></div>
          <div class="t-meta mono">${esc(n.meta)}</div>
        </div>
      `).join("");

      // Unified Quick Action Box: Grill-Me Interviews + Stacked Blockers
      const clearedAudit = (data.audit || []).filter((a) => ["task_unblocked", "decision_resolved", "hermes_blocker_cleared"].includes(a.event)).length;
      $("#hitl-meta").textContent = `${pendingDecs.length} interview(s) · ${waiting.length} blocker(s) · ${clearedAudit} cleared in recent audit`;

      $("#decisions-box").innerHTML = pendingDecs.map((d) => `
        <div class="dec-card">
          <div class="k-meta">
            <span class="pill">@${esc(d.from_agent)}</span>
            <span class="pill">${esc(d.kind)}</span>
          </div>
          <h3>${esc(d.title)}</h3>
          <p class="hitl-q">${esc(d.question)}</p>
          <div class="dec-opts">
            ${(d.options || []).map((opt, idx) => `
              <label class="dec-opt">
                <input type="radio" name="dec-${esc(d.id)}" value="${esc(opt)}" ${idx === 0 ? "checked" : ""}>
                <span>${esc(opt)}</span>
              </label>
            `).join("")}
          </div>
          <input class="dec-note" id="dec-note-${esc(d.id)}" type="text" placeholder="Optional steering note for Hermes/Pi...">
          <div class="hitl-actions">
            <button type="button" class="sm primary" onclick='submitDecision(${JSON.stringify(d.id)})'>Submit Preference</button>
          </div>
        </div>
      `).join("") + (resolvedDecs.length ? `
        <details class="receipt-box">
          <summary>Resolved Preferences (${resolvedDecs.length}) &middot; Saved to ~/Notes/EverOS/decisions/</summary>
          <div class="receipt-meta">
            ${resolvedDecs.slice(0, 6).map((d) => `<div><strong>${esc(d.title)}:</strong> ${esc(d.chosen_option)} ${d.note ? `(${esc(d.note)})` : ""}</div>`).join("")}
          </div>
        </details>` : "") || '<div style="color:var(--muted);font-size:13px">No pending grill-me interviews.</div>';

      $("#hitl-queue").innerHTML = waiting.map((t) => {
        const blob = [t.title, t.description, t.blocker_question, t.last_output].filter(Boolean).join(" ");
        const urls = [...new Set((blob.match(/https?:\/\/[^\s<>"'`)]+/g) || []).map((u) => u.replace(/[.,;:]+$/, "")))];
        const paths = [...new Set((blob.match(/(?:\/home\/t0psh31f|\/persist)\/[^\s<>"'`)]+/g) || []).map((p) => p.replace(/[.,;:]+$/, "")))];
        const linkBtns = urls.map((u) => {
          let label = u;
          try { const pu = new URL(u); label = pu.hostname + (pu.pathname !== "/" ? pu.pathname.slice(0, 26) : ""); } catch {}
          return `<a class="sm" style="display:inline-flex;align-items:center;gap:4px;padding:4px 9px;border-radius:7px;border:1px solid #334155;background:#1e293b;color:#93c5fd;text-decoration:none;font-size:12px" href="${esc(u)}" target="_blank" rel="noopener noreferrer">Open: ${esc(label)} &#8599;</a>`;
        }).join("");
        const fileBtns = paths.map((p) => {
          const base = p.split("/").filter(Boolean).pop() || p;
          return `<button type="button" class="sm" onclick='previewOversightFile(${JSON.stringify(p)}, ${JSON.stringify(t.id)})'>View: ${esc(base)}</button>`;
        }).join("");
        return `
        <div class="hitl-card">
          <div class="k-meta">
            <span class="pill warn">${esc(t.priority)}</span>
            <span class="pill">@${esc(t.owner)}</span>
            <span class="pill">${esc(t.autonomy)}</span>
            ${t.cwd ? `<span class="pill mono" style="font-size:11px">${esc(t.cwd.replace("/home/t0psh31f", "~"))}</span>` : ""}
          </div>
          <h3>${linkify(t.title)}</h3>
          <p class="hitl-q">${linkify(t.blocker_question || t.description)}</p>
          ${(linkBtns || fileBtns) ? `<div style="display:flex;flex-wrap:wrap;gap:6px;margin:8px 0">${linkBtns}${fileBtns}</div>` : ""}
          ${(t.description || t.last_output) ? `
          <details class="receipt-box" style="margin-bottom:8px">
            <summary>Details &amp; Last Worker Output</summary>
            <div class="receipt-meta">
              ${t.description ? `<div><strong>Details:</strong> ${linkify(t.description)}</div>` : ""}
              ${t.last_output ? `<div class="mono" style="white-space:pre-wrap;font-size:11px;margin-top:6px;max-height:180px;overflow:auto">${esc(t.last_output)}</div>` : ""}
            </div>
          </details>` : ""}
          <pre id="fp-${esc(t.id)}" class="mono" style="display:none;white-space:pre-wrap;font-size:11px;max-height:260px;overflow:auto;background:#0b1220;border:1px solid #1e293b;border-radius:8px;padding:10px;margin:8px 0"></pre>
          <div class="hitl-actions">
            <button type="button" class="sm primary" onclick='openUnblock(${JSON.stringify(t.id)}, ${JSON.stringify(t.title)}, ${JSON.stringify(t.blocker_question || t.description)})'>Unblock &amp; Resume</button>
            <button type="button" class="sm ok" onclick='taskAction(${JSON.stringify(t.id)}, "hermes_clear", {note:"Cleared by Hermes; summarized in next review."})'>Mark Done &amp; Log</button>
            <button type="button" class="sm" onclick='taskAction(${JSON.stringify(t.id)}, "ping")'>Ping Starvox-64</button>
          </div>
        </div>`;
      }).join("") || '<div style="color:var(--muted);font-size:13px">No blocked tasks waiting for human hands.</div>';

      renderProjects(data);
      renderSummaries(data);
      renderBurnChart(data.router.hourly_24h || []);

      // Kanban Board
      $("#sched-banner").textContent = `Work-Steal: ${b.auto_dispatch ? "ON" : "OFF"} · ${data.scheduler.last_event || ""}`;
      const cols = [
        { key: "queued", label: "Queued (Work-Steal Pool)", items: queued, cls: "" },
        { key: "in_progress", label: "Active (Working Now)", items: active, cls: "active" },
        { key: "waiting_human", label: "Waiting Human (Yielded)", items: waiting, cls: "waiting" },
        { key: "done", label: "Completed", items: done, cls: "done" },
      ];
      $("#kanban-board").innerHTML = cols.map((c) => `
        <div class="k-col">
          <div class="k-col-head"><span>${esc(c.label)}</span><span class="pill">${c.items.length}</span></div>
          ${c.items.map((t) => `
            <div class="k-card ${c.cls}">
              <div class="k-meta">
                <span class="pill ${t.priority === "P0" ? "bad" : (t.priority === "P1" ? "warn" : "")}">${esc(t.priority)}</span>
                <span class="pill">@${esc(t.owner)}</span>
              </div>
              <div class="k-title">${esc(t.title)}</div>
              <div class="k-desc">${esc((t.blocker_question || t.description || "").slice(0, 140))}</div>
              <div class="k-btns">
                ${c.key === "queued" ? `<button type="button" class="sm primary" onclick='taskAction(${JSON.stringify(t.id)}, "dispatch")'>Dispatch to Pi</button>` : ""}
                ${c.key === "waiting_human" ? `<button type="button" class="sm primary" onclick='openUnblock(${JSON.stringify(t.id)}, ${JSON.stringify(t.title)}, ${JSON.stringify(t.blocker_question || t.description)})'>Unblock</button>` : ""}
                ${c.key === "queued" ? `<button type="button" class="sm" onclick='taskAction(${JSON.stringify(t.id)}, "block", {question:"Marked waiting for human review."})'>Yield/Escalate</button>` : ""}
                ${c.key !== "done" ? `<button type="button" class="sm ok" onclick='taskAction(${JSON.stringify(t.id)}, "complete")'>Done</button>` : `<button type="button" class="sm" onclick='taskAction(${JSON.stringify(t.id)}, "requeue")'>Re-Queue</button>`}
                <button type="button" class="sm danger" onclick='taskAction(${JSON.stringify(t.id)}, "delete")'>&times;</button>
              </div>
            </div>
          `).join("") || '<div style="font-size:12px;color:var(--muted);padding:8px 2px">Empty</div>'}
        </div>
      `).join("");

      // EverOS Todos
      $("#todos-box").innerHTML = Object.entries(data.tasks.todos || {}).filter(([, items]) => items.length).map(([sec, items]) => `
        <h3 style="margin:10px 0 6px;font-size:12px;text-transform:uppercase;color:var(--muted)">${esc(sec)}</h3>
        <div style="display:flex;flex-direction:column;gap:5px">
          ${items.map((it) => `<div style="padding:7px 10px;border:1px solid var(--border);border-radius:6px;background:var(--surface-2);font-size:13px"><span class="pill ${it.state === "done" ? "ok" : (it.state === "in-progress" ? "warn" : "")}">${esc(it.state)}</span> ${esc(it.text)}</div>`).join("")}
        </div>
      `).join("");

      // Providers & Models
      $("#tbl-providers").innerHTML = (data.router.providers_24h || []).map((p) => `
        <tr>
          <th>${esc(p.provider)}</th>
          <td data-label="Calls" class="num">${p.calls}</td>
          <td data-label="Prompt" class="num">${fmtNum(p.prompt_tokens)}</td>
          <td data-label="Output" class="num">${fmtNum(p.completion_tokens)}</td>
          <td data-label="P:C" class="num">${p.ratio}:1</td>
          <td data-label="OK %" class="num"><span class="pill ${p.ok_rate_pct >= 90 ? "ok" : "warn"}">${p.ok_rate_pct}%</span></td>
          <td data-label="USD" class="num">$${p.cost_usd.toFixed(4)}</td>
        </tr>
      `).join("");
      $("#tbl-models").innerHTML = (data.router.models_24h || []).map((m) => `
        <tr>
          <th class="mono">${esc(m.model)}</th>
          <td data-label="Provider">${esc(m.provider)}</td>
          <td data-label="Calls" class="num">${m.calls}</td>
          <td data-label="Avg ms" class="num">${m.avg_latency_ms}ms</td>
          <td data-label="$/1k Out" class="num">$${Number(m.cost_per_1k_out || 0).toFixed(4)}</td>
          <td data-label="OK %" class="num"><span class="pill ${m.ok_rate_pct >= 90 ? "ok" : "warn"}">${m.ok_rate_pct}%</span></td>
        </tr>
      `).join("");

      // Units & Sessions
      $("#units-summary").textContent = `${activeUnits}/${totalUnits} active`;
      $("#tbl-units").innerHTML = (data.units || []).map((u) => `
        <tr>
          <th>${esc(u.label)}</th>
          <td data-label="Role">${esc(u.role)}</td>
          <td data-label="Owner">${esc(u.owner)}</td>
          <td data-label="Autonomy"><span class="pill">${esc(u.autonomy)}</span></td>
          <td data-label="State"><span class="pill ${u.active === "active" ? "ok" : "bad"}">${esc(u.active)}</span></td>
          <td data-label="RAM" class="num">${u.memory_mb !== null ? u.memory_mb : "—"}</td>
          <td data-label="Restarts" class="num">${u.restarts}</td>
        </tr>
      `).join("");

      const pd = data.pi.daemon || {};
      $("#pi-summary").textContent = `jobs=${pd.active_jobs ?? "?"} · done=${pd.tasks_completed ?? "?"}`;
      $("#tbl-pi").innerHTML = (data.pi.sessions || []).map((s) => `
        <tr>
          <th class="mono" style="font-size:12px">${esc(s.name)}</th>
          <td data-label="Size" class="num">${s.size_mb.toFixed(2)} MB</td>
          <td data-label="Status"><span class="pill ${s.bloated ? "bad" : "ok"}">${s.bloated ? "BLOATED" : "OK"}</span></td>
          <td data-label="Action"><button type="button" class="sm ${s.bloated ? "danger" : ""}" onclick='openArchiveModal(${JSON.stringify(s.name)}, ${s.size_mb})'>Archive</button></td>
        </tr>
      `).join("");

      $("#tbl-hermes").innerHTML = (data.hermes_sessions || []).map((s) => `
        <tr>
          <th>${esc(s.title)} <span class="pill">${esc(s.scope)}</span></th>
          <td data-label="Model" class="mono" style="font-size:12px">${esc(s.model || "default")}</td>
          <td data-label="Msgs/Tools" class="num">${s.messages}/${s.tool_calls}</td>
          <td data-label="Tokens" class="num">${fmtNum(s.input_tokens)}/${fmtNum(s.output_tokens)}</td>
          <td data-label="USD" class="num">$${s.cost_usd.toFixed(4)}</td>
        </tr>
      `).join("");

      // Evals
      $("#eval-grade").textContent = suite ? `Grade ${suite.grade} · ${suite.overall_score}/100` : "Not run";
      $("#tbl-suite").innerHTML = (suite ? suite.checks : []).map((c) => `
        <tr>
          <th>${esc(c.name)}</th>
          <td data-label="Status"><span class="pill ${c.passed ? "ok" : "bad"}">${c.passed ? "PASS" : "FAIL"}</span></td>
          <td data-label="Score" class="num">${c.score}</td>
          <td data-label="ms" class="num">${c.ms}ms</td>
          <td data-label="Evidence" class="mono" style="font-size:12px">${esc(c.detail)}</td>
        </tr>
      `).join("");
      const re = data.evals.router_eval || {};
      $("#combo-ts").textContent = re.timestamp ? re.timestamp.slice(0, 19) + "Z" : "";
      $("#tbl-combos").innerHTML = Object.entries(re.combos || {}).map(([name, c]) => `
        <tr>
          <th class="mono">${esc(name)}</th>
          <td data-label="Routed" class="mono" style="font-size:12px">${esc(c.routed || "—")}</td>
          <td data-label="Status"><span class="pill ${c.ok ? "ok" : "bad"}">${esc(c.status)}</span></td>
          <td data-label="Tools"><span class="pill ${c.tool_ok ? "ok" : "warn"}">${c.tool_ok ? "PASS" : "FAIL"}</span></td>
          <td data-label="Latency" class="num">${c.ms}ms</td>
        </tr>
      `).join("");
      const pnames = data.router.provider_names || {};
      $("#tbl-legs").innerHTML = Object.entries(re.legs || {}).map(([leg, l]) => {
        const parts = leg.split("/");
        const pretty = pnames[parts[0]] ? `${pnames[parts[0]]} / ${parts.slice(1).join("/")}` : leg;
        return `<tr>
          <th class="mono" style="font-size:12px">${esc(pretty)}</th>
          <td data-label="Status"><span class="pill ${l.ok ? "ok" : "bad"}">${esc(l.status)}</span></td>
          <td data-label="Tools"><span class="pill ${l.tool_ok ? "ok" : "warn"}">${l.tool_ok ? "OK" : "NO"}</span></td>
          <td data-label="Latency" class="num">${l.ms}ms</td>
          <td data-label="Route" class="mono" style="font-size:12px">${esc(l.routed || "—")}</td>
        </tr>`;
      }).join("");

      // Books & Audit
      $("#tbl-books").innerHTML = (data.tasks.books || []).map((bk) => `
        <tr>
          <th>${esc(bk.title)}</th>
          <td data-label="State"><span class="pill ok">${esc(bk.state)}</span></td>
          <td data-label="Ch" class="num">${bk.chapters}</td>
          <td data-label="Artifacts" class="mono" style="font-size:11px">${esc((bk.artifacts || []).join(", "))}</td>
        </tr>
      `).join("");
      $("#tbl-features").innerHTML = (data.tasks.features || []).slice(-8).reverse().map((f) => `
        <tr>
          <th>${esc(f.name)}</th>
          <td data-label="Owner">${esc(f.claimedBy || "—")}</td>
          <td data-label="State"><span class="pill ${f.state === "passing" ? "ok" : (f.state === "blocked" ? "warn" : "")}">${esc(f.state)}</span></td>
        </tr>
      `).join("");
      $("#tbl-audit").innerHTML = (data.audit || []).map((a) => `
        <tr>
          <th class="mono" style="font-size:12px">${esc((a.ts || "").slice(0, 19))}Z</th>
          <td data-label="Event"><span class="pill">${esc(a.event)}</span></td>
          <td data-label="Actor">${esc(a.actor)}</td>
          <td data-label="Summary">${esc(a.summary)}</td>
        </tr>
      `).join("") || '<tr><td colspan="4" style="color:var(--muted)">No audit events yet.</td></tr>';

      renderFeed();
    }

    async function loadOverview() {
      const res = await fetch("/api/overview");
      if (!res.ok) return;
      renderAll(await res.json());
    }

    $("#btn-refresh").addEventListener("click", loadOverview);
    $("#btn-eval").addEventListener("click", async () => {
      $("#btn-eval").disabled = true;
      $("#btn-eval").textContent = "Starting eval suite...";
      await fetch("/api/evals/run", { method: "POST" });
      showToast("Running 5-track Oversight Eval Suite...");
      const poll = setInterval(async () => {
        await loadOverview();
        if (LATEST && !LATEST.evals.state.running) {
          clearInterval(poll);
          showToast("Eval suite complete.");
        }
      }, 2500);
    });

    document.addEventListener("keydown", (e) => {
      if (["INPUT", "TEXTAREA", "SELECT"].includes(document.activeElement.tagName)) return;
      if (e.key === "r") loadOverview();
      if (e.key >= "1" && e.key <= "7" && tabs[Number(e.key) - 1]) selectTab(tabs[Number(e.key) - 1].id);
    });

    loadOverview();
    setInterval(() => { if ($("#auto-refresh").checked) loadOverview(); }, 15000);
  </script>
</body>
</html>
"""


class OversightHandler(BaseHTTPRequestHandler):
    def log_message(self, fmt: str, *args: Any) -> None:
        return

    def _send_json(self, code: int, payload: Any) -> None:
        body = json.dumps(payload).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _read_json(self) -> dict[str, Any]:
        length = int(self.headers.get("Content-Length", "0"))
        if length <= 0 or length > 131072:
            return {}
        return json.loads(self.rfile.read(length).decode("utf-8"))

    def do_GET(self) -> None:
        parsed = urlparse(self.path)
        if parsed.path in ("/", "/index.html"):
            body = INDEX_HTML.encode("utf-8")
            self.send_response(HTTPStatus.OK)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
        elif parsed.path == "/health":
            self._send_json(HTTPStatus.OK, {"ok": True, "service": "agent-oversight", "timestamp": utc_now_iso()})
        elif parsed.path == "/api/overview":
            self._send_json(HTTPStatus.OK, build_overview_payload())
        elif parsed.path == "/api/guardrails":
            self._send_json(HTTPStatus.OK, evaluate_guardrails())
        elif parsed.path == "/api/tasks":
            self._send_json(HTTPStatus.OK, {"tasks": load_tasks(), "scheduler": dict(_DISPATCH_STATE)})
        elif parsed.path == "/api/projects":
            self._send_json(HTTPStatus.OK, {"projects": _enrich_projects(osum.load_projects(ensure_data_dir()))})
        elif parsed.path == "/api/decisions":
            self._send_json(HTTPStatus.OK, {"decisions": osum.load_decisions(ensure_data_dir())})
        elif parsed.path == "/api/summaries":
            self._send_json(HTTPStatus.OK, {"summaries": osum.list_summaries(20), "starvox": osum.get_active_starvox_persona()})
        elif parsed.path == "/api/evals/status":
            self._send_json(HTTPStatus.OK, collect_evals())
        elif parsed.path == "/api/file-preview":
            from urllib.parse import parse_qs
            raw_p = (parse_qs(parsed.query).get("path") or [""])[0].strip()
            allowed_roots = (
                Path("/home/t0psh31f/Notes/EverOS").resolve(),
                Path("/home/t0psh31f/Clan/NFP").resolve(),
                Path("/home/t0psh31f/Projects").resolve(),
                Path("/persist/var/lib/pi-agent/sessions").resolve(),
            )
            try:
                target = Path(raw_p).expanduser().resolve()
                low = str(target).lower()
                if any(tok in low for tok in ("/secrets", "sops-nix", ".env", "id_ed25519", "id_rsa", ".age")):
                    self._send_json(HTTPStatus.FORBIDDEN, {"ok": False, "error": "Sensitive path blocked"})
                elif not any(target == root or root in target.parents for root in allowed_roots):
                    self._send_json(HTTPStatus.FORBIDDEN, {"ok": False, "error": "Path outside allowed review roots"})
                elif not target.exists():
                    self._send_json(HTTPStatus.NOT_FOUND, {"ok": False, "error": "File not found"})
                elif target.is_dir():
                    entries = sorted(p.name + ("/" if p.is_dir() else "") for p in target.iterdir())[:80]
                    self._send_json(HTTPStatus.OK, {"ok": True, "path": str(target), "content": "\n".join(entries)})
                else:
                    txt = target.read_text(encoding="utf-8", errors="replace")
                    if len(txt) > 24000:
                        txt = txt[:12000] + "\n\n... [truncated] ...\n\n" + txt[-10000:]
                    self._send_json(HTTPStatus.OK, {"ok": True, "path": str(target), "content": txt})
            except Exception as exc:
                self._send_json(HTTPStatus.BAD_REQUEST, {"ok": False, "error": str(exc)})
        else:
            self._send_json(HTTPStatus.NOT_FOUND, {"error": "Not found"})

    def do_POST(self) -> None:
        parsed = urlparse(self.path)
        try:
            body = self._read_json()
        except Exception:
            self._send_json(HTTPStatus.BAD_REQUEST, {"error": "Invalid JSON body"})
            return

        if parsed.path == "/api/evals/run":
            started = trigger_eval_background()
            self._send_json(HTTPStatus.ACCEPTED, {"started": started, "state": dict(_EVAL_STATE)})
        elif parsed.path == "/api/budget":
            self._send_json(HTTPStatus.OK, {"ok": True, "budget": save_budget(body)})
        elif parsed.path == "/api/tasks":
            try:
                task = create_task(body)
                self._send_json(HTTPStatus.CREATED, {"ok": True, "task": task})
            except ValueError as exc:
                self._send_json(HTTPStatus.BAD_REQUEST, {"ok": False, "error": str(exc)})
        elif parsed.path == "/api/tasks/action":
            res = update_task_state(str(body.get("task_id", "")), str(body.get("action", "")), body)
            self._send_json(HTTPStatus.OK if res.get("ok") else HTTPStatus.BAD_REQUEST, res)
        elif parsed.path == "/api/tasks/dispatch":
            res = dispatch_task_async(str(body.get("task_id", "")))
            self._send_json(HTTPStatus.ACCEPTED if res.get("ok") else HTTPStatus.CONFLICT, res)
        elif parsed.path == "/api/tasks/escalate":
            res = register_external_escalation(body)
            self._send_json(HTTPStatus.OK, res)
        elif parsed.path == "/api/projects":
            try:
                proj = osum.create_project(ensure_data_dir(), body)
                append_audit("project_created", "erik", f"Created project '{proj['name']}'", {"project_id": proj["id"]})
                self._send_json(HTTPStatus.CREATED, {"ok": True, "project": proj})
            except ValueError as exc:
                self._send_json(HTTPStatus.BAD_REQUEST, {"ok": False, "error": str(exc)})
        elif parsed.path == "/api/projects/subtask":
            try:
                pid = str(body.get("project_id", ""))
                st = osum.add_subtask(ensure_data_dir(), pid, body)
                append_audit("subtask_added", "erik", f"Added subtask '{st['title']}' to {pid}", {"project_id": pid, "subtask_id": st["id"]})
                self._send_json(HTTPStatus.CREATED, {"ok": True, "subtask": st})
            except ValueError as exc:
                self._send_json(HTTPStatus.BAD_REQUEST, {"ok": False, "error": str(exc)})
        elif parsed.path == "/api/projects/receipt":
            files_raw = body.get("files_changed")
            arts_raw = body.get("artifacts")
            files_list = files_raw if isinstance(files_raw, list) else [x.strip() for x in str(files_raw or "").split(",") if x.strip()]
            arts_list = arts_raw if isinstance(arts_raw, list) else [x.strip() for x in str(arts_raw or "").split(",") if x.strip()]
            res = osum.complete_subtask_with_receipt(
                ensure_data_dir(),
                str(body.get("project_id", "")),
                str(body.get("subtask_id", "")),
                by=str(body.get("by", "erik")),
                summary=str(body.get("summary", "")),
                files_changed=files_list,
                artifacts=arts_list,
                tokens_used=int(body.get("tokens_used") or 0),
                state=str(body.get("state", "done")),
            )
            if res.get("ok"):
                append_audit("receipt_logged", str(body.get("by", "erik")), f"[{res['project']}] {res['subtask']['title']} ({res['subtask']['state']})", {"project_id": body.get("project_id"), "subtask_id": body.get("subtask_id")})
            self._send_json(HTTPStatus.OK if res.get("ok") else HTTPStatus.BAD_REQUEST, res)
        elif parsed.path == "/api/projects/receipt-append":
            files_raw = body.get("files_changed")
            arts_raw = body.get("artifacts")
            files_list = files_raw if isinstance(files_raw, list) else [x.strip() for x in str(files_raw or "").split(",") if x.strip()]
            arts_list = arts_raw if isinstance(arts_raw, list) else [x.strip() for x in str(arts_raw or "").split(",") if x.strip()]
            res = osum.append_project_receipt(
                ensure_data_dir(),
                str(body.get("project_id", "proj-agent-fleet")),
                str(body.get("title", "Automated Agent Receipt")),
                by=str(body.get("by", "pi")),
                summary=str(body.get("summary", "")),
                files_changed=files_list,
                artifacts=arts_list,
                tokens_used=int(body.get("tokens_used") or 0),
                state=str(body.get("state", "done")),
            )
            if res.get("ok"):
                append_audit("receipt_logged", str(body.get("by", "pi")), f"[{res['project']}] {res['subtask']['title']}", {"project_id": body.get("project_id")})
            self._send_json(HTTPStatus.OK if res.get("ok") else HTTPStatus.BAD_REQUEST, res)
        elif parsed.path == "/api/missions/run":
            res = trigger_mission_async(str(body.get("mission", "")))
            self._send_json(HTTPStatus.ACCEPTED if res.get("ok") else HTTPStatus.CONFLICT, res)
        elif parsed.path == "/api/projects/dispatch":
            res = dispatch_project_subtask(str(body.get("project_id", "")), str(body.get("subtask_id", "")))
            self._send_json(HTTPStatus.ACCEPTED if res.get("ok") else HTTPStatus.CONFLICT, res)
        elif parsed.path == "/api/decisions":
            try:
                dec = osum.create_decision(ensure_data_dir(), body)
                append_audit("decision_created", dec.get("from_agent", "hermes"), f"Queued grill-me: {dec['title']}", {"decision_id": dec["id"]})
                if body.get("speak", False):
                    osum.speak_starvox(f"New preference question from {dec['from_agent']}: {dec['title']}", blocking=False)
                self._send_json(HTTPStatus.CREATED, {"ok": True, "decision": dec})
            except ValueError as exc:
                self._send_json(HTTPStatus.BAD_REQUEST, {"ok": False, "error": str(exc)})
        elif parsed.path == "/api/decisions/answer":
            did = str(body.get("decision_id", ""))
            chosen = str(body.get("chosen", "")).strip()
            note = str(body.get("note", ""))
            res = osum.answer_decision(ensure_data_dir(), did, chosen, note)
            if res.get("ok"):
                dec = res["decision"]
                append_audit("decision_resolved", "erik", f"Answered '{dec['title']}': {chosen}", {"decision_id": did, "note": note[:140]})
                # Auto-apply budget guardrail policy when user answers dec-budget-policy
                if did == "dec-budget-policy":
                    if "auto-pause" in chosen.lower():
                        save_budget({"enforce_budget_cap": True})
                    elif "advisory" in chosen.lower():
                        save_budget({"enforce_budget_cap": False})
                elif did == "dec-books-launch":
                    added = osum.enqueue_books_launch_subtasks(ensure_data_dir(), chosen)
                    if added:
                        append_audit("subtasks_seeded", "hermes", f"Auto-queued {len(added)} Books launch-prep subtask(s) from grill-me answer", {"decision_id": did})
            self._send_json(HTTPStatus.OK if res.get("ok") else HTTPStatus.BAD_REQUEST, res)
        elif parsed.path == "/api/summaries/generate":
            speak = bool(body.get("speak", True))
            res = osum.generate_6h_summary(ensure_data_dir(), ER_DB_PATH, build_overview_payload(), speak=speak)
            append_audit("summary_generated", "hermes", f"Saved 6h summary {res['filename']} ({res['tokens_6h']:,} tok, voice={res['voice'].get('engine')})", {"path": res["path"]})
            self._send_json(HTTPStatus.OK, res)
        elif parsed.path == "/api/hermes/ping":
            res = escalate_via_hermes(
                str(body.get("title", "Control Plane Bridge Test")),
                str(body.get("message", "Hermes human-in-the-loop bridge and Starvox-64 voice channel are operational.")),
                risk="medium",
                speak=True,
            )
            self._send_json(HTTPStatus.OK, res)
        elif parsed.path == "/api/sessions/archive":
            res = archive_pi_session(str(body.get("filename", "")))
            self._send_json(HTTPStatus.OK if res.get("ok") else HTTPStatus.BAD_REQUEST, res)
        else:
            self._send_json(HTTPStatus.NOT_FOUND, {"error": "Not found"})


def self_test() -> int:
    data = build_overview_payload()
    assert "router" in data and "guardrails" in data and "tasks" in data and "audit" in data
    assert "projects" in data and "decisions" in data and "active_work" in data and "summaries" in data
    assert isinstance(data["tasks"]["queue"], list) and len(data["tasks"]["queue"]) >= 1
    assert isinstance(data["projects"], list) and len(data["projects"]) >= 1
    assert 'step="0.1"' in INDEX_HTML
    print(json.dumps({
        "test": "PASS",
        "router_available": data["router"]["available"],
        "queue_tasks": len(data["tasks"]["queue"]),
        "projects": len(data["projects"]),
        "pending_decisions": sum(1 for d in data["decisions"] if d["status"] == "pending"),
        "waiting_human": sum(1 for t in data["tasks"]["queue"] if t["state"] == "waiting_human"),
        "active_work": data["active_work"],
        "starvox_persona": data["starvox_persona"],
        "summaries_count": len(data["summaries"]),
        "units": len(data["units"]),
    }, indent=2))
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description="NFP Agent Control Plane & Token Economy Console")
    ap.add_argument("--host", default=DEFAULT_HOST)
    ap.add_argument("--port", type=int, default=DEFAULT_PORT)
    ap.add_argument("--test", action="store_true")
    ap.add_argument("--run-evals", action="store_true")
    ap.add_argument("--generate-summary", action="store_true", help="Generate 6h Hermes summary, save to ~/Notes/EverOS/summaries/, and alert via Starvox-64")
    ap.add_argument("--no-speak", action="store_true", help="Skip Starvox-64 voice alert when generating summary")
    ap.add_argument("--run-mission", default="", help="Run a standing mission cycle (affiliate-hunter, books-pipeline, crypto-cycle)")
    args = ap.parse_args()

    if args.test:
        return self_test()
    if args.run_evals:
        report = run_oversight_eval_suite()
        print(json.dumps(report, indent=2))
        return 0 if report["passed"] == report["total"] else 1
    if args.generate_summary:
        res = osum.generate_6h_summary(ensure_data_dir(), ER_DB_PATH, build_overview_payload(), speak=not args.no_speak)
        append_audit("summary_generated", "hermes-timer", f"Quarterly 6h summary saved: {res['filename']}", {"path": res["path"]})
        print(json.dumps(res, indent=2))
        return 0 if res.get("ok") else 1
    if args.run_mission:
        res = osum.run_standing_mission(args.run_mission, ensure_data_dir())
        append_audit("mission_completed", "systemd-timer", f"{args.run_mission}: ok={res.get('ok')} {str(res.get('summary') or res.get('status') or res.get('reason') or res.get('error') or '')[:120]}", {"mission": args.run_mission})
        print(json.dumps(res, indent=2))
        return 0 if (res.get("ok") or res.get("skipped")) else 1

    threading.Thread(target=work_steal_scheduler_loop, daemon=True).start()
    server = ThreadingHTTPServer((args.host, args.port), OversightHandler)
    print(f"[agent-oversight] Control Plane listening on http://{args.host}:{args.port} (data={ensure_data_dir()})", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
