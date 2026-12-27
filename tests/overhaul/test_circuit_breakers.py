#!/usr/bin/env python3
"""Phase 1B verification suite: Inline Runtime Circuit Breakers & DamageControlGuard."""

import sys
import tempfile
import time
from pathlib import Path
import unittest

REPO_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO_ROOT / "layers/70-agents/78-llm-routers"))

from guardrails import GuardrailPolicy, RuntimeCircuitBreakers  # noqa: E402


class TestRuntimeCircuitBreakers(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db_path = Path(self.tmp.name) / "guardrails.sqlite"
        self.cb = RuntimeCircuitBreakers(
            db_path=self.db_path,
            policy=GuardrailPolicy(
                max_consecutive_retries=3,
                routine_session_cap_usd=3.0,
                deep_session_cap_usd=15.0,
                daily_baseline_usd=4.0,
                velocity_warn_multiplier=2.5,
                velocity_halt_multiplier=5.0,
                default_tool_timeout_s=30,
                build_tool_timeout_s=600,
                default_run_wall_clock_s=900,
                default_max_steps=5,
            ),
        )

    def tearDown(self):
        self.tmp.cleanup()

    def test_3_retry_semantic_loop_trips_breaker(self):
        self.cb.start_session("s-loop")
        # 3 semantically equivalent failures (different timestamps, PIDs, line numbers)
        r1 = self.cb.record_tool_outcome(
            "s-loop", "edit_file", "/repo/foo.nix", False,
            "2026-12-27T01:00:01Z pid=111 SyntaxError at line 42: unexpected token"
        )
        self.assertFalse(r1["tripped"])
        r2 = self.cb.record_tool_outcome(
            "s-loop", "edit_file", "/repo/foo.nix", False,
            "2026-12-27T01:00:09Z pid=222 SyntaxError at line 45: unexpected token"
        )
        self.assertFalse(r2["tripped"])
        r3 = self.cb.record_tool_outcome(
            "s-loop", "edit_file", "/repo/foo.nix", False,
            "2026-12-27T01:00:15Z pid=333 SyntaxError at line 49: unexpected token"
        )
        self.assertTrue(r3["tripped"])
        self.assertEqual(r3["code"], "RETRY_LOOP_TRIPPED")
        self.assertTrue(r3["escalate"])

        # Subsequent LLM & tool calls on halted session must be blocked immediately
        blocked_llm = self.cb.pre_llm_call("s-loop", 0.01)
        self.assertFalse(blocked_llm["allowed"])
        self.assertEqual(blocked_llm["code"], "SESSION_HALTED")
        blocked_tool = self.cb.pre_tool_call("s-loop", "read_file", "/repo/foo.nix")
        self.assertFalse(blocked_tool["allowed"])

    def test_session_spend_cap_and_memo_override(self):
        self.cb.start_session("s-budget", tier="routine")
        ok = self.cb.pre_llm_call("s-budget", 2.50)
        self.assertTrue(ok["allowed"])
        self.cb.record_llm_spend("s-budget", "tier-ops", 2.50)

        # Next $0.60 exceeds $3.00 routine cap -> halted synchronously
        denied = self.cb.pre_llm_call("s-budget", 0.60)
        self.assertFalse(denied["allowed"])
        self.assertEqual(denied["code"], "SESSION_SPEND_CAP_EXCEEDED")
        self.assertTrue(denied["requires_memo_override"])

        # Human Memo override raises cap to $10 -> resumes cleanly
        self.cb.override_session_cap("s-budget", 10.0, memo_id="memo-spend-001")
        resumed = self.cb.pre_llm_call("s-budget", 0.60)
        self.assertTrue(resumed["allowed"])

    def test_daily_velocity_2_5x_warn_and_5x_halt(self):
        # Baseline is $4.00/day -> 2.5x = $10.00 warn, 5.0x = $20.00 halt
        self.cb.start_session("s-vel", tier="deep", cap_usd=40.0)
        self.cb.record_llm_spend("s-vel", "tier-ops", 10.50)
        warn_res = self.cb.pre_llm_call("s-vel", 0.50)
        self.assertTrue(warn_res["allowed"])
        self.assertEqual(warn_res["velocity"]["status"], "WARN_VELOCITY")
        self.assertTrue(warn_res["velocity"]["alert"])

        self.cb.record_llm_spend("s-vel", "tier-frontier", 9.50)  # total = $20.00 (5.0x)
        halt_res = self.cb.pre_llm_call("s-vel", 0.50)
        self.assertFalse(halt_res["allowed"])
        self.assertEqual(halt_res["code"], "VELOCITY_HALT_5X")
        self.assertTrue(halt_res["requires_memo_override"])

    def test_step_wallclock_readonly_and_damage_control(self):
        now = time.time()
        self.cb.start_session("s-ceil", started_at=now - 1000)
        wall = self.cb.pre_llm_call("s-ceil", 0.01, now=now)
        self.assertFalse(wall["allowed"])
        self.assertEqual(wall["code"], "WALL_CLOCK_EXCEEDED")

        # Step ceiling (max_steps = 5)
        self.cb.start_session("s-steps")
        for _ in range(5):
            self.assertTrue(self.cb.pre_llm_call("s-steps", 0.01)["allowed"])
        step_deny = self.cb.pre_llm_call("s-steps", 0.01)
        self.assertFalse(step_deny["allowed"])
        self.assertEqual(step_deny["code"], "STEP_LIMIT_EXCEEDED")

        # Read-only kill switch blocks mutating tool while allowing read-only tool
        self.cb.start_session("s-ro")
        self.cb.set_read_only("s-ro", True)
        self.assertTrue(self.cb.pre_tool_call("s-ro", "read_file", "a.nix", mutating=False)["allowed"])
        ro_deny = self.cb.pre_tool_call("s-ro", "write_file", "a.nix", mutating=True)
        self.assertFalse(ro_deny["allowed"])
        self.assertEqual(ro_deny["code"], "READ_ONLY_KILL_SWITCH")

        # Integrated DamageControlGuard blocks rm -rf / and honors active_overrides
        self.cb.set_read_only("s-ro", False)
        dc_deny = self.cb.pre_tool_call("s-ro", "bash", "/", mutating=True, command="rm -rf /etc")
        self.assertFalse(dc_deny["allowed"])
        self.assertEqual(dc_deny["code"], "DAMAGE_CONTROL_BLOCKED")
        card_id = dc_deny["a2ui_card"]["card_id"]
        self.assertTrue(self.cb.damage_guard.approve_override(card_id, ttl_seconds=120))
        dc_allow = self.cb.pre_tool_call("s-ro", "bash", "/", mutating=True, command="rm -rf /etc")
        self.assertTrue(dc_allow["allowed"])
        self.assertEqual(dc_allow["timeout_s"], 30)
        dc_build = self.cb.pre_tool_call("s-ro", "bash", ".", mutating=True, command="nix build", is_build=True)
        self.assertEqual(dc_build["timeout_s"], 600)


if __name__ == "__main__":
    unittest.main()
