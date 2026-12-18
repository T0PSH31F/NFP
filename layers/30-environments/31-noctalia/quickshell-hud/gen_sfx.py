#!/usr/bin/env python3
"""Build-time pure-Python synthesizer for subtle Quickshell HUD mechanical/energy WAV SFX."""

from __future__ import annotations

import math
import struct
import sys
import wave
from pathlib import Path

SAMPLE_RATE = 44100


def write_wav(path: Path, samples: list[float]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(SAMPLE_RATE)
        frames = bytearray()
        for s in samples:
            clamped = max(-0.98, min(0.98, s))
            frames.extend(struct.pack("<h", int(clamped * 32767)))
        wf.writeframes(bytes(frames))


def synth_sweep(
    duration_s: float,
    f_start: float,
    f_end: float,
    amp: float,
    harmonic_ratio: float = 1.5,
    attack_s: float = 0.008,
) -> list[float]:
    count = int(SAMPLE_RATE * duration_s)
    out: list[float] = []
    phase1 = 0.0
    phase2 = 0.0
    for i in range(count):
        t = i / SAMPLE_RATE
        u = i / max(1, count - 1)
        freq = f_start + (f_end - f_start) * (u**0.75)
        phase1 += 2.0 * math.pi * freq / SAMPLE_RATE
        phase2 += 2.0 * math.pi * (freq * harmonic_ratio) / SAMPLE_RATE
        atk = min(1.0, t / attack_s)
        dec = math.exp(-4.2 * u)
        tone = math.sin(phase1) + 0.28 * math.sin(phase2)
        out.append(tone * amp * atk * dec)
    return out


def synth_click(duration_s: float = 0.045) -> list[float]:
    count = int(SAMPLE_RATE * duration_s)
    out: list[float] = []
    for i in range(count):
        t = i / SAMPLE_RATE
        u = i / max(1, count - 1)
        env = math.exp(-14.0 * u) * min(1.0, t / 0.002)
        tone = math.sin(2.0 * math.pi * 1180.0 * t) + 0.45 * math.sin(2.0 * math.pi * 1770.0 * t)
        out.append(tone * 0.16 * env)
    return out


def synth_orb_chime(duration_s: float = 0.22) -> list[float]:
    count = int(SAMPLE_RATE * duration_s)
    out: list[float] = []
    for i in range(count):
        t = i / SAMPLE_RATE
        u = i / max(1, count - 1)
        env = math.exp(-6.0 * u) * min(1.0, t / 0.01)
        tone = (
            math.sin(2.0 * math.pi * 440.0 * t)
            + 0.45 * math.sin(2.0 * math.pi * 660.0 * t)
            + 0.22 * math.sin(2.0 * math.pi * 880.0 * t)
        )
        out.append(tone * 0.18 * env)
    return out


def main() -> int:
    if len(sys.argv) != 2:
        print("Usage: gen_sfx.py <output-dir>", file=sys.stderr)
        return 1
    out_dir = Path(sys.argv[1])
    write_wav(out_dir / "drawer_open.wav", synth_sweep(0.16, 260.0, 580.0, 0.20, 1.5))
    write_wav(out_dir / "drawer_close.wav", synth_sweep(0.14, 520.0, 220.0, 0.18, 1.5))
    write_wav(out_dir / "tab_click.wav", synth_click(0.045))
    write_wav(out_dir / "orb_pulse.wav", synth_orb_chime(0.22))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
