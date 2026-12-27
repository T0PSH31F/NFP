#!/usr/bin/env python3
"""
Phase 3 Finalization (2B) Urgent Push Alert Dispatcher Verification:
  (a) `needs_approval` (Pi Durable Memo + NFP Gate KYC) and `breaker_tripped`
      (3-retry loop, $3/$15 cap, 5x velocity, Global Pause) fire deduplicated
      outbound pings with direct https://gate.nfp.nix deep links across
      configured channels (ntfy-sh, Matrix Synapse, Hermes Telegram bridge).
  (b) Routine `active` and `completed_digest` events fire ZERO outbound pings.
"""

from __future__ import annotations

import json
import shutil
import socket
import sys
import tempfile
import threading
import unittest
import urllib.request
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[4]
sys.path.insert(0, str(REPO_ROOT / "layers/70-agents/77-dash-desk-ui"))

from command_center import CommandCenterState, UrgentAlertDispatcher, start_server  # noqa: E402


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


class TestUrgentAlertDispatcher(unittest.TestCase):
    def test_needs_approval_and_breaker_tripped_dedup_across_channels(self) -> None:
        sent: list[tuple[str, str, dict[str, str], str]] = []

        def fake_send(method: str, url: str, headers: dict[str, str], body: bytes) -> int:
            sent.append((method, url, headers, body.decode("utf-8")))
            return 200

        dispatcher = UrgentAlertDispatcher(
            gate_url="https://gate.nfp.nix",
            channels={
                "ntfy": {"enable": True, "url": "http://127.0.0.1:8099/nfp-alerts", "token": "ntfy-tok"},
                "matrix": {
                    "enable": True,
                    "homeserverUrl": "http://127.0.0.1:8008",
                    "roomId": "!ops:nfp.nix",
                    "accessToken": "mat-tok",
                },
                "telegram": {
                    "enable": True,
                    "endpointUrl": "http://127.0.0.1:8085/telegram/notify",
                    "chatId": "12345",
                    "token": "tg-tok",
                },
            },
            dedup_ttl_seconds=300.0,
            sender=fake_send,
        )

        # 1. Needs Approval -> fires once across all 3 channels with deep link
        r1 = dispatcher.dispatch("needs_approval", "memo-42-abc", "Pi Memo: shell_exec", "Run deploy", now=1000.0)
        self.assertTrue(r1["sent"])
        self.assertFalse(r1["deduplicated"])
        self.assertEqual(r1["deep_link"], "https://gate.nfp.nix/?view=approvals")
        self.assertEqual(len(sent), 3)
        self.assertTrue(all("https://gate.nfp.nix/?view=approvals" in s[3] for s in sent))

        # 2. Duplicate trigger within TTL -> deduplicated (zero extra sends)
        r1_dup = dispatcher.dispatch("needs_approval", "memo-42-abc", "Pi Memo: shell_exec", "Run deploy", now=1050.0)
        self.assertFalse(r1_dup["sent"])
        self.assertTrue(r1_dup["deduplicated"])
        self.assertEqual(len(sent), 3)

        # 3. Breaker Tripped -> fires with governance deep link
        r2 = dispatcher.dispatch(
            "breaker_tripped",
            "sess-1:VELOCITY_HALT_5X",
            "5x Daily Velocity Halt",
            "Rolling 24h spend hit 5.2x baseline",
            now=1100.0,
        )
        self.assertTrue(r2["sent"])
        self.assertEqual(r2["deep_link"], "https://gate.nfp.nix/?view=governance")
        self.assertEqual(len(sent), 6)

        # 4. Routine Active & Completed Digest -> strictly suppressed (ZERO pings)
        r_active = dispatcher.dispatch("active", "sess-2", "Running task", "Working...", now=1120.0)
        r_done = dispatcher.dispatch("completed_digest", "rcpt-9", "Daily build ok", "All green", now=1125.0)
        self.assertFalse(r_active["sent"])
        self.assertTrue(r_active["suppressed"])
        self.assertFalse(r_done["sent"])
        self.assertTrue(r_done["suppressed"])
        self.assertEqual(len(sent), 6)

    def test_command_center_endpoints_fire_only_on_urgent_events(self) -> None:
        tmp = Path(tempfile.mkdtemp(prefix="nfp-cc-alerts-"))
        sent: list[dict] = []

        def fake_send(method: str, url: str, headers: dict[str, str], body: bytes) -> int:
            sent.append({"method": method, "url": url, "headers": headers, "body": body.decode("utf-8")})
            return 200

        dispatcher = UrgentAlertDispatcher(
            gate_url="https://gate.nfp.nix",
            channels={
                "ntfy": {"enable": True, "url": "http://127.0.0.1:8099/nfp-alerts", "token": "ntfy-secret-tok"},
                "matrix": {
                    "enable": True,
                    "homeserverUrl": "http://127.0.0.1:8008",
                    "roomId": "!ops:nfp.nix",
                    "accessToken": "matrix-secret-tok",
                },
            },
            sender=fake_send,
        )
        state = CommandCenterState(
            data_dir=tmp / "cc",
            gate_data_dir=tmp / "gate",
            books_root=tmp / "books",
            alert_dir=tmp / "alerts",
            pi_durable_url="http://127.0.0.1:1",
            guardrails_url="http://127.0.0.1:1",
            gbrain_url="http://127.0.0.1:1",
            honcho_url="http://127.0.0.1:1",
            todo_file=tmp / "todo.md",
            vault_dir=tmp,
            repo_dir=REPO_ROOT,
            connect_pi_ws=False,
            alert_dispatcher=dispatcher,
        )
        port = _free_port()
        srv = start_server(state, host="127.0.0.1", port=port)
        t = threading.Thread(target=srv.serve_forever, daemon=True)
        t.start()
        base = f"http://127.0.0.1:{port}"
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))

        def post(path: str, payload: dict) -> int:
            req = urllib.request.Request(
                f"{base}{path}",
                data=json.dumps(payload).encode("utf-8"),
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            with opener.open(req, timeout=4.0) as r:
                return r.status

        try:
            # Routine Completed Digest receipt -> ZERO push alerts
            self.assertEqual(post("/api/projects/receipt-append", {"agent": "pi", "title": "Routine sync", "summary": "ok"}), 200)
            self.assertEqual(post("/api/agy/deltas", {"task_id": "t1", "branch": "agy/t1", "event": {"type": "final", "result": "done"}}), 200)
            self.assertEqual(len(sent), 0, f"Routine completions must never trigger push pings: {sent}")

            # Urgent Pi Durable Memo -> 1 push alert to BOTH ntfy-sh + Matrix (duplicate POST deduplicated)
            memo = {"taskId": 7, "key": "k99", "toolName": "shell_exec", "argsPreview": "deploy", "status": "pending"}
            self.assertEqual(post("/api/memos", memo), 201)
            self.assertEqual(post("/api/memos", memo), 201)
            self.assertEqual(len(sent), 2)
            self.assertEqual(sent[0]["headers"].get("Authorization"), "Bearer ntfy-secret-tok")
            self.assertEqual(sent[1]["headers"].get("Authorization"), "Bearer matrix-secret-tok")
            self.assertTrue(all("https://gate.nfp.nix/?view=approvals" in s["body"] for s in sent))

            # Urgent Breaker Tripped -> 1 push alert to BOTH ntfy-sh + Matrix
            self.assertEqual(
                post("/api/alerts/breaker", {"session_id": "s-99", "code": "RETRY_LOOP_TRIPPED", "reason": "3 retries"}),
                200,
            )
            self.assertEqual(len(sent), 4)
            self.assertTrue(all("https://gate.nfp.nix/?view=governance" in s["body"] for s in sent[2:]))

            # Hardened auth guard: anonymous ntfy / Matrix without tokens MUST NOT dispatch
            anon_sent: list[str] = []
            anon_disp = UrgentAlertDispatcher(
                gate_url="https://gate.nfp.nix",
                channels={
                    "ntfy": {"enable": True, "url": "http://127.0.0.1:8099/nfp-alerts", "tokenFile": ""},
                    "matrix": {"enable": True, "homeserverUrl": "http://127.0.0.1:8008", "roomId": "!ops:nfp.nix", "accessTokenFile": ""},
                },
                sender=lambda m, u, h, b: (anon_sent.append(u) or 200),
            )
            res_anon = anon_disp.dispatch("needs_approval", "anon-1", "Test", "Should not send anonymously")
            self.assertFalse(res_anon["sent"])
            self.assertEqual(len(anon_sent), 0)
        finally:
            state.close()
            srv.shutdown()
            srv.server_close()
            shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    unittest.main()
