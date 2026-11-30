#!/usr/bin/env python3
"""NFP Approval Gate Desktop Pop-up Watcher (zenity) -> Jarvis PWA (:8096)."""

import argparse
import json
import os
import subprocess
import sys
import time
from pathlib import Path

ALERT_DIR = Path(os.environ.get("NFP_ALERT_DIR", Path.home() / ".local/share/nfp-alerts"))
PENDING_DIR = ALERT_DIR / "pending_approvals"
RESOLVED_DIR = ALERT_DIR / "resolved"
ZENITY_BIN = os.environ.get("ZENITY_BIN", "zenity")
DASHBOARD_URL = os.environ.get("NFP_APPROVAL_DASHBOARD_URL", "http://127.0.0.1:8096")


def resolve_card(card_path: Path, decision: str) -> None:
    if decision == "defer":
        return
    RESOLVED_DIR.mkdir(parents=True, exist_ok=True)
    try:
        data = json.loads(card_path.read_text(encoding="utf-8"))
    except Exception:
        data = {"card_id": card_path.stem}
    data["status"] = "approved" if decision == "approve" else "rejected"
    (RESOLVED_DIR / card_path.name).write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
    card_path.unlink(missing_ok=True)
    if decision == "approve":
        cmd = data.get("command") or next(
            (((a.get("payload") or {}).get("command") or "").strip() for a in data.get("actions", []) if a.get("action_type") == "approve"),
            "",
        )
        if cmd:
            subprocess.Popen(["bash", "-lc", cmd], start_new_session=True)


def show_card_dialog(card_path: Path) -> str:
    try:
        data = json.loads(card_path.read_text(encoding="utf-8"))
    except Exception:
        return "defer"
    title = data.get("title", "Aperture Science Approval Gate")
    source = data.get("source_agent", "agent")
    risk = str(data.get("risk_level", "medium")).upper()
    body = f"Source: {source}  |  Risk: {risk}\n\n{data.get('summary', '(no description)')}"
    if data.get("url"):
        body += f"\n\nLink: {data['url']}"
    cmd = data.get("command") or next(
        (((a.get("payload") or {}).get("command") or "").strip() for a in data.get("actions", []) if a.get("action_type") == "approve"),
        "",
    )
    if cmd:
        body += f"\n\nCommand:\n{cmd}"

    proc = subprocess.run(
        [
            ZENITY_BIN, "--question",
            f"--title=GLaDOS Approval Gate — {title}",
            f"--text={body}",
            "--ok-label=Approve", "--cancel-label=Deny",
            "--extra-button=Defer", "--extra-button=Open Dashboard",
            "--width=560",
        ],
        capture_output=True, text=True, check=False,
    )
    out = (proc.stdout or "").strip()
    if out == "Open Dashboard":
        subprocess.Popen(["xdg-open", DASHBOARD_URL], start_new_session=True)
        return "defer"
    return "defer" if out == "Defer" else ("approve" if proc.returncode == 0 else "reject")


def main() -> int:
    parser = argparse.ArgumentParser(description="NFP Approval Gate Desktop Pop-up Watcher")
    parser.add_argument("--review", action="store_true", help="Review existing pending cards now")
    args = parser.parse_args()
    PENDING_DIR.mkdir(parents=True, exist_ok=True)

    if args.review:
        for p in sorted(PENDING_DIR.glob("card-*.json")):
            if p.stat().st_size == 0:
                p.unlink(missing_ok=True)
            else:
                resolve_card(p, show_card_dialog(p))
        return 0

    seen: set[str] = {p.name for p in PENDING_DIR.glob("card-*.json")}
    while True:
        try:
            for p in sorted(PENDING_DIR.glob("card-*.json")):
                if p.name in seen or p.stat().st_size == 0:
                    continue
                seen.add(p.name)
                resolve_card(p, show_card_dialog(p))
        except Exception as exc:
            print(f"[nfp-approval-ui] watcher error: {exc}", file=sys.stderr, flush=True)
        time.sleep(3)


if __name__ == "__main__":
    raise SystemExit(main())
