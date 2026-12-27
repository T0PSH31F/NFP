#!/usr/bin/env python3
"""
NFP Unified Command Center Desktop Pop-up & Notification Watcher.

Subscribes to the Unified Command Center SSE stream (http://127.0.0.1:3102/api/events)
and immediately opens a focused browser app-mode window on urgent approvals, Pi Durable
Memo gates, tripped breakers, or explicit `gate_open` requests (with notify-send cue).
Legacy ~/.local/share/nfp-alerts/pending_approvals polling is retired by default
(available only via explicit --legacy-poll).
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import threading
import time
import urllib.request
from pathlib import Path
from typing import Any

ALERT_DIR = Path(os.environ.get("NFP_ALERT_DIR", str(Path.home() / ".local/share/nfp-alerts")))
PENDING_DIR = ALERT_DIR / "pending_approvals"
RESOLVED_DIR = ALERT_DIR / "resolved"
ZENITY_BIN = os.environ.get("ZENITY_BIN", "zenity")
NOTIFY_BIN = os.environ.get("NOTIFY_SEND_BIN", "notify-send")
GATE_URL = os.environ.get(
    "COMMAND_CENTER_URL",
    os.environ.get("NFP_GATE_URL", "http://127.0.0.1:3102"),
).rstrip("/")
POPUP_URGENCIES = {"immediate", "critical", "high"}


def _find_browser() -> str | None:
    user = os.environ.get("USER") or Path.home().name
    extra_dirs = [f"/etc/profiles/per-user/{user}/bin", "/run/current-system/sw/bin"]
    for cand in ("chromium", "chromium-browser", "google-chrome", "brave", "firefox", "xdg-open"):
        hit = shutil.which(cand)
        if hit:
            return hit
        for d in extra_dirs:
            p = Path(d) / cand
            if p.is_file() and os.access(p, os.X_OK):
                return str(p)
    return None


def open_gate_window(url: str, title: str = "NFP Gate — Action Required", body: str = "", urgency: str = "high") -> bool:
    """Bring up a focused browser window for the gate URL and fire a desktop notification."""
    notify_exe = NOTIFY_BIN if os.path.isfile(NOTIFY_BIN) and os.access(NOTIFY_BIN, os.X_OK) else shutil.which(NOTIFY_BIN)
    if notify_exe:
        try:
            subprocess.Popen(
                [notify_exe, "-u", "critical" if urgency in ("immediate", "critical") else "normal", title, body or url],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                start_new_session=True,
            )
        except OSError as exc:
            print(f"[nfp-approval-ui] notify-send failed: {exc}", file=sys.stderr, flush=True)

    if os.environ.get("NFP_GATE_DRY_RUN") == "1":
        print(f"[nfp-approval-ui] DRY_RUN popup -> {url} ({title})", flush=True)
        return True

    if not (os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY")):
        print(f"[nfp-approval-ui] No display set; skipped window launch for {url}", flush=True)
        return False

    browser = _find_browser()
    if not browser:
        print(f"[nfp-approval-ui] No browser found in PATH ({os.environ.get('PATH', '')}); skipped popup for {url}", file=sys.stderr, flush=True)
        return False
    bname = Path(browser).name
    profile_dir = Path.home() / ".local/share/nfp-gate/browser-profile"
    if bname in ("brave", "chromium", "chromium-browser", "google-chrome"):
        profile_dir.mkdir(parents=True, exist_ok=True)
        cmd = [
            browser,
            f"--user-data-dir={profile_dir}",
            f"--app={url}",
            "--class=nfp-gate-popup",
            "--window-size=940,860",
            "--no-first-run",
            "--no-default-browser-check",
        ]
        if os.environ.get("WAYLAND_DISPLAY"):
            cmd.append("--ozone-platform=wayland")
        else:
            cmd.append("--new-window")
    else:
        cmd = [browser, url]
    try:
        subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
        print(f"[nfp-approval-ui] Opened popup via {bname}: {url}", flush=True)
        return True
    except OSError as exc:
        print(f"[nfp-approval-ui] Popup launch failed: {exc}", file=sys.stderr, flush=True)
        return False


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
    if data.get("command"):
        body += f"\n\nCommand:\n{data['command']}"

    proc = subprocess.run(
        [
            ZENITY_BIN, "--question",
            f"--title=NFP Gate — {title}",
            f"--text={body}",
            "--ok-label=Approve", "--cancel-label=Deny",
            "--extra-button=Defer", "--extra-button=Open Gate UI",
            "--width=560",
        ],
        capture_output=True, text=True, check=False,
    )
    out = (proc.stdout or "").strip()
    if out == "Open Gate UI":
        open_gate_window(GATE_URL, title=title)
        return "defer"
    return "defer" if out == "Defer" else ("approve" if proc.returncode == 0 else "reject")


def sse_listener(seen_popups: set[str], stop_event: threading.Event) -> None:
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    sse_url = f"{GATE_URL}/api/events"
    while not stop_event.is_set():
        try:
            req = urllib.request.Request(sse_url, headers={"Accept": "text/event-stream"})
            with opener.open(req, timeout=60) as resp:
                for raw in resp:
                    if stop_event.is_set():
                        break
                    line = raw.decode("utf-8", errors="ignore").strip()
                    if not line.startswith("data:"):
                        continue
                    try:
                        ev: dict[str, Any] = json.loads(line[5:].strip())
                    except ValueError:
                        continue
                    etype = ev.get("type")
                    gid = str(ev.get("id") or "")
                    gurl = str(ev.get("gate_url") or (f"{GATE_URL}/?view=approvals&gate={gid}" if gid else f"{GATE_URL}/?view=approvals"))
                    urgency = str(ev.get("urgency") or "normal")
                    if etype == "gate_open":
                        open_gate_window(gurl, title="Command Center: Immediate Attention", body=f"Agent opened gate {gid or 'queue'}", urgency="immediate")
                    elif etype in ("action_created", "memo_created", "breaker_tripped") and ev.get("notify", True) and urgency in POPUP_URGENCIES:
                        if gid and gid in seen_popups:
                            continue
                        if gid:
                            seen_popups.add(gid)
                        parts = [str(ev.get("title") or gid)]
                        if ev.get("why") or ev.get("summary"):
                            parts.append(str(ev.get("why") or ev.get("summary")))
                        sc = int(ev.get("step_count") or 0)
                        if sc:
                            parts.append(f"{sc} checklist step{'s' if sc != 1 else ''}")
                        if ev.get("what_to_return"):
                            parts.append(f"Provide: {ev['what_to_return']}")
                        open_gate_window(gurl, title=f"Command Center ({urgency.upper()})", body="\n".join(parts)[:300], urgency=urgency)
        except Exception as exc:
            print(f"[nfp-approval-ui] SSE reconnect in 3s: {exc}", file=sys.stderr, flush=True)
            time.sleep(3)


def main() -> int:
    parser = argparse.ArgumentParser(description="NFP Unified Command Center Desktop Pop-up Watcher")
    parser.add_argument("--review", action="store_true", help="Open Unified Command Center approval queue now")
    parser.add_argument("--open", dest="open_id", nargs="?", const="", help="Pop up Command Center immediately")
    parser.add_argument("--legacy-poll", action="store_true", help="Enable legacy ~/.local/share/nfp-alerts polling fallback")
    args = parser.parse_args()

    if args.open_id is not None:
        url = f"{GATE_URL}/?view=approvals&gate={args.open_id}" if args.open_id else f"{GATE_URL}/?view=approvals"
        return 0 if open_gate_window(url, title="Command Center: Action Required") else 1

    if args.review:
        open_gate_window(f"{GATE_URL}/?view=approvals", title="Command Center: Review Queue")
        return 0

    stop = threading.Event()
    seen_popups: set[str] = set()
    if not args.legacy_poll:
        # Primary mode: stream Unified Command Center SSE directly (zero legacy directory polling)
        sse_listener(seen_popups, stop)
        return 0

    PENDING_DIR.mkdir(parents=True, exist_ok=True)
    t = threading.Thread(target=sse_listener, args=(seen_popups, stop), daemon=True)
    t.start()

    seen_cards: set[str] = {p.name for p in PENDING_DIR.glob("card-*.json")}
    while True:
        try:
            for p in sorted(PENDING_DIR.glob("card-*.json")):
                if p.name in seen_cards or p.stat().st_size == 0:
                    continue
                seen_cards.add(p.name)
                try:
                    with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(f"{GATE_URL}/api/health", timeout=1.5):
                        open_gate_window(f"{GATE_URL}/?view=approvals", title="Command Center: New Alert Card", body=p.stem, urgency="high")
                except Exception:
                    resolve_card(p, show_card_dialog(p))
        except Exception as exc:
            print(f"[nfp-approval-ui] watcher error: {exc}", file=sys.stderr, flush=True)
        time.sleep(3)


if __name__ == "__main__":
    raise SystemExit(main())
