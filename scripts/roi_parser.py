#!/usr/bin/env python3
"""Jarvis / NFP Business ROI Telemetry Parser & Executive Statement Generator."""

import argparse
import datetime
import json
import os
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT / "layers" / "70-agents" / "75-mcp"))

EMAIL_STATE = Path(os.environ.get("JEV_EMAIL_STATE", Path.home() / ".local/share/jev/email-triage-state.json"))
ALERTS_LOG = Path(os.environ.get("NFP_ALERTS_LOG", Path.home() / ".local/share/nfp-alerts/alerts.jsonl"))
RESOLVED_DIR = Path(os.environ.get("NFP_RESOLVED_DIR", Path.home() / ".local/share/nfp-alerts/resolved"))


def compute_roi(hourly_rate: float = 45.0, service_fee: float = 499.0) -> dict:
    emails_triaged = 0
    junk_filtered = 0
    if EMAIL_STATE.exists():
        try:
            data = json.loads(EMAIL_STATE.read_text(encoding="utf-8"))
            hist = data.get("history", [])
            emails_triaged = len(hist)
            junk_filtered = sum(1 for h in hist if h.get("category") in ("spam", "newsletter") or not h.get("action_required"))
        except Exception:
            pass

    alerts_logged = 0
    if ALERTS_LOG.exists():
        try:
            alerts_logged = sum(1 for line in ALERTS_LOG.read_text(encoding="utf-8").splitlines() if line.strip())
        except Exception:
            pass

    approvals_resolved = len(list(RESOLVED_DIR.glob("card-*.json"))) if RESOLVED_DIR.exists() else 0

    # Conservative time-saved model: 5 min per junk email filtered, 3 min per alert triaged, 10 min per resolved gate
    minutes_saved = junk_filtered * 5 + alerts_logged * 3 + approvals_resolved * 10
    hours_saved = round(minutes_saved / 60.0, 2)
    admin_value = round(hours_saved * hourly_rate, 2)
    net_value = round(admin_value - service_fee, 2)
    roi_mult = round(admin_value / service_fee, 2) if service_fee > 0 else 0.0

    return {
        "generated_at": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        "emails_triaged": emails_triaged,
        "junk_filtered": junk_filtered,
        "alerts_logged": alerts_logged,
        "approvals_resolved": approvals_resolved,
        "hours_saved": hours_saved,
        "hourly_rate_usd": hourly_rate,
        "total_value_usd": admin_value,
        "service_fee_usd": service_fee,
        "net_value_usd": net_value,
        "roi_multiplier": roi_mult,
    }


def format_report(m: dict, org: str = "NFP FLEET") -> str:
    return "\n".join([
        "=====================================================",
        f"MONTHLY JARVIS ROI REPORT — {org}",
        "=====================================================",
        f"• Emails Triaged / Junk Filtered:   {m['emails_triaged']} / {m['junk_filtered']}",
        f"• Alerts Logged / Gates Resolved:   {m['alerts_logged']} / {m['approvals_resolved']}",
        f"• Admin Hours Saved ({m['hours_saved']} hrs @ ${m['hourly_rate_usd']:.0f}/hr): +${m['total_value_usd']:,.2f}",
        "-----------------------------------------------------",
        f"TOTAL VALUE DELIVERED:              ${m['total_value_usd']:,.2f}",
        f"MONTHLY SERVICE FEE:               -${m['service_fee_usd']:,.2f}",
        f"NET MONTHLY VALUE:                  ${m['net_value_usd']:+,.2f} ({m['roi_multiplier']}x)",
        "=====================================================",
    ])


def main() -> int:
    parser = argparse.ArgumentParser(description="Jarvis Business ROI Telemetry Parser")
    parser.add_argument("--org", default="NFP FLEET")
    parser.add_argument("--json", action="store_true")
    parser.add_argument("--emit-card", action="store_true", help="Emit A2UI summary card to pending_approvals")
    args = parser.parse_args()

    metrics = compute_roi()
    report = format_report(metrics, org=args.org)
    if args.emit_card:
        import importlib.util
        spec = importlib.util.spec_from_file_location("nfp_todo_mcp", REPO_ROOT / "layers/70-agents/75-mcp/nfp-todo-mcp.py")
        if spec and spec.loader:
            mod = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(mod)
            mod.emit_approval_card(
                caller_agent="jarvis-roi",
                title=f"Monthly ROI Report ({args.org})",
                summary=report,
                risk="low",
                category="roi_report",
                details=metrics,
            )
    print(json.dumps(metrics, indent=2) if args.json else report)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
