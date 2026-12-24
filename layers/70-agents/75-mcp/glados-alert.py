#!/usr/bin/env python3
"""
NFP Visual-Audio GLaDOS Alert Dispatcher (GladOS-alert.py)

Shared visual notification + GLaDOS speech alert tool for NFP AI Agents and the Quickshell HUD.
When an agent encounters a blocker, needs human verification, or finishes a gate, it invokes
`GladOS-alert.py` to describe the issue and the required user action.
"""

from __future__ import annotations

import argparse
import datetime
import fcntl
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any

ALERT_DIR = Path(os.environ.get("NFP_ALERT_DIR", "~/.local/share/nfp-alerts")).expanduser()
ALERTS_LOG = ALERT_DIR / "alerts.jsonl"
TASK_META_PATH = Path.home() / "Notes/EverOS/scratch/.hud-task-meta.json"
GLADOS_ALERT_SH = Path("/home/t0psh31f/.local/bin/glados-alert.sh")
GLADOS_PY = Path("/home/t0psh31f/Projects/GLaDOS/.venv/bin/python")
GLADOS_REPO = Path("/home/t0psh31f/Projects/GLaDOS")


def _task_key(text: str) -> str:
    clean = re.sub(r"@(?:hermes|pi|opencode|claude|gemini|antigravity|agy|erik|me)\b", "", text, flags=re.I)
    clean = re.sub(r"\[(?:SAFE-AUTO|AUTONOMOUS-AFFILIATE-AGENT|⏳\s*AWAITING-APPROVAL|BLOCKED)\]", "", clean, flags=re.I)
    clean = re.sub(r"\(claimed by[^)]*\)", "", clean, flags=re.I)
    clean = re.sub(r"\(\[Report\]\([^)]+\)\)", "", clean, flags=re.I)
    clean = re.sub(r"\s+", " ", clean).strip().lower()
    return hashlib.sha1(clean.encode("utf-8")).hexdigest()[:12]


def record_task_alert(
    task_query: str,
    agent: str,
    title: str,
    issue: str,
    action: str,
    is_blocker: bool,
) -> None:
    if not task_query.strip():
        return
    TASK_META_PATH.parent.mkdir(parents=True, exist_ok=True)
    if not TASK_META_PATH.exists():
        TASK_META_PATH.write_text("{}", encoding="utf-8")
    try:
        with open(TASK_META_PATH, "r+", encoding="utf-8") as fh:
            fcntl.flock(fh, fcntl.LOCK_EX)
            raw = fh.read().strip()
            meta = json.loads(raw) if raw else {}
            if not isinstance(meta, dict):
                meta = {}
            key = _task_key(task_query)
            entry = meta.get(key) if isinstance(meta.get(key), dict) else {}
            comments = entry.get("comments") if isinstance(entry.get("comments"), list) else []
            now_str = datetime.datetime.now().strftime("%Y-%m-%d %H:%M")
            comment_body = f"{issue}" + (f" -> Action: {action}" if action else "")
            comments.append({
                "author": agent or "agent",
                "text": comment_body,
                "time": now_str,
                "kind": "blocker" if is_blocker else "alert",
            })
            entry["comments"] = comments[-25:]
            if is_blocker:
                entry["blocked"] = True
                entry["blockerReason"] = issue
                if action:
                    entry["unblockAction"] = action
            meta[key] = entry
            fh.seek(0)
            fh.truncate()
            fh.write(json.dumps(meta, indent=2))
            fcntl.flock(fh, fcntl.LOCK_UN)
    except (OSError, json.JSONDecodeError):
        pass


def dispatch_alert(
    title: str,
    issue: str,
    action: str = "",
    agent: str = "agent",
    risk: str = "medium",
    task: str = "",
    blocker: bool = False,
    no_audio: bool = False,
) -> dict[str, Any]:
    ALERT_DIR.mkdir(parents=True, exist_ok=True)
    ts = datetime.datetime.now(datetime.timezone.utc).isoformat()
    body = issue.strip() or title.strip()
    if action.strip():
        body = f"{body}\nRequired action: {action.strip()}"

    event = {
        "timestamp": ts,
        "agent": agent,
        "title": title,
        "issue": issue,
        "action": action,
        "risk": risk,
        "task": task,
        "blocker": blocker,
    }
    try:
        with open(ALERTS_LOG, "a", encoding="utf-8") as af:
            af.write(json.dumps(event, ensure_ascii=False) + "\n")
    except OSError:
        pass

    if task.strip():
        record_task_alert(task, agent, title, issue, action, is_blocker=blocker)

    urgency = "critical" if risk in ("high", "critical") or blocker else "normal"
    speech = f"{title}. {issue}." + (f" Required action: {action}." if action else "")

    visual_sent = False
    audio_sent = False

    if shutil.which("notify-send"):
        try:
            subprocess.Popen(
                ["notify-send", "-u", urgency, "-a", agent or "nfp-agent", title, body],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                start_new_session=True,
            )
            visual_sent = True
        except OSError:
            pass

    # Route actionable/high-risk/blocker alerts into NFP Gate so the interactive GUI pops up
    gate_url = ""
    if action.strip() or blocker or risk in ("high", "critical"):
        import urllib.request

        gate_base = os.environ.get("NFP_GATE_URL", "http://127.0.0.1:3103").rstrip("/")
        payload = json.dumps({
            "title": title,
            "type": "approval" if (blocker or risk in ("high", "critical")) else "manual",
            "urgency": "critical" if risk == "critical" else ("high" if (blocker or risk == "high" or action.strip()) else "normal"),
            "agent_id": agent or "nfp-agent",
            "why": issue,
            "description": body,
            "instructions": action.strip() or issue,
            "what_to_return": action.strip(),
            "notify": True,
        }).encode("utf-8")
        try:
            opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
            req = urllib.request.Request(
                f"{gate_base}/api/actions",
                data=payload,
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            with opener.open(req, timeout=3.0) as resp:
                gate_resp = json.loads(resp.read().decode("utf-8"))
                gate_url = (gate_resp.get("action") or {}).get("gate_url", "")
                visual_sent = True
        except Exception:
            pass

    if not no_audio:
        starvox_bin = shutil.which("starvox-64") or "/run/current-system/sw/bin/starvox-64"
        if Path(starvox_bin).exists():
            try:
                subprocess.Popen(
                    [starvox_bin, "speak", speech],
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    start_new_session=True,
                )
                audio_sent = True
            except OSError:
                pass

    if not audio_sent and GLADOS_ALERT_SH.exists() and not no_audio:
        try:
            subprocess.Popen(
                [
                    str(GLADOS_ALERT_SH),
                    "--title",
                    title,
                    "--source",
                    agent or "nfp-agent",
                    "--risk",
                    risk,
                    *(["--approval"] if urgency == "critical" else []),
                    body,
                ],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                start_new_session=True,
            )
            visual_sent = True
            audio_sent = GLADOS_PY.exists()
        except OSError:
            pass

    if not audio_sent and not no_audio:
        if GLADOS_PY.exists() and GLADOS_REPO.exists():
            py_code = (
                "import sys; import sounddevice as sd; "
                "from glados.TTS.tts_glados import SpeechSynthesizer; "
                "s=SpeechSynthesizer(); sd.play(s.generate_speech_audio(sys.argv[1]), s.sample_rate); sd.wait()"
            )
            try:
                env = os.environ.copy()
                env["PYTHONPATH"] = "src"
                subprocess.Popen(
                    [str(GLADOS_PY), "-c", py_code, speech],
                    cwd=str(GLADOS_REPO),
                    env=env,
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    start_new_session=True,
                )
                audio_sent = True
            except OSError:
                pass
        elif shutil.which("pw-play"):
            chime = Path.home() / ".config/quickshell/hud/sfx/orb_pulse.wav"
            if chime.exists():
                try:
                    subprocess.Popen(
                        ["pw-play", str(chime)],
                        stdout=subprocess.DEVNULL,
                        stderr=subprocess.DEVNULL,
                        start_new_session=True,
                    )
                    audio_sent = True
                except OSError:
                    pass

    return {
        "ok": True,
        "title": title,
        "issue": issue,
        "action": action,
        "visual": visual_sent,
        "audio": audio_sent,
        "gate_url": gate_url,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="NFP GLaDOS Visual-Audio Alert Dispatcher")
    parser.add_argument("--title", default="Agent Advisory", help="Alert title")
    parser.add_argument("--issue", default="", help="Description of the issue or block")
    parser.add_argument("--action", default="", help="Required human action to unblock or resolve")
    parser.add_argument("--task", default="", help="Associated task title/text in todo.md")
    parser.add_argument("--agent", "--source", dest="agent", default="nfp-agent", help="Originating agent")
    parser.add_argument("--risk", default="medium", choices=["low", "medium", "high", "critical"])
    parser.add_argument("--blocker", action="store_true", help="Flag associated task as blocked")
    parser.add_argument("--no-audio", action="store_true", help="Suppress audio output")
    parser.add_argument("message", nargs="*", help="Fallback message if --issue is omitted")
    args = parser.parse_args()

    issue_txt = args.issue.strip() or " ".join(args.message).strip() or "Attention required."
    res = dispatch_alert(
        title=args.title,
        issue=issue_txt,
        action=args.action,
        agent=args.agent,
        risk=args.risk,
        task=args.task,
        blocker=args.blocker,
        no_audio=args.no_audio,
    )
    print(json.dumps(res))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
