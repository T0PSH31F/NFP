#!/usr/bin/env python3
"""
NFP Chopper Phone MCP Server (stdio JSON-RPC 2.0)
Exposes Chopper (Google Pixel 10 Pro XL) capabilities to NFP agents via:
  1. Termux HTTP bridge (Termux:API + Shizuku rish) over Tailnet
  2. Automatic ADB-over-Tailnet fallback for UI/app actions if Shizuku rish is inactive
"""

from __future__ import annotations

import base64
import json
import os
import re
import shlex
import subprocess
import sys
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from typing import Any, Dict, List, Optional, Tuple

PHONE_HOST = os.environ.get("PHONE_HOST", "chopper.nfp.nix")
PHONE_PORT = int(os.environ.get("PHONE_PORT", "8000"))
PHONE_ADB_PORT = int(os.environ.get("PHONE_ADB_PORT", "5555"))
ADB_BIN = os.environ.get("ADB_BIN", "adb")
TOKEN_FILE = os.environ.get("PHONE_TOKEN_FILE", "/run/secrets/vars/chopper-bridge/api-token")
FALLBACK_TOKEN_FILE = os.path.expanduser("~/.config/nfp/chopper-bridge.token")
BASE_URL = f"http://{PHONE_HOST}:{PHONE_PORT}"
ADB_TARGET = f"{PHONE_HOST}:{PHONE_ADB_PORT}"
SCREENSHOT_OUT = "/tmp/chopper-screen.png"
BOUNDS_RE = re.compile(r"\[(\d+),(\d+)\]\[(\d+),(\d+)\]")
KEYCODE_RE = re.compile(r"^[A-Z0-9_]{2,40}$")
PKG_RE = re.compile(r"^[a-zA-Z0-9_]+(\.[a-zA-Z0-9_]+)+$")

TOOLS = [
    {
        "name": "chopper_status",
        "description": "Check Chopper bridge reachability, battery, Termux:API availability, Shizuku status, and ADB fallback status.",
        "inputSchema": {"type": "object", "properties": {}},
    },
    {
        "name": "chopper_notifications",
        "description": "List active Android notifications on Chopper.",
        "inputSchema": {"type": "object", "properties": {}},
    },
    {
        "name": "chopper_notify",
        "description": "Display a notification or short toast on Chopper.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "title": {"type": "string", "description": "Notification title (default: NFP Agent)"},
                "content": {"type": "string", "description": "Notification or toast message body"},
                "toast": {"type": "boolean", "description": "Show ephemeral toast instead of persistent notification"},
                "id": {"type": "string", "description": "Optional notification tag/id for updates"},
            },
            "required": ["content"],
        },
    },
    {
        "name": "chopper_clipboard_get",
        "description": "Read current text from Chopper clipboard.",
        "inputSchema": {"type": "object", "properties": {}},
    },
    {
        "name": "chopper_clipboard_set",
        "description": "Copy text to Chopper clipboard.",
        "inputSchema": {
            "type": "object",
            "properties": {"text": {"type": "string"}},
            "required": ["text"],
        },
    },
    {
        "name": "chopper_sms_list",
        "description": "List recent SMS messages on Chopper.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "limit": {"type": "integer", "description": "Number of messages (1-50, default 10)"},
                "type": {"type": "string", "enum": ["all", "inbox", "sent", "draft", "outbox"]},
            },
        },
    },
    {
        "name": "chopper_sms_send",
        "description": "Send an SMS message from Chopper.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "number": {"type": "string", "description": "Recipient phone number"},
                "text": {"type": "string", "description": "Message body"},
            },
            "required": ["number", "text"],
        },
    },
    {
        "name": "chopper_location",
        "description": "Get Chopper GPS/network location coordinates.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "provider": {"type": "string", "enum": ["gps", "network", "passive"]},
            },
        },
    },
    {
        "name": "chopper_wifi",
        "description": "Get current Wi-Fi connection info from Chopper.",
        "inputSchema": {"type": "object", "properties": {}},
    },
    {
        "name": "chopper_open_url",
        "description": "Open a URL or Android deep link on Chopper.",
        "inputSchema": {
            "type": "object",
            "properties": {"url": {"type": "string"}},
            "required": ["url"],
        },
    },
    {
        "name": "chopper_apps_list",
        "description": "List installed Android app package names (requires Shizuku or ADB).",
        "inputSchema": {
            "type": "object",
            "properties": {
                "include_system": {"type": "boolean", "description": "Include system apps (default false)"},
            },
        },
    },
    {
        "name": "chopper_app_launch",
        "description": "Launch an Android app by package name (e.g. com.whatsapp) or component activity.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "package": {"type": "string", "description": "Android package name"},
                "activity": {"type": "string", "description": "Optional package/activity component"},
            },
        },
    },
    {
        "name": "chopper_ui_tree",
        "description": "Dump compact interactive UI elements on Chopper screen with center tap coordinates (cx, cy).",
        "inputSchema": {"type": "object", "properties": {}},
    },
    {
        "name": "chopper_screenshot",
        "description": f"Capture Chopper's screen and save PNG to {SCREENSHOT_OUT} for inspection.",
        "inputSchema": {"type": "object", "properties": {}},
    },
    {
        "name": "chopper_tap",
        "description": "Tap coordinates (x, y) on Chopper screen.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "x": {"type": "integer"},
                "y": {"type": "integer"},
            },
            "required": ["x", "y"],
        },
    },
    {
        "name": "chopper_swipe",
        "description": "Swipe from (x1, y1) to (x2, y2) over duration_ms.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "x1": {"type": "integer"},
                "y1": {"type": "integer"},
                "x2": {"type": "integer"},
                "y2": {"type": "integer"},
                "duration_ms": {"type": "integer", "description": "Default 300ms"},
            },
            "required": ["x1", "y1", "x2", "y2"],
        },
    },
    {
        "name": "chopper_type",
        "description": "Type text into the focused field on Chopper screen.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "text": {"type": "string"},
                "enter": {"type": "boolean", "description": "Press Enter after typing"},
            },
            "required": ["text"],
        },
    },
    {
        "name": "chopper_keyevent",
        "description": "Send an Android keyevent (e.g. KEYCODE_HOME, KEYCODE_BACK, KEYCODE_ENTER, KEYCODE_WAKEUP).",
        "inputSchema": {
            "type": "object",
            "properties": {"keycode": {"type": "string"}},
            "required": ["keycode"],
        },
    },
    {
        "name": "chopper_shell",
        "description": "Execute a shell command on Chopper via Shizuku (privileged shell) or Termux.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "command": {"type": "string"},
                "mode": {"type": "string", "enum": ["shizuku", "termux"]},
                "timeout": {"type": "integer"},
            },
            "required": ["command"],
        },
    },
]


def load_token() -> str:
    env_tok = os.environ.get("PHONE_TOKEN", "").strip()
    if env_tok:
        return env_tok
    for path in (TOKEN_FILE, FALLBACK_TOKEN_FILE):
        try:
            with open(path, "r", encoding="utf-8") as fh:
                tok = fh.read().strip()
                if tok:
                    return tok
        except OSError:
            continue
    return ""


def http_call(method: str, path: str, payload: Optional[Dict[str, Any]] = None, timeout: int = 20) -> Tuple[int, Dict[str, Any]]:
    token = load_token()
    if not token:
        return 0, {
            "error": "missing_phone_token",
            "hint": f"Generate Clan var 'chopper-bridge' or place token at {TOKEN_FILE}",
        }
    headers = {
        "Authorization": f"Bearer {token}",
        "Accept": "application/json",
    }
    data = None
    if payload is not None:
        data = json.dumps(payload).encode("utf-8")
        headers["Content-Type"] = "application/json"
    req = urllib.request.Request(f"{BASE_URL}{path}", data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read().decode("utf-8", "replace")
            return resp.status, json.loads(raw) if raw.strip() else {}
    except urllib.error.HTTPError as exc:
        raw = exc.read().decode("utf-8", "replace")
        try:
            parsed = json.loads(raw) if raw.strip() else {}
        except ValueError:
            parsed = {"raw": raw[:300]}
        return exc.code, parsed
    except Exception as exc:
        return 0, {"error": "bridge_unreachable", "url": BASE_URL, "detail": str(exc)}


def adb_run(shell_cmd: str, timeout: int = 15) -> Tuple[bool, str]:
    try:
        subprocess.run([ADB_BIN, "connect", ADB_TARGET], capture_output=True, text=True, timeout=5)
        proc = subprocess.run(
            [ADB_BIN, "-s", ADB_TARGET, "shell", shell_cmd],
            capture_output=True,
            text=True,
            timeout=timeout,
        )
        if proc.returncode == 0:
            return True, proc.stdout
        return False, (proc.stderr or proc.stdout).strip()
    except Exception as exc:
        return False, str(exc)


def parse_ui_xml(xml_text: str) -> List[Dict[str, Any]]:
    nodes: List[Dict[str, Any]] = []
    try:
        root = ET.fromstring(xml_text)
    except ET.ParseError:
        return nodes
    idx = 0
    for el in root.iter("node"):
        text = (el.attrib.get("text") or "").strip()
        desc = (el.attrib.get("content-desc") or "").strip()
        res_id = (el.attrib.get("resource-id") or "").strip()
        clickable = el.attrib.get("clickable") == "true"
        scrollable = el.attrib.get("scrollable") == "true"
        focused = el.attrib.get("focused") == "true"
        editable = "EditText" in (el.attrib.get("class") or "")
        if not (text or desc or clickable or scrollable or editable):
            continue
        m = BOUNDS_RE.match(el.attrib.get("bounds") or "")
        if not m:
            continue
        x1, y1, x2, y2 = map(int, m.groups())
        if x2 <= x1 or y2 <= y1:
            continue
        nodes.append(
            {k: v for k, v in {
                "i": idx,
                "text": text[:200] if text else None,
                "desc": desc[:200] if desc else None,
                "id": res_id.split(":id/", 1)[-1] if ":id/" in res_id else (res_id or None),
                "pkg": el.attrib.get("package") or None,
                "cx": (x1 + x2) // 2,
                "cy": (y1 + y2) // 2,
                "bounds": [x1, y1, x2, y2],
                "click": clickable,
                "edit": editable,
                "scroll": scrollable,
                "focus": focused,
            }.items() if v is not None and v is not False}
        )
        idx += 1
        if idx >= 250:
            break
    return nodes


def call_tool(name: str, args: Dict[str, Any]) -> Dict[str, Any]:
    if name == "chopper_status":
        code, data = http_call("GET", "/health", timeout=8)
        adb_ok, adb_out = adb_run("getprop ro.product.model", timeout=5)
        return {"bridge_status": code, "bridge": data, "adb_connected": adb_ok, "adb_info": adb_out.strip()}

    if name == "chopper_notifications":
        return http_call("GET", "/notifications", timeout=12)[1]

    if name == "chopper_notify":
        return http_call("POST", "/notify", args, timeout=8)[1]

    if name == "chopper_clipboard_get":
        return http_call("GET", "/clipboard", timeout=8)[1]

    if name == "chopper_clipboard_set":
        return http_call("POST", "/clipboard", {"text": str(args.get("text", ""))}, timeout=8)[1]

    if name == "chopper_sms_list":
        q = urllib.parse.urlencode({
            "limit": int(args.get("limit", 10)),
            "type": str(args.get("type", "inbox")),
        })
        return http_call("GET", f"/sms?{q}", timeout=12)[1]

    if name == "chopper_sms_send":
        return http_call("POST", "/sms", args, timeout=15)[1]

    if name == "chopper_location":
        q = urllib.parse.urlencode({"provider": str(args.get("provider", "gps"))})
        return http_call("GET", f"/location?{q}", timeout=22)[1]

    if name == "chopper_wifi":
        return http_call("GET", "/wifi", timeout=8)[1]

    if name == "chopper_open_url":
        return http_call("POST", "/open-url", {"url": str(args.get("url", ""))}, timeout=10)[1]

    if name == "chopper_apps_list":
        inc = bool(args.get("include_system", False))
        code, data = http_call("GET", f"/apps?system={'true' if inc else 'false'}", timeout=15)
        if code == 200:
            return data
        adb_ok, out = adb_run("pm list packages" if inc else "pm list packages -3", timeout=15)
        if adb_ok:
            pkgs = sorted(l.replace("package:", "", 1).strip() for l in out.splitlines() if l.startswith("package:"))
            return {"packages": pkgs, "count": len(pkgs), "via": "adb"}
        return data

    if name == "chopper_app_launch":
        code, data = http_call("POST", "/app/launch", args, timeout=12)
        if code == 200:
            return data
        pkg = str(args.get("package", "")).strip()
        if pkg and PKG_RE.match(pkg):
            adb_ok, out = adb_run(f"monkey -p {shlex.quote(pkg)} -c android.intent.category.LAUNCHER 1", timeout=10)
            if adb_ok:
                return {"ok": True, "output": out.strip(), "via": "adb"}
        return data

    if name == "chopper_ui_tree":
        code, data = http_call("GET", "/ui", timeout=15)
        if code == 200:
            return data
        adb_ok, out = adb_run("uiautomator dump /data/local/tmp/nfp_ui.xml >/dev/null && cat /data/local/tmp/nfp_ui.xml", timeout=15)
        if adb_ok and "<hierarchy" in out:
            els = parse_ui_xml(out)
            return {"elements": els, "count": len(els), "via": "adb"}
        return data

    if name == "chopper_screenshot":
        code, data = http_call("GET", "/screenshot", timeout=15)
        b64 = data.get("base64") if code == 200 else None
        if b64:
            with open(SCREENSHOT_OUT, "wb") as fh:
                fh.write(base64.b64decode(b64))
            return {"ok": True, "path": SCREENSHOT_OUT, "bytes": os.path.getsize(SCREENSHOT_OUT)}
        try:
            proc = subprocess.run([ADB_BIN, "-s", ADB_TARGET, "exec-out", "screencap", "-p"], capture_output=True, timeout=15)
            if proc.returncode == 0 and proc.stdout:
                with open(SCREENSHOT_OUT, "wb") as fh:
                    fh.write(proc.stdout)
                return {"ok": True, "path": SCREENSHOT_OUT, "bytes": len(proc.stdout), "via": "adb"}
        except Exception:
            pass
        return data

    if name == "chopper_tap":
        code, data = http_call("POST", "/tap", args, timeout=10)
        if code == 200:
            return data
        x, y = int(args["x"]), int(args["y"])
        adb_ok, out = adb_run(f"input tap {x} {y}", timeout=8)
        return {"ok": True, "via": "adb"} if adb_ok else data

    if name == "chopper_swipe":
        code, data = http_call("POST", "/swipe", args, timeout=10)
        if code == 200:
            return data
        dur = max(50, min(5000, int(args.get("duration_ms", 300))))
        adb_ok, _ = adb_run(f"input swipe {int(args['x1'])} {int(args['y1'])} {int(args['x2'])} {int(args['y2'])} {dur}", timeout=10)
        return {"ok": True, "via": "adb"} if adb_ok else data

    if name == "chopper_type":
        code, data = http_call("POST", "/type", args, timeout=10)
        if code == 200:
            return data
        text = str(args.get("text", "")).replace(" ", "%s")
        cmd = f"input text {shlex.quote(text)}"
        if args.get("enter"):
            cmd += " && input keyevent KEYCODE_ENTER"
        adb_ok, _ = adb_run(cmd, timeout=10)
        return {"ok": True, "via": "adb"} if adb_ok else data

    if name == "chopper_keyevent":
        code, data = http_call("POST", "/key", args, timeout=10)
        if code == 200:
            return data
        kc = str(args.get("keycode", "")).strip().upper()
        if KEYCODE_RE.match(kc):
            adb_ok, _ = adb_run(f"input keyevent {kc}", timeout=8)
            if adb_ok:
                return {"ok": True, "via": "adb"}
        return data

    if name == "chopper_shell":
        return http_call("POST", "/shell", args, timeout=int(args.get("timeout", 20)) + 5)[1]

    return {"error": f"Unknown tool: {name}"}


def handle_rpc(msg: Dict[str, Any]) -> Dict[str, Any]:
    req_id = msg.get("id")
    method = msg.get("method", "")
    params = msg.get("params") or {}

    if method == "initialize":
        return {
            "jsonrpc": "2.0",
            "id": req_id,
            "result": {
                "protocolVersion": "2024-11-05",
                "capabilities": {"tools": {}},
                "serverInfo": {"name": "nfp-chopper-phone", "version": "1.0.0"},
            },
        }
    if method == "tools/list":
        return {"jsonrpc": "2.0", "id": req_id, "result": {"tools": TOOLS}}
    if method == "tools/call":
        name = str(params.get("name", ""))
        args = params.get("arguments") or {}
        try:
            res = call_tool(name, args)
        except Exception as exc:
            res = {"error": str(exc)}
        return {
            "jsonrpc": "2.0",
            "id": req_id,
            "result": {"content": [{"type": "text", "text": json.dumps(res, indent=2)}]},
        }
    return {"jsonrpc": "2.0", "id": req_id, "result": {}}


def main() -> None:
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            msg = json.loads(line)
            if "id" in msg:
                resp = handle_rpc(msg)
                sys.stdout.write(json.dumps(resp) + "\n")
                sys.stdout.flush()
        except Exception:
            continue


if __name__ == "__main__":
    main()
