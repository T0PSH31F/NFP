#!/usr/bin/env python3
"""
Phase 2 Verification: Unmodified AGY isolated git-worktree coding adapter,
stream-json -> OTel/Command Center parser, independent Evaluator gate,
and agy acp JetBrains/Zed docs.
"""

from __future__ import annotations

import json
import os
import stat
import subprocess
import sys
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO_ROOT / "layers/70-agents/71-harness"))

from agy_worktree_adapter import build_agy_command, run_agy_in_worktree  # noqa: E402


class TestAgyWorktreeAdapter(unittest.TestCase):
    def _init_temp_repo(self, root: Path) -> Path:
        repo = root / "repo"
        repo.mkdir()
        subprocess.run(["git", "init", "-b", "main"], cwd=str(repo), check=True, capture_output=True)
        subprocess.run(["git", "config", "user.email", "test@example.com"], cwd=str(repo), check=True)
        subprocess.run(["git", "config", "user.name", "Test"], cwd=str(repo), check=True)
        (repo / "app.py").write_text("VALUE = 1\n", encoding="utf-8")
        subprocess.run(["git", "add", "."], cwd=str(repo), check=True)
        subprocess.run(["git", "commit", "-m", "init"], cwd=str(repo), check=True, capture_output=True)
        return repo

    def _make_fake_agy(self, root: Path) -> Path:
        fake = root / "fake-agy"
        fake.write_text(
            """#!/usr/bin/env python3
import json, os, sys
from pathlib import Path
# Assert proxy env vars were stripped
for k in ("OPENAI_BASE_URL", "ANTHROPIC_BASE_URL", "AGY_OAUTH_OVERRIDE"):
    assert k not in os.environ, f"Unexpected proxy env var leaked: {k}"
# Record exact argv
Path("argv.json").write_text(json.dumps(sys.argv[1:]), encoding="utf-8")
# Modify file inside isolated worktree
Path("app.py").write_text("VALUE = 42\\n", encoding="utf-8")
print(json.dumps({"type": "tool_use", "tool_name": "edit_file", "path": "app.py"}))
print(json.dumps({"type": "result", "result": "updated VALUE to 42"}))
""",
            encoding="utf-8",
        )
        fake.chmod(fake.stat().st_mode | stat.S_IEXEC)
        return fake

    def test_exact_cli_flags(self) -> None:
        cmd = build_agy_command("fix bug")
        self.assertEqual(
            cmd,
            ["agy", "-p", "fix bug", "--sandbox", "--mode", "accept-edits", "--effort", "high", "--output-format", "stream-json"],
        )

    def test_isolated_worktree_otel_and_evaluator_gate(self) -> None:
        spans = []
        deltas = []

        class OTelHandler(BaseHTTPRequestHandler):
            def log_message(self, fmt, *args):
                pass

            def do_POST(self):
                n = int(self.headers.get("Content-Length", "0"))
                spans.append(json.loads(self.rfile.read(n).decode("utf-8")))
                self.send_response(200)
                self.send_header("Content-Length", "2")
                self.end_headers()
                self.wfile.write(b"{}")

        srv = HTTPServer(("127.0.0.1", 0), OTelHandler)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        try:
            with tempfile.TemporaryDirectory(prefix="agy-wt-") as td:
                root = Path(td)
                repo = self._init_temp_repo(root)
                fake_agy = self._make_fake_agy(root)
                os.environ["OPENAI_BASE_URL"] = "http://should-be-stripped"

                # 1. Passing Evaluator gate -> accepted
                ok = run_agy_in_worktree(
                    repo,
                    "feat-42",
                    "set VALUE=42",
                    verify_commands=['python3 -c "import app; assert app.VALUE == 42"'],
                    agy_bin=str(fake_agy),
                    otel_endpoint=f"http://127.0.0.1:{srv.server_address[1]}",
                    command_center_url=None,
                    on_delta=deltas.append,
                )
                self.assertEqual(ok.status, "accepted")
                self.assertEqual(ok.tool_events, 1)
                self.assertEqual(ok.events_parsed, 2)
                self.assertEqual(len(deltas), 2)
                # Original repo main branch remains UNTOUCHED
                self.assertEqual((repo / "app.py").read_text(encoding="utf-8"), "VALUE = 1\n")
                # Worktree has the edited value & exact flags
                argv = json.loads((Path(ok.worktree) / "argv.json").read_text(encoding="utf-8"))
                self.assertIn("--sandbox", argv)
                self.assertIn("--mode", argv)
                self.assertIn("accept-edits", argv)
                self.assertIn("--effort", argv)
                self.assertIn("high", argv)
                self.assertIn("stream-json", argv)

                # OTel spans emitted (AGENT start, TOOL edit_file, AGENT complete)
                span_dump = json.dumps(spans)
                self.assertIn("AGENT", span_dump)
                self.assertIn("TOOL", span_dump)
                self.assertIn("agy.tool.edit_file", span_dump)

                # 2. Failing Evaluator gate -> rejected_by_evaluator
                bad = run_agy_in_worktree(
                    repo,
                    "feat-bad",
                    "set VALUE=42",
                    verify_commands=['python3 -c "import app; assert app.VALUE == 999"'],
                    agy_bin=str(fake_agy),
                    otel_endpoint=None,
                    command_center_url=None,
                    on_delta=lambda _: None,
                )
                self.assertEqual(bad.status, "rejected_by_evaluator")
                self.assertFalse(bad.evaluator_checks[0].passed)
        finally:
            os.environ.pop("OPENAI_BASE_URL", None)
            srv.shutdown()
            srv.server_close()

    def test_agy_acp_docs_cover_jetbrains_and_zed_workaround(self) -> None:
        doc = (REPO_ROOT / "layers/00-cyberia/01-docs/agy-acp.md").read_text(encoding="utf-8")
        self.assertIn("JetBrains", doc)
        self.assertIn("Zed", doc)
        self.assertIn("agy acp", doc)
        self.assertIn("AGY_ENABLE_SHARED_SERVER=1", doc)
        self.assertIn("agy server", doc)
        self.assertIn("SIGKILL", doc)


if __name__ == "__main__":
    unittest.main()
