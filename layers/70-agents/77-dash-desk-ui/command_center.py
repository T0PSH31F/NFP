#!/usr/bin/env python3
"""
NFP Unified Command Center (:3102 + gate.nfp.nix)
=================================================
Consolidates `agent-oversight :3102`, `nfp-gate :3103`, and `approval-ui.py`
into ONE lean, responsive control plane behind Tailscale/Authentik.

Architecture:
  - Connects upstream to Pi Durable's `hello -> snapshot -> deltas` WebSocket (:8089/ws).
  - Serves downstream `hello -> snapshot -> deltas` WebSocket (/ws) + SSE (/api/events).
  - Enforces SQLite WAL `requestId` idempotency across ALL mutating HTTP & WS actions.
  - Preserves 100% of `nfp-gate` CLI/MCP API routes (KYC, one-time ephemeral secret
    pickup, Books outbox, CSRF human-only guard) and `/api/file-preview`.
  - Complements `herdr` by surfacing active session IDs and deep-link commands without
    duplicating live PTY multiplexing.
  - Aggregates 5 operator views:
      1. Ambient Agent Inbox
      2. Verification & Memo Approval Queue
      3. Live Orchestration & Steering (`/steer` + per-session Read-Only Kill Switch)
      4. Governance & Spend Velocity Panel (`:4005`, global pause/resume, Langfuse/Grafana)
      5. Memory Hygiene Queue (L1 Git diffs, L2 Honcho `:8000` on `tier-fast`, L3 GBrain
         `:8012` project vs. `calibre_catalog`/`calibre_deep` footprint, L4 Sleep reports)
"""

from __future__ import annotations

import argparse
import datetime
import http.cookies
import importlib.util
import json
import os
import queue
import re
import shutil
import socket
import sqlite3
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Callable

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from ws_lite import WebSocketClient, WebSocketServerConn, compute_accept_key  # noqa: E402


def _load_nfp_gate_module() -> Any:
    spec = importlib.util.spec_from_file_location("nfp_gate_compat", str(HERE / "nfp-gate.py"))
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


_NFP_GATE = _load_nfp_gate_module()
GateStore = _NFP_GATE.GateStore
GateBroker = _NFP_GATE.GateBroker
notify_side_effects = _NFP_GATE.notify_side_effects

HOST_ID = socket.gethostname() or "luffy"
SECRET_REDACT_RE = re.compile(
    r"(sk-[A-Za-z0-9_-]{12,}|ghp_[A-Za-z0-9]{12,}|Bearer\s+[A-Za-z0-9._-]{8,}|"
    r"(?:api[_-]?key|token|secret|password)\s*[=:]\s*['\"]?[^\s'\",}]+)",
    re.I,
)


def utc_now() -> str:
    return datetime.datetime.now(datetime.timezone.utc).isoformat()


def sanitize_text(text: str, max_len: int = 1200) -> str:
    cleaned = SECRET_REDACT_RE.sub("[REDACTED]", str(text or ""))
    return cleaned[:max_len]


def _no_proxy_opener() -> urllib.request.OpenerDirector:
    return urllib.request.build_opener(urllib.request.ProxyHandler({}))


def _http_json(
    method: str,
    url: str,
    body: dict[str, Any] | None = None,
    *,
    headers: dict[str, str] | None = None,
    timeout: float = 3.0,
) -> tuple[int, dict[str, Any]]:
    data = json.dumps(body).encode("utf-8") if body is not None else None
    req_headers = {"Accept": "application/json"}
    if data is not None:
        req_headers["Content-Type"] = "application/json"
    if headers:
        req_headers.update(headers)
    req = urllib.request.Request(url, data=data, headers=req_headers, method=method)
    try:
        with _no_proxy_opener().open(req, timeout=timeout) as resp:
            raw = resp.read().decode("utf-8", errors="replace").strip()
            parsed = json.loads(raw) if raw.startswith(("{", "[")) else {"body": raw}
            return resp.status, parsed if isinstance(parsed, dict) else {"items": parsed}
    except urllib.error.HTTPError as exc:
        raw = exc.read().decode("utf-8", errors="replace").strip()
        try:
            parsed = json.loads(raw)
        except Exception:
            parsed = {"error": raw or str(exc)}
        return exc.code, parsed if isinstance(parsed, dict) else {"error": str(parsed)}
    except Exception as exc:
        return 0, {"error": str(exc)}


class IdempotencyLedger:
    """SQLite WAL store guaranteeing requestId idempotency across reconnects and retries."""

    def __init__(self, db_path: Path) -> None:
        self.db_path = Path(db_path)
        self._lock = threading.Lock()
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        with self._connect() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS idempotency_ledger (
                    request_id TEXT PRIMARY KEY,
                    operation TEXT NOT NULL,
                    response_json TEXT NOT NULL,
                    created_at TEXT NOT NULL
                );
                """
            )
            conn.commit()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(str(self.db_path), timeout=10.0)
        conn.execute("PRAGMA journal_mode=WAL;")
        conn.execute("PRAGMA synchronous=NORMAL;")
        return conn

    def execute(
        self,
        request_id: str | None,
        operation: str,
        fn: Callable[[], dict[str, Any]],
    ) -> tuple[dict[str, Any], bool]:
        rid = (request_id or "").strip()
        if not rid:
            return fn(), False
        with self._lock:
            with self._connect() as conn:
                row = conn.execute(
                    "SELECT response_json FROM idempotency_ledger WHERE request_id = ?;",
                    (rid,),
                ).fetchone()
                if row:
                    return json.loads(row[0]), True
            result = fn()
            with self._connect() as conn:
                conn.execute(
                    "INSERT OR IGNORE INTO idempotency_ledger (request_id, operation, response_json, created_at) VALUES (?, ?, ?, ?);",
                    (rid, operation, json.dumps(result, ensure_ascii=False), utc_now()),
                )
                conn.commit()
            return result, False


URGENT_ALERT_CATEGORIES = frozenset({"needs_approval", "breaker_tripped"})


class UrgentAlertDispatcher:
    """
    2B Outbound Urgent Push Alert Dispatcher.
    Sends deduplicated push pings with a direct deep link to https://gate.nfp.nix
    ONLY on `needs_approval` or `breaker_tripped`. Never alerts on routine
    `active` or `completed_digest` events.
    Supports hardened ntfy-sh (:8099), Matrix Synapse (:8008), and Hermes Telegram bridge.
    """

    def __init__(
        self,
        *,
        gate_url: str = "https://gate.nfp.nix",
        channels: dict[str, Any] | None = None,
        dedup_ttl_seconds: float = 300.0,
        sender: Callable[[str, str, dict[str, str], bytes], int] | None = None,
    ) -> None:
        self.gate_url = gate_url.rstrip("/")
        self.channels = channels if channels is not None else self._load_channels_from_env()
        self.dedup_ttl_seconds = max(1.0, float(dedup_ttl_seconds))
        self._sender = sender or self._default_send
        self._lock = threading.Lock()
        self._seen: dict[str, float] = {}
        self.sent_history: list[dict[str, Any]] = []

    @staticmethod
    def _load_channels_from_env() -> dict[str, Any]:
        raw = os.environ.get("URGENT_ALERT_CHANNELS_JSON", "").strip()
        if raw:
            try:
                parsed = json.loads(raw)
                if isinstance(parsed, dict):
                    return parsed
            except Exception:
                pass
        ntfy_url = os.environ.get("NFP_GATE_NTFY_URL", "").strip()
        return {"ntfy": {"enable": bool(ntfy_url), "url": ntfy_url}} if ntfy_url else {}

    @staticmethod
    def _read_secret(path_str: str) -> str:
        p = Path(path_str) if path_str else None
        if p and p.is_file():
            return p.read_text(encoding="utf-8").strip()
        return ""

    @staticmethod
    def _default_send(method: str, url: str, headers: dict[str, str], body: bytes) -> int:
        req = urllib.request.Request(url, data=body, headers=headers, method=method)
        try:
            with _no_proxy_opener().open(req, timeout=3.0) as resp:
                return int(resp.status)
        except urllib.error.HTTPError as exc:
            return int(exc.code)
        except Exception:
            return 0

    def dispatch(
        self,
        category: str,
        event_id: str,
        title: str,
        summary: str,
        *,
        now: float | None = None,
    ) -> dict[str, Any]:
        cat = str(category or "").strip().lower()
        if cat not in URGENT_ALERT_CATEGORIES:
            return {"sent": False, "suppressed": True, "reason": f"non_urgent_category:{cat}"}

        ts = now if now is not None else time.monotonic()
        dedup_key = f"{cat}:{event_id}"
        with self._lock:
            prev = self._seen.get(dedup_key)
            if prev is not None and (ts - prev) < self.dedup_ttl_seconds:
                return {"sent": False, "deduplicated": True, "dedup_key": dedup_key}
            self._seen[dedup_key] = ts
            # Prune stale keys lazily
            if len(self._seen) > 512:
                cutoff = ts - self.dedup_ttl_seconds
                self._seen = {k: v for k, v in self._seen.items() if v >= cutoff}

        view = "approvals" if cat == "needs_approval" else "governance"
        deep_link = f"{self.gate_url}/?view={view}"
        clean_title = sanitize_text(title, 140)
        clean_summary = sanitize_text(summary, 320)
        message_text = f"[{cat.upper()}] {clean_title}\n{clean_summary}\nOpen: {deep_link}"

        deliveries: list[dict[str, Any]] = []

        # 1. Hardened ntfy-sh (:8099) — authenticated token required (never anonymous)
        ntfy = self.channels.get("ntfy") or {}
        if ntfy.get("enable") and ntfy.get("url"):
            tok = str(ntfy.get("token") or self._read_secret(str(ntfy.get("tokenFile") or "")))
            if tok:
                hdrs = {
                    "Title": f"NFP {cat.upper()}: {clean_title}",
                    "Priority": "urgent" if cat == "breaker_tripped" else "high",
                    "Tags": "rotating_light" if cat == "breaker_tripped" else "warning",
                    "Click": deep_link,
                    "Authorization": f"Bearer {tok}",
                }
                status = self._sender("POST", str(ntfy["url"]), hdrs, message_text.encode("utf-8"))
                deliveries.append({"channel": "ntfy", "status": status, "url": str(ntfy["url"])})

        # 2. Matrix Synapse (:8008) — bot access token required
        matrix = self.channels.get("matrix") or {}
        if matrix.get("enable") and matrix.get("homeserverUrl") and matrix.get("roomId"):
            tok = str(matrix.get("accessToken") or self._read_secret(str(matrix.get("accessTokenFile") or "")))
            if tok:
                txn = uuid.uuid4().hex[:12]
                room = urllib.parse.quote(str(matrix["roomId"]), safe="")
                m_url = f"{str(matrix['homeserverUrl']).rstrip('/')}/_matrix/client/v3/rooms/{room}/send/m.room.message/{txn}"
                hdrs = {
                    "Content-Type": "application/json",
                    "Authorization": f"Bearer {tok}",
                }
                payload = json.dumps({"msgtype": "m.notice", "body": message_text}).encode("utf-8")
                status = self._sender("PUT", m_url, hdrs, payload)
                deliveries.append({"channel": "matrix", "status": status, "room": str(matrix["roomId"])})

        # 3. Hermes Telegram bridge
        tg = self.channels.get("telegram") or {}
        if tg.get("enable") and tg.get("endpointUrl"):
            hdrs = {"Content-Type": "application/json"}
            tok = str(tg.get("token") or self._read_secret(str(tg.get("tokenFile") or "")))
            if tok:
                hdrs["Authorization"] = f"Bearer {tok}"
            payload = json.dumps(
                {
                    "chat_id": str(tg.get("chatId") or ""),
                    "text": message_text,
                    "url": deep_link,
                    "category": cat,
                }
            ).encode("utf-8")
            status = self._sender("POST", str(tg["endpointUrl"]), hdrs, payload)
            deliveries.append({"channel": "telegram", "status": status})

        record = {
            "sent": bool(deliveries),
            "deduplicated": False,
            "category": cat,
            "event_id": event_id,
            "deep_link": deep_link,
            "deliveries": deliveries,
            "timestamp": utc_now(),
        }
        with self._lock:
            self.sent_history.append(record)
            self.sent_history = self.sent_history[-100:]
        return record


class CommandCenterState:
    """Central coordinator connecting Pi Durable WS, Guardrails :4005, GBrain :8012, Honcho :8000, and GateStore."""

    def __init__(
        self,
        *,
        data_dir: Path,
        gate_data_dir: Path,
        books_root: Path,
        alert_dir: Path,
        pi_durable_url: str = "http://127.0.0.1:8089",
        guardrails_url: str = "http://127.0.0.1:4005",
        gbrain_url: str = "http://127.0.0.1:8012",
        honcho_url: str = "http://127.0.0.1:8000",
        todo_file: Path | None = None,
        vault_dir: Path | None = None,
        skills_dir: Path | None = None,
        repo_dir: Path | None = None,
        langfuse_url: str = "https://langfuse.nfp.nix",
        grafana_url: str = "https://grafana.nfp.nix",
        public_url: str = "https://gate.nfp.nix",
        connect_pi_ws: bool = True,
        alert_dispatcher: UrgentAlertDispatcher | None = None,
    ) -> None:
        self.data_dir = Path(data_dir)
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self.broker = GateBroker()
        self.gate_store = GateStore(gate_data_dir, books_root, alert_dir, broker=self.broker)
        self.ledger = IdempotencyLedger(self.data_dir / "idempotency.sqlite")
        self.alerts = alert_dispatcher or UrgentAlertDispatcher(gate_url=public_url)

        self.pi_durable_url = pi_durable_url.rstrip("/")
        self.guardrails_url = guardrails_url.rstrip("/")
        self.gbrain_url = gbrain_url.rstrip("/")
        self.honcho_url = honcho_url.rstrip("/")
        self.todo_file = Path(todo_file) if todo_file else Path.home() / "Notes/EverOS/todo.md"
        self.vault_dir = Path(vault_dir) if vault_dir else Path.home() / "Notes/EverOS"
        self.skills_dir = Path(skills_dir) if skills_dir else Path.home() / "Clan/NFP/layers/70-agents/79-skills"
        self.repo_dir = Path(repo_dir) if repo_dir else Path.home() / "Clan/NFP"
        self.honcho_staged_file = Path(
            os.environ.get("HONCHO_STAGED_FILE", str(gate_data_dir / "honcho_staged_writes.json"))
        )
        self.langfuse_url = langfuse_url.rstrip("/")
        self.grafana_url = grafana_url.rstrip("/")
        self.public_url = public_url.rstrip("/")

        self._lock = threading.Lock()
        self._ws_clients: set[WebSocketServerConn] = set()
        self._seq = 0
        self._stop = threading.Event()

        # Live Pi Durable upstream WS mirror
        self.pi_ws_connected = False
        self.pi_conversation_id: str | None = None
        self.pi_seq = 0
        self.pi_view: dict[str, Any] = {}
        self.pi_memos: dict[str, dict[str, Any]] = {}
        self.pi_read_only_sessions: set[str] = set()
        self.pi_replay_audit: dict[str, Any] = {}
        self.pi_recent_deltas: list[dict[str, Any]] = []

        # Live AGY worktrees & events
        self.agy_runs: dict[str, dict[str, Any]] = {}
        self.completed_digest: list[dict[str, Any]] = []
        self.escalations: list[dict[str, Any]] = []

        self._pi_thread: threading.Thread | None = None
        if connect_pi_ws:
            self._pi_thread = threading.Thread(target=self._pi_ws_loop, daemon=True)
            self._pi_thread.start()

    def close(self) -> None:
        self._stop.set()
        with self._lock:
            clients = list(self._ws_clients)
            self._ws_clients.clear()
        for c in clients:
            c.close()

    # ── Client WebSocket hub (hello -> snapshot -> deltas) ──────────────────
    def register_ws(self, conn: WebSocketServerConn) -> None:
        with self._lock:
            self._ws_clients.add(conn)
            cur_seq = self._seq
        conn.send_json(
            {
                "type": "hello",
                "protocol": "nfp-command-center-ws/1",
                "host": HOST_ID,
                "seq": cur_seq,
                "piConnected": self.pi_ws_connected,
                "timestamp": utc_now(),
            }
        )
        conn.send_json(
            {
                "type": "snapshot",
                "seq": cur_seq,
                "data": self.build_snapshot(),
            }
        )

    def unregister_ws(self, conn: WebSocketServerConn) -> None:
        with self._lock:
            self._ws_clients.discard(conn)

    def emit_delta(self, op: str, payload: dict[str, Any]) -> int:
        with self._lock:
            self._seq += 1
            seq = self._seq
            frame = {
                "type": "deltas",
                "seq": seq,
                "ops": [{"op": op, **payload, "timestamp": utc_now()}],
            }
            clients = list(self._ws_clients)
        dead: list[WebSocketServerConn] = []
        for c in clients:
            try:
                c.send_json(frame)
            except Exception:
                dead.append(c)
        if dead:
            with self._lock:
                for c in dead:
                    self._ws_clients.discard(c)
        return seq

    # ── Upstream Pi Durable WS bridge ───────────────────────────────────────
    def _pi_ws_url(self) -> str:
        if self.pi_durable_url.startswith("https://"):
            return "wss://" + self.pi_durable_url[len("https://") :] + "/ws"
        if self.pi_durable_url.startswith("http://"):
            return "ws://" + self.pi_durable_url[len("http://") :] + "/ws"
        return f"ws://{self.pi_durable_url}/ws"

    def _ingest_pi_frame(self, msg: dict[str, Any]) -> None:
        mtype = msg.get("type")
        if mtype == "hello":
            with self._lock:
                self.pi_ws_connected = True
                self.pi_conversation_id = str(msg.get("conversationId") or "")
                self.pi_seq = int(msg.get("seq") or 0)
            self.emit_delta("pi_connected", {"conversationId": self.pi_conversation_id})
        elif mtype == "snapshot":
            with self._lock:
                self.pi_seq = int(msg.get("seq") or 0)
                if msg.get("conversationId"):
                    self.pi_conversation_id = str(msg["conversationId"])
                if isinstance(msg.get("view"), dict):
                    self.pi_view = msg["view"]
                self.pi_replay_audit = msg.get("replayAudit") or {}
                self.pi_read_only_sessions = set(msg.get("readOnlySessions") or [])
                for card in msg.get("memos") or []:
                    if isinstance(card, dict) and card.get("key"):
                        k = f"{card.get('taskId')}:{card.get('key')}"
                        card_copy = dict(card)
                        card_copy["argsPreview"] = sanitize_text(card_copy.get("argsPreview", ""), 400)
                        self.pi_memos[k] = card_copy
            self.emit_delta("pi_snapshot_synced", {"memos": len(self.pi_memos)})
        elif mtype == "deltas":
            ops = msg.get("ops") or []
            with self._lock:
                self.pi_seq = int(msg.get("seq") or (self.pi_seq + 1))
                for op in ops:
                    if not isinstance(op, dict):
                        continue
                    self.pi_recent_deltas.append({"seq": self.pi_seq, "op": op, "ts": utc_now()})
                    self.pi_recent_deltas = self.pi_recent_deltas[-60:]
                    if op.get("op") == "memo_card" and isinstance(op.get("card"), dict):
                        card = dict(op["card"])
                        card["argsPreview"] = sanitize_text(card.get("argsPreview", ""), 400)
                        self.pi_memos[f"{card.get('taskId')}:{card.get('key')}"] = card
                        if card.get("status") == "pending":
                            memo_eid = f"memo-{card.get('taskId')}-{card.get('key')}"
                            self.broker.publish(
                                {
                                    "type": "action_created",
                                    "source": "pi-memo",
                                    "id": memo_eid,
                                    "title": f"Pi Memo Approval: {card.get('toolName')}",
                                    "why": f"High-impact tool call parked on Memo gate: {card.get('argsPreview', '')[:160]}",
                                    "urgency": "high",
                                    "gate_url": f"{self.public_url}/?view=approvals",
                                    "notify": True,
                                }
                            )
                            self.alerts.dispatch(
                                "needs_approval",
                                memo_eid,
                                f"Pi Memo Approval: {card.get('toolName')}",
                                str(card.get("argsPreview") or ""),
                            )
                    elif op.get("op") == "read_only_toggled":
                        sid = str(op.get("sessionId") or "default")
                        if op.get("enabled"):
                            self.pi_read_only_sessions.add(sid)
                        else:
                            self.pi_read_only_sessions.discard(sid)
            self.emit_delta("pi_deltas", {"piSeq": self.pi_seq, "ops": ops})

    def _pi_ws_loop(self) -> None:
        ws_url = self._pi_ws_url()
        while not self._stop.is_set():
            client = WebSocketClient(ws_url, timeout=4.0)
            try:
                client.connect()
                while not self._stop.is_set():
                    try:
                        frame = client.recv_json(timeout=2.0)
                        self._ingest_pi_frame(frame)
                    except socket.timeout:
                        continue
            except Exception:
                with self._lock:
                    was_connected = self.pi_ws_connected
                    self.pi_ws_connected = False
                if was_connected:
                    self.emit_delta("pi_disconnected", {})
            finally:
                client.close()
            self._stop.wait(2.0)

    # ── External & Local State Collectors ───────────────────────────────────
    def record_memo_card(self, card: dict[str, Any]) -> dict[str, Any]:
        sanitized = dict(card)
        sanitized["argsPreview"] = sanitize_text(sanitized.get("argsPreview", ""), 400)
        key = f"{sanitized.get('taskId')}:{sanitized.get('key')}"
        with self._lock:
            self.pi_memos[key] = sanitized
        self.emit_delta("memo_card", {"card": sanitized})
        if sanitized.get("status", "pending") == "pending":
            memo_eid = f"memo-{sanitized.get('taskId')}-{sanitized.get('key')}"
            self.broker.publish(
                {
                    "type": "action_created",
                    "source": "pi-memo",
                    "id": memo_eid,
                    "title": f"Memo Gate: {sanitized.get('toolName', 'tool')}",
                    "why": sanitized.get("argsPreview", "")[:180],
                    "urgency": "high",
                    "gate_url": f"{self.public_url}/?view=approvals",
                    "notify": True,
                }
            )
            self.alerts.dispatch(
                "needs_approval",
                memo_eid,
                f"Memo Gate: {sanitized.get('toolName', 'tool')}",
                sanitized.get("argsPreview", ""),
            )
        return sanitized

    def record_agy_delta(self, delta: dict[str, Any]) -> dict[str, Any]:
        task_id = str(delta.get("task_id") or delta.get("taskId") or f"agy-{uuid.uuid4().hex[:6]}")
        with self._lock:
            run = self.agy_runs.setdefault(
                task_id,
                {
                    "task_id": task_id,
                    "trace_id": str(delta.get("trace_id") or ""),
                    "branch": str(delta.get("branch") or ""),
                    "worktree": str(delta.get("worktree") or ""),
                    "status": "active",
                    "events": 0,
                    "last_event": {},
                    "updated_at": utc_now(),
                },
            )
            run["events"] += 1
            if delta.get("branch"):
                run["branch"] = str(delta["branch"])
            if delta.get("worktree"):
                run["worktree"] = str(delta["worktree"])
            evt = delta.get("event") if isinstance(delta.get("event"), dict) else {}
            run["last_event"] = evt
            if evt.get("type") in ("result", "final"):
                run["status"] = "completed"
                self.completed_digest.insert(
                    0,
                    {
                        "id": f"agy-{task_id}",
                        "agent": "agy",
                        "title": f"AGY worktree {task_id} ({run['branch'] or 'branch'})",
                        "summary": sanitize_text(str(evt.get("result") or evt.get("text") or "Completed"), 240),
                        "timestamp": utc_now(),
                    },
                )
                self.completed_digest = self.completed_digest[:40]
            run["updated_at"] = utc_now()
            snapshot_run = dict(run)
        self.emit_delta("agy_delta", {"run": snapshot_run})
        return snapshot_run

    def fetch_guardrails(self) -> dict[str, Any]:
        code, data = _http_json("GET", f"{self.guardrails_url}/v1/status", timeout=2.0)
        if code == 200:
            data["reachable"] = True
            return data
        return {
            "reachable": False,
            "status": "unreachable",
            "global_paused": False,
            "global_pause_reason": "",
            "active_sessions": 0,
            "sessions": [],
            "halted_sessions": [],
            "policy": {
                "routine_session_cap_usd": 3.0,
                "deep_session_cap_usd": 15.0,
                "max_override_cap_usd": 50.0,
                "velocity_warn_multiplier": 2.5,
                "velocity_halt_multiplier": 5.0,
            },
            "velocity": {
                "status": "UNKNOWN",
                "ratio": 0.0,
                "rolling_24h_usd": 0.0,
                "projected_24h_usd": 0.0,
                "baseline_usd": 5.0,
            },
            "error": data.get("error", "guardrails unreachable"),
        }

    def fetch_pi_live(self) -> dict[str, Any]:
        code, health = _http_json("GET", f"{self.pi_durable_url}/healthz", timeout=1.5)
        mcode, mdata = _http_json("GET", f"{self.pi_durable_url}/v1/memos", timeout=1.5)
        rcode, rdata = _http_json("GET", f"{self.pi_durable_url}/v1/read-only", timeout=1.5)
        with self._lock:
            if mcode == 200:
                for c in mdata.get("memos") or []:
                    if isinstance(c, dict) and c.get("key"):
                        cc = dict(c)
                        cc["argsPreview"] = sanitize_text(cc.get("argsPreview", ""), 400)
                        self.pi_memos[f"{cc.get('taskId')}:{cc.get('key')}"] = cc
            if rcode == 200:
                self.pi_read_only_sessions = set(rdata.get("readOnlySessions") or [])
                if rdata.get("conversationId"):
                    self.pi_conversation_id = str(rdata["conversationId"])
            memos = sorted(self.pi_memos.values(), key=lambda x: -float(x.get("createdAt") or 0))
            ro = sorted(self.pi_read_only_sessions)
            conv_id = self.pi_conversation_id
            ws_ok = self.pi_ws_connected
            audit = dict(self.pi_replay_audit)
            recent = list(self.pi_recent_deltas[-20:])
        return {
            "reachable": code == 200,
            "wsConnected": ws_ok,
            "conversationId": conv_id or (health.get("conversationId") if code == 200 else None),
            "runtime": health.get("runtime", "@earendil-works/pi-durable") if code == 200 else None,
            "watcher": health.get("watcher") if code == 200 else None,
            "memos": memos,
            "readOnlySessions": ro,
            "replayAudit": audit,
            "recentDeltas": recent,
        }

    def parse_todo_kanban(self) -> dict[str, Any]:
        sections: dict[str, list[dict[str, Any]]] = {}
        if not self.todo_file.is_file():
            return {"path": str(self.todo_file), "exists": False, "sections": sections}
        current = "Inbox"
        try:
            for idx, raw in enumerate(self.todo_file.read_text(encoding="utf-8", errors="replace").splitlines(), 1):
                line = raw.strip()
                if line.startswith("## "):
                    current = line[3:].strip()
                    sections.setdefault(current, [])
                    continue
                m = re.match(r"^- \[([ xX])\]\s+(.+)$", line)
                if m:
                    done = m.group(1).lower() == "x"
                    sections.setdefault(current, []).append(
                        {"line": idx, "done": done, "text": m.group(2).strip()[:220]}
                    )
        except OSError:
            pass
        return {"path": str(self.todo_file), "exists": True, "sections": sections}

    def discover_herdr_sessions(self) -> list[dict[str, Any]]:
        """Surface active herdr workspace/session IDs & deep links without duplicating PTYs."""
        sessions: list[dict[str, Any]] = []
        herdr_bin = shutil.which("herdr")
        if herdr_bin:
            try:
                proc = subprocess.run(
                    [herdr_bin, "workspace", "list"],
                    capture_output=True,
                    text=True,
                    timeout=1.5,
                    check=False,
                )
                if proc.returncode == 0 and proc.stdout.strip():
                    for line in proc.stdout.strip().splitlines()[:12]:
                        clean = line.strip()
                        if not clean or clean.lower().startswith(("id", "name", "---")):
                            continue
                        parts = clean.split()
                        sid = parts[0]
                        sessions.append(
                            {
                                "id": sid,
                                "label": clean[:96],
                                "source": "herdr",
                                "attachCommand": f"herdr workspace focus {sid}",
                            }
                        )
            except Exception:
                pass
        # Also include local tmux sessions if present so operator can jump straight to PTY
        tmux_bin = shutil.which("tmux")
        if tmux_bin:
            try:
                proc = subprocess.run(
                    [tmux_bin, "list-sessions", "-F", "#{session_name}|#{session_windows}|#{session_attached}"],
                    capture_output=True,
                    text=True,
                    timeout=1.0,
                    check=False,
                )
                if proc.returncode == 0:
                    for line in proc.stdout.strip().splitlines()[:10]:
                        parts = line.split("|")
                        if len(parts) >= 2:
                            sname = parts[0]
                            sessions.append(
                                {
                                    "id": f"tmux:{sname}",
                                    "label": f"{sname} ({parts[1]}w)",
                                    "source": "tmux",
                                    "attachCommand": f"tmux attach -t {sname}",
                                }
                            )
            except Exception:
                pass
        return sessions

    def discover_worktrees(self) -> list[dict[str, Any]]:
        out: list[dict[str, Any]] = []
        with self._lock:
            tracked = {r["worktree"]: dict(r) for r in self.agy_runs.values() if r.get("worktree")}
            unpathed = [dict(r) for r in self.agy_runs.values() if not r.get("worktree")]
        if (self.repo_dir / ".git").exists():
            try:
                proc = subprocess.run(
                    ["git", "-C", str(self.repo_dir), "worktree", "list", "--porcelain"],
                    capture_output=True,
                    text=True,
                    timeout=2.0,
                    check=False,
                )
                if proc.returncode == 0:
                    cur: dict[str, Any] = {}
                    for line in proc.stdout.splitlines() + [""]:
                        if not line.strip():
                            if cur.get("worktree"):
                                wt = cur["worktree"]
                                meta = tracked.pop(wt, {})
                                out.append(
                                    {
                                        "worktree": wt,
                                        "branch": cur.get("branch", meta.get("branch", "detached")),
                                        "head": cur.get("head", "")[:10],
                                        "task_id": meta.get("task_id", Path(wt).name),
                                        "status": meta.get("status", "present"),
                                        "herdrHint": f"herdr workspace create --label {Path(wt).name}",
                                    }
                                )
                            cur = {}
                        elif line.startswith("worktree "):
                            cur["worktree"] = line[len("worktree ") :].strip()
                        elif line.startswith("HEAD "):
                            cur["head"] = line[len("HEAD ") :].strip()
                        elif line.startswith("branch "):
                            cur["branch"] = line[len("branch ") :].replace("refs/heads/", "").strip()
            except Exception:
                pass
        for meta in list(tracked.values()) + unpathed:
            out.append(meta)
        return out

    def discover_hermes_threads(self) -> list[dict[str, Any]]:
        threads: list[dict[str, Any]] = []
        candidates = [
            Path("/persist/var/lib/hermes/sessions"),
            Path.home() / ".hermes/sessions",
        ]
        for base in candidates:
            if not base.is_dir():
                continue
            files = sorted(base.glob("*.json*"), key=lambda p: p.stat().st_mtime, reverse=True)[:10]
            for f in files:
                st = f.stat()
                threads.append(
                    {
                        "session_id": f.stem,
                        "path": str(f),
                        "size_bytes": st.st_size,
                        "updated_at": datetime.datetime.fromtimestamp(st.st_mtime, datetime.timezone.utc).isoformat(),
                        "herdrHint": f"herdr workspace focus hermes",
                    }
                )
            if threads:
                break
        return threads

    def _read_honcho_staged(self) -> list[dict[str, Any]]:
        if not self.honcho_staged_file.is_file():
            return []
        try:
            data = json.loads(self.honcho_staged_file.read_text(encoding="utf-8"))
            if isinstance(data, list):
                return [item for item in data if isinstance(item, dict) and item.get("status") == "pending"]
        except Exception:
            pass
        return []

    def _git_diff_snippet(self, directory: Path, rel_paths: list[str]) -> str:
        if not (directory / ".git").exists():
            # Try parent repo
            try:
                top = subprocess.run(
                    ["git", "-C", str(directory), "rev-parse", "--show-toplevel"],
                    capture_output=True,
                    text=True,
                    timeout=1.5,
                    check=False,
                )
                if top.returncode != 0:
                    return ""
                git_root = Path(top.stdout.strip())
            except Exception:
                return ""
        else:
            git_root = directory
        try:
            proc = subprocess.run(
                ["git", "-C", str(git_root), "diff", "--no-color", "-U2", "--", *rel_paths],
                capture_output=True,
                text=True,
                timeout=2.0,
                check=False,
            )
            diff = proc.stdout.strip()
            if not diff:
                proc2 = subprocess.run(
                    ["git", "-C", str(git_root), "log", "-n", "1", "-p", "-U1", "--", *rel_paths],
                    capture_output=True,
                    text=True,
                    timeout=2.0,
                    check=False,
                )
                diff = proc2.stdout.strip()
            return diff[:6000]
        except Exception:
            return ""

    def fetch_memory_hygiene(self) -> dict[str, Any]:
        # Layer 1: MEMORY.md (<=2200) + USER.md (<=1375) + SKILL.md Git diffs
        mem_path = self.vault_dir / "MEMORY.md"
        user_path = self.vault_dir / "USER.md"
        mem_chars = len(mem_path.read_text(encoding="utf-8", errors="replace")) if mem_path.is_file() else 0
        user_chars = len(user_path.read_text(encoding="utf-8", errors="replace")) if user_path.is_file() else 0
        l1_diff = self._git_diff_snippet(self.vault_dir, ["MEMORY.md", "USER.md"])
        skill_diff = self._git_diff_snippet(self.repo_dir, ["layers/70-agents/79-skills"])

        # Layer 2: Honcho (:8000 on tier-fast) dialectic status + staged writes
        h_code, h_ws = _http_json("POST", f"{self.honcho_url}/v3/workspaces/list", {}, timeout=1.5)
        honcho_ok = 200 <= h_code < 300
        honcho_peers: list[Any] = []
        honcho_sessions: list[Any] = []
        if honcho_ok:
            pc, pd = _http_json("POST", f"{self.honcho_url}/v3/workspaces/default/peers/list", {}, timeout=1.5)
            if pc == 200:
                honcho_peers = pd.get("items") or pd.get("peers") or []
            sc, sd = _http_json("POST", f"{self.honcho_url}/v3/workspaces/default/sessions/list", {}, timeout=1.5)
            if sc == 200:
                honcho_sessions = sd.get("items") or sd.get("sessions") or []
        honcho_staged = self._read_honcho_staged()

        # Layer 3: GBrain (:8012) project vs calibre_catalog / calibre_deep footprint + Layer 4 staged writes
        g_code, g_stats = _http_json("GET", f"{self.gbrain_url}/v1/stats", timeout=1.5)
        s_code, g_staged = _http_json("GET", f"{self.gbrain_url}/v1/staged-writes", timeout=1.5)
        gbrain_ok = g_code == 200

        return {
            "layer1": {
                "vault_dir": str(self.vault_dir),
                "memory_md_chars": mem_chars,
                "memory_md_cap": 2200,
                "user_md_chars": user_chars,
                "user_md_cap": 1375,
                "core_git_diff": l1_diff,
                "skills_git_diff": skill_diff,
            },
            "layer2_honcho": {
                "url": self.honcho_url,
                "reachable": honcho_ok,
                "model_tier": "tier-fast",
                "gateway": self.guardrails_url,
                "workspaces_count": len(h_ws.get("items") or []) if honcho_ok else 0,
                "peers_count": len(honcho_peers),
                "sessions_count": len(honcho_sessions),
                "staged_writes": honcho_staged,
            },
            "layer3_gbrain": {
                "url": self.gbrain_url,
                "reachable": gbrain_ok,
                "project_memories": g_stats.get("project_memories", 0) if gbrain_ok else 0,
                "calibre_catalog_count": g_stats.get("calibre_catalog_count", 0) if gbrain_ok else 0,
                "calibre_deep_books": g_stats.get("calibre_deep_books", 0) if gbrain_ok else 0,
                "calibre_deep_chunks": g_stats.get("calibre_deep_chunks", 0) if gbrain_ok else 0,
                "calibre_deep_lru_cap": g_stats.get("calibre_deep_lru_cap", 200) if gbrain_ok else 200,
                "sqlite_bytes": g_stats.get("sqlite_bytes", 0) if gbrain_ok else 0,
                "by_collection": g_stats.get("by_collection", {}) if gbrain_ok else {},
                "metrics": g_stats.get("metrics", {}) if gbrain_ok else {},
                "last_consolidation": g_stats.get("last_consolidation") if gbrain_ok else None,
                "staged_writes": (g_staged.get("staged_writes") or []) if s_code == 200 else [],
            },
        }

    def build_snapshot(self) -> dict[str, Any]:
        pi = self.fetch_pi_live()
        guardrails = self.fetch_guardrails()
        gate_actions = self.gate_store.list_actions()
        gate_outbox = self.gate_store.list_outbox()
        gate_cards = self.gate_store.list_pending_cards()
        worktrees = self.discover_worktrees()
        herdr = self.discover_herdr_sessions()
        todo = self.parse_todo_kanban()
        hermes_threads = self.discover_hermes_threads()
        memory = self.fetch_memory_hygiene()

        # Ambient Agent Inbox: 4 clean buckets
        needs_approval: list[dict[str, Any]] = []
        for m in pi["memos"]:
            if m.get("status") == "pending":
                needs_approval.append(
                    {
                        "kind": "pi_memo",
                        "id": f"memo-{m['taskId']}-{m['key']}",
                        "taskId": m["taskId"],
                        "key": m["key"],
                        "title": f"Tool approval: {m.get('toolName')}",
                        "summary": m.get("argsPreview", ""),
                        "urgency": "high",
                        "created_at": m.get("createdAt"),
                    }
                )
        for a in gate_actions:
            if a.get("status") in ("pending", "in_progress", "deferred"):
                needs_approval.append(
                    {
                        "kind": "gate_action",
                        "id": a["id"],
                        "title": a.get("title", a["id"]),
                        "summary": a.get("why") or a.get("description") or "",
                        "type": a.get("type", "manual"),
                        "urgency": a.get("urgency", "normal"),
                        "created_at": a.get("created_at"),
                    }
                )
        for ob in gate_outbox:
            if ob.get("status") == "pending_approval":
                needs_approval.append(
                    {
                        "kind": "books_outbox",
                        "id": ob.get("item_id"),
                        "title": f"Books outbox: {ob.get('channel', '')} / {ob.get('action_type', '')}",
                        "summary": f"Book: {ob.get('book_slug', '')}",
                        "urgency": "normal",
                        "created_at": ob.get("created_at"),
                    }
                )

        active: list[dict[str, Any]] = []
        for s in guardrails.get("sessions") or []:
            if not s.get("halted"):
                active.append(
                    {
                        "kind": "session",
                        "session_id": s["session_id"],
                        "tier": s.get("tier", "routine"),
                        "spend_usd": s.get("spend_usd", 0.0),
                        "cap_usd": s.get("cap_usd", 3.0),
                        "steps": s.get("steps", 0),
                        "read_only": s.get("read_only", False) or (s["session_id"] in pi["readOnlySessions"]),
                    }
                )
        for wt in worktrees:
            if wt.get("status") == "active":
                active.append(
                    {
                        "kind": "agy_worktree",
                        "session_id": wt.get("task_id"),
                        "branch": wt.get("branch"),
                        "worktree": wt.get("worktree"),
                    }
                )

        halted: list[dict[str, Any]] = []
        if guardrails.get("global_paused"):
            halted.append(
                {
                    "kind": "global_pause",
                    "session_id": "FLEET",
                    "reason": guardrails.get("global_pause_reason") or "Globally paused by operator",
                }
            )
        for h in guardrails.get("halted_sessions") or []:
            halted.append(
                {
                    "kind": "breaker_tripped",
                    "session_id": h.get("session_id"),
                    "reason": h.get("halt_reason"),
                    "spend_usd": h.get("spend_usd"),
                    "cap_usd": h.get("cap_usd"),
                }
            )
        with self._lock:
            digest = list(self.completed_digest[:25])
            escalations = list(self.escalations[-20:])
            seq = self._seq
        for a in gate_actions:
            if a.get("status") in ("completed", "approved", "rejected"):
                digest.append(
                    {
                        "id": a["id"],
                        "agent": a.get("agent_id", "gate"),
                        "title": a.get("title", a["id"]),
                        "summary": f"Status: {a.get('status')}",
                        "timestamp": a.get("resolved_at") or a.get("created_at"),
                    }
                )

        return {
            "seq": seq,
            "host": HOST_ID,
            "timestamp": utc_now(),
            "links": {
                "command_center": self.public_url,
                "langfuse": self.langfuse_url,
                "grafana": self.grafana_url,
            },
            "herdr_sessions": herdr,
            "inbox": {
                "needs_approval": needs_approval,
                "active": active,
                "completed_digest": digest[:30],
                "halted": halted,
                "escalations": escalations,
            },
            "approvals": {
                "pi_memos": pi["memos"],
                "gate_actions": gate_actions,
                "books_outbox": gate_outbox,
                "pending_cards": gate_cards,
            },
            "orchestration": {
                "pi_durable": pi,
                "hermes_threads": hermes_threads,
                "todo_kanban": todo,
                "agy_worktrees": worktrees,
            },
            "governance": guardrails,
            "memory": memory,
        }

    # ── Idempotent Mutations ────────────────────────────────────────────────
    def decide_memo(
        self,
        task_id: str | int,
        *,
        key: str,
        decision: str,
        feedback: str = "",
        session_id: str = "",
        decided_by: str = "operator",
        request_id: str | None = None,
    ) -> tuple[dict[str, Any], bool]:
        dec = decision.strip().lower()
        if dec not in ("allow", "approve", "deny", "reject", "approve_read_only"):
            raise ValueError(f"Unsupported memo decision: {decision}")
        allow = dec in ("allow", "approve", "approve_read_only")
        mode = "approve_read_only" if dec == "approve_read_only" else ("allow" if allow else "deny")
        sid = session_id or self.pi_conversation_id or "default"

        def _apply() -> dict[str, Any]:
            payload = {
                "key": key,
                "allow": allow,
                "mode": mode,
                "feedback": feedback,
                "decidedBy": decided_by,
                "sessionId": sid,
                "requestId": request_id,
            }
            code, res = _http_json(
                "POST",
                f"{self.pi_durable_url}/v1/memos/{urllib.parse.quote(str(task_id))}/decide",
                payload,
                timeout=5.0,
            )
            if code < 200 or code >= 300:
                raise RuntimeError(f"Pi Durable memo decide failed (HTTP {code}): {res}")
            if mode == "approve_read_only":
                _http_json(
                    "POST",
                    f"{self.guardrails_url}/v1/read-only",
                    {"session_id": sid, "enabled": True},
                    timeout=2.0,
                )
            with self._lock:
                ck = f"{task_id}:{key}"
                if ck in self.pi_memos:
                    self.pi_memos[ck]["status"] = (
                        "approved_read_only" if mode == "approve_read_only" else ("approved" if allow else "denied")
                    )
                    self.pi_memos[ck]["feedback"] = feedback
                if mode == "approve_read_only":
                    self.pi_read_only_sessions.add(sid)
            self.emit_delta("memo_decided", {"taskId": task_id, "key": key, "mode": mode, "allow": allow})
            return {"ok": True, "taskId": task_id, "key": key, "mode": mode, "allow": allow, "upstream": res}

        return self.ledger.execute(request_id, f"decide_memo:{task_id}:{key}", _apply)

    def inject_steer(
        self,
        instruction: str,
        *,
        session_id: str = "",
        request_id: str | None = None,
    ) -> tuple[dict[str, Any], bool]:
        text = instruction.strip()
        if not text:
            raise ValueError("Steer instruction cannot be empty")

        def _apply() -> dict[str, Any]:
            code, res = _http_json(
                "POST",
                f"{self.pi_durable_url}/v1/steer",
                {"content": text, "sessionId": session_id, "requestId": request_id},
                timeout=5.0,
            )
            if code < 200 or code >= 300:
                raise RuntimeError(f"Pi Durable steer failed (HTTP {code}): {res}")
            self.emit_delta(
                "steer_injected",
                {"sessionId": session_id or res.get("conversationId"), "instruction": sanitize_text(text, 240)},
            )
            return {"ok": True, "steered": True, "upstream": res}

        return self.ledger.execute(request_id, "steer", _apply)

    def toggle_read_only(
        self,
        session_id: str,
        *,
        enabled: bool,
        request_id: str | None = None,
    ) -> tuple[dict[str, Any], bool]:
        sid = session_id.strip() or self.pi_conversation_id or "default"

        def _apply() -> dict[str, Any]:
            g_code, g_res = _http_json(
                "POST",
                f"{self.guardrails_url}/v1/read-only",
                {"session_id": sid, "enabled": bool(enabled)},
                timeout=3.0,
            )
            p_code, p_res = _http_json(
                "POST",
                f"{self.pi_durable_url}/v1/read-only",
                {"sessionId": sid, "enabled": bool(enabled), "requestId": request_id},
                timeout=3.0,
            )
            with self._lock:
                if enabled:
                    self.pi_read_only_sessions.add(sid)
                else:
                    self.pi_read_only_sessions.discard(sid)
            self.emit_delta("read_only_toggled", {"sessionId": sid, "enabled": bool(enabled)})
            return {
                "ok": True,
                "session_id": sid,
                "read_only": bool(enabled),
                "guardrails_http": g_code,
                "guardrails": g_res,
                "pi_durable_http": p_code,
                "pi_durable": p_res,
            }

        return self.ledger.execute(request_id, f"read_only:{sid}:{enabled}", _apply)

    def set_global_pause(
        self,
        paused: bool,
        *,
        reason: str = "",
        request_id: str | None = None,
    ) -> tuple[dict[str, Any], bool]:
        def _apply() -> dict[str, Any]:
            code, res = _http_json(
                "POST",
                f"{self.guardrails_url}/v1/global-pause",
                {"paused": bool(paused), "reason": reason},
                timeout=3.0,
            )
            self.emit_delta("global_pause_toggled", {"paused": bool(paused), "reason": reason})
            if paused:
                self.alerts.dispatch(
                    "breaker_tripped",
                    f"global-pause:{reason or 'operator'}",
                    "Global Fleet Pause Active",
                    reason or "All agent LLM calls and mutating tools halted by operator.",
                )
            return {"ok": code == 200, "paused": bool(paused), "reason": reason, "upstream": res}

        return self.ledger.execute(request_id, f"global_pause:{paused}", _apply)

    def decide_memory_staged(
        self,
        layer: str,
        staged_id: str,
        decision: str,
        *,
        reason: str = "",
        request_id: str | None = None,
    ) -> tuple[dict[str, Any], bool]:
        dec = decision.strip().lower()
        if dec not in ("approve", "reject"):
            raise ValueError(f"Unsupported memory decision: {decision}")

        def _apply() -> dict[str, Any]:
            if layer == "L2-honcho":
                items = []
                if self.honcho_staged_file.is_file():
                    items = json.loads(self.honcho_staged_file.read_text(encoding="utf-8"))
                target = None
                for it in items:
                    if it.get("staged_id") == staged_id and it.get("status") == "pending":
                        target = it
                        it["status"] = "approved" if dec == "approve" else "rejected"
                        it["resolved_at"] = utc_now()
                        break
                if not target:
                    raise FileNotFoundError(f"Honcho staged write not found: {staged_id}")
                self.honcho_staged_file.write_text(json.dumps(items, indent=2) + "\n", encoding="utf-8")
                replay_res = None
                if dec == "approve":
                    ws = urllib.parse.quote(str(target.get("workspace") or "default"), safe="")
                    sid = urllib.parse.quote(str(target.get("session_id") or "default"), safe="")
                    _, replay_res = _http_json(
                        "POST",
                        f"{self.honcho_url}/v3/workspaces/{ws}/sessions/{sid}/messages",
                        {"messages": [{"peer_id": target.get("peer_id", "operator"), "content": target.get("content", "")}]},
                        timeout=3.0,
                    )
                self.emit_delta("memory_staged_decided", {"layer": layer, "staged_id": staged_id, "decision": dec})
                return {"ok": True, "layer": layer, "staged_id": staged_id, "decision": dec, "upstream": replay_res}

            code, res = _http_json(
                "POST",
                f"{self.gbrain_url}/v1/staged-writes/decide",
                {"staged_id": staged_id, "decision": dec, "reason": reason},
                timeout=3.0,
            )
            if code < 200 or code >= 300:
                raise RuntimeError(f"GBrain staged write decision failed (HTTP {code}): {res}")
            self.emit_delta("memory_staged_decided", {"layer": "L3-gbrain", "staged_id": staged_id, "decision": dec})
            return {"ok": True, "layer": "L3-gbrain", "staged_id": staged_id, "decision": dec, "upstream": res}

        return self.ledger.execute(request_id, f"memory:{layer}:{staged_id}:{dec}", _apply)

    def handle_ws_command(self, msg: dict[str, Any]) -> dict[str, Any]:
        op = str(msg.get("type") or "")
        request_id = str(msg.get("requestId") or "") or None
        if op == "ping":
            return {"type": "ack", "requestId": request_id, "ok": True, "pong": utc_now()}
        try:
            if op == "decide_memo":
                res, replay = self.decide_memo(
                    msg["taskId"],
                    key=str(msg["key"]),
                    decision=str(msg.get("decision") or ("allow" if msg.get("allow") else "deny")),
                    feedback=str(msg.get("feedback") or ""),
                    session_id=str(msg.get("sessionId") or ""),
                    request_id=request_id,
                )
            elif op == "steer":
                res, replay = self.inject_steer(
                    str(msg.get("instruction") or msg.get("content") or ""),
                    session_id=str(msg.get("sessionId") or ""),
                    request_id=request_id,
                )
            elif op == "set_read_only":
                res, replay = self.toggle_read_only(
                    str(msg.get("sessionId") or ""),
                    enabled=bool(msg.get("enabled", True)),
                    request_id=request_id,
                )
            elif op == "global_pause":
                res, replay = self.set_global_pause(
                    bool(msg.get("paused", True)),
                    reason=str(msg.get("reason") or ""),
                    request_id=request_id,
                )
            elif op == "decide_memory":
                res, replay = self.decide_memory_staged(
                    str(msg.get("layer") or "L3-gbrain"),
                    str(msg["stagedId"]),
                    str(msg["decision"]),
                    reason=str(msg.get("reason") or ""),
                    request_id=request_id,
                )
            else:
                return {"type": "ack", "requestId": request_id, "ok": False, "error": f"Unknown WS op: {op}"}
            return {
                "type": "ack",
                "requestId": request_id,
                "ok": True,
                "idempotentReplay": replay,
                "result": res,
            }
        except Exception as exc:
            return {"type": "ack", "requestId": request_id, "ok": False, "error": str(exc)}


def _allowed_preview_roots(state: CommandCenterState) -> tuple[Path, ...]:
    roots = [
        Path.home() / "Notes/EverOS",
        Path.home() / "Clan/NFP",
        Path.home() / "Projects",
        Path("/persist/var/lib/pi-agent/sessions"),
        state.vault_dir,
        state.repo_dir,
    ]
    return tuple(r.expanduser().resolve() for r in roots)


def preview_file_safe(raw_path: str, allowed_roots: tuple[Path, ...]) -> tuple[int, dict[str, Any]]:
    try:
        target = Path(raw_path).expanduser().resolve()
    except Exception as exc:
        return 400, {"ok": False, "error": str(exc)}
    low = str(target).lower()
    if any(tok in low for tok in ("/secrets", "sops-nix", ".env", "id_ed25519", "id_rsa", ".age", ".human_token")):
        return 403, {"ok": False, "error": "Sensitive path blocked"}
    if not any(target == root or root in target.parents for root in allowed_roots):
        return 403, {"ok": False, "error": "Path outside allowed review roots"}
    if not target.exists():
        return 404, {"ok": False, "error": "File not found"}
    if target.is_dir():
        entries = sorted(p.name + ("/" if p.is_dir() else "") for p in target.iterdir())[:100]
        return 200, {"ok": True, "path": str(target), "is_dir": True, "content": "\n".join(entries)}
    txt = target.read_text(encoding="utf-8", errors="replace")
    if len(txt) > 24000:
        txt = txt[:12000] + "\n\n... [truncated] ...\n\n" + txt[-10000:]
    return 200, {"ok": True, "path": str(target), "is_dir": False, "content": sanitize_text(txt, 25000)}


def preview_worktree_diff(raw_path: str, allowed_roots: tuple[Path, ...]) -> tuple[int, dict[str, Any]]:
    try:
        target = Path(raw_path).expanduser().resolve()
    except Exception as exc:
        return 400, {"ok": False, "error": str(exc)}
    if not any(target == root or root in target.parents for root in allowed_roots) and "-agy-worktrees" not in str(target):
        return 403, {"ok": False, "error": "Worktree path outside allowed roots"}
    if not target.is_dir():
        return 404, {"ok": False, "error": "Worktree directory not found"}
    proc = subprocess.run(
        ["git", "-C", str(target), "diff", "--no-color", "-U2"],
        capture_output=True,
        text=True,
        timeout=3.0,
        check=False,
    )
    stat = subprocess.run(
        ["git", "-C", str(target), "status", "--short"],
        capture_output=True,
        text=True,
        timeout=2.0,
        check=False,
    )
    return 200, {
        "ok": True,
        "path": str(target),
        "status_short": stat.stdout.strip()[:2000],
        "diff": sanitize_text(proc.stdout.strip(), 20000) or "(clean working tree)",
    }


def make_handler(state: CommandCenterState, ui_dir: Path, port: int) -> type[BaseHTTPRequestHandler]:
    allowed_roots = _allowed_preview_roots(state)
    static_files = {
        "/app.css": ("text/css; charset=utf-8", ui_dir / "app.css"),
        "/app.js": ("application/javascript; charset=utf-8", ui_dir / "app.js"),
    }

    class CommandCenterHandler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def log_message(self, fmt: str, *args: Any) -> None:
            pass

        def _send_json(self, code: int, payload: Any) -> None:
            raw = json.dumps(payload, ensure_ascii=False).encode("utf-8")
            self.send_response(code)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)

        def _read_json(self) -> dict[str, Any]:
            length = int(self.headers.get("Content-Length", "0"))
            if length <= 0:
                return {}
            if length > 524288:
                raise ValueError("Payload too large")
            parsed = json.loads(self.rfile.read(length).decode("utf-8"))
            if not isinstance(parsed, dict):
                raise ValueError("JSON body must be an object")
            return parsed

        def _request_id(self, body: dict[str, Any]) -> str | None:
            return (self.headers.get("X-Request-Id") or str(body.get("requestId") or "")).strip() or None

        def _require_human(self) -> bool:
            # Allow authenticated Authentik proxy user OR browser CSRF double-submit token
            if self.headers.get("X-Authentik-Username"):
                return True
            cookie_hdr = self.headers.get("Cookie", "")
            jar = http.cookies.SimpleCookie()
            try:
                jar.load(cookie_hdr)
            except Exception:
                pass
            cval = jar["nfp_gate_human"].value if "nfp_gate_human" in jar else ""
            hval = self.headers.get("X-Gate-CSRF", "")
            if not state.gate_store.verify_human(cval, hval):
                self._send_json(
                    HTTPStatus.FORBIDDEN,
                    {"error": "Human-only endpoint: browser CSRF token or Authentik session required"},
                )
                return False
            return True

        def _handle_ws_upgrade(self) -> None:
            ws_key = self.headers.get("Sec-WebSocket-Key")
            if not ws_key:
                self._send_json(HTTPStatus.BAD_REQUEST, {"error": "Missing Sec-WebSocket-Key"})
                return
            accept = compute_accept_key(ws_key)
            resp = (
                "HTTP/1.1 101 Switching Protocols\r\n"
                "Upgrade: websocket\r\n"
                "Connection: Upgrade\r\n"
                f"Sec-WebSocket-Accept: {accept}\r\n\r\n"
            ).encode("ascii")
            self.connection.sendall(resp)
            conn = WebSocketServerConn(self.connection)
            state.register_ws(conn)
            try:
                while not conn.closed:
                    try:
                        msg = conn.recv_json(timeout=30.0)
                    except ConnectionError:
                        break
                    if msg is None:
                        continue
                    ack = state.handle_ws_command(msg)
                    conn.send_json(ack)
            finally:
                state.unregister_ws(conn)
                conn.close()
                self.close_connection = True

        def do_HEAD(self) -> None:
            parsed = urllib.parse.urlparse(self.path)
            if parsed.path in ("/", "/index.html", "/health", "/api/health"):
                self.send_response(HTTPStatus.OK)
                self.send_header("Content-Length", "0")
                self.end_headers()
            else:
                self.send_response(HTTPStatus.NOT_FOUND)
                self.send_header("Content-Length", "0")
                self.end_headers()

        def do_GET(self) -> None:
            parsed = urllib.parse.urlparse(self.path)
            path = parsed.path
            qs = urllib.parse.parse_qs(parsed.query)

            if path == "/ws" and self.headers.get("Upgrade", "").lower() == "websocket":
                self._handle_ws_upgrade()
                return

            if path in ("/", "/index.html"):
                html_path = ui_dir / "index.html"
                html = html_path.read_text(encoding="utf-8")
                tok = state.gate_store.human_token()
                html = html.replace("__NFP_GATE_CSRF__", tok)
                body = html.encode("utf-8")
                self.send_response(HTTPStatus.OK)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Cache-Control", "no-store")
                self.send_header("Set-Cookie", f"nfp_gate_human={tok}; Path=/; HttpOnly; SameSite=Strict")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
                return

            if path in static_files:
                ctype, fpath = static_files[path]
                body = fpath.read_bytes()
                self.send_response(HTTPStatus.OK)
                self.send_header("Content-Type", ctype)
                self.send_header("Cache-Control", "no-store")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
                return

            try:
                if path in ("/health", "/api/health"):
                    actions = state.gate_store.list_actions()
                    outbox = state.gate_store.list_outbox()
                    cards = state.gate_store.list_pending_cards()
                    pending_actions = [a for a in actions if a.get("status") in ("pending", "in_progress", "deferred")]
                    pending_outbox = [o for o in outbox if o.get("status") == "pending_approval"]
                    pending_memos = [m for m in state.pi_memos.values() if m.get("status") == "pending"]
                    self._send_json(
                        HTTPStatus.OK,
                        {
                            "ok": True,
                            "status": "ok",
                            "service": "nfp-command-center",
                            "host": HOST_ID,
                            "port": port,
                            "url": state.public_url,
                            "pi_ws_connected": state.pi_ws_connected,
                            "pending_memos": len(pending_memos),
                            "pending_actions": len(pending_actions),
                            "pending_outbox": len(pending_outbox),
                            "pending_cards": len(cards),
                            "timestamp": utc_now(),
                        },
                    )
                elif path == "/api/snapshot":
                    self._send_json(HTTPStatus.OK, state.build_snapshot())
                elif path == "/api/events":
                    self.send_response(HTTPStatus.OK)
                    self.send_header("Content-Type", "text/event-stream")
                    self.send_header("Cache-Control", "no-cache")
                    self.send_header("Connection", "keep-alive")
                    self.end_headers()
                    q = state.broker.subscribe()
                    try:
                        hello = json.dumps({"type": "hello", "service": "nfp-command-center", "timestamp": utc_now()})
                        self.wfile.write(f"data: {hello}\n\n".encode("utf-8"))
                        self.wfile.flush()
                        while True:
                            try:
                                ev = q.get(timeout=15.0)
                                self.wfile.write(f"data: {json.dumps(ev, ensure_ascii=False)}\n\n".encode("utf-8"))
                                self.wfile.flush()
                            except queue.Empty:
                                self.wfile.write(b": keepalive\n\n")
                                self.wfile.flush()
                    except (BrokenPipeError, ConnectionResetError, OSError):
                        pass
                    finally:
                        state.broker.unsubscribe(q)
                        self.close_connection = True
                elif path == "/api/guardrails":
                    self._send_json(HTTPStatus.OK, state.fetch_guardrails())
                elif path == "/api/memory/hygiene":
                    self._send_json(HTTPStatus.OK, state.fetch_memory_hygiene())
                elif path == "/api/herdr/sessions":
                    self._send_json(HTTPStatus.OK, {"sessions": state.discover_herdr_sessions()})
                elif path == "/api/file-preview":
                    raw_p = (qs.get("path") or [""])[0].strip()
                    code, payload = preview_file_safe(raw_p, allowed_roots)
                    self._send_json(code, payload)
                elif path == "/api/worktree-diff":
                    raw_p = (qs.get("path") or [""])[0].strip()
                    code, payload = preview_worktree_diff(raw_p, allowed_roots)
                    self._send_json(code, payload)
                # ── nfp-gate 100% compatibility routes ──────────────────────
                elif path == "/api/actions":
                    items = state.gate_store.list_actions(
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
                    res = state.gate_store.pickup_secret(item_id, actor=actor)
                    self._send_json(HTTPStatus.OK if res.get("ok") else HTTPStatus.NOT_FOUND, res)
                elif path.startswith("/api/actions/"):
                    item_id = urllib.parse.unquote(path.split("/", 3)[3])
                    item = state.gate_store.get_action(item_id)
                    self._send_json(HTTPStatus.OK if item else HTTPStatus.NOT_FOUND, {"action": item} if item else {"error": "Not found"})
                elif path == "/api/outbox":
                    self._send_json(HTTPStatus.OK, {"items": state.gate_store.list_outbox()})
                elif path.startswith("/api/outbox/"):
                    item_id = urllib.parse.unquote(path.split("/", 3)[3])
                    item = state.gate_store.get_outbox_item(item_id)
                    self._send_json(HTTPStatus.OK if item else HTTPStatus.NOT_FOUND, {"item": item} if item else {"error": "Not found"})
                elif path == "/api/portfolio":
                    self._send_json(HTTPStatus.OK, {"portfolio": state.gate_store.get_portfolio()})
                elif path == "/api/pending":
                    self._send_json(HTTPStatus.OK, {"cards": state.gate_store.list_pending_cards()})
                elif path == "/favicon.ico":
                    self.send_response(HTTPStatus.NO_CONTENT)
                    self.send_header("Content-Length", "0")
                    self.end_headers()
                else:
                    self._send_json(HTTPStatus.NOT_FOUND, {"error": "Unknown route", "path": path})
            except ValueError as exc:
                self._send_json(HTTPStatus.BAD_REQUEST, {"error": str(exc)})
            except Exception as exc:
                self._send_json(HTTPStatus.INTERNAL_SERVER_ERROR, {"error": str(exc)})

        def do_POST(self) -> None:
            parsed = urllib.parse.urlparse(self.path)
            path = parsed.path
            try:
                body = self._read_json()
                req_id = self._request_id(body)

                # Agent-callable ingestion endpoints (no human CSRF needed)
                if path == "/api/memos":
                    card = state.record_memo_card(body)
                    self._send_json(HTTPStatus.CREATED, {"ok": True, "card": card})
                elif path == "/api/agy/deltas":
                    run = state.record_agy_delta(body)
                    self._send_json(HTTPStatus.OK, {"ok": True, "run": run})
                elif path == "/api/tasks/escalate":
                    entry = {"id": f"esc-{uuid.uuid4().hex[:8]}", **body, "timestamp": utc_now()}
                    with state._lock:
                        state.escalations.append(entry)
                        state.escalations = state.escalations[-40:]
                    state.emit_delta("escalation", {"entry": entry})
                    if body.get("breaker") or body.get("code") in (
                        "RETRY_LOOP_TRIPPED",
                        "SESSION_SPEND_CAP_EXCEEDED",
                        "VELOCITY_HALT_5X",
                        "GLOBAL_PAUSED",
                    ):
                        state.alerts.dispatch(
                            "breaker_tripped",
                            str(body.get("event_id") or body.get("session_id") or entry["id"]),
                            f"Breaker Tripped: {body.get('code') or 'HALT'}",
                            str(body.get("reason") or body.get("summary") or "Session halted by circuit breaker"),
                        )
                    self._send_json(HTTPStatus.OK, {"ok": True, "escalation": entry})
                elif path == "/api/alerts/breaker":
                    eid = str(body.get("event_id") or f"breaker-{body.get('session_id', 'fleet')}-{body.get('code', 'halt')}")
                    res = state.alerts.dispatch(
                        "breaker_tripped",
                        eid,
                        str(body.get("title") or f"Breaker Tripped ({body.get('code', 'HALT')})"),
                        str(body.get("reason") or "Runtime circuit breaker halted execution"),
                    )
                    state.emit_delta("breaker_tripped", {"event_id": eid, "code": body.get("code"), "reason": body.get("reason")})
                    self._send_json(HTTPStatus.OK, res)
                elif path == "/api/projects/receipt-append":
                    entry = {
                        "id": f"rcpt-{uuid.uuid4().hex[:8]}",
                        "agent": str(body.get("agent") or "pi"),
                        "title": str(body.get("title") or body.get("project") or "Work Receipt"),
                        "summary": sanitize_text(str(body.get("summary") or body.get("note") or ""), 240),
                        "timestamp": utc_now(),
                    }
                    with state._lock:
                        state.completed_digest.insert(0, entry)
                        state.completed_digest = state.completed_digest[:40]
                    state.emit_delta("receipt_appended", {"entry": entry})
                    self._send_json(HTTPStatus.OK, {"ok": True, "receipt": entry})
                elif path == "/api/actions":
                    record = state.gate_store.create_action(body)
                    state.emit_delta("gate_action_created", {"action": record})
                    if body.get("notify", True):
                        state.alerts.dispatch(
                            "needs_approval",
                            f"gate-{record['id']}",
                            f"NFP Gate ({record.get('type', 'manual')}): {record.get('title', record['id'])}",
                            str(record.get("why") or record.get("description") or ""),
                        )
                        threading.Thread(target=notify_side_effects, args=(record,), daemon=True).start()
                    self._send_json(HTTPStatus.CREATED, {"action": record})
                elif path == "/api/open":
                    res = state.gate_store.request_open(str(body.get("id") or ""))
                    state.emit_delta("gate_open", {"id": str(body.get("id") or "")})
                    self._send_json(HTTPStatus.OK, res)
                elif m := re.match(r"^/api/actions/([^/]+)/cancel$", path):
                    item_id = urllib.parse.unquote(m.group(1))
                    rec = state.gate_store.resolve_action(
                        item_id, "cancel", actor=str(body.get("agent_id") or "agent"), note=str(body.get("reason") or "")
                    )
                    state.emit_delta("gate_action_resolved", {"action": rec})
                    self._send_json(HTTPStatus.OK, {"action": rec})

                # ── Human-only idempotent control plane mutations ───────────
                elif m := re.match(r"^/api/memos/([^/]+)/decide$", path):
                    if not self._require_human():
                        return
                    task_id = urllib.parse.unquote(m.group(1))
                    res, replay = state.decide_memo(
                        task_id,
                        key=str(body.get("key") or ""),
                        decision=str(body.get("decision") or ("allow" if body.get("allow") else "deny")),
                        feedback=str(body.get("feedback") or ""),
                        session_id=str(body.get("sessionId") or ""),
                        decided_by=self.headers.get("X-Authentik-Username") or "operator",
                        request_id=req_id,
                    )
                    self._send_json(HTTPStatus.OK, {**res, "requestId": req_id, "idempotentReplay": replay})
                elif path == "/api/steer":
                    if not self._require_human():
                        return
                    res, replay = state.inject_steer(
                        str(body.get("instruction") or body.get("content") or ""),
                        session_id=str(body.get("sessionId") or ""),
                        request_id=req_id,
                    )
                    self._send_json(HTTPStatus.OK, {**res, "requestId": req_id, "idempotentReplay": replay})
                elif m := re.match(r"^/api/sessions/([^/]+)/read-only$", path):
                    if not self._require_human():
                        return
                    sid = urllib.parse.unquote(m.group(1))
                    res, replay = state.toggle_read_only(
                        sid, enabled=bool(body.get("enabled", True)), request_id=req_id
                    )
                    self._send_json(HTTPStatus.OK, {**res, "requestId": req_id, "idempotentReplay": replay})
                elif path == "/api/governance/pause":
                    if not self._require_human():
                        return
                    res, replay = state.set_global_pause(
                        bool(body.get("paused", True)),
                        reason=str(body.get("reason") or ""),
                        request_id=req_id,
                    )
                    self._send_json(HTTPStatus.OK, {**res, "requestId": req_id, "idempotentReplay": replay})
                elif path == "/api/memory/staged/decide":
                    if not self._require_human():
                        return
                    res, replay = state.decide_memory_staged(
                        str(body.get("layer") or "L3-gbrain"),
                        str(body.get("staged_id") or body.get("stagedId") or ""),
                        str(body.get("decision") or "reject"),
                        reason=str(body.get("reason") or ""),
                        request_id=req_id,
                    )
                    self._send_json(HTTPStatus.OK, {**res, "requestId": req_id, "idempotentReplay": replay})
                elif path == "/api/memory/consolidate":
                    if not self._require_human():
                        return
                    code, res = _http_json("POST", f"{state.gbrain_url}/v1/consolidate", {}, timeout=10.0)
                    state.emit_delta("memory_consolidated", {"report": res})
                    self._send_json(HTTPStatus.OK if code == 200 else HTTPStatus.BAD_GATEWAY, res)
                elif m := re.match(r"^/api/actions/([^/]+)/(approve|reject|complete|defer)$", path):
                    if not self._require_human():
                        return
                    item_id = urllib.parse.unquote(m.group(1))
                    act = m.group(2)

                    def _do_gate() -> dict[str, Any]:
                        rec = state.gate_store.resolve_action(
                            item_id,
                            act,
                            actor=self.headers.get("X-Authentik-Username") or "human",
                            note=str(body.get("note") or body.get("reason") or ""),
                            responses=body.get("responses") if isinstance(body.get("responses"), dict) else None,
                            secret_responses=body.get("secret_responses")
                            if isinstance(body.get("secret_responses"), dict)
                            else None,
                            checked_steps=body.get("checked_steps")
                            if isinstance(body.get("checked_steps"), list)
                            else None,
                        )
                        state.emit_delta("gate_action_resolved", {"action": rec})
                        return {"action": rec}

                    res, replay = state.ledger.execute(req_id, f"gate:{item_id}:{act}", _do_gate)
                    self._send_json(HTTPStatus.OK, {**res, "requestId": req_id, "idempotentReplay": replay})
                elif m := re.match(r"^/api/outbox/([^/]+)/(approve|reject)$", path):
                    if not self._require_human():
                        return
                    item_id = urllib.parse.unquote(m.group(1))
                    rec = state.gate_store.decide_outbox(item_id, m.group(2), reason=str(body.get("reason") or ""))
                    state.emit_delta("outbox_decided", {"item": rec})
                    self._send_json(HTTPStatus.OK, {"item": rec})
                elif m := re.match(r"^/api/pending/([^/]+)/decide$", path):
                    if not self._require_human():
                        return
                    card_id = urllib.parse.unquote(m.group(1))
                    rec = state.gate_store.decide_pending_card(card_id, str(body.get("decision") or "reject"))
                    state.emit_delta("pending_card_decided", {"card": rec})
                    self._send_json(HTTPStatus.OK, {"card": rec})
                else:
                    self._send_json(HTTPStatus.NOT_FOUND, {"error": "Unknown route", "path": path})
            except FileNotFoundError as exc:
                self._send_json(HTTPStatus.NOT_FOUND, {"error": str(exc)})
            except ValueError as exc:
                self._send_json(HTTPStatus.BAD_REQUEST, {"error": str(exc)})
            except Exception as exc:
                self._send_json(HTTPStatus.INTERNAL_SERVER_ERROR, {"error": str(exc)})

    return CommandCenterHandler


def start_server(
    state: CommandCenterState,
    *,
    host: str = "127.0.0.1",
    port: int = 3102,
    ui_dir: Path | None = None,
) -> ThreadingHTTPServer:
    resolved_ui = ui_dir or (HERE / "command_center_ui")
    srv = ThreadingHTTPServer((host, port), make_handler(state, resolved_ui, port))
    srv.daemon_threads = True
    return srv


def main() -> int:
    parser = argparse.ArgumentParser(description="NFP Unified Command Center (:3102)")
    parser.add_argument("--host", default=os.environ.get("COMMAND_CENTER_HOST", "0.0.0.0"))
    parser.add_argument("--port", type=int, default=int(os.environ.get("COMMAND_CENTER_PORT", "3102")))
    args = parser.parse_args()

    state = CommandCenterState(
        data_dir=Path(os.environ.get("OVERSIGHT_DATA_DIR", "/var/lib/agent-oversight")),
        gate_data_dir=Path(os.environ.get("NFP_GATE_DATA_DIR", str(Path.home() / ".local/share/nfp-gate"))),
        books_root=Path(os.environ.get("NFP_GATE_BOOKS_ROOT", str(Path.home() / "Projects/Autonomous_Income/Books"))),
        alert_dir=Path(os.environ.get("NFP_ALERT_DIR", str(Path.home() / ".local/share/nfp-alerts"))),
        pi_durable_url=os.environ.get("PI_DURABLE_URL", "http://127.0.0.1:8089"),
        guardrails_url=os.environ.get("GUARDRAILS_URL", "http://127.0.0.1:4005"),
        gbrain_url=os.environ.get("GBRAIN_URL", "http://127.0.0.1:8012"),
        honcho_url=os.environ.get("HONCHO_URL", "http://127.0.0.1:8000"),
        todo_file=Path(os.environ.get("NFP_TODO_FILE", str(Path.home() / "Notes/EverOS/todo.md"))),
        vault_dir=Path(os.environ.get("GBRAIN_VAULT_DIR", str(Path.home() / "Notes/EverOS"))),
        langfuse_url=os.environ.get("LANGFUSE_URL", "https://langfuse.nfp.nix"),
        grafana_url=os.environ.get("GRAFANA_URL", "https://grafana.nfp.nix"),
        public_url=os.environ.get("NFP_GATE_URL", "https://gate.nfp.nix"),
    )
    srv = start_server(state, host=args.host, port=args.port)
    print(f"[nfp-command-center] Listening on http://{args.host}:{args.port}", flush=True)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        state.close()
        srv.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
