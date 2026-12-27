#!/usr/bin/env python3
"""
Phase 2 Verification:
  1. Live SIGKILL crash-and-resume test against compiled @earendil-works/pi-durable
     Node worker + SQLite WAL storage proving zero double-execution of an unmarked
     side-effecting tool (`side_effect_action`).
  2. Structural checks on buildNpmPackage derivation, ExecStartPre SQLite backup,
     sole todo.md watcher, and agentaflow-books-mcp (:8766) catalog registration.
"""

from __future__ import annotations

import json
import os
import signal
import subprocess
import tempfile
import time
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[4]
CRASH_WORKER = REPO_ROOT / "layers/80-lib/83-packages/pi-durable/dist/test/crash-worker.js"


class TestPiDurableCrashResume(unittest.TestCase):
    def test_live_sigkill_zero_double_execution(self) -> None:
        self.assertTrue(
            CRASH_WORKER.is_file(),
            "Run `npm --prefix layers/80-lib/83-packages/pi-durable run build` before crash-resume test",
        )
        with tempfile.TemporaryDirectory(prefix="pi-sigkill-") as td:
            db_path = Path(td) / "pi-durable.sqlite"
            ledger_path = Path(td) / "side_effects.log"
            ws_dir = Path(td) / "workspace"
            ws_dir.mkdir()

            # 1. Start worker in `run` mode and wait until side_effect_action writes to ledger
            proc = subprocess.Popen(
                ["node", str(CRASH_WORKER), "run", str(db_path), str(ledger_path), str(ws_dir)],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.PIPE,
                text=True,
            )
            try:
                started = False
                deadline = time.time() + 15
                while time.time() < deadline:
                    if ledger_path.exists() and ledger_path.read_text(encoding="utf-8").strip():
                        started = True
                        break
                    if proc.poll() is not None:
                        break
                    time.sleep(0.05)
                if not started:
                    err = proc.stderr.read() if proc.stderr else ""
                    self.fail(f"Worker never executed side_effect_action (stderr={err})")

                # 2. Send real SIGKILL mid-execution!
                os.kill(proc.pid, signal.SIGKILL)
                rc = proc.wait(timeout=10)
                self.assertEqual(rc, -signal.SIGKILL)
            finally:
                if proc.poll() is None:
                    proc.kill()
                    proc.wait(timeout=5)
                if proc.stderr:
                    proc.stderr.close()

            # Confirm external side effect executed exactly ONCE before crash
            before_lines = [l for l in ledger_path.read_text(encoding="utf-8").splitlines() if l.strip()]
            self.assertEqual(len(before_lines), 1, f"Expected 1 side effect before SIGKILL, got {before_lines}")

            # 3. Reopen the SAME SQLite WAL DB and resume cleanly
            resume = subprocess.run(
                ["node", str(CRASH_WORKER), "resume", str(db_path), str(ledger_path), str(ws_dir)],
                capture_output=True,
                text=True,
                timeout=30,
            )
            self.assertEqual(resume.returncode, 0, f"Resume failed: {resume.stderr}")
            summary = json.loads(resume.stdout.strip().splitlines()[-1])

            # 4. Proof: unmarked side-effecting tool was NOT double-executed!
            self.assertEqual(
                summary["executionCount"],
                1,
                f"DOUBLE EXECUTION DETECTED after SIGKILL: {summary['ledger']}",
            )
            tool_results_json = json.dumps(summary["toolResults"]).lower()
            self.assertIn("interrupted", tool_results_json, f"Expected interrupted diagnostic, got {summary['toolResults']}")

    def test_declarative_nix_packaging_and_books_mcp_registration(self) -> None:
        pkg_nix = (REPO_ROOT / "layers/80-lib/83-packages/pi-durable/default.nix").read_text(encoding="utf-8")
        svc_nix = (REPO_ROOT / "layers/70-agents/71-harness/pi-durable-ts.nix").read_text(encoding="utf-8")
        catalog_nix = (REPO_ROOT / "layers/70-agents/75-mcp/server-catalog.nix").read_text(encoding="utf-8")
        pkg_json = json.loads((REPO_ROOT / "layers/80-lib/83-packages/pi-durable/package.json").read_text(encoding="utf-8"))

        # Exact pinned version (no caret/tilde)
        self.assertEqual(pkg_json["dependencies"]["@earendil-works/pi-durable"], "1.12.0")
        self.assertIn("buildNpmPackage", pkg_nix)
        self.assertNotIn("AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA=", pkg_nix)

        # ExecStartPre SQLite backup + sole todo.md watcher + wired to Phase 1 :4005 / GBrain :8012 / OTel :4318
        self.assertIn("ExecStartPre", svc_nix)
        self.assertIn(".backup", svc_nix)
        self.assertIn("hermes-ratchet.enable = lib.mkForce false", svc_nix)
        self.assertIn("pi-coding-agent.enableDaemon = lib.mkForce false", svc_nix)
        self.assertIn("PI_GATEWAY_URL = gatewayUrl", svc_nix)
        self.assertIn("GBRAIN_URL = gbrainUrl", svc_nix)
        self.assertIn("http://127.0.0.1:4318", svc_nix)

        # Books MCP (:8766) & GBrain & Pi Durable MCP registered in server-catalog.nix
        self.assertIn("agentaflow-books-mcp =", catalog_nix)
        self.assertIn(":8766/mcp", catalog_nix)
        self.assertIn("pi-durable-mcp.py", catalog_nix)
        self.assertIn("gbrain-mcp.py", catalog_nix)
        self.assertIn("childAllowlists =", catalog_nix)


if __name__ == "__main__":
    unittest.main()
