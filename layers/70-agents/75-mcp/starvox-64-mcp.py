#!/usr/bin/env python3
"""
Starvox-64 Fleet Voice & Persona Bridge — Unified CLI + MCP stdio server.

Talks to `hermes-live-gateway` (:8880) so EVERY agent (Hermes, Pi, OpenCode,
Claude Code, Codex, Kiro, Antigravity) shares one active persona/voice combo
and one local TTS engine (Kokoro-82M / Piper / espeak-ng).

Interfaces:
  MCP stdio:  starvox-64-mcp.py --mcp
  CLI:        starvox-64 list | active | switch <persona> | reload | speak <text>
  Legacy TTS: glados-tts-cli "<text>" | glados-tts-cli -f out.wav -t in.txt
              glados-speak "<text>"
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile
import urllib.error
import urllib.request
from typing import Any, Dict, List, Optional, Tuple

VOICE_URL = (os.environ.get("STARVOX_64_URL") or os.environ.get("NFP_VOICE_URL") or "http://127.0.0.1:8880").rstrip("/")
HTTP_TIMEOUT = float(os.environ.get("STARVOX_64_TIMEOUT") or os.environ.get("NFP_VOICE_TIMEOUT") or "30")


def _http_json(method: str, path: str, payload: Optional[Dict[str, Any]] = None) -> Tuple[int, Dict[str, Any]]:
    data = json.dumps(payload).encode("utf-8") if payload is not None else None
    headers = {"Accept": "application/json"}
    if data is not None:
        headers["Content-Type"] = "application/json"
    req = urllib.request.Request(f"{VOICE_URL}{path}", data=data, headers=headers, method=method)
    # Never route loopback/tailnet voice calls through HTTP_PROXY
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    try:
        with opener.open(req, timeout=HTTP_TIMEOUT) as resp:
            return resp.status, json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        raw = exc.read().decode("utf-8", errors="replace")
        try:
            return exc.code, json.loads(raw)
        except Exception:
            return exc.code, {"status": "error", "error": raw or str(exc)}
    except Exception as exc:
        return 0, {"status": "unreachable", "error": str(exc), "url": VOICE_URL}


def _http_tts_wav(text: str, persona: Optional[str] = None) -> Tuple[bool, bytes, Dict[str, str], str]:
    payload: Dict[str, Any] = {"text": text}
    if persona:
        payload["persona"] = persona
    req = urllib.request.Request(
        f"{VOICE_URL}/v1/tts/synthesize",
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json", "Accept": "audio/wav"},
        method="POST",
    )
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    try:
        with opener.open(req, timeout=HTTP_TIMEOUT) as resp:
            wav_bytes = resp.read()
            meta = {
                "engine": resp.headers.get("X-TTS-Engine", ""),
                "persona_id": resp.headers.get("X-Persona-Id", ""),
                "elapsed_ms": resp.headers.get("X-Elapsed-Ms", ""),
            }
            return True, wav_bytes, meta, ""
    except urllib.error.HTTPError as exc:
        return False, b"", {}, f"HTTP {exc.code}: {exc.read().decode('utf-8', errors='replace')}"
    except Exception as exc:
        return False, b"", {}, str(exc)


def _play_wav(wav_path: str) -> Tuple[bool, str]:
    for player in ("pw-play", "paplay", "aplay"):
        bin_path = shutil.which(player)
        if bin_path:
            try:
                proc = subprocess.run([bin_path, wav_path], capture_output=True, timeout=60)
                if proc.returncode == 0:
                    return True, player
            except Exception:
                continue
    return False, ""


def list_personas() -> Dict[str, Any]:
    code, data = _http_json("GET", "/v1/personas")
    if code != 200:
        return {"status": "error", "http_status": code, **data}
    compact = [
        {
            "id": p.get("id"),
            "name": p.get("name"),
            "universe": p.get("universe"),
            "tts_engine": p.get("tts_engine"),
            "kokoro_voice": p.get("kokoro_voice"),
            "aliases": p.get("aliases", []),
        }
        for p in data.get("personas", [])
    ]
    return {
        "status": "ok",
        "active_persona": data.get("active_persona"),
        "count": len(compact),
        "personas": compact,
    }


def get_active_persona() -> Dict[str, Any]:
    code, data = _http_json("GET", "/v1/persona")
    if code != 200:
        return {"status": "error", "http_status": code, **data}
    return {"status": "ok", **data}


def switch_persona(persona: str) -> Dict[str, Any]:
    code, data = _http_json("POST", "/v1/persona/switch", {"persona": persona})
    if code != 200:
        return {"status": "error", "http_status": code, **data}
    return data


def reload_personas() -> Dict[str, Any]:
    code, data = _http_json("POST", "/v1/personas/reload")
    if code != 200:
        return {"status": "error", "http_status": code, **data}
    return data


def speak_text(
    text: str,
    persona: Optional[str] = None,
    output_path: Optional[str] = None,
    play: bool = True,
) -> Dict[str, Any]:
    text = text.strip()
    if not text:
        return {"status": "error", "error": "Empty text"}

    ok, wav_bytes, meta, err = _http_tts_wav(text, persona=persona)
    if not ok or not wav_bytes:
        return {"status": "error", "error": err or "TTS synthesis returned empty audio", "url": VOICE_URL}

    cleanup = False
    target_path = output_path
    if not target_path:
        fd, target_path = tempfile.mkstemp(prefix="starvox-64-", suffix=".wav")
        os.close(fd)
        cleanup = True

    played = False
    player_used = ""
    try:
        with open(target_path, "wb") as wf:
            wf.write(wav_bytes)
        if play:
            played, player_used = _play_wav(target_path)
        return {
            "status": "ok",
            "persona_id": meta.get("persona_id") or persona or "active",
            "engine": meta.get("engine", ""),
            "elapsed_ms": meta.get("elapsed_ms", ""),
            "bytes": len(wav_bytes),
            "output_path": None if cleanup else target_path,
            "played": played,
            "player": player_used or None,
        }
    finally:
        if cleanup and os.path.exists(target_path):
            try:
                os.unlink(target_path)
            except OSError:
                pass


# ── MCP stdio server ────────────────────────────────────────────────────────

TOOLS: List[Dict[str, Any]] = [
    {
        "name": "voice_list_personas",
        "description": "List all available NFP voice/persona presets and which one is currently active fleet-wide.",
        "inputSchema": {"type": "object", "properties": {}, "additionalProperties": False},
    },
    {
        "name": "voice_get_persona",
        "description": "Get the currently active persona including its TTS voice settings and system_prompt.",
        "inputSchema": {"type": "object", "properties": {}, "additionalProperties": False},
    },
    {
        "name": "voice_switch_persona",
        "description": (
            "Hot-swap the fleet-wide active persona/voice preset on :8880 (persists across restarts). "
            "Returns the new persona's system_prompt and personality_notes so the calling agent can adopt its tone immediately."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "persona": {
                    "type": "string",
                    "description": "Persona ID or alias (e.g. glados, cortana, jarvis, lain, navi, hk55, paimon, prinnies, adjutant, roll_casket, vince_noir).",
                }
            },
            "required": ["persona"],
            "additionalProperties": False,
        },
    },
    {
        "name": "voice_speak",
        "description": "Synthesize speech using the active (or overridden) NFP persona voice via :8880, optionally playing locally via PipeWire or saving to a WAV file.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "text": {"type": "string", "description": "Concise 1-2 sentence text to speak."},
                "persona": {"type": "string", "description": "Optional one-off persona ID/alias override without changing the active preset."},
                "play": {"type": "boolean", "description": "Play synthesized audio locally (default true).", "default": True},
                "output_path": {"type": "string", "description": "Optional path to save the synthesized WAV file."},
            },
            "required": ["text"],
            "additionalProperties": False,
        },
    },
]


def _mcp_result(req_id: Any, payload: Dict[str, Any]) -> Dict[str, Any]:
    return {
        "jsonrpc": "2.0",
        "id": req_id,
        "result": {"content": [{"type": "text", "text": json.dumps(payload, indent=2)}]},
    }


def handle_rpc(msg: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    req_id = msg.get("id")
    method = msg.get("method", "")
    params = msg.get("params") or {}

    if req_id is None and method.startswith("notifications/"):
        return None
    if method == "initialize":
        return {
            "jsonrpc": "2.0",
            "id": req_id,
            "result": {
                "protocolVersion": "2024-11-05",
                "capabilities": {"tools": {}},
                "serverInfo": {"name": "starvox-64-mcp", "version": "1.0.0"},
            },
        }
    if method == "ping":
        return {"jsonrpc": "2.0", "id": req_id, "result": {}}
    if method == "tools/list":
        return {"jsonrpc": "2.0", "id": req_id, "result": {"tools": TOOLS}}
    if method == "tools/call":
        name = params.get("name")
        args = params.get("arguments") or {}
        if name == "voice_list_personas":
            return _mcp_result(req_id, list_personas())
        if name == "voice_get_persona":
            return _mcp_result(req_id, get_active_persona())
        if name == "voice_switch_persona":
            return _mcp_result(req_id, switch_persona(str(args.get("persona", ""))))
        if name == "voice_speak":
            out_path = args.get("output_path")
            persona = args.get("persona")
            play = bool(args.get("play", True))
            return _mcp_result(
                req_id,
                speak_text(
                    text=str(args.get("text", "")),
                    persona=str(persona) if persona else None,
                    output_path=str(out_path) if out_path else None,
                    play=play,
                ),
            )
        return {"jsonrpc": "2.0", "id": req_id, "error": {"code": -32601, "message": f"Unknown tool: {name}"}}
    if req_id is not None:
        return {"jsonrpc": "2.0", "id": req_id, "error": {"code": -32601, "message": f"Method not found: {method}"}}
    return None


def serve_mcp() -> int:
    for raw_line in sys.stdin:
        line = raw_line.strip()
        if not line:
            continue
        try:
            msg = json.loads(line)
        except json.JSONDecodeError:
            continue
        resp = handle_rpc(msg)
        if resp is not None:
            sys.stdout.write(json.dumps(resp) + "\n")
            sys.stdout.flush()
    return 0


# ── CLI ─────────────────────────────────────────────────────────────────────

def _read_input_text(text_parts: List[str], input_file: Optional[str]) -> str:
    if input_file:
        with open(input_file, "r", encoding="utf-8", errors="replace") as fh:
            return fh.read().strip()
    if text_parts:
        return " ".join(text_parts).strip()
    if not sys.stdin.isatty():
        return sys.stdin.read().strip()
    return ""


def _run_speak_args(argv: List[str]) -> int:
    ap = argparse.ArgumentParser(prog="starvox-64 speak")
    ap.add_argument("-p", "--persona", default=None, help="One-off persona ID/alias override")
    ap.add_argument("-f", "--output", default=None, help="Write WAV to this file (implies --no-play unless --play)")
    ap.add_argument("-t", "--input", default=None, help="Read text from this file")
    ap.add_argument("--no-play", action="store_true", help="Do not play audio locally")
    ap.add_argument("--play", action="store_true", help="Force playback even when writing -f")
    ap.add_argument("text", nargs="*", help="Text to speak")
    args = ap.parse_args(argv)

    text = _read_input_text(args.text, args.input)
    play = (not args.no_play) if not args.output else bool(args.play)
    res = speak_text(text=text, persona=args.persona, output_path=args.output, play=play)
    print(json.dumps(res))
    return 0 if res.get("status") == "ok" else 1


def main(argv: Optional[List[str]] = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    if "--mcp" in args:
        return serve_mcp()

    if not args or args[0] in ("-h", "--help"):
        print(
            "Usage: starvox-64 <command>\n"
            "Commands:\n"
            "  list                              List personas and active preset\n"
            "  active                            Show active persona details\n"
            "  switch <persona>                  Switch fleet-wide active persona/voice\n"
            "  reload                            Reload persona manifests on :8880\n"
            "  speak [-p ID] [-f out] [-t in]    Synthesize/play speech via :8880\n"
            "  --mcp                             Run MCP stdio server\n"
            "\n"
            "Legacy compatibility: glados-tts-cli/glados-speak flags (-f, -t, or text) route to `speak`."
        )
        return 0

    cmd, rest = args[0], args[1:]
    if cmd == "list":
        res = list_personas()
        print(json.dumps(res, indent=2))
        return 0 if res.get("status") == "ok" else 1
    if cmd == "active":
        res = get_active_persona()
        print(json.dumps(res, indent=2))
        return 0 if res.get("status") == "ok" else 1
    if cmd == "switch":
        if not rest:
            print(json.dumps({"status": "error", "error": "Missing persona name"}), file=sys.stderr)
            return 2
        res = switch_persona(rest[0])
        print(json.dumps(res, indent=2))
        return 0 if res.get("status") == "ok" else 1
    if cmd == "reload":
        res = reload_personas()
        print(json.dumps(res, indent=2))
        return 0 if res.get("status") == "ok" else 1
    if cmd == "speak":
        return _run_speak_args(rest)

    # Compatibility mode for `glados-tts-cli -f out -t in` or `glados-speak "hello"`
    return _run_speak_args(args)


if __name__ == "__main__":
    sys.exit(main())
