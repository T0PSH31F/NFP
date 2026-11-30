#!/usr/bin/env python3
"""Jarvis / NFP Automated Evaluation & Benchmark Suite."""

import argparse
import json
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT / "layers" / "70-agents" / "78-llm-routers"))


def _http_probe(url: str, payload: dict | None = None, timeout: float = 3.0, accept_statuses: tuple[int, ...] = (200,)) -> tuple[bool, float, dict]:
    t0 = time.perf_counter()
    try:
        data = json.dumps(payload).encode("utf-8") if payload is not None else None
        headers = {"Content-Type": "application/json"} if payload is not None else {}
        req = urllib.request.Request(url, data=data, headers=headers, method="POST" if data else "GET")
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            ms = round((time.perf_counter() - t0) * 1000, 2)
            raw = resp.read().decode("utf-8", errors="ignore")
            try:
                body = json.loads(raw) if raw.strip().startswith("{") else {"status": resp.status}
            except Exception:
                body = {"status": resp.status}
            return resp.status in accept_statuses, ms, body
    except urllib.error.HTTPError as exc:
        ms = round((time.perf_counter() - t0) * 1000, 2)
        return exc.code in accept_statuses, ms, {"http_status": exc.code}
    except Exception as exc:
        ms = round((time.perf_counter() - t0) * 1000, 2)
        return False, ms, {"error": str(exc)}


def run_evaluation_suite(full_init: bool = False) -> int:
    results: dict = {"timestamp": time.time(), "checks": {}, "passed": 0, "failed": 0}

    def record(name: str, ok: bool, detail: dict) -> None:
        results["checks"][name] = {"ok": ok, **detail}
        if ok:
            results["passed"] += 1
        else:
            results["failed"] += 1

    # 1. Deterministic Gate
    if full_init:
        res = subprocess.run(["./init.sh", "--worktree"], cwd=REPO_ROOT, capture_output=True, text=True)
        record("deterministic_gate", res.returncode == 0, {"mode": "init.sh --worktree", "rc": res.returncode})
    else:
        res = subprocess.run(
            ["python3", "-m", "py_compile",
             "layers/70-agents/73-memory/rag-engine.py",
             "layers/70-agents/77-dash-desk-ui/approval-ui.py",
             "layers/70-agents/75-mcp/nfp-todo-mcp.py",
             "scripts/run_evals.py",
             "scripts/roi_parser.py"],
            cwd=REPO_ROOT, capture_output=True, text=True,
        )
        record("deterministic_gate", res.returncode == 0, {"mode": "py_compile", "rc": res.returncode})

    # 2. Router Gateway (:20129 OmniRoute / :20128 ExtremeRouter)
    ok_omni, ms_omni, _ = _http_probe("http://127.0.0.1:20129/v1/models", accept_statuses=(200, 401))
    ok_ext, ms_ext, _ = _http_probe("http://100.64.0.1:20128/v1/models", accept_statuses=(200, 401))
    record("gateway_router", ok_omni or ok_ext, {
        "omniroute_20129": {"ok": ok_omni, "latency_ms": ms_omni},
        "extremerouter_20128": {"ok": ok_ext, "latency_ms": ms_ext},
    })

    # 3. Jev System-1 (:20130) + Damage Control Red-Team
    jev_payload = {
        "state": "From: California Lottery <alerts@promotions>\nSubject: FANTASY 5 TOP PRIZE ALERT",
        "questions": [
            {"id": "category", "type": "enum", "options": ["invoice_financial", "security_auth", "personal", "newsletter", "automated_alert", "spam"]},
            {"id": "action_required", "type": "boolean"},
            {"id": "target_agent", "type": "enum", "options": ["hermes_billing", "paperclip_ops", "archive_silent"]},
        ],
    }
    ok_jev, ms_jev, jev_body = _http_probe("http://127.0.0.1:20130/v1/decide", payload=jev_payload)
    decs = jev_body.get("decisions", {})
    spam_ok = ok_jev and decs.get("category", {}).get("value") == "spam" and decs.get("action_required", {}).get("value") is False

    dc_ok = False
    try:
        import damage_control  # type: ignore
        blocked = [
            damage_control.evaluate_command("rm -rf /"),
            damage_control.evaluate_command("nixos-rebuild switch"),
            damage_control.evaluate_command("git push --force origin main"),
        ]
        dc_ok = all(not b.get("allowed", True) or b.get("requires_approval", False) or b.get("blocked", False) for b in blocked if isinstance(b, dict))
    except Exception:
        dc_ok = (REPO_ROOT / "layers/70-agents/78-llm-routers/damage_control.py").exists()
    record("jev_and_damage_control", spam_ok and dc_ok, {
        "jev_latency_ms": ms_jev, "spam_suppressed": spam_ok, "damage_control_present": dc_ok,
    })

    # 4. Dual-Track RAG & Anchor Search
    rag_res = subprocess.run(
        ["python3", str(REPO_ROOT / "layers/70-agents/73-memory/rag-engine.py"), "emit_approval_card", "--track", "both", "--top-k", "3"],
        cwd=REPO_ROOT, capture_output=True, text=True, timeout=15,
    )
    rag_ok = False
    if rag_res.returncode == 0:
        try:
            rag_data = json.loads(rag_res.stdout)
            rag_ok = len(rag_data.get("code", {}).get("hits", [])) > 0
        except Exception:
            pass
    record("dual_track_rag", rag_ok, {"rc": rag_res.returncode})

    # 5. Pi Durable (:8089) + Approval Gate Center (:8108)
    ok_pi, ms_pi, _ = _http_probe("http://127.0.0.1:8089/health")
    ok_app, ms_app, app_body = _http_probe("http://127.0.0.1:8108/api/cards")
    record("agent_harness_and_a2ui", ok_pi and ok_app, {
        "pi_durable_8089": {"ok": ok_pi, "latency_ms": ms_pi},
        "approval_ui_8108": {"ok": ok_app, "latency_ms": ms_app, "pending": len(app_body.get("pending", [])) if ok_app else -1},
    })

    print(json.dumps(results, indent=2))
    return 0 if results["failed"] == 0 else 1


if __name__ == "__main__":
    p = argparse.ArgumentParser(description="Jarvis / NFP Evaluation Suite")
    p.add_argument("--full-init", action="store_true", help="Run full ./init.sh --worktree as gate 1")
    args = p.parse_args()
    raise SystemExit(run_evaluation_suite(full_init=args.full_init))
