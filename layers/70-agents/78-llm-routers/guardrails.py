#!/usr/bin/env python3
"""
NFP Deterministic Inline Runtime Circuit Breakers & Policy Guard
================================================================
Runs synchronously BEFORE every LLM and tool call, completely outside LLM control
and outside LiteLLM Enterprise. Enforces:
  1. Problem-level loop detection: halt & escalate after 3 consecutive identical
     or semantically equivalent failed retries on the same target.
  2. Hard per-session USD spend caps ($3 routine / $15 deep defaults, Memo-overridable).
  3. Aggregate daily velocity guardrails: WARN at 2.5x 7-day baseline, HALT at 5x.
  4. Per-tool timeout (30s default, overridable for builds), per-run wall-clock
     ceiling (15m default / 3x baseline), and hard step ceiling (100 steps default).
  5. Integrated DamageControlGuard with active Memo overrides.

Zero external Python dependencies (stdlib + sqlite3 WAL only).
"""

from __future__ import annotations

import dataclasses
import hashlib
import json
import os
import re
import sqlite3
import sys
import time
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from socketserver import ThreadingMixIn
from typing import Any, Dict, List, Optional, Tuple

sys.path.insert(0, str(Path(__file__).resolve().parent))
from damage_control import DamageControlGuard  # noqa: E402

DEFAULT_DB_PATH = Path(
    os.environ.get("AGENT_GUARDRAILS_DB", "/var/lib/agent-guardrails/state.sqlite")
)

_UUID_RE = re.compile(
    r"\b[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\b", re.I
)
_HEX_RE = re.compile(r"\b0x[0-9a-f]+\b", re.I)
_ISO_TS_RE = re.compile(
    r"\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}:\d{2}(?:\.\d+)?(?:Z|[+-]\d{2}:?\d{2})?", re.I
)
_NUM_RE = re.compile(r"\b\d+\b")
_WS_RE = re.compile(r"\s+")


def normalize_error_signature(error_text: str) -> str:
    """Normalize volatile tokens (UUIDs, timestamps, line numbers, PIDs) for semantic equivalence."""
    text = (error_text or "").strip().lower()
    text = _ISO_TS_RE.sub("<ts>", text)
    text = _UUID_RE.sub("<uuid>", text)
    text = _HEX_RE.sub("<hex>", text)
    text = re.sub(r"line\s+\d+", "line <n>", text)
    text = re.sub(r"port\s+\d+", "port <n>", text)
    text = re.sub(r"pid[=:\s]+\d+", "pid=<n>", text)
    text = _NUM_RE.sub("<n>", text)
    text = _WS_RE.sub(" ", text).strip()
    return text[:300]


def normalize_target(target: str) -> str:
    return _WS_RE.sub(" ", (target or "").strip().lower())[:256]


def problem_fingerprint(tool_name: str, target: str, error_text: str) -> str:
    canonical = f"{tool_name.strip().lower()}|{normalize_target(target)}|{normalize_error_signature(error_text)}"
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()[:24]


@dataclasses.dataclass
class GuardrailPolicy:
    max_consecutive_retries: int = 3
    routine_session_cap_usd: float = 3.0
    deep_session_cap_usd: float = 15.0
    max_override_cap_usd: float = 50.0
    daily_baseline_usd: float = 5.0
    velocity_warn_multiplier: float = 2.5
    velocity_halt_multiplier: float = 5.0
    default_tool_timeout_s: int = 30
    build_tool_timeout_s: int = 600
    default_run_wall_clock_s: int = 900
    default_max_steps: int = 100


class RuntimeCircuitBreakers:
    def __init__(
        self,
        db_path: Path = DEFAULT_DB_PATH,
        policy: Optional[GuardrailPolicy] = None,
        damage_db_path: Optional[Path] = None,
    ):
        self.db_path = Path(db_path)
        self.policy = policy or GuardrailPolicy()
        self.damage_guard = DamageControlGuard(
            db_path=damage_db_path or (self.db_path.parent / "command_audit.sqlite")
        )
        self._init_db()

    def _connect(self) -> sqlite3.Connection:
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(str(self.db_path), timeout=10.0)
        conn.execute("PRAGMA journal_mode=WAL;")
        conn.execute("PRAGMA synchronous=NORMAL;")
        return conn

    def _init_db(self) -> None:
        with self._connect() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS sessions (
                    session_id TEXT PRIMARY KEY,
                    tier TEXT NOT NULL DEFAULT 'routine',
                    started_at REAL NOT NULL,
                    spend_usd REAL NOT NULL DEFAULT 0.0,
                    cap_usd REAL NOT NULL,
                    steps INTEGER NOT NULL DEFAULT 0,
                    max_steps INTEGER NOT NULL,
                    max_wall_clock_s INTEGER NOT NULL,
                    halted INTEGER NOT NULL DEFAULT 0,
                    halt_reason TEXT,
                    read_only INTEGER NOT NULL DEFAULT 0
                );
                CREATE TABLE IF NOT EXISTS retry_history (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    session_id TEXT NOT NULL,
                    tool_name TEXT NOT NULL,
                    target TEXT NOT NULL,
                    fingerprint TEXT NOT NULL,
                    error_text TEXT NOT NULL,
                    success INTEGER NOT NULL,
                    created_at REAL NOT NULL
                );
                CREATE TABLE IF NOT EXISTS spend_ledger (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    session_id TEXT NOT NULL,
                    model TEXT NOT NULL,
                    cost_usd REAL NOT NULL,
                    recorded_at REAL NOT NULL
                );
                CREATE TABLE IF NOT EXISTS velocity_baseline (
                    id INTEGER PRIMARY KEY CHECK (id = 1),
                    daily_baseline_usd REAL NOT NULL,
                    updated_at REAL NOT NULL
                );
                """
            )
            conn.commit()

    def start_session(
        self,
        session_id: str,
        tier: str = "routine",
        cap_usd: Optional[float] = None,
        max_steps: Optional[int] = None,
        max_wall_clock_s: Optional[int] = None,
        started_at: Optional[float] = None,
    ) -> Dict[str, Any]:
        default_cap = (
            self.policy.deep_session_cap_usd
            if tier == "deep"
            else self.policy.routine_session_cap_usd
        )
        effective_cap = min(
            cap_usd if cap_usd is not None else default_cap,
            self.policy.max_override_cap_usd,
        )
        effective_steps = max_steps or self.policy.default_max_steps
        effective_wall = max_wall_clock_s or self.policy.default_run_wall_clock_s
        now = started_at if started_at is not None else time.time()
        with self._connect() as conn:
            conn.execute(
                """
                INSERT OR REPLACE INTO sessions
                (session_id, tier, started_at, spend_usd, cap_usd, steps, max_steps, max_wall_clock_s, halted, halt_reason, read_only)
                VALUES (?, ?, ?, 0.0, ?, 0, ?, ?, 0, NULL, 0);
                """,
                (session_id, tier, now, effective_cap, effective_steps, effective_wall),
            )
            conn.commit()
        return {
            "session_id": session_id,
            "tier": tier,
            "cap_usd": effective_cap,
            "max_steps": effective_steps,
            "max_wall_clock_s": effective_wall,
        }

    def set_daily_baseline(self, daily_baseline_usd: float) -> None:
        with self._connect() as conn:
            conn.execute(
                "INSERT OR REPLACE INTO velocity_baseline (id, daily_baseline_usd, updated_at) VALUES (1, ?, ?);",
                (max(0.01, float(daily_baseline_usd)), time.time()),
            )
            conn.commit()

    def get_daily_baseline(self) -> float:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT daily_baseline_usd FROM velocity_baseline WHERE id = 1;"
            ).fetchone()
            return float(row[0]) if row else self.policy.daily_baseline_usd

    def rolling_24h_spend(self, now: Optional[float] = None) -> float:
        cutoff = (now if now is not None else time.time()) - 86400.0
        with self._connect() as conn:
            row = conn.execute(
                "SELECT COALESCE(SUM(cost_usd), 0.0) FROM spend_ledger WHERE recorded_at >= ?;",
                (cutoff,),
            ).fetchone()
            return float(row[0] or 0.0)

    def check_velocity(self, projected_cost_usd: float = 0.0, now: Optional[float] = None) -> Dict[str, Any]:
        baseline = self.get_daily_baseline()
        current_24h = self.rolling_24h_spend(now=now)
        projected = current_24h + max(0.0, projected_cost_usd)
        ratio = projected / baseline if baseline > 0 else 0.0
        if ratio >= self.policy.velocity_halt_multiplier:
            return {
                "allowed": False,
                "status": "HALT_VELOCITY_GATE",
                "ratio": round(ratio, 3),
                "rolling_24h_usd": round(current_24h, 4),
                "projected_24h_usd": round(projected, 4),
                "baseline_usd": baseline,
                "escalate": True,
                "reason": f"Daily spend velocity {ratio:.2f}x >= {self.policy.velocity_halt_multiplier}x baseline (${projected:.2f} vs ${baseline:.2f})",
            }
        if ratio >= self.policy.velocity_warn_multiplier:
            return {
                "allowed": True,
                "status": "WARN_VELOCITY",
                "ratio": round(ratio, 3),
                "rolling_24h_usd": round(current_24h, 4),
                "projected_24h_usd": round(projected, 4),
                "baseline_usd": baseline,
                "alert": True,
                "reason": f"Daily spend velocity {ratio:.2f}x >= {self.policy.velocity_warn_multiplier}x baseline",
            }
        return {
            "allowed": True,
            "status": "OK",
            "ratio": round(ratio, 3),
            "rolling_24h_usd": round(current_24h, 4),
            "projected_24h_usd": round(projected, 4),
            "baseline_usd": baseline,
            "alert": False,
        }

    def pre_llm_call(
        self,
        session_id: str,
        estimated_cost_usd: float,
        model: str = "tier-fast",
        now: Optional[float] = None,
    ) -> Dict[str, Any]:
        """Synchronous inline gate executed BEFORE every LLM call."""
        ts = now if now is not None else time.time()
        with self._connect() as conn:
            row = conn.execute(
                "SELECT started_at, spend_usd, cap_usd, steps, max_steps, max_wall_clock_s, halted, halt_reason FROM sessions WHERE session_id = ?;",
                (session_id,),
            ).fetchone()
            if not row:
                self.start_session(session_id, started_at=ts)
                row = conn.execute(
                    "SELECT started_at, spend_usd, cap_usd, steps, max_steps, max_wall_clock_s, halted, halt_reason FROM sessions WHERE session_id = ?;",
                    (session_id,),
                ).fetchone()

            started_at, spend_usd, cap_usd, steps, max_steps, max_wall_clock_s, halted, halt_reason = row

            if halted:
                return {
                    "allowed": False,
                    "code": "SESSION_HALTED",
                    "reason": halt_reason or "Session halted by circuit breaker",
                    "escalate": True,
                }

            elapsed = ts - started_at
            if elapsed > max_wall_clock_s:
                reason = f"Wall-clock ceiling exceeded ({elapsed:.1f}s > {max_wall_clock_s}s)"
                self._halt_session(conn, session_id, reason)
                return {"allowed": False, "code": "WALL_CLOCK_EXCEEDED", "reason": reason, "escalate": True}

            if steps >= max_steps:
                reason = f"Step ceiling exceeded ({steps} >= {max_steps})"
                self._halt_session(conn, session_id, reason)
                return {"allowed": False, "code": "STEP_LIMIT_EXCEEDED", "reason": reason, "escalate": True}

            projected_session = spend_usd + max(0.0, estimated_cost_usd)
            if projected_session > cap_usd:
                reason = f"Session spend cap exceeded (${projected_session:.4f} > ${cap_usd:.2f})"
                self._halt_session(conn, session_id, reason)
                return {
                    "allowed": False,
                    "code": "SESSION_SPEND_CAP_EXCEEDED",
                    "reason": reason,
                    "escalate": True,
                    "requires_memo_override": True,
                }

            velocity = self.check_velocity(projected_cost_usd=estimated_cost_usd, now=ts)
            if not velocity["allowed"]:
                self._halt_session(conn, session_id, velocity["reason"])
                return {
                    "allowed": False,
                    "code": "VELOCITY_HALT_5X",
                    "reason": velocity["reason"],
                    "velocity": velocity,
                    "escalate": True,
                    "requires_memo_override": True,
                }

            conn.execute(
                "UPDATE sessions SET steps = steps + 1 WHERE session_id = ?;",
                (session_id,),
            )
            conn.commit()
            return {
                "allowed": True,
                "code": "OK",
                "step": steps + 1,
                "remaining_budget_usd": round(cap_usd - spend_usd, 4),
                "velocity": velocity,
            }

    def record_llm_spend(
        self, session_id: str, model: str, actual_cost_usd: float, now: Optional[float] = None
    ) -> Dict[str, Any]:
        ts = now if now is not None else time.time()
        cost = max(0.0, float(actual_cost_usd))
        with self._connect() as conn:
            conn.execute(
                "UPDATE sessions SET spend_usd = spend_usd + ? WHERE session_id = ?;",
                (cost, session_id),
            )
            conn.execute(
                "INSERT INTO spend_ledger (session_id, model, cost_usd, recorded_at) VALUES (?, ?, ?, ?);",
                (session_id, model, cost, ts),
            )
            conn.commit()
        return self.check_velocity(0.0, now=ts)

    def override_session_cap(self, session_id: str, new_cap_usd: float, memo_id: str) -> Dict[str, Any]:
        capped = min(float(new_cap_usd), self.policy.max_override_cap_usd)
        with self._connect() as conn:
            conn.execute(
                "UPDATE sessions SET cap_usd = ?, halted = 0, halt_reason = NULL WHERE session_id = ?;",
                (capped, session_id),
            )
            conn.commit()
        return {"session_id": session_id, "cap_usd": capped, "memo_id": memo_id, "resumed": True}

    def set_read_only(self, session_id: str, enabled: bool) -> Dict[str, Any]:
        with self._connect() as conn:
            conn.execute(
                "UPDATE sessions SET read_only = ? WHERE session_id = ?;",
                (1 if enabled else 0, session_id),
            )
            conn.commit()
        return {"session_id": session_id, "read_only": enabled}

    def pre_tool_call(
        self,
        session_id: str,
        tool_name: str,
        target: str,
        mutating: bool = False,
        command: Optional[str] = None,
        is_build: bool = False,
        agent_id: str = "agent",
    ) -> Dict[str, Any]:
        """Synchronous inline gate executed BEFORE every tool call."""
        with self._connect() as conn:
            row = conn.execute(
                "SELECT halted, halt_reason, read_only FROM sessions WHERE session_id = ?;",
                (session_id,),
            ).fetchone()
            if row:
                halted, halt_reason, read_only = row
                if halted:
                    return {
                        "allowed": False,
                        "code": "SESSION_HALTED",
                        "reason": halt_reason or "Session halted",
                        "escalate": True,
                    }
                if read_only and mutating:
                    return {
                        "allowed": False,
                        "code": "READ_ONLY_KILL_SWITCH",
                        "reason": f"Mutating tool '{tool_name}' blocked by active Read-Only Tool Kill Switch",
                        "escalate": True,
                    }

        if command:
            dc = self.damage_guard.inspect_command(command, agent_id=agent_id)
            if not dc["allowed"]:
                return {
                    "allowed": False,
                    "code": "DAMAGE_CONTROL_BLOCKED",
                    "reason": dc["description"],
                    "rule_id": dc["rule_id"],
                    "a2ui_card": dc.get("a2ui_card"),
                    "escalate": True,
                }

        timeout_s = (
            self.policy.build_tool_timeout_s if is_build else self.policy.default_tool_timeout_s
        )
        return {"allowed": True, "code": "OK", "timeout_s": timeout_s}

    def record_tool_outcome(
        self,
        session_id: str,
        tool_name: str,
        target: str,
        success: bool,
        error_text: str = "",
        now: Optional[float] = None,
    ) -> Dict[str, Any]:
        """
        Records a tool execution result and triggers problem-level loop detection.
        Halts & escalates after 3 consecutive identical or semantically equivalent
        failed retries on the same target.
        """
        ts = now if now is not None else time.time()
        fp = problem_fingerprint(tool_name, target, error_text) if not success else "ok"
        norm_target = normalize_target(target)

        with self._connect() as conn:
            if not conn.execute(
                "SELECT 1 FROM sessions WHERE session_id = ?;", (session_id,)
            ).fetchone():
                self.start_session(session_id, started_at=ts)

            conn.execute(
                """
                INSERT INTO retry_history (session_id, tool_name, target, fingerprint, error_text, success, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?);
                """,
                (session_id, tool_name, norm_target, fp, error_text[:500], 1 if success else 0, ts),
            )

            if success:
                conn.commit()
                return {"tripped": False, "consecutive_failures": 0}

            rows = conn.execute(
                """
                SELECT fingerprint, success FROM retry_history
                WHERE session_id = ? AND tool_name = ? AND target = ?
                ORDER BY id DESC LIMIT ?;
                """,
                (session_id, tool_name, norm_target, self.policy.max_consecutive_retries),
            ).fetchall()

            consecutive = 0
            for row_fp, row_ok in rows:
                if row_ok == 0 and row_fp == fp:
                    consecutive += 1
                else:
                    break

            if consecutive >= self.policy.max_consecutive_retries:
                reason = (
                    f"Problem-level loop detected: {consecutive} consecutive semantically equivalent "
                    f"failures on tool='{tool_name}' target='{norm_target}' (fp={fp})"
                )
                self._halt_session(conn, session_id, reason)
                return {
                    "tripped": True,
                    "code": "RETRY_LOOP_TRIPPED",
                    "consecutive_failures": consecutive,
                    "fingerprint": fp,
                    "reason": reason,
                    "escalate": True,
                }

            conn.commit()
            return {"tripped": False, "consecutive_failures": consecutive, "fingerprint": fp}

    def _halt_session(self, conn: sqlite3.Connection, session_id: str, reason: str) -> None:
        conn.execute(
            "UPDATE sessions SET halted = 1, halt_reason = ? WHERE session_id = ?;",
            (reason, session_id),
        )
        conn.commit()

    def get_status(self) -> Dict[str, Any]:
        with self._connect() as conn:
            halted = conn.execute(
                "SELECT session_id, halt_reason, spend_usd, cap_usd, steps FROM sessions WHERE halted = 1;"
            ).fetchall()
            active = conn.execute(
                "SELECT COUNT(*) FROM sessions WHERE halted = 0;"
            ).fetchone()[0]
        return {
            "status": "ok",
            "active_sessions": active,
            "halted_sessions": [
                {
                    "session_id": r[0],
                    "halt_reason": r[1],
                    "spend_usd": r[2],
                    "cap_usd": r[3],
                    "steps": r[4],
                }
                for r in halted
            ],
            "velocity": self.check_velocity(0.0),
        }


class _ThreadedServer(ThreadingMixIn, HTTPServer):
    daemon_threads = True


def serve(host: str = "127.0.0.1", port: int = 4005, db_path: Path = DEFAULT_DB_PATH) -> None:
    engine = RuntimeCircuitBreakers(db_path=db_path)

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, fmt: str, *args: Any) -> None:
            pass

        def _send(self, code: int, payload: Dict[str, Any]) -> None:
            raw = json.dumps(payload).encode("utf-8")
            self.send_response(code)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)

        def do_GET(self) -> None:
            if self.path in ("/health", "/healthz"):
                self._send(200, {"status": "ok", "service": "agent-guardrails"})
            elif self.path == "/v1/status":
                self._send(200, engine.get_status())
            else:
                self._send(404, {"error": "Not found"})

        def do_POST(self) -> None:
            length = int(self.headers.get("Content-Length", "0"))
            body = json.loads(self.rfile.read(length).decode("utf-8")) if length else {}
            if self.path == "/v1/pre-llm":
                res = engine.pre_llm_call(
                    body["session_id"],
                    float(body.get("estimated_cost_usd", 0.0)),
                    body.get("model", "tier-fast"),
                )
                self._send(200 if res["allowed"] else 429, res)
            elif self.path == "/v1/record-spend":
                res = engine.record_llm_spend(
                    body["session_id"], body.get("model", "tier-fast"), float(body.get("cost_usd", 0.0))
                )
                self._send(200, res)
            elif self.path == "/v1/pre-tool":
                res = engine.pre_tool_call(
                    body["session_id"],
                    body["tool_name"],
                    body.get("target", ""),
                    bool(body.get("mutating", False)),
                    body.get("command"),
                    bool(body.get("is_build", False)),
                    body.get("agent_id", "agent"),
                )
                self._send(200 if res["allowed"] else 403, res)
            elif self.path == "/v1/tool-outcome":
                res = engine.record_tool_outcome(
                    body["session_id"],
                    body["tool_name"],
                    body.get("target", ""),
                    bool(body.get("success", False)),
                    body.get("error_text", ""),
                )
                self._send(429 if res.get("tripped") else 200, res)
            elif self.path == "/v1/read-only":
                res = engine.set_read_only(body["session_id"], bool(body.get("enabled", True)))
                self._send(200, res)
            elif self.path == "/v1/override-cap":
                res = engine.override_session_cap(
                    body["session_id"], float(body["new_cap_usd"]), body["memo_id"]
                )
                self._send(200, res)
            else:
                self._send(404, {"error": "Unknown endpoint"})

    srv = _ThreadedServer((host, port), Handler)
    sys.stderr.write(f"[agent-guardrails] Listening on {host}:{port}\n")
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        srv.server_close()


if __name__ == "__main__":
    if "--serve" in sys.argv:
        serve(
            host=os.environ.get("GUARDRAILS_HOST", "127.0.0.1"),
            port=int(os.environ.get("GUARDRAILS_PORT", "4005")),
        )
    else:
        print(json.dumps({"usage": "guardrails.py --serve"}))
