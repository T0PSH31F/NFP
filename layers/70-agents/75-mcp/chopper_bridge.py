#!/usr/bin/env python3
"""
NFP Chopper Phone Bridge (Termux + Termux:API + Shizuku rish)
Runs on Android inside Termux (started automatically by Termux:Boot).
Binds 0.0.0.0:8000 so boot-time races with Tailscale VPN never fail with EADDRNOTAVAIL,
while strictly enforcing:
  1. Source IP must be Tailnet CGNAT (100.64.0.0/10) or loopback (127.0.0.0/8, ::1).
  2. Constant-time Authorization: Bearer <token> check on every request.
"""

from __future__ import annotations

import base64
import hmac
import ipaddress
import json
import os
import re
import shlex
import shutil
import subprocess
import time
import urllib.parse
import xml.etree.ElementTree as ET
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any, Dict, List, Optional, Tuple

HOST = os.environ.get("CHOPPER_BRIDGE_HOST", "0.0.0.0")
PORT = int(os.environ.get("CHOPPER_BRIDGE_PORT", "8000"))
TOKEN_FILE = os.environ.get(
    "CHOPPER_BRIDGE_TOKEN_FILE",
    os.path.expanduser("~/.config/nfp/chopper-bridge.token"),
)
ALLOWED_NETS = (
    ipaddress.IPv4Network((0x64400000, 10)),  # Tailscale CGNAT /10
    ipaddress.ip_network("127.0.0.0/8"),
    ipaddress.ip_network("::1/128"),
)
KEYCODE_RE = re.compile(r"^[A-Z0-9_]{2,40}$")
PKG_RE = re.compile(r"^[a-zA-Z0-9_]+(\.[a-zA-Z0-9_]+)+$")
ACTIVITY_RE = re.compile(r"^[a-zA-Z0-9_.$]+/[a-zA-Z0-9_.$]+$")
BOUNDS_RE = re.compile(r"\[(\d+),(\d+)\]\[(\d+),(\d+)\]")


def load_token() -> str:
    env_tok = os.environ.get("CHOPPER_BRIDGE_TOKEN", "").strip()
    if env_tok:
        return env_tok
    try:
        with open(TOKEN_FILE, "r", encoding="utf-8") as fh:
            return fh.read().strip()
    except OSError:
        return ""


def find_rish() -> Optional[str]:
    candidates = [
        os.environ.get("RISH_BIN", ""),
        os.path.expanduser("~/.local/bin/rish"),
        os.path.expanduser("~/rish"),
        "/data/data/com.termux/files/home/.local/bin/rish",
        "/data/data/com.termux/files/usr/bin/rish",
        shutil.which("rish") or "",
    ]
    for path in candidates:
        if path and os.path.isfile(path) and os.access(path, os.X_OK):
            return path
    return None


def run_cmd(cmd: List[str], timeout: int = 15, input_text: Optional[str] = None) -> Tuple[int, str, str]:
    try:
        proc = subprocess.run(
            cmd,
            input=input_text,
            capture_output=True,
            text=True,
            timeout=timeout,
        )
        return proc.returncode, proc.stdout, proc.stderr
    except subprocess.TimeoutExpired:
        return 124, "", f"Command timed out after {timeout}s"
    except Exception as exc:
        return 1, "", str(exc)


def run_termux(binary: str, args: Optional[List[str]] = None, timeout: int = 15, input_text: Optional[str] = None) -> Tuple[int, str, str]:
    exe = shutil.which(binary)
    if not exe:
        return 127, "", f"{binary} not installed (run: pkg install termux-api)"
    return run_cmd([exe, *(args or [])], timeout=timeout, input_text=input_text)


def run_rish(shell_cmd: str, timeout: int = 20) -> Tuple[bool, int, str, str]:
    rish = find_rish()
    if not rish:
        return False, 127, "", "rish binary not found; export rish from Shizuku into ~/.local/bin/rish"
    rc, out, err = run_cmd([rish, "-c", shell_cmd], timeout=timeout)
    if rc != 0 and ("Shizuku" in err or "binder" in err.lower() or "not running" in err.lower()):
        return False, rc, out, err or "Shizuku service not running"
    return True, rc, out, err


def shizuku_is_ready() -> Tuple[bool, str]:
    ok, rc, out, err = run_rish("id", timeout=5)
    if ok and rc == 0 and "uid=" in out:
        return True, out.strip()
    return False, (err or out or "Shizuku inactive").strip()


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
        bounds_str = el.attrib.get("bounds") or ""
        m = BOUNDS_RE.match(bounds_str)
        if not m:
            continue
        x1, y1, x2, y2 = map(int, m.groups())
        if x2 <= x1 or y2 <= y1:
            continue
        nodes.append(
            {
                "i": idx,
                "text": text[:200] if text else None,
                "desc": desc[:200] if desc else None,
                "id": res_id.split(":id/", 1)[-1] if ":id/" in res_id else (res_id or None),
                "pkg": el.attrib.get("package") or None,
                "cls": (el.attrib.get("class") or "").rsplit(".", 1)[-1] or None,
                "cx": (x1 + x2) // 2,
                "cy": (y1 + y2) // 2,
                "bounds": [x1, y1, x2, y2],
                "click": clickable,
                "edit": editable,
                "scroll": scrollable,
                "focus": focused,
            }
        )
        idx += 1
        if idx >= 250:
            break
    return [{k: v for k, v in n.items() if v is not None and v is not False} for n in nodes]


class BridgeHandler(BaseHTTPRequestHandler):
    server_version = "NFPChopperBridge/1.0"

    def log_message(self, fmt: str, *args: Any) -> None:
        return

    def _send_json(self, status: int, payload: Dict[str, Any]) -> None:
        body = json.dumps(payload).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _authorize(self) -> bool:
        try:
            addr = ipaddress.ip_address(self.client_address[0].split("%", 1)[0])
        except ValueError:
            self._send_json(403, {"error": "invalid_client_ip"})
            return False
        if not any(addr in net for net in ALLOWED_NETS):
            self._send_json(403, {"error": "forbidden_network", "ip": str(addr)})
            return False

        expected = load_token()
        if not expected:
            self._send_json(503, {"error": "bridge_token_missing"})
            return False

        auth = self.headers.get("Authorization", "")
        if not auth.startswith("Bearer "):
            self._send_json(401, {"error": "unauthorized"})
            return False
        provided = auth[7:].strip()
        if not hmac.compare_digest(provided, expected):
            self._send_json(401, {"error": "unauthorized"})
            return False
        return True

    def _read_json(self) -> Optional[Dict[str, Any]]:
        try:
            length = int(self.headers.get("Content-Length", "0"))
        except ValueError:
            self._send_json(400, {"error": "invalid_content_length"})
            return None
        if length <= 0:
            return {}
        if length > 2_097_152:
            self._send_json(413, {"error": "payload_too_large"})
            return None
        raw = self.rfile.read(length).decode("utf-8", errors="replace")
        try:
            data = json.loads(raw)
            return data if isinstance(data, dict) else {}
        except ValueError:
            self._send_json(400, {"error": "invalid_json"})
            return None

    def _require_shizuku(self, shell_cmd: str, timeout: int = 20) -> Optional[Tuple[int, str, str]]:
        ok, rc, out, err = run_rish(shell_cmd, timeout=timeout)
        if not ok:
            self._send_json(
                503,
                {
                    "error": "shizuku_inactive",
                    "detail": err,
                    "hint": "Open Shizuku app on Chopper -> Start via Wireless debugging (or connect adb tcpip 5555).",
                },
            )
            return None
        return rc, out, err

    def do_GET(self) -> None:
        if not self._authorize():
            return
        parsed = urllib.parse.urlparse(self.path)
        path = parsed.path
        qs = urllib.parse.parse_qs(parsed.query)

        if path == "/health":
            shizuku_ok, shizuku_info = shizuku_is_ready()
            rc_bat, out_bat, _ = run_termux("termux-battery-status", timeout=5)
            battery = None
            if rc_bat == 0:
                try:
                    battery = json.loads(out_bat)
                except ValueError:
                    battery = out_bat.strip()
            self._send_json(
                200,
                {
                    "ok": True,
                    "termux_api": shutil.which("termux-notification-list") is not None,
                    "rish_present": find_rish() is not None,
                    "shizuku_ready": shizuku_ok,
                    "shizuku_info": shizuku_info,
                    "battery": battery,
                    "uptime_epoch": int(time.time()),
                },
            )
            return

        if path == "/notifications":
            rc, out, err = run_termux("termux-notification-list", timeout=10)
            if rc != 0:
                self._send_json(500, {"error": "termux_failed", "detail": err})
                return
            try:
                self._send_json(200, {"notifications": json.loads(out or "[]")})
            except ValueError:
                self._send_json(200, {"raw": out})
            return

        if path == "/clipboard":
            rc, out, err = run_termux("termux-clipboard-get", timeout=5)
            if rc != 0:
                self._send_json(500, {"error": "termux_failed", "detail": err})
                return
            self._send_json(200, {"text": out})
            return

        if path == "/sms":
            limit = str(max(1, min(50, int((qs.get("limit") or ["10"])[0]))))
            sms_type = (qs.get("type") or ["inbox"])[0]
            if sms_type not in ("all", "inbox", "sent", "draft", "outbox"):
                sms_type = "inbox"
            rc, out, err = run_termux("termux-sms-list", ["-l", limit, "-t", sms_type], timeout=10)
            if rc != 0:
                self._send_json(500, {"error": "termux_failed", "detail": err})
                return
            try:
                self._send_json(200, {"messages": json.loads(out or "[]")})
            except ValueError:
                self._send_json(200, {"raw": out})
            return

        if path == "/location":
            provider = (qs.get("provider") or ["gps"])[0]
            if provider not in ("gps", "network", "passive"):
                provider = "gps"
            rc, out, err = run_termux("termux-location", ["-p", provider, "-r", "once"], timeout=20)
            if rc != 0:
                self._send_json(500, {"error": "termux_failed", "detail": err})
                return
            try:
                self._send_json(200, {"location": json.loads(out or "{}")})
            except ValueError:
                self._send_json(200, {"raw": out})
            return

        if path == "/wifi":
            rc, out, err = run_termux("termux-wifi-connectioninfo", timeout=5)
            if rc != 0:
                self._send_json(500, {"error": "termux_failed", "detail": err})
                return
            try:
                self._send_json(200, {"wifi": json.loads(out or "{}")})
            except ValueError:
                self._send_json(200, {"raw": out})
            return

        if path == "/apps":
            include_system = (qs.get("system") or ["false"])[0].lower() == "true"
            cmd = "pm list packages" if include_system else "pm list packages -3"
            res = self._require_shizuku(cmd, timeout=15)
            if res is None:
                return
            rc, out, err = res
            if rc != 0:
                self._send_json(500, {"error": "pm_failed", "detail": err})
                return
            pkgs = sorted(
                line.replace("package:", "", 1).strip()
                for line in out.splitlines()
                if line.startswith("package:")
            )
            self._send_json(200, {"packages": pkgs, "count": len(pkgs)})
            return

        if path == "/ui":
            res = self._require_shizuku(
                "uiautomator dump /data/local/tmp/nfp_ui.xml >/dev/null && cat /data/local/tmp/nfp_ui.xml",
                timeout=15,
            )
            if res is None:
                return
            rc, out, err = res
            if rc != 0 or "<hierarchy" not in out:
                self._send_json(500, {"error": "uiautomator_failed", "detail": err or out[:300]})
                return
            nodes = parse_ui_xml(out)
            self._send_json(200, {"elements": nodes, "count": len(nodes)})
            return

        if path == "/screenshot":
            res = self._require_shizuku(
                "screencap -p /data/local/tmp/nfp_screen.png && base64 -w 0 /data/local/tmp/nfp_screen.png",
                timeout=15,
            )
            if res is None:
                return
            rc, out, err = res
            b64 = out.strip()
            if rc != 0 or not b64:
                self._send_json(500, {"error": "screencap_failed", "detail": err})
                return
            self._send_json(200, {"mime": "image/png", "base64": b64})
            return

        self._send_json(404, {"error": "not_found"})

    def do_POST(self) -> None:
        if not self._authorize():
            return
        body = self._read_json()
        if body is None:
            return
        path = urllib.parse.urlparse(self.path).path

        if path == "/notify":
            title = str(body.get("title", "NFP Agent"))
            content = str(body.get("content", ""))
            toast = bool(body.get("toast", False))
            if toast:
                rc, _, err = run_termux("termux-toast", [content or title], timeout=5)
            else:
                args = ["--title", title, "--content", content]
                if body.get("id"):
                    args.extend(["--id", str(body["id"])])
                rc, _, err = run_termux("termux-notification", args, timeout=5)
            self._send_json(200 if rc == 0 else 500, {"ok": rc == 0, "error": err if rc else None})
            return

        if path == "/clipboard":
            text = str(body.get("text", ""))
            rc, _, err = run_termux("termux-clipboard-set", [], timeout=5, input_text=text)
            self._send_json(200 if rc == 0 else 500, {"ok": rc == 0, "error": err if rc else None})
            return

        if path == "/sms":
            number = str(body.get("number", "")).strip()
            text = str(body.get("text", ""))
            if not number or not text:
                self._send_json(400, {"error": "number_and_text_required"})
                return
            rc, _, err = run_termux("termux-sms-send", ["-n", number, text], timeout=15)
            self._send_json(200 if rc == 0 else 500, {"ok": rc == 0, "error": err if rc else None})
            return

        if path == "/open-url":
            url = str(body.get("url", "")).strip()
            if not url:
                self._send_json(400, {"error": "url_required"})
                return
            rc, _, err = run_termux("termux-open-url", [url], timeout=10)
            self._send_json(200 if rc == 0 else 500, {"ok": rc == 0, "error": err if rc else None})
            return

        if path == "/tts":
            text = str(body.get("text", "")).strip()
            if not text:
                self._send_json(400, {"error": "text_required"})
                return
            rc, _, err = run_termux("termux-tts-speak", [text], timeout=20)
            self._send_json(200 if rc == 0 else 500, {"ok": rc == 0, "error": err if rc else None})
            return

        if path == "/app/launch":
            pkg = str(body.get("package", "")).strip()
            activity = str(body.get("activity", "")).strip()
            if activity:
                if not ACTIVITY_RE.match(activity):
                    self._send_json(400, {"error": "invalid_activity"})
                    return
                cmd = f"am start -n {shlex.quote(activity)}"
            elif pkg:
                if not PKG_RE.match(pkg):
                    self._send_json(400, {"error": "invalid_package"})
                    return
                cmd = f"monkey -p {shlex.quote(pkg)} -c android.intent.category.LAUNCHER 1"
            else:
                self._send_json(400, {"error": "package_or_activity_required"})
                return
            res = self._require_shizuku(cmd, timeout=10)
            if res is None:
                return
            rc, out, err = res
            self._send_json(200 if rc == 0 else 500, {"ok": rc == 0, "output": out.strip(), "error": err.strip() or None})
            return

        if path == "/tap":
            try:
                x = int(body["x"])
                y = int(body["y"])
            except (KeyError, TypeError, ValueError):
                self._send_json(400, {"error": "integer_x_y_required"})
                return
            res = self._require_shizuku(f"input tap {x} {y}", timeout=8)
            if res is None:
                return
            rc, _, err = res
            self._send_json(200 if rc == 0 else 500, {"ok": rc == 0, "error": err.strip() or None})
            return

        if path == "/swipe":
            try:
                x1, y1 = int(body["x1"]), int(body["y1"])
                x2, y2 = int(body["x2"]), int(body["y2"])
                dur = max(50, min(5000, int(body.get("duration_ms", 300))))
            except (KeyError, TypeError, ValueError):
                self._send_json(400, {"error": "integer_coordinates_required"})
                return
            res = self._require_shizuku(f"input swipe {x1} {y1} {x2} {y2} {dur}", timeout=10)
            if res is None:
                return
            rc, _, err = res
            self._send_json(200 if rc == 0 else 500, {"ok": rc == 0, "error": err.strip() or None})
            return

        if path == "/type":
            text = str(body.get("text", ""))
            press_enter = bool(body.get("enter", False))
            if not text:
                self._send_json(400, {"error": "text_required"})
                return
            if text.isascii() and "\n" not in text:
                encoded = text.replace(" ", "%s")
                cmd = f"input text {shlex.quote(encoded)}"
                if press_enter:
                    cmd += " && input keyevent KEYCODE_ENTER"
                res = self._require_shizuku(cmd, timeout=10)
            else:
                run_termux("termux-clipboard-set", [], timeout=5, input_text=text)
                cmd = "input keyevent KEYCODE_PASTE"
                if press_enter:
                    cmd += " && input keyevent KEYCODE_ENTER"
                res = self._require_shizuku(cmd, timeout=10)
            if res is None:
                return
            rc, _, err = res
            self._send_json(200 if rc == 0 else 500, {"ok": rc == 0, "error": err.strip() or None})
            return

        if path == "/key":
            keycode = str(body.get("keycode", "")).strip().upper()
            if not KEYCODE_RE.match(keycode):
                self._send_json(400, {"error": "invalid_keycode"})
                return
            res = self._require_shizuku(f"input keyevent {keycode}", timeout=8)
            if res is None:
                return
            rc, _, err = res
            self._send_json(200 if rc == 0 else 500, {"ok": rc == 0, "error": err.strip() or None})
            return

        if path == "/shell":
            command = str(body.get("command", "")).strip()
            mode = str(body.get("mode", "shizuku"))
            timeout = max(1, min(60, int(body.get("timeout", 20))))
            if not command:
                self._send_json(400, {"error": "command_required"})
                return
            if mode == "termux":
                rc, out, err = run_cmd(["sh", "-c", command], timeout=timeout)
            else:
                res = self._require_shizuku(command, timeout=timeout)
                if res is None:
                    return
                rc, out, err = res
            self._send_json(200, {"returncode": rc, "stdout": out[:16384], "stderr": err[:4096]})
            return

        self._send_json(404, {"error": "not_found"})


def main() -> None:
    server = ThreadingHTTPServer((HOST, PORT), BridgeHandler)
    server.daemon_threads = True
    server.serve_forever()


if __name__ == "__main__":
    main()
