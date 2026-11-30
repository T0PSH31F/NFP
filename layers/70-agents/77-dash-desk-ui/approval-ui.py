#!/usr/bin/env python3
"""NFP Approval Gate GUI Pop-up Watcher & Reviewer (zenity GTK4)."""

import argparse
import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

ALERT_DIR = Path(os.environ.get("NFP_ALERT_DIR", Path.home() / ".local/share/nfp-alerts"))
PENDING_DIR = ALERT_DIR / "pending_approvals"
RESOLVED_DIR = ALERT_DIR / "resolved"
ZENITY_BIN = os.environ.get("ZENITY_BIN", "zenity")


def show_card_dialog(card_path: Path) -> str:
    """Display a GUI approval dialog for a card JSON file; return 'approve', 'reject', or 'defer'."""
    try:
        data = json.loads(card_path.read_text(encoding="utf-8"))
    except Exception:
        return "defer"

    title = data.get("title", "Aperture Science Approval Gate")
    source = data.get("source_agent", "agent")
    risk = str(data.get("risk_level", "medium")).upper()
    summary = data.get("summary", "(no description)")
    cmd = ""
    for act in data.get("actions", []):
        if act.get("action_type") == "approve":
            cmd = (act.get("payload") or {}).get("command", "") or ""

    body = f"Source: {source}  |  Risk: {risk}\n\n{summary}"
    if cmd:
        body += f"\n\nCommand:\n{cmd}"

    proc = subprocess.run(
        [
            ZENITY_BIN,
            "--question",
            f"--title=GLaDOS Approval Gate — {title}",
            f"--text={body}",
            "--ok-label=Approve",
            "--cancel-label=Deny",
            "--extra-button=Defer",
            "--width=520",
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    out = (proc.stdout or "").strip()
    if out == "Defer":
        return "defer"
    if proc.returncode == 0:
        return "approve"
    return "reject"


def resolve_card(card_path: Path, decision: str) -> None:
    if decision == "defer":
        return
    RESOLVED_DIR.mkdir(parents=True, exist_ok=True)
    try:
        data = json.loads(card_path.read_text(encoding="utf-8"))
    except Exception:
        data = {}
    data["status"] = "approved" if decision == "approve" else "rejected"
    dest = RESOLVED_DIR / card_path.name
    dest.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
    card_path.unlink(missing_ok=True)

    if decision == "approve":
        for act in data.get("actions", []):
            if act.get("action_type") == "approve":
                cmd = ((act.get("payload") or {}).get("command") or "").strip()
                if cmd:
                    subprocess.Popen(["bash", "-lc", cmd], start_new_session=True)
                    break


def main() -> int:
    parser = argparse.ArgumentParser(description="NFP Approval Gate GUI Watcher")
    parser.add_argument("--review", action="store_true", help="Review all existing pending approval cards now")
    args = parser.parse_args()

    PENDING_DIR.mkdir(parents=True, exist_ok=True)
    if args.review:
        for p in sorted(PENDING_DIR.glob("card-*.json")):
            if p.stat().st_size == 0:
                p.unlink(missing_ok=True)
                continue
            resolve_card(p, show_card_dialog(p))
        return 0

    seen: set[str] = {p.name for p in PENDING_DIR.glob("card-*.json")}
    while True:
        try:
            for p in sorted(PENDING_DIR.glob("card-*.json")):
                if p.name in seen:
                    continue
                seen.add(p.name)
                if p.stat().st_size == 0:
                    continue
                resolve_card(p, show_card_dialog(p))
        except Exception as exc:
            print(f"[nfp-approval-ui] error: {exc}", file=sys.stderr, flush=True)
        time.sleep(3)


if __name__ == "__main__":
    raise SystemExit(main())
