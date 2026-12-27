#!/usr/bin/env python3
"""
Phase 3 Backend Verification:
  1. WebSocket `hello -> snapshot -> deltas` handshake & live delta broadcast.
  2. `requestId` idempotency across WS & HTTP mutations (zero double-apply).
  3. Live Pi Durable Memo approval pause-and-resume executed through Command Center.
  4. Non-blocking `/steer` + per-session Read-Only Tool Kill Switch (no daemon restart).
  5. Global Pause/Resume on :4005 Guardrails.
  6. Full `nfp-gate` KYC + one-time ephemeral secret pickup compatibility on :3102.
"""

from __future__ import annotations

import json
import os
import re
import socket
import subprocess
import sys
import tempfile
import threading
import time
import unittest
import urllib.error
import urllib.request
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[4]
sys.path.insert(0, str(REPO_ROOT / "layers/70-agents/77-dash-desk-ui"))
sys.path.insert(0, str(REPO_ROOT / "layers/70-agents/78-llm-routers"))
sys.path.insert(0, str(REPO_ROOT / "layers/70-agents/73-memory"))

from command_center import CommandCenterState, start_server  # noqa: E402
from guardrails import RuntimeCircuitBreakers, make_middleware_server  # noqa: E402
from ws_lite import WebSocketClient  # noqa: E402


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


def _http_json(method: str, url: str, body: dict | None = None, headers: dict | None = None) -> tuple[int, dict]:
    data = json.dumps(body).encode("utf-8") if body is not None else None
    hdrs = {"Accept": "application/json"}
    if data is not None:
        hdrs["Content-Type"] = "application/json"
    if headers:
        hdrs.update(headers)
    req = urllib.request.Request(url, data=data, headers=hdrs, method=method)
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    try:
        with opener.open(req, timeout=5.0) as r:
            return r.status, json.loads(r.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        return exc.code, json.loads(exc.read().decode("utf-8"))


# Node script that starts a real @earendil-works/pi-durable server with a mocked LLM
# returning a high-impact `shell_exec` call so we can verify real Memo pause & resume!
NODE_MEMO_HARNESS = r"""
import path from "node:path";
import { BACKGROUND_CONTEXT } from "@earendil-works/chord/context";
import { createModels } from "@earendil-works/pi-ai/models";
import { fauxAssistantMessage, fauxProvider, fauxToolCall } from "@earendil-works/pi-ai/providers/faux";
import { createRegistry, Harness } from "@earendil-works/pi-durable";
import { openNodeSqliteStorage } from "@earendil-works/pi-durable/storage/sqlite/node";
import { createApprovalExtension, createSessionControlState } from "./dist/src/hooks.js";
import { startPiDurableServer } from "./dist/src/server.js";
import { createNfpTools } from "./dist/src/tools.js";

const tmpDir = process.env.TEST_TMP_DIR;
const port = Number(process.env.TEST_PI_PORT);
const ccUrl = process.env.TEST_CC_URL;
const markerFile = path.join(tmpDir, "memo_exec_count.txt");

const faux = fauxProvider({
  provider: "faux",
  models: [{ id: "tier-ops", name: "Faux Tier Ops" }],
});
faux.setResponses([
  fauxAssistantMessage(
    fauxToolCall("shell_exec", {
      command: `echo ok >> ${JSON.stringify(markerFile)} && echo DONE_AFTER_MEMO`,
    }),
    { stopReason: "toolUse" },
  ),
  fauxAssistantMessage("Memo resumed and completed."),
  fauxAssistantMessage("Steer acknowledged."),
]);

const context = BACKGROUND_CONTEXT;
const models = createModels();
models.setProvider(faux.provider);

const controlState = createSessionControlState();
const registry = createRegistry();
const { extension: toolsExt } = createNfpTools({
  gbrainUrl: "http://127.0.0.1:1",
  todoFilePath: path.join(tmpDir, "todo.md"),
  workspaceRoot: tmpDir,
});
registry.install(toolsExt);
registry.install(
  createApprovalExtension({
    commandCenterUrl: ccUrl,
    controlState,
    predicate: (name) => name === "shell_exec",
  }),
);

const storage = await openNodeSqliteStorage(path.join(tmpDir, "pi.sqlite"));
const harness = await Harness.open(storage, { models, registry }, context);
const root = await harness.root(context, {
  agent: { model: { provider: "faux", modelId: "tier-ops" }, cwd: tmpDir, maxTurns: 10 },
});
harness.resume();

const running = await startPiDurableServer({
  host: "127.0.0.1",
  port,
  harness,
  root,
  context,
  gatewayUrl: "http://127.0.0.1:4005/v1",
  controlState,
});

console.log(JSON.stringify({ ready: true, port: running.port, conversationId: root.id }));
process.on("SIGTERM", async () => {
  await running.close();
  await harness.close(context);
  process.exit(0);
});
"""


class TestCommandCenterWsAndControls(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="nfp-cc-ws-test-"))
        self.guard_port = _free_port()
        self.pi_port = _free_port()
        self.cc_port = _free_port()

        # 1. Start live Guardrails (:4005) server
        self.guard_engine = RuntimeCircuitBreakers(db_path=self.tmp / "guardrails.sqlite")
        self.guard_srv = make_middleware_server(self.guard_engine, host="127.0.0.1", port=self.guard_port)
        self.guard_thread = threading.Thread(target=self.guard_srv.serve_forever, daemon=True)
        self.guard_thread.start()

        # 2. Start live Pi Durable TS server (with real Memo Approval Hook + WS)
        harness_file = REPO_ROOT / "layers/80-lib/83-packages/pi-durable/.tmp-phase3-memo-harness.mjs"
        harness_file.write_text(NODE_MEMO_HARNESS, encoding="utf-8")
        self._harness_file = harness_file
        env = dict(os.environ)
        env["TEST_TMP_DIR"] = str(self.tmp)
        env["TEST_PI_PORT"] = str(self.pi_port)
        env["TEST_CC_URL"] = f"http://127.0.0.1:{self.cc_port}"
        self.pi_proc = subprocess.Popen(
            ["node", str(harness_file)],
            cwd=str(REPO_ROOT / "layers/80-lib/83-packages/pi-durable"),
            env=env,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )
        assert self.pi_proc.stdout is not None
        ready_line = self.pi_proc.stdout.readline().strip()
        ready = json.loads(ready_line)
        self.assertTrue(ready.get("ready"), ready_line)
        self.pi_conversation_id = str(ready["conversationId"])

        # 3. Start live Unified Command Center (:3102) connecting upstream to Pi Durable WS
        (self.tmp / "todo.md").write_text("## Erik\n- [ ] Verify Phase 3\n## Pi\n- [ ] Run memo test\n", encoding="utf-8")
        self.cc_state = CommandCenterState(
            data_dir=self.tmp / "cc-data",
            gate_data_dir=self.tmp / "gate-data",
            books_root=self.tmp / "books",
            alert_dir=self.tmp / "alerts",
            pi_durable_url=f"http://127.0.0.1:{self.pi_port}",
            guardrails_url=f"http://127.0.0.1:{self.guard_port}",
            gbrain_url="http://127.0.0.1:1",
            honcho_url="http://127.0.0.1:1",
            todo_file=self.tmp / "todo.md",
            vault_dir=self.tmp,
            repo_dir=REPO_ROOT,
            connect_pi_ws=True,
        )
        self.cc_srv = start_server(self.cc_state, host="127.0.0.1", port=self.cc_port)
        self.cc_thread = threading.Thread(target=self.cc_srv.serve_forever, daemon=True)
        self.cc_thread.start()
        self.cc_base = f"http://127.0.0.1:{self.cc_port}"

        # Wait for upstream Pi Durable WS bridge to connect
        deadline = time.time() + 5.0
        while not self.cc_state.pi_ws_connected and time.time() < deadline:
            time.sleep(0.05)
        self.assertTrue(self.cc_state.pi_ws_connected, "Command Center failed to connect to Pi Durable WS")

        # Obtain human CSRF cookie + token from GET /
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        with opener.open(f"{self.cc_base}/", timeout=5.0) as resp:
            html = resp.read().decode("utf-8")
            set_cookie = resp.headers.get("Set-Cookie", "")
        m = re.search(r'name="nfp-gate-csrf" content="([^"]+)"', html)
        self.assertIsNotNone(m)
        self.human_headers = {
            "Cookie": set_cookie.split(";", 1)[0],
            "X-Gate-CSRF": m.group(1),
        }

    def tearDown(self) -> None:
        self.cc_state.close()
        self.cc_srv.shutdown()
        self.cc_srv.server_close()
        self.guard_srv.shutdown()
        self.guard_srv.server_close()
        self.pi_proc.terminate()
        try:
            self.pi_proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            self.pi_proc.kill()
        self._harness_file.unlink(missing_ok=True)
        import shutil
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_01_ws_hello_snapshot_deltas_and_request_id_idempotency(self) -> None:
        ws = WebSocketClient(f"ws://127.0.0.1:{self.cc_port}/ws")
        ws.connect()
        try:
            hello = ws.recv_json(timeout=3.0)
            self.assertEqual(hello["type"], "hello")
            self.assertEqual(hello["protocol"], "nfp-command-center-ws/1")
            self.assertTrue(hello["piConnected"])

            snap = ws.recv_json(timeout=3.0)
            self.assertEqual(snap["type"], "snapshot")
            self.assertIn("inbox", snap["data"])
            self.assertIn("approvals", snap["data"])
            self.assertIn("orchestration", snap["data"])
            self.assertIn("governance", snap["data"])
            self.assertIn("memory", snap["data"])

            # Send idempotent WS mutation twice with identical requestId
            rid = "ws-ro-idem-001"
            ws.send_json({"type": "set_read_only", "sessionId": "sess-ws-1", "enabled": True, "requestId": rid})

            ack1 = None
            saw_delta = False
            for _ in range(6):
                frame = ws.recv_json(timeout=3.0)
                if frame["type"] == "deltas":
                    saw_delta = True
                elif frame["type"] == "ack" and frame.get("requestId") == rid:
                    ack1 = frame
                    break
            self.assertIsNotNone(ack1)
            self.assertTrue(ack1["ok"])
            self.assertFalse(ack1["idempotentReplay"])
            self.assertTrue(saw_delta)

            # Replay exact same requestId -> must return cached response with idempotentReplay=True
            ws.send_json({"type": "set_read_only", "sessionId": "sess-ws-1", "enabled": True, "requestId": rid})
            ack2 = ws.recv_json(timeout=3.0)
            self.assertEqual(ack2["type"], "ack")
            self.assertEqual(ack2["requestId"], rid)
            self.assertTrue(ack2["ok"])
            self.assertTrue(ack2["idempotentReplay"])
        finally:
            ws.close()

    def test_02_live_pi_memo_pause_and_resume_through_command_center(self) -> None:
        marker = self.tmp / "memo_exec_count.txt"
        self.assertFalse(marker.exists())

        # Submit task to Pi Durable that triggers high-impact `shell_exec` -> parks on Memo Gate
        code, sub = _http_json("POST", f"{self.cc_base}/api/steer", {"instruction": "Run gated command", "requestId": "steer-memo-1"}, self.human_headers)
        self.assertEqual(code, 200, sub)

        # Wait for parked Memo approval card to arrive in Command Center via WS/POST
        card = None
        deadline = time.time() + 6.0
        while time.time() < deadline:
            _, snap = _http_json("GET", f"{self.cc_base}/api/snapshot")
            pending = [m for m in snap["approvals"]["pi_memos"] if m.get("status") == "pending"]
            if pending:
                card = pending[0]
                break
            time.sleep(0.1)
        self.assertIsNotNone(card, "Pi Durable Memo card did not arrive at Command Center")
        self.assertEqual(card["toolName"], "shell_exec")
        # Confirm tool has NOT executed while parked
        time.sleep(0.2)
        self.assertFalse(marker.exists(), "Gated tool executed before human approval!")

        # Agent cannot self-approve without human CSRF token (HTTP 403)
        c403, _ = _http_json(
            "POST",
            f"{self.cc_base}/api/memos/{card['taskId']}/decide",
            {"key": card["key"], "decision": "allow", "requestId": "unauth-1"},
        )
        self.assertEqual(c403, 403)

        # Human approves Memo via Command Center with requestId idempotency
        c1, d1 = _http_json(
            "POST",
            f"{self.cc_base}/api/memos/{card['taskId']}/decide",
            {"key": card["key"], "decision": "allow", "requestId": "memo-approve-1"},
            self.human_headers,
        )
        self.assertEqual(c1, 200, d1)
        self.assertFalse(d1["idempotentReplay"])

        # Replay identical requestId -> idempotent replay, zero duplicate signal
        c2, d2 = _http_json(
            "POST",
            f"{self.cc_base}/api/memos/{card['taskId']}/decide",
            {"key": card["key"], "decision": "allow", "requestId": "memo-approve-1"},
            self.human_headers,
        )
        self.assertEqual(c2, 200)
        self.assertTrue(d2["idempotentReplay"])

        # Wait for Pi Durable task to resume and execute exactly once
        deadline = time.time() + 6.0
        while not marker.exists() and time.time() < deadline:
            time.sleep(0.1)
        self.assertTrue(marker.exists(), "Pi Durable did not resume and execute after Memo approval")
        self.assertEqual(len(marker.read_text(encoding="utf-8").strip().splitlines()), 1)

    def test_03_non_blocking_steer_and_read_only_kill_switch_and_global_pause(self) -> None:
        # 1. Non-blocking /steer + idempotency
        c1, r1 = _http_json(
            "POST",
            f"{self.cc_base}/api/steer",
            {"instruction": "Switch focus to verification receipt", "requestId": "steer-idem-99"},
            self.human_headers,
        )
        self.assertEqual(c1, 200, r1)
        self.assertTrue(r1["steered"])
        self.assertFalse(r1["idempotentReplay"])
        c2, r2 = _http_json(
            "POST",
            f"{self.cc_base}/api/steer",
            {"instruction": "Switch focus to verification receipt", "requestId": "steer-idem-99"},
            self.human_headers,
        )
        self.assertEqual(c2, 200)
        self.assertTrue(r2["idempotentReplay"])

        # 2. Per-session Read-Only Tool Kill Switch applied WITHOUT restarting daemons
        sid = self.pi_conversation_id
        c_arm, r_arm = _http_json(
            "POST",
            f"{self.cc_base}/api/sessions/{sid}/read-only",
            {"enabled": True, "requestId": "ro-arm-1"},
            self.human_headers,
        )
        self.assertEqual(c_arm, 200, r_arm)
        self.assertTrue(r_arm["read_only"])

        # Verify :4005 Guardrails immediately blocks mutating tool while allowing read-only tool
        blk = self.guard_engine.pre_tool_call(sid, "write_file_checked", "/tmp/x", mutating=True)
        self.assertFalse(blk["allowed"])
        self.assertEqual(blk["code"], "READ_ONLY_KILL_SWITCH")
        ok_read = self.guard_engine.pre_tool_call(sid, "read_file_safe", "/tmp/x", mutating=False)
        self.assertTrue(ok_read["allowed"])

        # Verify Pi Durable kernel also reflects Read-Only state immediately without restart
        _, pi_ro = _http_json("GET", f"http://127.0.0.1:{self.pi_port}/v1/read-only")
        self.assertIn(sid, pi_ro["readOnlySessions"])

        # Disarm Read-Only Kill Switch -> mutating tool allowed again immediately
        c_dis, r_dis = _http_json(
            "POST",
            f"{self.cc_base}/api/sessions/{sid}/read-only",
            {"enabled": False, "requestId": "ro-disarm-1"},
            self.human_headers,
        )
        self.assertEqual(c_dis, 200, r_dis)
        self.assertTrue(self.guard_engine.pre_tool_call(sid, "write_file_checked", "/tmp/x", mutating=True)["allowed"])

        # 3. Global Pause / Resume via Command Center -> :4005
        cp, rp = _http_json(
            "POST",
            f"{self.cc_base}/api/governance/pause",
            {"paused": True, "reason": "Spend drill", "requestId": "pause-1"},
            self.human_headers,
        )
        self.assertEqual(cp, 200, rp)
        llm_blk = self.guard_engine.pre_llm_call("any-session", 0.01)
        self.assertFalse(llm_blk["allowed"])
        self.assertEqual(llm_blk["code"], "GLOBAL_PAUSED")

        cr, rr = _http_json(
            "POST",
            f"{self.cc_base}/api/governance/pause",
            {"paused": False, "reason": "Drill complete", "requestId": "resume-1"},
            self.human_headers,
        )
        self.assertEqual(cr, 200, rr)
        self.assertTrue(self.guard_engine.pre_llm_call("any-session", 0.01)["allowed"])

    def test_04_nfp_gate_kyc_ephemeral_secret_pickup_compat(self) -> None:
        c_create, created = _http_json(
            "POST",
            f"{self.cc_base}/api/actions",
            {
                "title": "Provider KYC Verification",
                "type": "kyc",
                "urgency": "immediate",
                "why": "API billing requires identity confirmation",
                "instructions": "Complete portal form and paste temporary token.",
                "what_to_return": "Temporary token",
                "next_step": "Resume pipeline",
                "fields": [{"name": "kyc_token", "label": "Token", "secret": True}],
                "notify": False,
            },
        )
        self.assertEqual(c_create, 201, created)
        gid = created["action"]["id"]

        # Unauthenticated agent cannot self-complete
        c403, _ = _http_json("POST", f"{self.cc_base}/api/actions/{gid}/complete", {"note": "bypass"})
        self.assertEqual(c403, 403)

        # Human completes with secret
        c_done, done = _http_json(
            "POST",
            f"{self.cc_base}/api/actions/{gid}/complete",
            {"note": "verified", "secret_responses": {"kyc_token": "ephemeral-secret-xyz"}, "requestId": "kyc-1"},
            self.human_headers,
        )
        self.assertEqual(c_done, 200, done)
        self.assertTrue(done["action"]["has_secret_response"])

        # One-time secret pickup succeeds once, then 404
        cp1, p1 = _http_json("GET", f"{self.cc_base}/api/actions/{gid}/pickup?actor=agent")
        self.assertEqual(cp1, 200, p1)
        self.assertEqual(p1["secrets"]["kyc_token"], "ephemeral-secret-xyz")
        cp2, _ = _http_json("GET", f"{self.cc_base}/api/actions/{gid}/pickup?actor=agent")
        self.assertEqual(cp2, 404)


if __name__ == "__main__":
    unittest.main()
