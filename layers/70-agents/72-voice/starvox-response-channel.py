#!/usr/bin/env python3
"""
Starvox-64 / GLaDOS Interactive Voice Response Channel.

Automatically opens a ~10-second listening window right after a Starvox-64 / GLaDOS
notification finishes speaking:
  - Displays a floating Wayland recording popup (Quickshell Layer-Shell overlay with
    Zenity fallback) showing live REC status, mic level meter, countdown, and a Cancel button.
  - Streams live 16kHz mono PCM from PipeWire (`pw-record` / `parecord` / `arecord`) with
    adaptive noise-floor VAD + pre-roll buffer.
  - If Erik does not speak within the window (default 10s), cleanly closes the channel.
  - If Erik speaks, transcribes via Wyoming faster-whisper (:10300), sends the turn (with
    the notification context + full conversation history) to hermes-live-gateway (:8880),
    speaks the response via Starvox-64, and keeps the channel open for follow-up turns until
    Erik finishes conversing, says goodbye/cancel, or clicks Cancel.
"""

from __future__ import annotations

import argparse
import collections
import datetime
import fcntl
import json
import math
import os
import re
import shutil
import signal
import socket
import struct
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
import wave
from pathlib import Path
from typing import Any, Deque, Dict, List, Optional, Tuple

VOICE_URL = (
    os.environ.get("STARVOX_64_URL")
    or os.environ.get("NFP_VOICE_URL")
    or "http://127.0.0.1:8880"
).rstrip("/")
WYOMING_HOST = os.environ.get("WYOMING_STT_HOST", "127.0.0.1")
WYOMING_PORT = int(os.environ.get("WYOMING_STT_PORT", "10300"))
FALLBACK_WYOMING_HOST = os.environ.get("WYOMING_STT_FALLBACK_HOST", "luffy.nfp.nix")
DEFAULT_WINDOW_SEC = float(os.environ.get("STARVOX_LISTEN_SECONDS", "10.0"))
SILENCE_END_SEC = float(os.environ.get("STARVOX_SILENCE_END_SECONDS", "1.7"))
MAX_UTTERANCE_SEC = float(os.environ.get("STARVOX_MAX_UTTERANCE_SECONDS", "45.0"))
DUCK_VOLUME_PCT = int(os.environ.get("STARVOX_DUCK_PCT", "15"))
AEC_SOURCE_NAME = os.environ.get("STARVOX_AEC_SOURCE", "starvox_aec_source")
POPUP_DIR = Path(
    os.environ.get("STARVOX_POPUP_DIR")
    or str(Path(__file__).resolve().parent / "response-popup")
)
CONVERSATION_LOG = Path(
    os.environ.get(
        "STARVOX_CONVERSATION_LOG",
        str(Path.home() / "Notes/EverOS/scratch/starvox-conversations.jsonl"),
    )
)

SAMPLE_RATE = 16000
SAMPLE_WIDTH = 2
CHANNELS = 1
FRAME_MS = 100
FRAME_BYTES = int(SAMPLE_RATE * SAMPLE_WIDTH * CHANNELS * (FRAME_MS / 1000.0))  # 3200 bytes

EXIT_PATTERNS = [
    re.compile(r"\b(?:never\s*mind|nevermind|cancel|close\s+(?:the\s+)?channel|stop\s+listening)\b", re.I),
    re.compile(r"\b(?:that(?:'s| is)\s+(?:all|it)|we(?:'re| are)\s+done|i(?:'m| am)\s+done|all\s+done|dismiss)\b", re.I),
    re.compile(r"^\s*(?:goodbye|good\s+bye|bye|done|stop|quit|exit|nope|no\s+thanks|nothing)\s*[.!?]*\s*$", re.I),
]

HALLUCINATION_PHRASES = {
    "",
    ".",
    "..",
    "...",
    "thank you.",
    "thank you",
    "thanks.",
    "thanks for watching.",
    "thanks for watching!",
    "you",
    "[blank_audio]",
    "(blank audio)",
    "mbc",
}


def detect_desktop_env() -> Dict[str, str]:
    """Ensure XDG_RUNTIME_DIR, WAYLAND_DISPLAY, and DISPLAY are populated even from systemd."""
    env = dict(os.environ)
    for k in ("HTTP_PROXY", "HTTPS_PROXY", "http_proxy", "https_proxy", "ALL_PROXY", "all_proxy"):
        env.pop(k, None)

    uid = os.getuid()
    runtime_dir = env.get("XDG_RUNTIME_DIR") or f"/run/user/{uid}"
    if not Path(runtime_dir).is_dir() and Path("/run/user/1000").is_dir():
        runtime_dir = "/run/user/1000"
    env["XDG_RUNTIME_DIR"] = runtime_dir

    if not env.get("WAYLAND_DISPLAY"):
        rpath = Path(runtime_dir)
        if rpath.is_dir():
            for sock in sorted(rpath.glob("wayland-*")):
                if not sock.name.endswith(".lock") and sock.is_socket():
                    env["WAYLAND_DISPLAY"] = sock.name
                    break

    if not env.get("DISPLAY") and Path("/tmp/.X11-unix/X0").exists():
        env["DISPLAY"] = ":0"

    env["STARVOX_IN_CHANNEL"] = "1"
    return env


def compute_rms_int16(pcm_bytes: bytes) -> float:
    n = len(pcm_bytes) // 2
    if n == 0:
        return 0.0
    samples = struct.unpack(f"<{n}h", pcm_bytes[: n * 2])
    acc = 0.0
    for s in samples:
        acc += s * s
    return math.sqrt(acc / n)


def compute_voice_band_rms(pcm_bytes: bytes) -> float:
    """1st-order 280Hz-3400Hz voice-bandpass RMS at 16kHz to reject bass rumble & hiss."""
    n = len(pcm_bytes) // 2
    if n == 0:
        return 0.0
    samples = struct.unpack(f"<{n}h", pcm_bytes[: n * 2])
    # High-pass ~280Hz (alpha_hp = 0.90) + Low-pass ~3400Hz (alpha_lp = 0.57) at 16kHz
    hp_y = 0.0
    prev_x = float(samples[0])
    lp_y = 0.0
    acc = 0.0
    for s in samples:
        x = float(s)
        hp_y = 0.90 * (hp_y + x - prev_x)
        prev_x = x
        lp_y = lp_y + 0.57 * (hp_y - lp_y)
        acc += lp_y * lp_y
    return math.sqrt(acc / n)


def detect_aec_source(env: Dict[str, str]) -> Optional[str]:
    """Return PipeWire WebRTC AEC+NS source name if active in the current PipeWire session."""
    pactl = shutil.which("pactl")
    if pactl:
        try:
            out = subprocess.check_output([pactl, "list", "sources", "short"], env=env, text=True, timeout=2.0)
            for line in out.splitlines():
                cols = line.split()
                if len(cols) >= 2 and cols[1] == AEC_SOURCE_NAME:
                    return AEC_SOURCE_NAME
        except Exception:
            pass
    return None


def _parse_sink_inputs(raw: str) -> List[Dict[str, Any]]:
    items: List[Dict[str, Any]] = []
    cur: Optional[Dict[str, Any]] = None
    for line in raw.splitlines():
        m_id = re.match(r"^Sink Input #(\d+)", line)
        if m_id:
            if cur:
                items.append(cur)
            cur = {"id": m_id.group(1), "vol_pct": None, "app": "", "media": "", "corked": False}
            continue
        if not cur:
            continue
        s = line.strip()
        if s.startswith("Corked:"):
            cur["corked"] = "yes" in s.lower()
        elif s.startswith("Volume:") and cur["vol_pct"] is None:
            m_v = re.search(r"(\d+)%", s)
            if m_v:
                cur["vol_pct"] = int(m_v.group(1))
        elif s.startswith("application.name ="):
            cur["app"] = s.split("=", 1)[1].strip().strip('"')
        elif s.startswith("media.name ="):
            cur["media"] = s.split("=", 1)[1].strip().strip('"')
    if cur:
        items.append(cur)
    return items


def duck_background_media(env: Dict[str, str], duck_pct: int = DUCK_VOLUME_PCT) -> int:
    """Lower active non-Starvox playback streams (YouTube, Spotify, mpv, etc.) and record original volumes."""
    if duck_pct >= 100 or duck_pct < 0:
        return 0
    pactl = shutil.which("pactl")
    if not pactl:
        return 0
    duck_file = Path(env["XDG_RUNTIME_DIR"]) / "starvox-ducked.json"
    saved: Dict[str, int] = {}
    if duck_file.exists():
        try:
            saved = json.loads(duck_file.read_text(encoding="utf-8"))
        except Exception:
            saved = {}
    try:
        raw = subprocess.check_output([pactl, "list", "sink-inputs"], env=env, text=True, timeout=2.5)
    except Exception:
        return len(saved)

    skip_tokens = ("pw-play", "paplay", "aplay", "starvox", "glados", "pipewire", "noctalia")
    for item in _parse_sink_inputs(raw):
        sid = item["id"]
        vol = item["vol_pct"]
        if vol is None or item["corked"]:
            continue
        ident = f"{item['app']} {item['media']}".lower()
        if any(tok in ident for tok in skip_tokens):
            continue
        if sid not in saved and vol > duck_pct:
            saved[sid] = vol
            try:
                subprocess.run(
                    [pactl, "set-sink-input-volume", sid, f"{duck_pct}%"],
                    env=env,
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    timeout=1.5,
                )
            except Exception:
                pass
    if saved:
        try:
            duck_file.write_text(json.dumps(saved), encoding="utf-8")
        except OSError:
            pass
    return len(saved)


def restore_background_media(env: Dict[str, str]) -> int:
    """Restore original volumes of any media streams ducked by Starvox-64."""
    duck_file = Path(env["XDG_RUNTIME_DIR"]) / "starvox-ducked.json"
    if not duck_file.exists():
        return 0
    pactl = shutil.which("pactl")
    restored = 0
    try:
        saved = json.loads(duck_file.read_text(encoding="utf-8"))
    except Exception:
        saved = {}
    if pactl and isinstance(saved, dict):
        for sid, orig_vol in saved.items():
            try:
                subprocess.run(
                    [pactl, "set-sink-input-volume", str(sid), f"{int(orig_vol)}%"],
                    env=env,
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    timeout=1.5,
                )
                restored += 1
            except Exception:
                pass
    try:
        duck_file.unlink()
    except OSError:
        pass
    return restored


def is_exit_phrase(text: str) -> bool:
    clean = text.strip()
    if not clean:
        return False
    return any(p.search(clean) for p in EXIT_PATTERNS)


def is_hallucination(text: str, speech_frames: int) -> bool:
    norm = re.sub(r"\s+", " ", text.strip().lower())
    if norm in HALLUCINATION_PHRASES:
        return True
    if speech_frames <= 3 and len(norm) <= 4:
        return True
    return False


def _generate_chime_wav(tones: List[Tuple[float, float]], volume: float = 0.16) -> str:
    """Synthesize a crisp short PCM sine chime to a temp WAV file."""
    rate = 22050
    frames = bytearray()
    for freq, dur_s in tones:
        total = int(rate * dur_s)
        fade = max(1, int(total * 0.18))
        for i in range(total):
            env_mul = 1.0
            if i < fade:
                env_mul = i / fade
            elif i > total - fade:
                env_mul = (total - i) / fade
            val = int(32767 * volume * env_mul * math.sin(2.0 * math.pi * freq * i / rate))
            frames.extend(struct.pack("<h", max(-32767, min(32767, val))))
    fd, path = tempfile.mkstemp(prefix="starvox-chime-", suffix=".wav")
    os.close(fd)
    with wave.open(path, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(rate)
        wf.writeframes(bytes(frames))
    return path


def play_chime(kind: str, env: Dict[str, str]) -> None:
    tones = (
        [(660.0, 0.055), (880.0, 0.075)]
        if kind == "open"
        else [(784.0, 0.05), (523.25, 0.07)]
    )
    player = shutil.which("pw-play") or shutil.which("paplay") or shutil.which("aplay")
    if not player:
        return
    wav_path = _generate_chime_wav(tones)
    try:
        subprocess.run([player, wav_path], env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=3)
    except Exception:
        pass
    finally:
        try:
            os.unlink(wav_path)
        except OSError:
            pass


def _http_json(method: str, path: str, payload: Optional[Dict[str, Any]] = None, timeout: float = 25.0) -> Tuple[int, Dict[str, Any]]:
    data = json.dumps(payload).encode("utf-8") if payload is not None else None
    headers = {"Accept": "application/json"}
    if data is not None:
        headers["Content-Type"] = "application/json"
    req = urllib.request.Request(f"{VOICE_URL}{path}", data=data, headers=headers, method=method)
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    try:
        with opener.open(req, timeout=timeout) as resp:
            return resp.status, json.loads(resp.read().decode("utf-8", "replace"))
    except urllib.error.HTTPError as exc:
        return exc.code, {"status": "error", "error": exc.read().decode("utf-8", "replace")}
    except Exception as exc:
        return 0, {"status": "error", "error": str(exc)}


def fetch_active_persona() -> Tuple[str, str]:
    code, data = _http_json("GET", "/v1/persona", timeout=2.5)
    if code == 200:
        inner = data.get("persona") if isinstance(data.get("persona"), dict) else data
        pid = str(inner.get("id") or data.get("active_persona") or "glados")
        pname = str(inner.get("name") or pid)
        return pid, pname
    return "glados", "GLaDOS"


def synthesize_wav(text: str, persona: Optional[str] = None) -> Optional[str]:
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
        with opener.open(req, timeout=25.0) as resp:
            wav_bytes = resp.read()
        if not wav_bytes:
            return None
        fd, path = tempfile.mkstemp(prefix="starvox-reply-", suffix=".wav")
        os.close(fd)
        Path(path).write_bytes(wav_bytes)
        return path
    except Exception:
        return None


def transcribe_pcm_wyoming(pcm_bytes: bytes) -> str:
    """Transcribe raw 16kHz 16-bit mono PCM via Wyoming faster-whisper (:10300)."""
    if not pcm_bytes:
        return ""
    hosts = [WYOMING_HOST]
    local_host = socket.gethostname().lower()
    if (
        FALLBACK_WYOMING_HOST
        and FALLBACK_WYOMING_HOST not in hosts
        and not FALLBACK_WYOMING_HOST.lower().startswith(f"{local_host}.")
        and FALLBACK_WYOMING_HOST.lower() != local_host
    ):
        hosts.append(FALLBACK_WYOMING_HOST)

    for host in hosts:
        try:
            with socket.create_connection((host, WYOMING_PORT), timeout=25.0) as sock:
                sock.settimeout(25.0)

                def _send(ev_type: str, data: Optional[Dict[str, Any]] = None, payload: bytes = b"") -> None:
                    hdr: Dict[str, Any] = {"type": ev_type}
                    dbytes = json.dumps(data).encode("utf-8") if data else b""
                    if dbytes:
                        hdr["data_length"] = len(dbytes)
                    if payload:
                        hdr["payload_length"] = len(payload)
                    sock.sendall((json.dumps(hdr) + "\n").encode("utf-8") + dbytes + payload)

                _send("transcribe", {"language": "en"})
                _send("audio-start", {"rate": SAMPLE_RATE, "width": SAMPLE_WIDTH, "channels": CHANNELS})
                for i in range(0, len(pcm_bytes), FRAME_BYTES):
                    _send(
                        "audio-chunk",
                        {"rate": SAMPLE_RATE, "width": SAMPLE_WIDTH, "channels": CHANNELS},
                        pcm_bytes[i : i + FRAME_BYTES],
                    )
                _send("audio-stop")

                fh = sock.makefile("rb")
                while True:
                    line = fh.readline()
                    if not line:
                        break
                    hdr = json.loads(line.decode("utf-8", "replace"))
                    dlen = int(hdr.get("data_length", 0))
                    plen = int(hdr.get("payload_length", 0))
                    dbytes = fh.read(dlen) if dlen else b""
                    if plen:
                        fh.read(plen)
                    if hdr.get("type") == "transcript":
                        data = json.loads(dbytes.decode("utf-8", "replace")) if dbytes else {}
                        return str(data.get("text") or "").strip()
        except Exception:
            continue
    return ""


class ResponseChannel:
    def __init__(
        self,
        context: str,
        window_sec: float,
        persona_override: Optional[str],
        use_popup: bool,
        env: Dict[str, str],
    ) -> None:
        self.context = context.strip()
        self.window_sec = max(2.0, window_sec)
        self.persona_override = persona_override
        self.use_popup = use_popup
        self.env = env

        runtime_dir = Path(env["XDG_RUNTIME_DIR"])
        self.lock_path = runtime_dir / "starvox-channel.lock"
        self.state_path = runtime_dir / "starvox-channel-state.json"
        self.cancel_path = runtime_dir / "starvox-channel.cancel"
        self.send_path = runtime_dir / "starvox-channel.send"
        self.log_path = runtime_dir / "starvox-channel.log"

        self.persona_id, self.persona_name = fetch_active_persona()
        if persona_override:
            self.persona_id = persona_override
        self.turn = 1
        self.last_user = ""
        self.last_reply = ""
        self.cancelled = False
        self.aec_source: Optional[str] = detect_aec_source(env)
        self.ducked_count: int = 0
        self.popup_proc: Optional[subprocess.Popen] = None
        self.popup_mode: str = "none"
        self.history: List[Dict[str, str]] = []

    def write_state(
        self,
        state: str,
        status_line: str,
        remaining_s: float = 0.0,
        level_pct: float = 0.0,
        recording: bool = False,
    ) -> None:
        payload = {
            "pid": os.getpid(),
            "state": state,
            "persona": self.persona_id,
            "persona_name": self.persona_name,
            "turn": self.turn,
            "remaining_s": round(max(0.0, remaining_s), 2),
            "window_s": round(self.window_sec, 2),
            "level_pct": round(max(0.0, min(100.0, level_pct)), 1),
            "recording": recording,
            "aec_active": bool(self.aec_source),
            "ducked_count": self.ducked_count,
            "status_line": status_line,
            "context": self.context[:220],
            "last_user": self.last_user[:220],
            "last_reply": self.last_reply[:220],
            "updated_at": time.time(),
        }
        tmp = self.state_path.with_suffix(".tmp")
        try:
            tmp.write_text(json.dumps(payload), encoding="utf-8")
            os.replace(tmp, self.state_path)
        except OSError:
            pass

    def check_cancelled(self) -> bool:
        if self.cancelled:
            return True
        if self.cancel_path.exists():
            self.cancelled = True
            return True
        if self.popup_proc is not None and self.popup_proc.poll() is not None:
            # If user closed/clicked Cancel in Quickshell or Zenity
            if self.popup_mode == "zenity" and self.popup_proc.returncode != 0:
                self.cancelled = True
                return True
            if self.popup_mode == "quickshell" and self.cancel_path.exists():
                self.cancelled = True
                return True
        return False

    def launch_popup(self) -> None:
        if not self.use_popup:
            return
        has_display = bool(self.env.get("WAYLAND_DISPLAY") or self.env.get("DISPLAY"))
        if not has_display:
            return

        pop_env = dict(self.env)
        pop_env["STARVOX_STATE_FILE"] = str(self.state_path)
        pop_env["STARVOX_CANCEL_FILE"] = str(self.cancel_path)
        pop_env["STARVOX_SEND_FILE"] = str(self.send_path)

        qs_bin = shutil.which("quickshell") or "/etc/profiles/per-user/t0psh31f/bin/quickshell"
        if Path(qs_bin).exists() and (POPUP_DIR / "shell.qml").exists() and pop_env.get("WAYLAND_DISPLAY"):
            try:
                self.popup_proc = subprocess.Popen(
                    [qs_bin, "-p", str(POPUP_DIR)],
                    env=pop_env,
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                )
                self.popup_mode = "quickshell"
                return
            except Exception:
                self.popup_proc = None

        zenity_bin = shutil.which("zenity")
        if zenity_bin:
            try:
                self.popup_proc = subprocess.Popen(
                    [
                        zenity_bin,
                        "--progress",
                        "--pulsate",
                        "--auto-close",
                        "--title",
                        f"{self.persona_name} · Voice Response Channel",
                        "--text",
                        f"Recording active ({int(self.window_sec)}s window).\nSpeak to reply or click Cancel to close channel.",
                        "--cancel-label",
                        "Cancel / Close Channel",
                    ],
                    env=pop_env,
                    stdin=subprocess.PIPE,
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                )
                self.popup_mode = "zenity"
            except Exception:
                self.popup_proc = None

    def close_popup(self) -> None:
        self.write_state("closed", "Channel closed", remaining_s=0.0, level_pct=0.0, recording=False)
        if self.popup_proc is not None:
            if self.popup_mode == "zenity" and self.popup_proc.stdin:
                try:
                    self.popup_proc.stdin.write(b"100\n")
                    self.popup_proc.stdin.flush()
                    self.popup_proc.stdin.close()
                except Exception:
                    pass
            try:
                self.popup_proc.terminate()
                self.popup_proc.wait(timeout=1.5)
            except Exception:
                try:
                    self.popup_proc.kill()
                except Exception:
                    pass
            self.popup_proc = None
        for p in (self.cancel_path, self.send_path, self.state_path):
            try:
                if p.exists():
                    p.unlink()
            except OSError:
                pass

    def _log(self, msg: str) -> None:
        try:
            ts = datetime.datetime.now().strftime("%H:%M:%S.%f")[:-3]
            with self.log_path.open("a", encoding="utf-8") as fh:
                fh.write(f"[{ts}] {msg}\n")
        except OSError:
            pass

    def _start_recorder(self) -> Optional[subprocess.Popen]:
        pw_cmd = ["pw-record", "--raw", "--rate", str(SAMPLE_RATE), "--channels", "1", "--format", "s16"]
        pa_cmd = ["parecord", "--raw", f"--rate={SAMPLE_RATE}", "--channels=1", "--format=s16le"]
        if self.aec_source:
            pw_cmd.extend(["--target", self.aec_source])
            pa_cmd.extend(["-d", self.aec_source])
        pw_cmd.append("-")

        for cmd in (
            pw_cmd,
            pa_cmd,
            ["arecord", "-q", "-t", "raw", "-f", "S16_LE", "-r", str(SAMPLE_RATE), "-c", "1", "-"],
        ):
            exe = shutil.which(cmd[0])
            if exe:
                cmd[0] = exe
                try:
                    return subprocess.Popen(
                        cmd,
                        env=self.env,
                        stdout=subprocess.PIPE,
                        stderr=subprocess.DEVNULL,
                    )
                except Exception:
                    continue
        return None

    def capture_utterance(self, listen_timeout: float) -> Tuple[Optional[bytes], int]:
        """Listen up to `listen_timeout` seconds for speech; once heard, capture until silence."""
        if self.send_path.exists():
            try:
                self.send_path.unlink()
            except OSError:
                pass

        rec = self._start_recorder()
        if rec is None or rec.stdout is None:
            self._log("ERROR: no audio recorder found")
            return None, 0

        pre_roll: Deque[bytes] = collections.deque(maxlen=6)  # 600ms pre-roll
        captured: bytearray = bytearray()
        calib_rms: List[float] = []
        speech_started = False
        consec_speech = 0
        speech_frames = 0
        silence_frames = 0
        max_silence_frames = max(6, int(SILENCE_END_SEC * 1000 / FRAME_MS))
        max_utterance_frames = int(MAX_UTTERANCE_SEC * 1000 / FRAME_MS)

        t_listen_start = time.monotonic()
        utterance_frames = 0
        floor = 100.0
        threshold = 280.0

        try:
            while True:
                if self.check_cancelled():
                    self._log("Capture cancelled by user")
                    return None, 0

                chunk = rec.stdout.read(FRAME_BYTES)
                if not chunk or len(chunk) < 64:
                    break

                rms = compute_voice_band_rms(chunk)
                # Normalize voice-band RMS (0..1800) to 0..100 for popup meter
                level_pct = min(100.0, (rms / 1800.0) * 100.0)

                if not speech_started:
                    if len(calib_rms) < 3:
                        calib_rms.append(rms)
                        if len(calib_rms) == 3:
                            floor = max(65.0, min(1400.0, sorted(calib_rms)[1]))
                            threshold = max(240.0, floor * 2.5)
                            self._log(
                                f"Turn {self.turn} calibrated: aec={bool(self.aec_source)} ducked={self.ducked_count} "
                                f"floor={floor:.1f} threshold={threshold:.1f}"
                            )
                    elif rms < threshold:
                        # Continuously track slowly shifting background media/room floor
                        floor = max(65.0, min(1400.0, 0.88 * floor + 0.12 * rms))
                        threshold = max(240.0, floor * 2.5)

                    pre_roll.append(chunk)
                    elapsed = time.monotonic() - t_listen_start
                    rem = listen_timeout - elapsed
                    if rem <= 0:
                        self._log(f"Turn {self.turn} listen timeout ({listen_timeout:.1f}s, no speech)")
                        return None, 0

                    self.write_state(
                        "listening",
                        f"Mic live — speak to reply ({rem:.1f}s) or click Cancel",
                        remaining_s=rem,
                        level_pct=level_pct,
                        recording=True,
                    )

                    if rms >= threshold:
                        consec_speech += 1
                        if consec_speech >= 2:
                            speech_started = True
                            speech_frames = consec_speech
                            self._log(f"Turn {self.turn} speech detected (vb_rms={rms:.1f} >= {threshold:.1f})")
                            for pr in pre_roll:
                                captured.extend(pr)
                            self.write_state(
                                "recording",
                                "Hearing you... pause when finished or click Send",
                                remaining_s=listen_timeout,
                                level_pct=level_pct,
                                recording=True,
                            )
                    else:
                        consec_speech = 0
                else:
                    captured.extend(chunk)
                    utterance_frames += 1
                    if rms >= max(175.0, threshold * 0.65):
                        speech_frames += 1
                        silence_frames = 0
                    else:
                        silence_frames += 1

                    self.write_state(
                        "recording",
                        "Hearing you... pause to send or click Cancel",
                        remaining_s=listen_timeout,
                        level_pct=level_pct,
                        recording=True,
                    )

                    if self.send_path.exists():
                        try:
                            self.send_path.unlink()
                        except OSError:
                            pass
                        self._log(f"Turn {self.turn} manual Send clicked ({utterance_frames * FRAME_MS / 1000:.1f}s)")
                        break
                    if silence_frames >= max_silence_frames or utterance_frames >= max_utterance_frames:
                        self._log(f"Turn {self.turn} speech ended ({utterance_frames * FRAME_MS / 1000:.1f}s, speech_frames={speech_frames})")
                        break
        finally:
            try:
                rec.terminate()
                rec.wait(timeout=1.5)
            except Exception:
                try:
                    rec.kill()
                except Exception:
                    pass

        return (bytes(captured) if speech_started else None), speech_frames

    def play_wav_interruptible(self, wav_path: str) -> bool:
        player = shutil.which("pw-play") or shutil.which("paplay") or shutil.which("aplay")
        if not player:
            return False
        proc = subprocess.Popen(
            [player, wav_path],
            env=self.env,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        try:
            while proc.poll() is None:
                if self.check_cancelled():
                    proc.terminate()
                    try:
                        proc.wait(timeout=1.0)
                    except Exception:
                        proc.kill()
                    return False
                time.sleep(0.05)
            return proc.returncode == 0
        finally:
            if proc.poll() is None:
                proc.kill()

    def speak_reply(self, text: str) -> bool:
        self.last_reply = text
        self.write_state("speaking", f"{self.persona_name} is speaking...", remaining_s=0.0, level_pct=0.0, recording=False)
        wav = synthesize_wav(text, persona=self.persona_id)
        if not wav:
            return False
        try:
            return self.play_wav_interruptible(wav)
        finally:
            try:
                os.unlink(wav)
            except OSError:
                pass

    def log_conversation(self) -> None:
        if not self.history:
            return
        try:
            CONVERSATION_LOG.parent.mkdir(parents=True, exist_ok=True)
            rec = {
                "timestamp": datetime.datetime.now(datetime.timezone.utc).isoformat(),
                "persona": self.persona_id,
                "notification_context": self.context,
                "turns": len([m for m in self.history if m["role"] == "user"]),
                "messages": self.history,
            }
            with CONVERSATION_LOG.open("a", encoding="utf-8") as fh:
                fh.write(json.dumps(rec, ensure_ascii=False) + "\n")
        except OSError:
            pass

    def run(self) -> int:
        self.lock_path.parent.mkdir(parents=True, exist_ok=True)
        lock_fh = self.lock_path.open("w")
        try:
            fcntl.flock(lock_fh.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            # Another Starvox response channel is already open; avoid overlapping mics/popups
            return 0

        def _on_sig(_signum: int, _frame: Any) -> None:
            self.cancelled = True

        signal.signal(signal.SIGTERM, _on_sig)
        signal.signal(signal.SIGINT, _on_sig)

        # Clean stale signal files from any prior crash
        for p in (self.cancel_path, self.send_path):
            try:
                if p.exists():
                    p.unlink()
            except OSError:
                pass

        try:
            self.ducked_count = duck_background_media(self.env, DUCK_VOLUME_PCT)
            self._log(f"Channel opened (aec={self.aec_source or 'default'}, ducked={self.ducked_count})")
            self.write_state(
                "listening",
                f"Mic live — speak to reply ({self.window_sec:.0f}s) or click Cancel",
                remaining_s=self.window_sec,
                level_pct=0.0,
                recording=True,
            )
            self.launch_popup()
            play_chime("open", self.env)

            remaining_window = self.window_sec
            while not self.check_cancelled():
                t0 = time.monotonic()
                pcm, speech_frames = self.capture_utterance(remaining_window)
                if self.check_cancelled():
                    break
                if not pcm:
                    # Timed out cleanly with no speech
                    break

                self.write_state("transcribing", "Transcribing speech...", remaining_s=0.0, level_pct=0.0, recording=False)
                transcript = transcribe_pcm_wyoming(pcm)
                self._log(f"Turn {self.turn} transcript={transcript!r} (bytes={len(pcm)})")
                if self.check_cancelled():
                    break

                if is_hallucination(transcript, speech_frames):
                    self._log(f"Turn {self.turn} ignored hallucination/empty")
                    # False noise trigger — resume remaining time in the current listening window
                    elapsed = time.monotonic() - t0
                    remaining_window = max(2.5, remaining_window - elapsed)
                    if remaining_window <= 2.6 and self.turn == 1:
                        break
                    continue

                self.last_user = transcript
                if is_exit_phrase(transcript):
                    self._log(f"Turn {self.turn} exit phrase detected")
                    self.speak_reply("Channel closed.")
                    break

                self.history.append({"role": "user", "content": transcript})
                self.write_state("thinking", f"{self.persona_name} is thinking...", remaining_s=0.0, level_pct=0.0, recording=False)

                code, resp = _http_json(
                    "POST",
                    "/v1/voice/converse",
                    {
                        "messages": self.history,
                        "notification_context": self.context,
                        "persona": self.persona_override,
                    },
                    timeout=30.0,
                )
                self._log(f"Turn {self.turn} converse HTTP={code} reply={str(resp.get('reply',''))[:100]!r}")
                if self.check_cancelled():
                    break

                reply = str(resp.get("reply") or "").strip() if code == 200 else ""
                if resp.get("persona"):
                    self.persona_id = str(resp["persona"])
                if resp.get("persona_name"):
                    self.persona_name = str(resp["persona_name"])
                if resp.get("switched_persona"):
                    self.persona_override = self.persona_id

                if not reply:
                    reply = "I heard you, though the voice gateway did not return a reply."

                self.history.append({"role": "assistant", "content": reply})
                self.speak_reply(reply)
                if self.check_cancelled():
                    break

                # Keep channel open with a fresh 10s window for the next turn!
                self.turn += 1
                remaining_window = self.window_sec
                play_chime("open", self.env)

            play_chime("close", self.env)
            self.log_conversation()
            return 0
        finally:
            self.close_popup()
            restored = restore_background_media(self.env)
            if restored:
                self._log(f"Restored {restored} ducked background media stream(s)")
            try:
                fcntl.flock(lock_fh.fileno(), fcntl.LOCK_UN)
                lock_fh.close()
            except Exception:
                pass


def self_test() -> int:
    assert is_exit_phrase("That's all, thanks")
    assert is_exit_phrase("cancel")
    assert is_exit_phrase("goodbye")
    assert not is_exit_phrase("Tell me about the 6 hour summary")
    assert compute_rms_int16(struct.pack("<4h", 1000, -1000, 1000, -1000)) == 1000.0
    # Verify 60Hz rumble is attenuated strongly relative to 1kHz speech tone
    low_60 = b"".join(struct.pack("<h", int(8000 * math.sin(2 * math.pi * 60 * i / 16000))) for i in range(1600))
    mid_1k = b"".join(struct.pack("<h", int(8000 * math.sin(2 * math.pi * 1000 * i / 16000))) for i in range(1600))
    assert compute_voice_band_rms(mid_1k) > compute_voice_band_rms(low_60) * 2.5
    assert is_hallucination("Thank you.", 2)
    assert not is_hallucination("Approve the book launch", 12)

    # Verify Wyoming STT + /v1/voice/converse live
    env = detect_desktop_env()
    aec_src = detect_aec_source(env)
    pid, pname = fetch_active_persona()
    code, conv = _http_json(
        "POST",
        "/v1/voice/converse",
        {
            "notification_context": "Hermes quarterly summary saved. 3 pending blocks.",
            "messages": [{"role": "user", "content": "Acknowledge the response channel test in five words."}],
        },
        timeout=20.0,
    )
    print(json.dumps({
        "test": "PASS" if code == 200 and conv.get("reply") else "PARTIAL",
        "active_persona": pid,
        "persona_name": pname,
        "wayland_display": env.get("WAYLAND_DISPLAY"),
        "aec_source": aec_src,
        "popup_qml_exists": (POPUP_DIR / "shell.qml").exists(),
        "converse_http": code,
        "converse_reply": conv.get("reply"),
        "converse_ms": conv.get("elapsed_ms"),
    }, indent=2))
    return 0 if code == 200 else 1


def main(argv: Optional[List[str]] = None) -> int:
    ap = argparse.ArgumentParser(description="Starvox-64 / GLaDOS Interactive Voice Response Channel")
    ap.add_argument("--context", default="", help="Text of the notification that triggered this channel")
    ap.add_argument("--timeout", type=float, default=DEFAULT_WINDOW_SEC, help="Listening window in seconds (default: 10)")
    ap.add_argument("--persona", default=None, help="Optional persona override")
    ap.add_argument("--no-popup", action="store_true", help="Disable desktop popup overlay")
    ap.add_argument("--test", action="store_true", help="Run non-interactive self-test")
    args = ap.parse_args(argv)

    if args.test:
        return self_test()

    env = detect_desktop_env()
    chan = ResponseChannel(
        context=args.context,
        window_sec=args.timeout,
        persona_override=args.persona,
        use_popup=not args.no_popup,
        env=env,
    )
    return chan.run()


if __name__ == "__main__":
    raise SystemExit(main())
