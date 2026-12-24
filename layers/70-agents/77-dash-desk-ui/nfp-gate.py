#!/usr/bin/env python3
"""
NFP Gate — Fleet-wide Human Review & Approval Gate Service.

Modes:
  nfp-gate serve [--host 127.0.0.1] [--port 3103]
  nfp-gate --mcp
  nfp-gate status | list | request | wait | open | cancel | pickup
  nfp-gate --self-test
"""

from __future__ import annotations

import argparse
import datetime
import fcntl
import hashlib
import hmac
import http.cookies
import json
import os
import queue
import re
import secrets
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

DEFAULT_HOST = os.environ.get("NFP_GATE_HOST", "127.0.0.1")
DEFAULT_PORT = int(os.environ.get("NFP_GATE_PORT", "3103"))
DATA_DIR = Path(os.environ.get("NFP_GATE_DATA_DIR", str(Path.home() / ".local/share/nfp-gate")))
BOOKS_ROOT = Path(os.environ.get("NFP_GATE_BOOKS_ROOT", str(Path.home() / "Projects/Autonomous_Income/Books")))
ALERT_DIR = Path(os.environ.get("NFP_ALERT_DIR", str(Path.home() / ".local/share/nfp-alerts")))
GATE_URL = os.environ.get("NFP_GATE_URL", f"http://127.0.0.1:{DEFAULT_PORT}").rstrip("/")
NTFY_URL = os.environ.get("NFP_GATE_NTFY_URL", "http://127.0.0.1:2586/nfp-alerts")
STARVOX_BIN = os.environ.get("STARVOX_BIN", "/run/current-system/sw/bin/starvox-64")
STATIC_DIR = Path(os.environ.get("NFP_GATE_STATIC_DIR", str(Path(__file__).resolve().parent / "nfp-gate")))

HOST_ID = socket.gethostname() or "unknown"
VALID_TYPES = frozenset(
    {"manual", "kyc", "registration", "captcha", "capital", "approval", "input", "command", "artifact"}
)
VALID_URGENCIES = frozenset({"immediate", "critical", "high", "normal", "low"})
URGENCY_RANK = {"immediate": 0, "critical": 1, "high": 2, "normal": 3, "low": 4}
OPEN_STATUSES = frozenset({"pending", "in_progress", "deferred"})
SAFE_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$")
SECRET_KEY_HINT = re.compile(r"(secret|token|password|api.?key|private.?key|mnemonic|seed|wallet.?key|ssn)", re.I)


def utc_now() -> str:
    return datetime.datetime.now(datetime.timezone.utc).isoformat()


def _safe_id(raw: str) -> str:
    val = str(raw or "").strip()
    if not SAFE_ID_RE.match(val):
        raise ValueError(f"Invalid id: {raw!r}")
    return val


def atomic_write_json(path: Path, data: Any, mode: int = 0o644) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = json.dumps(data, indent=2, ensure_ascii=False) + "\n"
    fd, tmp_name = tempfile.mkstemp(prefix=f".{path.name}.{HOST_ID}.", suffix=".tmp", dir=str(path.parent))
    try:
        os.fchmod(fd, mode)
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(payload)
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp_name, path)
    except Exception:
        try:
            os.unlink(tmp_name)
        except OSError:
            pass
        raise


def read_json(path: Path, default: Any = None) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def _no_proxy_opener() -> urllib.request.OpenerDirector:
    return urllib.request.build_opener(urllib.request.ProxyHandler({}))


class GateBroker:
    """Thread-safe SSE broadcaster for live UI and desktop watcher events."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._subs: list[queue.Queue[dict[str, Any]]] = []

    def subscribe(self) -> queue.Queue[dict[str, Any]]:
        q: queue.Queue[dict[str, Any]] = queue.Queue(maxsize=64)
        with self._lock:
            self._subs.append(q)
        return q

    def unsubscribe(self, q: queue.Queue[dict[str, Any]]) -> None:
        with self._lock:
            if q in self._subs:
                self._subs.remove(q)

    def publish(self, event: dict[str, Any]) -> None:
        payload = dict(event)
        payload.setdefault("timestamp", utc_now())
        with self._lock:
            dead: list[queue.Queue[dict[str, Any]]] = []
            for q in self._subs:
                try:
                    q.put_nowait(payload)
                except queue.Full:
                    dead.append(q)
            for q in dead:
                self._subs.remove(q)


class GateStore:
    def __init__(self, data_dir: Path, books_root: Path, alert_dir: Path, broker: GateBroker | None = None) -> None:
        self.data_dir = data_dir
        self.actions_dir = data_dir / "actions"
        self.ephemeral_dir = data_dir / "ephemeral"
        self.audit_log = data_dir / "audit.jsonl"
        self.token_file = data_dir / ".human_token"
        self.books_root = books_root
        self.outbox_dir = books_root / "harness" / "state" / "outbox"
        self.portfolio_file = books_root / "harness" / "state" / "portfolio_kanban.json"
        self.pending_dir = alert_dir / "pending_approvals"
        self.resolved_dir = alert_dir / "resolved"
        self.broker = broker or GateBroker()
        self._lock = threading.Lock()
        self.ensure_dirs()

    def ensure_dirs(self) -> None:
        self.actions_dir.mkdir(parents=True, exist_ok=True)
        self.ephemeral_dir.mkdir(parents=True, exist_ok=True)
        try:
            os.chmod(self.ephemeral_dir, 0o700)
        except OSError:
            pass
        self.pending_dir.mkdir(parents=True, exist_ok=True)
        self.resolved_dir.mkdir(parents=True, exist_ok=True)

    def human_token(self) -> str:
        with self._lock:
            if self.token_file.is_file():
                tok = self.token_file.read_text(encoding="utf-8").strip()
                if len(tok) >= 32:
                    return tok
            tok = secrets.token_urlsafe(32)
            self.token_file.parent.mkdir(parents=True, exist_ok=True)
            fd, tmp_name = tempfile.mkstemp(prefix=".tok.", dir=str(self.token_file.parent))
            os.fchmod(fd, 0o600)
            with os.fdopen(fd, "w", encoding="utf-8") as fh:
                fh.write(tok + "\n")
                fh.flush()
                os.fsync(fh.fileno())
            os.replace(tmp_name, self.token_file)
            return tok

    def verify_human(self, cookie_val: str, header_val: str) -> bool:
        expected = self.human_token()
        return bool(cookie_val and header_val) and hmac.compare_digest(cookie_val, expected) and hmac.compare_digest(header_val, expected)

    def _audit(self, event: str, item_id: str, actor: str, extra: dict[str, Any] | None = None) -> None:
        entry = {"timestamp": utc_now(), "event": event, "id": item_id, "actor": actor, "host": HOST_ID}
        if extra:
            entry["meta"] = {k: v for k, v in extra.items() if not SECRET_KEY_HINT.search(k)}
        try:
            self.data_dir.mkdir(parents=True, exist_ok=True)
            with self.audit_log.open("a", encoding="utf-8") as fh:
                fcntl.flock(fh, fcntl.LOCK_EX)
                fh.write(json.dumps(entry, ensure_ascii=False) + "\n")
                fh.flush()
                fcntl.flock(fh, fcntl.LOCK_UN)
        except OSError:
            pass

    def _action_path(self, item_id: str) -> Path:
        sid = _safe_id(item_id)
        p = (self.actions_dir / f"{sid}.json").resolve()
        if p.parent != self.actions_dir.resolve():
            raise ValueError("Path escape")
        return p

    def _ephemeral_path(self, item_id: str) -> Path:
        sid = _safe_id(item_id)
        p = (self.ephemeral_dir / f"{sid}.json").resolve()
        if p.parent != self.ephemeral_dir.resolve():
            raise ValueError("Path escape")
        return p

    def _check_expiry(self, item: dict[str, Any]) -> dict[str, Any]:
        if item.get("status") not in OPEN_STATUSES:
            return item
        ttl = item.get("ttl_seconds")
        created = item.get("created_at")
        if not ttl or not created:
            return item
        try:
            created_dt = datetime.datetime.fromisoformat(created.replace("Z", "+00:00"))
            age = (datetime.datetime.now(datetime.timezone.utc) - created_dt).total_seconds()
            if age > float(ttl):
                item["status"] = "expired"
                item["resolved_at"] = utc_now()
                item["resolution_note"] = f"Expired after {ttl}s TTL"
                atomic_write_json(self._action_path(item["id"]), item)
                self._audit("action_expired", item["id"], "system")
        except Exception:
            pass
        return item

    def list_actions(self, *, status: str = "", item_type: str = "", urgency: str = "", agent_id: str = "", project: str = "") -> list[dict[str, Any]]:
        out: list[dict[str, Any]] = []
        for p in sorted(self.actions_dir.glob("*.json")):
            if p.name.startswith("."):
                continue
            item = read_json(p)
            if not isinstance(item, dict) or not item.get("id"):
                continue
            item = self._check_expiry(item)
            if status and item.get("status") != status:
                continue
            if item_type and item.get("type") != item_type:
                continue
            if urgency and item.get("urgency") != urgency:
                continue
            if agent_id and item.get("agent_id") != agent_id:
                continue
            if project and item.get("project") != project and item.get("book_slug") != project:
                continue
            out.append(item)
        out.sort(key=lambda x: (
            0 if x.get("status") in OPEN_STATUSES else 1,
            URGENCY_RANK.get(str(x.get("urgency", "normal")), 3),
            x.get("created_at", ""),
        ))
        return out

    def get_action(self, item_id: str) -> dict[str, Any] | None:
        p = self._action_path(item_id)
        item = read_json(p)
        if not isinstance(item, dict):
            return None
        return self._check_expiry(item)

    def create_action(self, payload: dict[str, Any]) -> dict[str, Any]:
        title = str(payload.get("title") or "").strip()
        if not title:
            raise ValueError("title is required")
        item_type = str(payload.get("type") or "manual").strip().lower()
        if item_type not in VALID_TYPES:
            raise ValueError(f"Invalid type {item_type!r}; expected one of {sorted(VALID_TYPES)}")
        urgency = str(payload.get("urgency") or "normal").strip().lower()
        if urgency not in VALID_URGENCIES:
            urgency = "normal"

        description = str(payload.get("description") or payload.get("summary") or "").strip()
        why = str(payload.get("why") or payload.get("context") or "").strip()
        instructions = str(payload.get("instructions") or "").strip()
        what_to_return = str(payload.get("what_to_return") or payload.get("expected_input") or "").strip()
        next_step = str(payload.get("next_step") or "").strip()
        steps = [str(s).strip() for s in (payload.get("steps") if isinstance(payload.get("steps"), list) else []) if str(s).strip()]
        raw_artifacts = payload.get("artifacts") if isinstance(payload.get("artifacts"), list) else []
        artifacts = [
            a if isinstance(a, dict) else {"label": str(a), "url": str(a)}
            for a in raw_artifacts if a
        ]

        # Reject contextless popups so the human is never dropped into a blank gate.
        if urgency in ("immediate", "critical", "high") and not (description or why or instructions or steps):
            raise ValueError(
                "High/immediate gates require actionable context: provide at least one of "
                "why, description, instructions, or steps."
            )

        slug = re.sub(r"[^a-z0-9]+", "-", title.lower()).strip("-")[:24] or "gate"
        item_id = f"gate-{slug}-{secrets.token_hex(4)}"
        now = utc_now()
        fields = payload.get("fields") if isinstance(payload.get("fields"), list) else []
        ttl = payload.get("ttl_seconds")
        ttl_int = int(ttl) if ttl not in (None, "", 0) else None

        record: dict[str, Any] = {
            "id": item_id,
            "title": title,
            "type": item_type,
            "urgency": urgency,
            "status": "pending",
            "agent_id": str(payload.get("agent_id") or "agent").strip(),
            "project": str(payload.get("project") or payload.get("book_slug") or "").strip(),
            "book_slug": str(payload.get("book_slug") or "").strip(),
            "why": why,
            "description": description,
            "instructions": instructions,
            "what_to_return": what_to_return,
            "next_step": next_step,
            "artifacts": artifacts,
            "url": str(payload.get("url") or "").strip(),
            "command": str(payload.get("command") or "").strip(),
            "diff_preview": payload.get("diff_preview"),
            "steps": steps,
            "fields": fields,
            "required_by": str(payload.get("required_by") or "").strip(),
            "ttl_seconds": ttl_int,
            "metadata": payload.get("metadata") if isinstance(payload.get("metadata"), dict) else {},
            "created_at": now,
            "created_by_host": HOST_ID,
            "updated_at": now,
            "resolved_at": None,
            "resolved_by": None,
            "resolution_note": "",
            "responses": {},
            "checked_steps": [],
            "has_secret_response": False,
            "secret_consumed": False,
            "gate_url": f"{GATE_URL}/?gate={item_id}",
        }
        atomic_write_json(self._action_path(item_id), record)
        self._audit("action_created", item_id, record["agent_id"], {"type": item_type, "urgency": urgency, "title": title})
        notify_summary = why or description or instructions or (f"Step 1: {steps[0]}" if steps else "")
        self.broker.publish({
            "type": "action_created",
            "id": item_id,
            "title": title,
            "summary": notify_summary[:280],
            "why": why[:280],
            "step_count": len(steps),
            "what_to_return": what_to_return[:200],
            "action_type": item_type,
            "urgency": urgency,
            "agent_id": record["agent_id"],
            "url": record["url"],
            "gate_url": record["gate_url"],
            "notify": bool(payload.get("notify", True)),
        })
        return record

    def resolve_action(
        self,
        item_id: str,
        decision: str,
        *,
        actor: str = "human",
        note: str = "",
        responses: dict[str, Any] | None = None,
        secret_responses: dict[str, Any] | None = None,
        checked_steps: list[int] | None = None,
    ) -> dict[str, Any]:
        p = self._action_path(item_id)
        item = read_json(p)
        if not isinstance(item, dict):
            raise FileNotFoundError(f"Action not found: {item_id}")
        status_map = {
            "approve": "approved",
            "reject": "rejected",
            "complete": "completed",
            "defer": "deferred",
            "cancel": "cancelled",
        }
        if decision not in status_map:
            raise ValueError(f"Invalid decision: {decision}")
        now = utc_now()
        item["status"] = status_map[decision]
        item["updated_at"] = now
        if decision != "defer":
            item["resolved_at"] = now
            item["resolved_by"] = actor
        if note:
            item["resolution_note"] = str(note)
        if isinstance(responses, dict) and responses:
            clean_resp = {}
            secret_overflow = dict(secret_responses or {})
            for k, v in responses.items():
                if SECRET_KEY_HINT.search(str(k)):
                    secret_overflow[str(k)] = str(v)
                else:
                    clean_resp[str(k)] = v
            item["responses"] = clean_resp
            secret_responses = secret_overflow
        if isinstance(checked_steps, list):
            item["checked_steps"] = [int(i) for i in checked_steps]
        if isinstance(secret_responses, dict) and secret_responses:
            atomic_write_json(
                self._ephemeral_path(item_id),
                {"id": item_id, "created_at": now, "secrets": secret_responses},
                mode=0o600,
            )
            item["has_secret_response"] = True
            item["secret_consumed"] = False
            secret_keys = sorted(secret_responses.keys())
        else:
            secret_keys = []

        atomic_write_json(p, item)
        self._audit(
            f"action_{status_map[decision]}",
            item_id,
            actor,
            {"note_len": len(note or ""), "response_keys": sorted((item.get("responses") or {}).keys()), "secret_keys": secret_keys},
        )
        self.broker.publish({"type": "action_updated", "id": item_id, "status": item["status"]})
        return item

    def pickup_secret(self, item_id: str, actor: str = "agent") -> dict[str, Any]:
        ep = self._ephemeral_path(item_id)
        if not ep.is_file():
            return {"ok": False, "error": "No unconsumed secret for this gate"}
        data = read_json(ep) or {}
        try:
            ep.unlink()
        except OSError:
            pass
        item = self.get_action(item_id)
        if item:
            item["secret_consumed"] = True
            item["updated_at"] = utc_now()
            atomic_write_json(self._action_path(item_id), item)
        self._audit("secret_picked_up", item_id, actor, {"secret_keys": sorted((data.get("secrets") or {}).keys())})
        self.broker.publish({"type": "action_updated", "id": item_id, "secret_consumed": True})
        return {"ok": True, "id": item_id, "secrets": data.get("secrets") or {}}

    def request_open(self, item_id: str = "") -> dict[str, Any]:
        target_url = f"{GATE_URL}/?gate={_safe_id(item_id)}" if item_id else GATE_URL
        self.broker.publish({"type": "gate_open", "id": item_id, "gate_url": target_url, "urgency": "immediate"})
        return {"ok": True, "id": item_id, "gate_url": target_url}

    # --- Books Factory Outbox & Portfolio adapters ---
    def _find_outbox_file(self, item_id: str) -> Path | None:
        sid = _safe_id(item_id)
        for cat in ("listings", "marketing", "emails"):
            p = self.outbox_dir / cat / f"{sid}.json"
            if p.is_file():
                return p
        return None

    def list_outbox(self) -> list[dict[str, Any]]:
        items: list[dict[str, Any]] = []
        if not self.outbox_dir.is_dir():
            return items
        for cat in ("listings", "marketing", "emails"):
            cat_dir = self.outbox_dir / cat
            if not cat_dir.is_dir():
                continue
            for p in sorted(cat_dir.glob("*.json")):
                if p.name.startswith("."):
                    continue
                data = read_json(p)
                if isinstance(data, dict):
                    data.setdefault("item_id", p.stem)
                    data.setdefault("category", cat)
                    items.append(data)
        items.sort(key=lambda x: (0 if str(x.get("status", "")).startswith("pending") else 1, x.get("created_at", "")))
        return items

    def get_outbox_item(self, item_id: str) -> dict[str, Any] | None:
        p = self._find_outbox_file(item_id)
        return read_json(p) if p else None

    def decide_outbox(self, item_id: str, decision: str, reason: str = "") -> dict[str, Any]:
        p = self._find_outbox_file(item_id)
        if not p:
            raise FileNotFoundError(f"Outbox item not found: {item_id}")
        data = read_json(p)
        if not isinstance(data, dict):
            raise ValueError("Invalid outbox JSON")
        now = utc_now()
        if decision == "approve":
            data["status"] = "approved"
            data["approved_at"] = now
            data["approved_by_host"] = HOST_ID
            data["dispatch_status"] = data.get("dispatch_status") or "approved_local_no_webhook"
        elif decision == "reject":
            data["status"] = "rejected"
            data["rejected_at"] = now
            data["rejected_by_host"] = HOST_ID
            data["rejection_reason"] = reason
            data["dispatch_status"] = "rejected_local"
        else:
            raise ValueError(f"Invalid decision: {decision}")
        atomic_write_json(p, data)
        self._audit(f"outbox_{data['status']}", item_id, "human", {"channel": data.get("channel")})
        self.broker.publish({"type": "outbox_updated", "id": item_id, "status": data["status"]})
        return data

    def get_portfolio(self) -> dict[str, Any]:
        data = read_json(self.portfolio_file, {"books": {}})
        return data if isinstance(data, dict) else {"books": {}}

    # --- Legacy pending_approvals A2UI card adapter ---
    def list_pending_cards(self) -> list[dict[str, Any]]:
        cards: list[dict[str, Any]] = []
        if not self.pending_dir.is_dir():
            return cards
        for p in sorted(self.pending_dir.glob("card-*.json")):
            if p.stat().st_size == 0:
                continue
            data = read_json(p)
            if isinstance(data, dict):
                data.setdefault("card_id", p.stem)
                data["_filename"] = p.name
                cards.append(data)
        return cards

    def decide_pending_card(self, card_id: str, decision: str) -> dict[str, Any]:
        sid = _safe_id(card_id)
        candidates = [self.pending_dir / f"{sid}.json", self.pending_dir / f"{sid}"]
        target = next((c for c in candidates if c.is_file()), None)
        if not target:
            raise FileNotFoundError(f"Card not found: {card_id}")
        data = read_json(target) or {"card_id": sid}
        data["status"] = "approved" if decision == "approve" else "rejected"
        data["resolved_at"] = utc_now()
        data["resolved_by_host"] = HOST_ID
        atomic_write_json(self.resolved_dir / target.name, data)
        target.unlink(missing_ok=True)
        self._audit(f"card_{data['status']}", sid, "human")
        self.broker.publish({"type": "pending_updated", "id": sid, "status": data["status"]})
        return data

    def health(self) -> dict[str, Any]:
        actions = self.list_actions()
        open_actions = [a for a in actions if a.get("status") in OPEN_STATUSES]
        outbox_open = [o for o in self.list_outbox() if str(o.get("status", "")).startswith("pending")]
        cards = self.list_pending_cards()
        return {
            "status": "ok",
            "service": "nfp-gate",
            "host": HOST_ID,
            "gui_url": GATE_URL,
            "open_actions": len(open_actions),
            "urgent_actions": sum(1 for a in open_actions if a.get("urgency") in ("immediate", "critical", "high")),
            "pending_outbox": len(outbox_open),
            "pending_cards": len(cards),
        }


def notify_side_effects(record: dict[str, Any]) -> None:
    """Best-effort ntfy push + Starvox-64 speech for urgent gates (never raises)."""
    urgency = record.get("urgency", "normal")
    if urgency not in ("immediate", "critical", "high"):
        return
    title = f"[NFP Gate · {urgency.upper()}] {record.get('title', 'Action Required')}"
    parts = []
    if record.get("why"):
        parts.append(f"Why: {record['why']}")
    if record.get("description"):
        parts.append(record["description"])
    if record.get("instructions"):
        parts.append(f"Instructions: {record['instructions']}")
    steps = record.get("steps") or []
    if steps:
        parts.append("Steps:\n" + "\n".join(f"  {i+1}. {s}" for i, s in enumerate(steps[:6])))
    if record.get("what_to_return"):
        parts.append(f"Provide: {record['what_to_return']}")
    parts.append(f"Open: {record.get('gate_url', GATE_URL)}")
    body = "\n\n".join(parts).strip()
    try:
        req = urllib.request.Request(
            NTFY_URL,
            data=body.encode("utf-8"),
            headers={"Title": title, "Priority": "high" if urgency in ("immediate", "critical") else "default", "Tags": "warning,bell"},
            method="POST",
        )
        with _no_proxy_opener().open(req, timeout=2.5):
            pass
    except Exception:
        pass
    if urgency in ("immediate", "critical") and os.path.isfile(STARVOX_BIN) and os.access(STARVOX_BIN, os.X_OK):
        why_snip = (record.get("why") or record.get("description") or "").strip()[:110]
        spoken = f"Human action required. {record.get('title', '')}. {why_snip}".strip()[:220]
        try:
            subprocess.Popen([STARVOX_BIN, "speak", spoken], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
        except OSError:
            pass


def make_handler(store: GateStore, port: int) -> type[BaseHTTPRequestHandler]:
    html_path = STATIC_DIR / "index.html"

    class GateHandler(BaseHTTPRequestHandler):
        def log_message(self, fmt: str, *args: Any) -> None:
            sys.stderr.write(f"[nfp-gate] {self.address_string()} - {fmt % args}\n")

        def _send_json(self, code: int, body: dict[str, Any], extra_headers: dict[str, str] | None = None) -> None:
            raw = json.dumps(body, ensure_ascii=False).encode("utf-8")
            self.send_response(code)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(raw)))
            self.send_header("Cache-Control", "no-store")
            if extra_headers:
                for k, v in extra_headers.items():
                    self.send_header(k, v)
            self.end_headers()
            self.wfile.write(raw)

        def _read_json(self) -> dict[str, Any]:
            length = int(self.headers.get("Content-Length") or "0")
            if length == 0:
                return {}
            if length < 0 or length > 2 * 1024 * 1024:
                raise ValueError("Payload too large")
            raw = self.rfile.read(length)
            data = json.loads(raw.decode("utf-8"))
            if not isinstance(data, dict):
                raise ValueError("JSON object expected")
            return data

        def _require_human(self) -> bool:
            cookie_hdr = self.headers.get("Cookie") or ""
            jar = http.cookies.SimpleCookie()
            try:
                jar.load(cookie_hdr)
            except http.cookies.CookieError:
                pass
            c_val = jar["nfp_gate_session"].value if "nfp_gate_session" in jar else ""
            h_val = self.headers.get("X-Gate-CSRF") or ""
            if not store.verify_human(c_val, h_val):
                self._send_json(HTTPStatus.FORBIDDEN, {"error": "Human browser session + CSRF token required"})
                return False
            return True

        def _serve_index(self) -> None:
            if not html_path.is_file():
                self._send_json(HTTPStatus.INTERNAL_SERVER_ERROR, {"error": "index.html missing"})
                return
            token = store.human_token()
            html = html_path.read_text(encoding="utf-8").replace("__NFP_GATE_CSRF__", token)
            raw = html.encode("utf-8")
            self.send_response(HTTPStatus.OK)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(raw)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("Set-Cookie", f"nfp_gate_session={token}; HttpOnly; SameSite=Strict; Path=/")
            self.send_header("X-Frame-Options", "DENY")
            self.end_headers()
            self.wfile.write(raw)

        def _serve_sse(self) -> None:
            self.send_response(HTTPStatus.OK)
            self.send_header("Content-Type", "text/event-stream")
            self.send_header("Cache-Control", "no-cache")
            self.send_header("Connection", "keep-alive")
            self.end_headers()
            q = store.broker.subscribe()
            try:
                self.wfile.write(f"data: {json.dumps({'type': 'connected'})}\n\n".encode("utf-8"))
                self.wfile.flush()
                while True:
                    try:
                        ev = q.get(timeout=15)
                        self.wfile.write(f"data: {json.dumps(ev, ensure_ascii=False)}\n\n".encode("utf-8"))
                        self.wfile.flush()
                    except queue.Empty:
                        self.wfile.write(b": keepalive\n\n")
                        self.wfile.flush()
            except (BrokenPipeError, ConnectionResetError, OSError):
                pass
            finally:
                store.broker.unsubscribe(q)

        def do_GET(self) -> None:
            parsed = urllib.parse.urlparse(self.path)
            path = parsed.path
            qs = urllib.parse.parse_qs(parsed.query)
            try:
                if path == "/" or path == "/index.html":
                    self._serve_index()
                elif path in ("/health", "/api/health"):
                    h = store.health()
                    h["port"] = port
                    self._send_json(HTTPStatus.OK, h)
                elif path == "/api/events":
                    self._serve_sse()
                elif path == "/api/actions":
                    items = store.list_actions(
                        status=(qs.get("status") or [""])[0],
                        item_type=(qs.get("type") or [""])[0],
                        urgency=(qs.get("urgency") or [""])[0],
                        agent_id=(qs.get("agent_id") or [""])[0],
                        project=(qs.get("project") or [""])[0],
                    )
                    self._send_json(HTTPStatus.OK, {"actions": items})
                elif re.match(r"^/api/actions/[^/]+/pickup$", path):
                    item_id = urllib.parse.unquote(path.split("/")[3])
                    actor = (qs.get("actor") or ["agent"])[0]
                    res = store.pickup_secret(item_id, actor=actor)
                    self._send_json(HTTPStatus.OK if res.get("ok") else HTTPStatus.NOT_FOUND, res)
                elif path.startswith("/api/actions/"):
                    item_id = urllib.parse.unquote(path.split("/", 3)[3])
                    item = store.get_action(item_id)
                    if not item:
                        self._send_json(HTTPStatus.NOT_FOUND, {"error": "Not found"})
                    else:
                        self._send_json(HTTPStatus.OK, {"action": item})
                elif path == "/api/outbox":
                    self._send_json(HTTPStatus.OK, {"items": store.list_outbox()})
                elif path.startswith("/api/outbox/"):
                    item_id = urllib.parse.unquote(path.split("/", 3)[3])
                    item = store.get_outbox_item(item_id)
                    if not item:
                        self._send_json(HTTPStatus.NOT_FOUND, {"error": "Not found"})
                    else:
                        self._send_json(HTTPStatus.OK, {"item": item})
                elif path == "/api/portfolio":
                    self._send_json(HTTPStatus.OK, {"portfolio": store.get_portfolio()})
                elif path == "/favicon.ico":
                    self.send_response(HTTPStatus.NO_CONTENT)
                    self.end_headers()
                elif path == "/api/pending":
                    self._send_json(HTTPStatus.OK, {"cards": store.list_pending_cards()})
                else:
                    self._send_json(HTTPStatus.NOT_FOUND, {"error": "Unknown route"})
            except ValueError as exc:
                self._send_json(HTTPStatus.BAD_REQUEST, {"error": str(exc)})
            except Exception as exc:
                self._send_json(HTTPStatus.INTERNAL_SERVER_ERROR, {"error": str(exc)})

        def do_HEAD(self) -> None:
            parsed = urllib.parse.urlparse(self.path)
            if parsed.path in ("/", "/index.html", "/health", "/api/health"):
                self.send_response(HTTPStatus.OK)
                self.end_headers()
            else:
                self.send_response(HTTPStatus.NOT_FOUND)
                self.end_headers()

        def do_POST(self) -> None:
            parsed = urllib.parse.urlparse(self.path)
            path = parsed.path
            try:
                body = self._read_json()
                if path == "/api/actions":
                    record = store.create_action(body)
                    if body.get("notify", True):
                        threading.Thread(target=notify_side_effects, args=(record,), daemon=True).start()
                    self._send_json(HTTPStatus.CREATED, {"action": record})
                elif path == "/api/open":
                    self._send_json(HTTPStatus.OK, store.request_open(str(body.get("id") or "")))
                elif path == "/api/open-external":
                    if not self._require_human():
                        return
                    target_url = str(body.get("url") or "").strip()
                    if not re.match(r"^https?://", target_url, re.I):
                        self._send_json(HTTPStatus.BAD_REQUEST, {"error": "Only http/https URLs allowed"})
                        return
                    opener_bin = shutil.which("xdg-open") or "/run/current-system/sw/bin/xdg-open"
                    env = dict(os.environ)
                    env.setdefault("DISPLAY", ":0")
                    env.setdefault("WAYLAND_DISPLAY", "wayland-0")
                    user_bin = f"/etc/profiles/per-user/{os.environ.get('USER') or Path.home().name}/bin"
                    env["PATH"] = f"{user_bin}:/run/current-system/sw/bin:{env.get('PATH', '')}"
                    subprocess.Popen([opener_bin, target_url], env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
                    self._send_json(HTTPStatus.OK, {"ok": True, "url": target_url})
                elif m := re.match(r"^/api/actions/([^/]+)/cancel$", path):
                    item_id = urllib.parse.unquote(m.group(1))
                    rec = store.resolve_action(item_id, "cancel", actor=str(body.get("agent_id") or "agent"), note=str(body.get("reason") or ""))
                    self._send_json(HTTPStatus.OK, {"action": rec})
                elif m := re.match(r"^/api/actions/([^/]+)/(approve|reject|complete|defer)$", path):
                    if not self._require_human():
                        return
                    item_id = urllib.parse.unquote(m.group(1))
                    act = m.group(2)
                    rec = store.resolve_action(
                        item_id,
                        act,
                        actor="human",
                        note=str(body.get("note") or body.get("reason") or ""),
                        responses=body.get("responses") if isinstance(body.get("responses"), dict) else None,
                        secret_responses=body.get("secret_responses") if isinstance(body.get("secret_responses"), dict) else None,
                        checked_steps=body.get("checked_steps") if isinstance(body.get("checked_steps"), list) else None,
                    )
                    self._send_json(HTTPStatus.OK, {"action": rec})
                elif m := re.match(r"^/api/outbox/([^/]+)/(approve|reject)$", path):
                    if not self._require_human():
                        return
                    item_id = urllib.parse.unquote(m.group(1))
                    rec = store.decide_outbox(item_id, m.group(2), reason=str(body.get("reason") or ""))
                    self._send_json(HTTPStatus.OK, {"item": rec})
                elif m := re.match(r"^/api/pending/([^/]+)/decide$", path):
                    if not self._require_human():
                        return
                    card_id = urllib.parse.unquote(m.group(1))
                    dec = str(body.get("decision") or "reject")
                    rec = store.decide_pending_card(card_id, dec)
                    self._send_json(HTTPStatus.OK, {"card": rec})
                else:
                    self._send_json(HTTPStatus.NOT_FOUND, {"error": "Unknown route"})
            except FileNotFoundError as exc:
                self._send_json(HTTPStatus.NOT_FOUND, {"error": str(exc)})
            except ValueError as exc:
                self._send_json(HTTPStatus.BAD_REQUEST, {"error": str(exc)})
            except Exception as exc:
                self._send_json(HTTPStatus.INTERNAL_SERVER_ERROR, {"error": str(exc)})

    return GateHandler


# --- HTTP client helpers used by CLI & MCP ---
def _http_call(method: str, path: str, body: dict[str, Any] | None = None, base_url: str = GATE_URL, timeout: float = 10.0) -> dict[str, Any]:
    url = base_url.rstrip("/") + path
    data = json.dumps(body).encode("utf-8") if body is not None else None
    headers = {"Content-Type": "application/json"} if data is not None else {}
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    with _no_proxy_opener().open(req, timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8"))


# --- MCP stdio server ---
MCP_TOOLS: list[dict[str, Any]] = [
    {
        "name": "gui_status",
        "description": "Discovery alias compatible with Books Factory GUI: returns nfp-gate URL and live health counts.",
        "inputSchema": {"type": "object", "properties": {}},
    },
    {
        "name": "gate_status",
        "description": "Check nfp-gate health, URL, and pending counts by urgency/source.",
        "inputSchema": {"type": "object", "properties": {}},
    },
    {
        "name": "gate_list",
        "description": "List staged human review gates, Books outbox items, and legacy alert cards.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "status": {"type": "string", "description": "Filter actions by status (pending, completed, approved, rejected, deferred, cancelled)."},
                "type": {"type": "string", "description": "Filter actions by type (manual, kyc, registration, captcha, capital, approval, input, command, artifact)."},
                "project": {"type": "string", "description": "Filter actions by project or book_slug."},
            },
        },
    },
    {
        "name": "gate_request",
        "description": (
            "Stage a required human action or approval gate. Always provide clear context so the human knows "
            "exactly what to do (why, instructions/description, actionable steps, url, what_to_return, next_step). "
            "High/immediate gates reject empty/contextless requests and automatically pop up the WebUI on the desktop, "
            "push ntfy to chopper, and speak via starvox-64."
        ),
        "inputSchema": {
            "type": "object",
            "required": ["title", "type"],
            "properties": {
                "title": {"type": "string"},
                "type": {"type": "string", "enum": sorted(VALID_TYPES)},
                "urgency": {"type": "string", "enum": sorted(VALID_URGENCIES), "default": "high"},
                "why": {"type": "string", "description": "Why human hands are needed and what workflow is blocked."},
                "description": {"type": "string", "description": "Short summary of the request."},
                "instructions": {"type": "string", "description": "Detailed actionable instructions for the human."},
                "what_to_return": {"type": "string", "description": "What confirmation ID, answer, or artifact to submit back."},
                "next_step": {"type": "string", "description": "What the agent will do automatically once resolved."},
                "artifacts": {"type": "array", "description": "Reference links/files [{label, url}].", "items": {"type": "object"}},
                "agent_id": {"type": "string"},
                "project": {"type": "string"},
                "book_slug": {"type": "string"},
                "url": {"type": "string", "description": "External link (e.g. KYC verification or registration portal)."},
                "command": {"type": "string", "description": "Command preview shown to the human (never auto-executed without approval)."},
                "steps": {"type": "array", "items": {"type": "string"}, "description": "Ordered checkable action steps."},
                "fields": {"type": "array", "items": {"type": "object"}, "description": "Structured form fields [{name, label, type, secret, required, placeholder}]."},
                "required_by": {"type": "string"},
                "ttl_seconds": {"type": "integer"},
                "notify": {"type": "boolean", "default": True},
            },
        },
    },
    {
        "name": "gate_wait",
        "description": "Wait (poll) for a human gate to leave open state, returning its resolution or timeout.",
        "inputSchema": {
            "type": "object",
            "required": ["id"],
            "properties": {
                "id": {"type": "string"},
                "timeout_seconds": {"type": "integer", "default": 120},
                "poll_seconds": {"type": "number", "default": 2.0},
            },
        },
    },
    {
        "name": "gate_open",
        "description": "Ask the desktop watcher to immediately bring up and focus the nfp-gate WebUI (optionally focused on one gate id).",
        "inputSchema": {
            "type": "object",
            "properties": {"id": {"type": "string"}},
        },
    },
    {
        "name": "gate_cancel",
        "description": "Cancel/withdraw a pending gate you staged.",
        "inputSchema": {
            "type": "object",
            "required": ["id"],
            "properties": {
                "id": {"type": "string"},
                "agent_id": {"type": "string"},
                "reason": {"type": "string"},
            },
        },
    },
    {
        "name": "gate_pickup_secret",
        "description": "One-time retrieval of masked secret fields entered by the human for a resolved gate (deleted immediately upon read).",
        "inputSchema": {
            "type": "object",
            "required": ["id"],
            "properties": {"id": {"type": "string"}, "actor": {"type": "string"}},
        },
    },
]


def _mcp_dispatch_tool(name: str, args: dict[str, Any]) -> dict[str, Any]:
    if name in ("gui_status", "gate_status"):
        try:
            health = _http_call("GET", "/api/health", timeout=3.0)
            return {"gui_url": GATE_URL, "healthy": True, "health": health}
        except Exception as exc:
            return {"gui_url": GATE_URL, "healthy": False, "error": str(exc)}
    if name == "gate_list":
        qs = urllib.parse.urlencode({k: v for k, v in args.items() if v})
        actions = _http_call("GET", f"/api/actions?{qs}" if qs else "/api/actions")
        outbox = _http_call("GET", "/api/outbox")
        pending = _http_call("GET", "/api/pending")
        return {"actions": actions.get("actions", []), "outbox": outbox.get("items", []), "pending_cards": pending.get("cards", [])}
    if name == "gate_request":
        return _http_call("POST", "/api/actions", args)
    if name == "gate_wait":
        item_id = _safe_id(str(args["id"]))
        timeout_s = float(args.get("timeout_seconds", 120))
        poll_s = max(0.25, float(args.get("poll_seconds", 2.0)))
        deadline = time.monotonic() + timeout_s
        while True:
            rec = _http_call("GET", f"/api/actions/{urllib.parse.quote(item_id)}").get("action") or {}
            if rec.get("status") not in OPEN_STATUSES:
                return {"resolved": True, "action": rec}
            if time.monotonic() >= deadline:
                return {"resolved": False, "timed_out": True, "action": rec}
            time.sleep(poll_s)
    if name == "gate_open":
        return _http_call("POST", "/api/open", {"id": str(args.get("id") or "")})
    if name == "gate_cancel":
        item_id = _safe_id(str(args["id"]))
        return _http_call("POST", f"/api/actions/{urllib.parse.quote(item_id)}/cancel", args)
    if name == "gate_pickup_secret":
        item_id = _safe_id(str(args["id"]))
        actor = urllib.parse.quote(str(args.get("actor") or "agent"))
        return _http_call("GET", f"/api/actions/{urllib.parse.quote(item_id)}/pickup?actor={actor}")
    raise ValueError(f"Unknown tool: {name}")


def run_mcp() -> int:
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            msg = json.loads(line)
        except json.JSONDecodeError:
            continue
        mid = msg.get("id")
        method = msg.get("method", "")
        params = msg.get("params") or {}
        if method == "initialize":
            resp = {
                "jsonrpc": "2.0",
                "id": mid,
                "result": {
                    "protocolVersion": "2024-11-05",
                    "capabilities": {"tools": {}},
                    "serverInfo": {"name": "nfp-gate", "version": "1.0.0"},
                },
            }
        elif method == "notifications/initialized":
            continue
        elif method == "tools/list":
            resp = {"jsonrpc": "2.0", "id": mid, "result": {"tools": MCP_TOOLS}}
        elif method == "tools/call":
            try:
                out = _mcp_dispatch_tool(params.get("name", ""), params.get("arguments") or {})
                resp = {
                    "jsonrpc": "2.0",
                    "id": mid,
                    "result": {"content": [{"type": "text", "text": json.dumps(out, indent=2)}], "isError": False},
                }
            except Exception as exc:
                resp = {
                    "jsonrpc": "2.0",
                    "id": mid,
                    "result": {"content": [{"type": "text", "text": json.dumps({"error": str(exc)})}], "isError": True},
                }
        else:
            if mid is None:
                continue
            resp = {"jsonrpc": "2.0", "id": mid, "error": {"code": -32601, "message": f"Method not found: {method}"}}
        sys.stdout.write(json.dumps(resp) + "\n")
        sys.stdout.flush()
    return 0


def run_self_test() -> int:
    tmp = Path(tempfile.mkdtemp(prefix="nfp-gate-selftest-"))
    try:
        books = tmp / "books"
        outbox_l = books / "harness/state/outbox/listings"
        outbox_l.mkdir(parents=True)
        atomic_write_json(outbox_l / "demo_listings_1.json", {
            "item_id": "demo_listings_1",
            "book_slug": "demo",
            "category": "listings",
            "channel": "gumroad",
            "action_type": "publish_release",
            "status": "pending_approval",
            "payload": {"book_slug": "demo"},
            "created_at": utc_now(),
        })
        atomic_write_json(books / "harness/state/portfolio_kanban.json", {"books": {"demo": {"slug": "demo", "title": "Demo", "state": "gtm-staged", "chapters": {"01.md": "draft"}, "platforms": ["gumroad"]}}})
        alerts = tmp / "alerts"
        (alerts / "pending_approvals").mkdir(parents=True)
        atomic_write_json(alerts / "pending_approvals/card-test1.json", {"card_id": "card-test1", "title": "Test card", "summary": "hi", "risk_level": "high", "source_agent": "pi"})

        store = GateStore(tmp / "gate", books, alerts)
        srv = ThreadingHTTPServer(("127.0.0.1", 0), make_handler(store, 0))
        port = srv.server_address[1]
        base = f"http://127.0.0.1:{port}"
        t = threading.Thread(target=srv.serve_forever, daemon=True)
        t.start()
        try:
            # 1. Health + discovery
            h = _http_call("GET", "/api/health", base_url=base)
            assert h["status"] == "ok" and h["pending_outbox"] == 1 and h["pending_cards"] == 1, h

            # 2a. Contextless immediate gate MUST be rejected with 400
            try:
                _http_call("POST", "/api/actions", {"title": "Bare Popup", "type": "kyc", "urgency": "immediate", "notify": False}, base_url=base)
                raise AssertionError("Contextless immediate gate should be rejected!")
            except urllib.error.HTTPError as e:
                assert e.code == 400, f"Expected 400, got {e.code}"

            # 2b. Agent creates actionable KYC action with full context
            created = _http_call("POST", "/api/actions", {
                "title": "Complete Test KYC",
                "type": "kyc",
                "urgency": "immediate",
                "why": "Payouts are blocked pending verification",
                "description": "Verify identity on portal",
                "instructions": "Upload ID and copy the confirmation number.",
                "what_to_return": "Confirmation ID",
                "next_step": "Agent resumes payout setup automatically",
                "url": "https://example.com/kyc",
                "steps": ["Step 1", "Step 2"],
                "fields": [{"name": "api_key", "label": "API Key", "secret": True}],
                "agent_id": "self-test",
                "notify": False,
            }, base_url=base)["action"]
            assert created["why"] and created["instructions"] and created["what_to_return"] and created["next_step"]
            gid = created["id"]

            # 3. Agent CANNOT self-approve / self-complete (must return 403)
            try:
                _http_call("POST", f"/api/actions/{gid}/complete", {"note": "hack"}, base_url=base)
                raise AssertionError("Agent unexpectedly bypassed CSRF human-only guard!")
            except urllib.error.HTTPError as e:
                assert e.code == 403, f"Expected 403, got {e.code}"

            # 4. Human loads GET / -> receives cookie + CSRF token
            with _no_proxy_opener().open(base + "/", timeout=5) as r:
                html = r.read().decode("utf-8")
                set_cookie = r.headers.get("Set-Cookie", "")
            m = re.search(r'name="nfp-gate-csrf" content="([^"]+)"', html)
            assert m, "CSRF meta tag missing"
            csrf = m.group(1)
            cookie = set_cookie.split(";", 1)[0]

            # 5. Human completes KYC with masked secret
            req = urllib.request.Request(
                f"{base}/api/actions/{gid}/complete",
                data=json.dumps({
                    "note": "done-123",
                    "checked_steps": [0, 1],
                    "responses": {"conf_id": "KYC-999"},
                    "secret_responses": {"api_key": "super-secret-value"},
                }).encode("utf-8"),
                headers={"Content-Type": "application/json", "Cookie": cookie, "X-Gate-CSRF": csrf},
                method="POST",
            )
            with _no_proxy_opener().open(req, timeout=5) as r:
                done = json.loads(r.read().decode("utf-8"))["action"]
            assert done["status"] == "completed" and done["has_secret_response"] is True and done["secret_consumed"] is False
            assert "super-secret-value" not in store.audit_log.read_text(encoding="utf-8"), "Secret leaked into audit log!"

            # 6. One-time secret pickup works once, then 404
            p1 = _http_call("GET", f"/api/actions/{gid}/pickup?actor=self-test", base_url=base)
            assert p1["ok"] and p1["secrets"]["api_key"] == "super-secret-value"
            try:
                _http_call("GET", f"/api/actions/{gid}/pickup?actor=self-test", base_url=base)
                raise AssertionError("Secret pickup should be one-time only")
            except urllib.error.HTTPError as e:
                assert e.code == 404

            # 7. Human approves outbox + pending card
            req_ob = urllib.request.Request(
                f"{base}/api/outbox/demo_listings_1/approve",
                data=b"{}",
                headers={"Content-Type": "application/json", "Cookie": cookie, "X-Gate-CSRF": csrf},
                method="POST",
            )
            with _no_proxy_opener().open(req_ob, timeout=5) as r:
                assert json.loads(r.read().decode("utf-8"))["item"]["status"] == "approved"
            req_pc = urllib.request.Request(
                f"{base}/api/pending/card-test1/decide",
                data=json.dumps({"decision": "approve"}).encode("utf-8"),
                headers={"Content-Type": "application/json", "Cookie": cookie, "X-Gate-CSRF": csrf},
                method="POST",
            )
            with _no_proxy_opener().open(req_pc, timeout=5) as r:
                assert json.loads(r.read().decode("utf-8"))["card"]["status"] == "approved"
            assert not (alerts / "pending_approvals/card-test1.json").exists()
            assert (alerts / "resolved/card-test1.json").is_file()

            # 8. Outbox human-only guard also returns 403 without CSRF
            try:
                _http_call("POST", "/api/outbox/demo_listings_1/reject", {}, base_url=base)
                raise AssertionError("Outbox bypass!")
            except urllib.error.HTTPError as e:
                assert e.code == 403

            print("SELF_TEST_OK")
        finally:
            srv.shutdown()
            srv.server_close()
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="NFP Gate — Human Review & Approval Service")
    parser.add_argument("--mcp", action="store_true", help="Run as MCP stdio server")
    parser.add_argument("--self-test", action="store_true", help="Run hermetic self-test suite")
    sub = parser.add_subparsers(dest="cmd")

    p_serve = sub.add_parser("serve", help="Run HTTP/SSE server")
    p_serve.add_argument("--host", default=DEFAULT_HOST)
    p_serve.add_argument("--port", type=int, default=DEFAULT_PORT)

    sub.add_parser("status", help="Show server health")
    sub.add_parser("list", help="List actions, outbox, and alert cards")

    p_req = sub.add_parser("request", help="Stage a new human action")
    p_req.add_argument("--title", required=True)
    p_req.add_argument("--type", default="manual", choices=sorted(VALID_TYPES))
    p_req.add_argument("--urgency", default="high", choices=sorted(VALID_URGENCIES))
    p_req.add_argument("--why", default="")
    p_req.add_argument("--description", default="")
    p_req.add_argument("--instructions", default="")
    p_req.add_argument("--what-to-return", default="")
    p_req.add_argument("--next-step", default="")
    p_req.add_argument("--agent-id", default="cli")
    p_req.add_argument("--project", default="")
    p_req.add_argument("--url", default="")
    p_req.add_argument("--command", default="")
    p_req.add_argument("--step", action="append", default=[])
    p_req.add_argument("--artifact", action="append", default=[], help="Reference as label=url_or_path")
    p_req.add_argument("--no-notify", action="store_true")

    p_wait = sub.add_parser("wait", help="Wait for gate resolution")
    p_wait.add_argument("id")
    p_wait.add_argument("--timeout", type=int, default=120)

    p_open = sub.add_parser("open", help="Ask desktop watcher to pop up gate UI")
    p_open.add_argument("id", nargs="?", default="")

    p_cancel = sub.add_parser("cancel", help="Cancel a pending gate")
    p_cancel.add_argument("id")
    p_cancel.add_argument("--reason", default="")

    p_pickup = sub.add_parser("pickup", help="One-time pickup of masked secret response")
    p_pickup.add_argument("id")
    p_pickup.add_argument("--actor", default="cli")

    args = parser.parse_args()
    if args.self_test:
        return run_self_test()
    if args.mcp:
        return run_mcp()
    if args.cmd == "serve" or args.cmd is None:
        host = getattr(args, "host", DEFAULT_HOST)
        port = getattr(args, "port", DEFAULT_PORT)
        store = GateStore(DATA_DIR, BOOKS_ROOT, ALERT_DIR)
        srv = ThreadingHTTPServer((host, port), make_handler(store, port))
        print(f"[nfp-gate] Listening on http://{host}:{port} (data={DATA_DIR})", flush=True)
        try:
            srv.serve_forever()
        except KeyboardInterrupt:
            pass
        return 0
    if args.cmd == "status":
        print(json.dumps(_mcp_dispatch_tool("gate_status", {}), indent=2))
    elif args.cmd == "list":
        print(json.dumps(_mcp_dispatch_tool("gate_list", {}), indent=2))
    elif args.cmd == "request":
        arts = []
        for raw_a in args.artifact:
            if "=" in raw_a:
                lbl, u = raw_a.split("=", 1)
                arts.append({"label": lbl.strip(), "url": u.strip()})
            else:
                arts.append({"label": raw_a.strip(), "url": raw_a.strip()})
        print(json.dumps(_mcp_dispatch_tool("gate_request", {
            "title": args.title,
            "type": args.type,
            "urgency": args.urgency,
            "why": args.why,
            "description": args.description,
            "instructions": args.instructions,
            "what_to_return": args.what_to_return,
            "next_step": args.next_step,
            "artifacts": arts,
            "agent_id": args.agent_id,
            "project": args.project,
            "url": args.url,
            "command": args.command,
            "steps": args.step,
            "notify": not args.no_notify,
        }), indent=2))
    elif args.cmd == "wait":
        print(json.dumps(_mcp_dispatch_tool("gate_wait", {"id": args.id, "timeout_seconds": args.timeout}), indent=2))
    elif args.cmd == "open":
        print(json.dumps(_mcp_dispatch_tool("gate_open", {"id": args.id}), indent=2))
    elif args.cmd == "cancel":
        print(json.dumps(_mcp_dispatch_tool("gate_cancel", {"id": args.id, "reason": args.reason}), indent=2))
    elif args.cmd == "pickup":
        print(json.dumps(_mcp_dispatch_tool("gate_pickup_secret", {"id": args.id, "actor": args.actor}), indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
