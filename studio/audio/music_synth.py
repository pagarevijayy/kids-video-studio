#!/usr/bin/env python3
"""Synthesize reusable procedural background music beds and SFX into music_library/."""

import math
import os
import random
import struct
import wave

SAMPLE_RATE = 44100


def write_wav_stereo(path: str, left: list[float], right: list[float]) -> None:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with wave.open(path, "w") as wf:
        wf.setnchannels(2)
        wf.setsampwidth(2)
        wf.setframerate(SAMPLE_RATE)
        frames = bytearray()
        for lv, rv in zip(left, right):
            frames.extend(struct.pack("<hh", max(-32767, min(32767, int(lv * 32767.0))), max(-32767, min(32767, int(rv * 32767.0)))))
        wf.writeframes(bytes(frames))


def midi_to_hz(midi: int) -> float:
    return 440.0 * (2.0 ** ((midi - 69) / 12.0))


def add_marimba(buf_l: list[float], buf_r: list[float], start_s: float, midi: int, dur_s: float, amp: float = 0.25, pan: float = 0.0) -> None:
    freq = midi_to_hz(midi)
    s0 = int(start_s * SAMPLE_RATE)
    n = int(dur_s * SAMPLE_RATE)
    gl = math.cos((pan + 1.0) * math.pi / 4.0) * amp
    gr = math.sin((pan + 1.0) * math.pi / 4.0) * amp
    for i in range(n):
        idx = s0 + i
        if idx >= len(buf_l):
            break
        t = i / SAMPLE_RATE
        env = min(1.0, t / 0.004) * math.exp(-t * 5.2)
        val = (
            0.78 * math.sin(2.0 * math.pi * freq * t)
            + 0.14 * math.sin(2.0 * math.pi * 2.0 * freq * t) * math.exp(-t * 8.0)
            + 0.18 * math.sin(2.0 * math.pi * 3.98 * freq * t) * math.exp(-t * 28.0)
        ) * env
        buf_l[idx] += val * gl
        buf_r[idx] += val * gr


def add_music_box(buf_l: list[float], buf_r: list[float], start_s: float, midi: int, dur_s: float, amp: float = 0.22, pan: float = 0.0) -> None:
    """Delicate bell/celesta tone for lullabies and poems."""
    freq = midi_to_hz(midi)
    s0 = int(start_s * SAMPLE_RATE)
    n = int(dur_s * SAMPLE_RATE)
    gl = math.cos((pan + 1.0) * math.pi / 4.0) * amp
    gr = math.sin((pan + 1.0) * math.pi / 4.0) * amp
    for i in range(n):
        idx = s0 + i
        if idx >= len(buf_l):
            break
        t = i / SAMPLE_RATE
        env = min(1.0, t / 0.005) * math.exp(-t * 2.8)
        val = (
            0.72 * math.sin(2.0 * math.pi * freq * t)
            + 0.20 * math.sin(2.0 * math.pi * 2.0 * freq * t) * math.exp(-t * 4.0)
            + 0.08 * math.sin(2.0 * math.pi * 3.0 * freq * t) * math.exp(-t * 10.0)
        ) * env
        buf_l[idx] += val * gl
        buf_r[idx] += val * gr


def add_bass(buf_l: list[float], buf_r: list[float], start_s: float, midi: int, dur_s: float, amp: float = 0.22) -> None:
    freq = midi_to_hz(midi)
    s0 = int(start_s * SAMPLE_RATE)
    n = int(dur_s * SAMPLE_RATE)
    for i in range(n):
        idx = s0 + i
        if idx >= len(buf_l):
            break
        t = i / SAMPLE_RATE
        release = min(1.0, (dur_s - t) / 0.04) if t > dur_s - 0.04 else 1.0
        env = min(1.0, t / 0.015) * release * math.exp(-t * 2.0)
        val = (0.85 * math.sin(2.0 * math.pi * freq * t) + 0.15 * math.sin(2.0 * math.pi * 2.0 * freq * t)) * env * amp
        buf_l[idx] += val
        buf_r[idx] += val


def add_ukulele_chord(buf_l: list[float], buf_r: list[float], start_s: float, notes: list[int], dur_s: float, amp: float = 0.09) -> None:
    for k, m in enumerate(notes):
        freq = midi_to_hz(m)
        s0 = int((start_s + k * 0.014) * SAMPLE_RATE)
        n = int(dur_s * SAMPLE_RATE)
        pan = -0.25 + 0.5 * (k / max(1, len(notes) - 1))
        gl = math.cos((pan + 1.0) * math.pi / 4.0) * amp
        gr = math.sin((pan + 1.0) * math.pi / 4.0) * amp
        for i in range(n):
            idx = s0 + i
            if idx >= len(buf_l):
                break
            t = i / SAMPLE_RATE
            env = min(1.0, t / 0.005) * math.exp(-t * 4.5)
            val = (0.72 * math.sin(2.0 * math.pi * freq * t) + 0.22 * math.sin(2.0 * math.pi * 2.0 * freq * t) * math.exp(-t * 5.0)) * env
            buf_l[idx] += val * gl
            buf_r[idx] += val * gr


def add_shaker(buf_l: list[float], buf_r: list[float], start_s: float, amp: float = 0.025, accent: bool = False) -> None:
    rng = random.Random(int(start_s * 1000))
    s0 = int(start_s * SAMPLE_RATE)
    n = int((0.045 if accent else 0.030) * SAMPLE_RATE)
    prev = 0.0
    scale = amp * (1.35 if accent else 1.0)
    for i in range(n):
        idx = s0 + i
        if idx >= len(buf_l):
            break
        t = i / SAMPLE_RATE
        white = rng.uniform(-1.0, 1.0)
        hp = white - 0.82 * prev
        prev = white
        val = hp * min(1.0, t / 0.003) * math.exp(-t * 75.0) * scale
        buf_l[idx] += val * 0.9
        buf_r[idx] += val * 1.1


def generate_marimba_playful(out_path: str) -> None:
    bpm = 124.0
    beat_s = 60.0 / bpm
    bar_s = 4.0 * beat_s
    bars = 8
    total = int(bars * bar_s * SAMPLE_RATE)
    bl, br = [0.0] * total, [0.0] * total
    chords = [
        (48, [60, 64, 67]), (43, [59, 62, 67]), (45, [60, 64, 69]), (41, [60, 65, 69]),
        (48, [60, 64, 67]), (41, [60, 65, 69]), (43, [59, 62, 67]), (48, [60, 64, 67]),
    ]
    melodies = [
        [72, 76, 79, 76, 81, 79, 76, 72], [74, 79, 74, 71, 74, 76, 74, 71],
        [72, 76, 81, 79, 76, 72, 76, 79], [77, 81, 84, 81, 77, 76, 74, 72],
        [72, 74, 76, 79, 84, 79, 76, 72], [77, 76, 77, 81, 84, 81, 77, 74],
        [74, 76, 79, 74, 83, 79, 74, 71], [72, 76, 79, 84, 79, 76, 72, 0],
    ]
    for b in range(bars):
        tb = b * bar_s
        root, cnotes = chords[b]
        add_bass(bl, br, tb, root, beat_s * 0.9, 0.22)
        add_bass(bl, br, tb + 2 * beat_s, root + 7, beat_s * 0.9, 0.18)
        for beat in range(4):
            add_ukulele_chord(bl, br, tb + beat * beat_s, cnotes, beat_s * 0.55, 0.075 if beat in (0, 2) else 0.095)
        for step, note in enumerate(melodies[b]):
            if note > 0:
                add_marimba(bl, br, tb + step * beat_s * 0.5, note, beat_s * 0.75, 0.19, -0.22 + 0.44 * ((step % 4) / 3.0))
        for step in range(8):
            add_shaker(bl, br, tb + step * beat_s * 0.5, 0.025, step % 2 == 1)
    for i in range(total):
        bl[i] = math.tanh(bl[i] * 1.15) * 0.85
        br[i] = math.tanh(br[i] * 1.15) * 0.85
    write_wav_stereo(out_path, bl, br)


def generate_lullaby_music_box(out_path: str) -> None:
    """Gentle 8-bar C-major music box + soft bass bed for nursery rhymes and poems."""
    bpm = 88.0
    beat_s = 60.0 / bpm
    bar_s = 4.0 * beat_s
    bars = 8
    total = int(bars * bar_s * SAMPLE_RATE)
    bl, br = [0.0] * total, [0.0] * total
    # Twinkle-inspired gentle arpeggio accompaniment
    prog = [
        (48, [60, 64, 67, 72]), (41, [60, 65, 69, 72]),
        (48, [60, 64, 67, 72]), (43, [59, 62, 67, 71]),
        (48, [60, 64, 67, 72]), (41, [60, 65, 69, 72]),
        (43, [59, 62, 67, 71]), (48, [60, 64, 67, 72]),
    ]
    for b in range(bars):
        tb = b * bar_s
        root, arp = prog[b]
        add_bass(bl, br, tb, root, bar_s * 0.9, 0.18)
        for step in range(8):
            m = arp[step % len(arp)] + (12 if step >= 4 else 0)
            pan = -0.25 + 0.5 * (step / 7.0)
            add_music_box(bl, br, tb + step * beat_s * 0.5, m, beat_s * 1.1, 0.16, pan)
    for i in range(total):
        bl[i] = math.tanh(bl[i] * 1.1) * 0.85
        br[i] = math.tanh(br[i] * 1.1) * 0.85
    write_wav_stereo(out_path, bl, br)


def generate_sfx(lib_dir: str) -> None:
    # Pop
    n = int(0.22 * SAMPLE_RATE)
    buf, ph = [], 0.0
    for i in range(n):
        t = i / SAMPLE_RATE
        ph += 2.0 * math.pi * (280.0 + 640.0 * (1.0 - math.exp(-t * 28.0))) / SAMPLE_RATE
        buf.append(math.sin(ph) * min(1.0, t / 0.004) * math.exp(-t * 22.0) * 0.65)
    write_wav_stereo(os.path.join(lib_dir, "sfx_pop.wav"), buf, buf)

    # Sparkle
    n = int(0.70 * SAMPLE_RATE)
    bl, br = [0.0] * n, [0.0] * n
    for k, m in enumerate([79, 84, 88, 91, 96]):
        add_music_box(bl, br, k * 0.055, m, 0.45, 0.22, -0.4 + 0.8 * k / 4.0)
    write_wav_stereo(os.path.join(lib_dir, "sfx_sparkle.wav"), bl, br)

    # Fanfare
    n = int(1.6 * SAMPLE_RATE)
    bl, br = [0.0] * n, [0.0] * n
    for t0, m, d in [(0.0, 60, 0.22), (0.14, 64, 0.22), (0.28, 67, 0.22), (0.44, 72, 0.85), (0.44, 76, 0.85), (0.44, 79, 0.85)]:
        add_marimba(bl, br, t0, m, d, 0.26, 0.0)
        add_marimba(bl, br, t0, m + 12, d, 0.13, 0.15)
    write_wav_stereo(os.path.join(lib_dir, "sfx_fanfare.wav"), bl, br)

    # Boing (playful spring pop for counting & surprises)
    n = int(0.32 * SAMPLE_RATE)
    buf, ph = [], 0.0
    for i in range(n):
        t = i / SAMPLE_RATE
        freq = 240.0 + 420.0 * (1.0 - math.exp(-t * 18.0)) + 45.0 * math.sin(2.0 * math.pi * 24.0 * t)
        ph += 2.0 * math.pi * freq / SAMPLE_RATE
        env = min(1.0, t / 0.005) * math.exp(-t * 11.0)
        buf.append(math.sin(ph) * env * 0.55)
    write_wav_stereo(os.path.join(lib_dir, "sfx_boing.wav"), buf, buf)

    # Ascending C-major counting chimes 1..10 (C5..E6)
    count_midis = [72, 74, 76, 77, 79, 81, 83, 84, 86, 88]
    for idx, m in enumerate(count_midis, start=1):
        n = int(0.42 * SAMPLE_RATE)
        bl, br = [0.0] * n, [0.0] * n
        add_marimba(bl, br, 0.0, m, 0.36, 0.34, 0.0)
        add_music_box(bl, br, 0.0, m + 12, 0.38, 0.20, 0.0)
        write_wav_stereo(os.path.join(lib_dir, f"sfx_count_{idx}.wav"), bl, br)


def generate_counting_bounce(out_path: str) -> None:
    """Upbeat, joyful 120 BPM glockenspiel + marimba + ukulele + bass bed for counting videos."""
    bpm = 120.0
    beat_s = 60.0 / bpm
    bar_s = 4.0 * beat_s
    bars = 8
    total = int(bars * bar_s * SAMPLE_RATE)
    bl, br = [0.0] * total, [0.0] * total
    chords = [
        (48, [60, 64, 67]), (41, [60, 65, 69]), (43, [59, 62, 67]), (48, [60, 64, 67]),
        (45, [60, 64, 69]), (41, [60, 65, 69]), (43, [59, 62, 67]), (48, [60, 64, 67]),
    ]
    melodies = [
        [72, 74, 76, 79, 76, 74, 72, 0], [77, 79, 81, 77, 79, 77, 76, 0],
        [74, 76, 79, 83, 79, 76, 74, 0], [72, 76, 79, 84, 79, 76, 72, 0],
        [76, 79, 81, 84, 81, 79, 76, 0], [77, 81, 84, 81, 77, 76, 74, 0],
        [74, 79, 83, 79, 74, 76, 74, 71], [72, 76, 79, 84, 88, 84, 79, 72],
    ]
    for b in range(bars):
        tb = b * bar_s
        root, cnotes = chords[b]
        add_bass(bl, br, tb, root, beat_s * 0.85, 0.24)
        add_bass(bl, br, tb + 2 * beat_s, root + 7, beat_s * 0.85, 0.20)
        for beat in range(4):
            add_ukulele_chord(bl, br, tb + beat * beat_s, cnotes, beat_s * 0.48, 0.08 if beat in (0, 2) else 0.11)
        for step, note in enumerate(melodies[b]):
            if note > 0:
                t_step = tb + step * beat_s * 0.5
                pan = -0.25 + 0.5 * ((step % 4) / 3.0)
                add_marimba(bl, br, t_step, note, beat_s * 0.65, 0.18, pan)
                if step % 2 == 0:
                    add_music_box(bl, br, t_step, note + 12, beat_s * 0.55, 0.09, -pan)
        for step in range(8):
            add_shaker(bl, br, tb + step * beat_s * 0.5, 0.028, step % 2 == 1)
    for i in range(total):
        bl[i] = math.tanh(bl[i] * 1.15) * 0.86
        br[i] = math.tanh(br[i] * 1.15) * 0.86
    write_wav_stereo(out_path, bl, br)


def ensure_music_library(lib_dir: str) -> None:
    os.makedirs(lib_dir, exist_ok=True)
    targets = {
        "marimba_playful.wav": lambda p: generate_marimba_playful(p),
        "lullaby_music_box.wav": lambda p: generate_lullaby_music_box(p),
        "counting_bounce.wav": lambda p: generate_counting_bounce(p),
    }
    for fname, fn in targets.items():
        p = os.path.join(lib_dir, fname)
        if not os.path.exists(p):
            fn(p)
            print(f"Generated {p}")
    required_sfx = ["sfx_pop.wav", "sfx_boing.wav"] + [f"sfx_count_{i}.wav" for i in range(1, 11)]
    if any(not os.path.exists(os.path.join(lib_dir, f)) for f in required_sfx):
        generate_sfx(lib_dir)
        print(f"Generated SFX in {lib_dir}")


if __name__ == "__main__":
    repo_root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    ensure_music_library(os.path.join(repo_root, "music_library"))
