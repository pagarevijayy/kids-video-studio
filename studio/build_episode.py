#!/usr/bin/env python3
"""Unified episode builder: voices -> timeline_render.json -> mixed audio -> MP4 + metadata."""

import argparse
import json
import math
import os
import re
import struct
import subprocess
import sys
import wave

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO_ROOT, "studio", "audio"))

from music_synth import ensure_music_library
from tts_provider import synthesize_line

SAMPLE_RATE = 44100


def get_duration(path: str) -> float:
    out = subprocess.check_output(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "default=noprint_wrappers=1:nokey=1", path],
        text=True,
    ).strip()
    return float(out)


def read_wav_stereo(path: str) -> tuple[list[float], list[float]]:
    with wave.open(path, "rb") as wf:
        raw = wf.readframes(wf.getnframes())
    n = len(raw) // 4
    samples = struct.unpack(f"<{n * 2}h", raw)
    return [samples[2 * i] / 32768.0 for i in range(n)], [samples[2 * i + 1] / 32768.0 for i in range(n)]


def write_wav_stereo(path: str, left: list[float], right: list[float]) -> None:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with wave.open(path, "wb") as wf:
        wf.setnchannels(2)
        wf.setsampwidth(2)
        wf.setframerate(SAMPLE_RATE)
        buf = bytearray()
        for lv, rv in zip(left, right):
            buf.extend(struct.pack("<hh", max(-32767, min(32767, int(lv * 32767.0))), max(-32767, min(32767, int(rv * 32767.0)))))
        wf.writeframes(bytes(buf))


def mix_into(dst_l: list[float], dst_r: list[float], src_l: list[float], src_r: list[float], start_s: float, gain: float) -> None:
    s0 = int(start_s * SAMPLE_RATE)
    for i in range(len(src_l)):
        idx = s0 + i
        if 0 <= idx < len(dst_l):
            dst_l[idx] += src_l[i] * gain
            dst_r[idx] += src_r[i] * gain


def resolve_sprite(path_rel: str | None) -> str | None:
    if not path_rel:
        return None
    if os.path.isabs(path_rel):
        return path_rel
    return os.path.join(REPO_ROOT, path_rel)


def estimate_karaoke_timings(lines: list[str], v_start_rel: float, v_dur: float) -> list[dict]:
    """Generate syllable-weighted karaoke word timings aligned to the voice window."""
    tokens = []
    for l_idx, line in enumerate(lines):
        for w in line.split():
            weight = max(1.0, len(re.sub(r"[^a-zA-Z]", "", w)) * 0.45)
            if any(p in w for p in (",", ";")):
                weight += 0.8
            if any(p in w for p in (".", "!", "?")):
                weight += 1.2
            tokens.append((l_idx, w, weight))
    total_w = sum(x[2] for x in tokens) or 1.0
    cur = v_start_rel
    out = []
    for l_idx, w, wt in tokens:
        dur = (wt / total_w) * v_dur
        out.append({"word": w, "startSec": round(cur, 3), "endSec": round(cur + dur, 3), "lineIndex": l_idx})
        cur += dur
    return out


def ensure_binaries() -> str:
    bin_path = os.path.join(REPO_ROOT, "studio", "renderer", "render_episode")
    src_path = os.path.join(REPO_ROOT, "studio", "renderer", "render_episode.swift")
    if not os.path.exists(bin_path) or os.path.getmtime(src_path) > os.path.getmtime(bin_path):
        print("Compiling render_episode.swift...")
        subprocess.run(["swiftc", "-O", src_path, "-o", bin_path], check=True)
    return bin_path


def fmt_ts(sec: float) -> str:
    total = int(round(sec))
    m, s = divmod(total, 60)
    return f"{m:02d}:{s:02d}"


def build_episode(episode_dir: str, aspect: str, tts_provider: str, dry_run: bool = False) -> None:
    ep_dir = os.path.abspath(episode_dir)
    with open(os.path.join(ep_dir, "episode.json")) as f:
        ep = json.load(f)

    music_dir = os.path.join(REPO_ROOT, "music_library")
    ensure_music_library(music_dir)

    width, height = (1080, 1920) if aspect == "9:16" else (1920, 1080)
    fps = int(ep.get("fps", 30))
    voices_dir = os.path.join(ep_dir, "voices")
    build_dir = os.path.join(ep_dir, "build", aspect.replace(":", "x"))
    wav_dir = os.path.join(ep_dir, "build", "voices_wav")
    out_dir = os.path.join(ep_dir, "output")
    os.makedirs(build_dir, exist_ok=True)
    os.makedirs(out_dir, exist_ok=True)

    voice_cfg = ep.get("voice_config", {})
    music_file = os.path.join(music_dir, ep.get("music", "marimba_playful.wav"))
    mus_l, mus_r = read_wav_stereo(music_file)
    mus_len = len(mus_l)
    sfx_pop = read_wav_stereo(os.path.join(music_dir, "sfx_pop.wav"))
    sfx_sparkle = read_wav_stereo(os.path.join(music_dir, "sfx_sparkle.wav"))
    sfx_fanfare = read_wav_stereo(os.path.join(music_dir, "sfx_fanfare.wav"))

    render_scenes = []
    audio_events = []
    voice_windows = []
    chapters = []

    t = 0.0
    for idx, sc in enumerate(ep["scenes"]):
        kind = sc["kind"]
        clip_id = sc.get("id", f"{idx:02d}_{kind}")
        narration = sc.get("narration", "")

        vdur = 0.0
        vwav = None
        if narration or os.path.exists(os.path.join(voices_dir, f"{clip_id}.wav")):
            vwav = synthesize_line(clip_id, narration, voices_dir, wav_dir, tts_provider, voice_cfg)
            vdur = get_duration(vwav)

        pad_after = float(sc.get("padAfterSec", 1.2 if kind == "flashcard" else 0.9))
        lead_in = float(sc.get("leadInSec", 0.30 if kind in ("intro", "outro", "rhyme_stanza") else 0.24))
        min_dur = float(sc.get("minDurationSec", 3.5))
        dur = max(min_dur, lead_in + vdur + pad_after)

        chapters.append(f"{fmt_ts(t)} {sc.get('chapter', kind.title())}")

        rsc = {
            "kind": kind,
            "startSec": round(t, 4),
            "durationSec": round(dur, 4),
            "skyTheme": sc.get("skyTheme", ep.get("defaultSkyTheme", "pastel")),
            "bgTop": sc.get("bgTop"),
            "bgBottom": sc.get("bgBottom"),
            "accent": sc.get("accent"),
            "titleLines": sc.get("titleLines"),
            "subtitle": sc.get("subtitle"),
            "ctaText": sc.get("ctaText"),
            "paradeSprites": [resolve_sprite(p) for p in sc.get("paradeSprites", [])],
            "cornerLeftSprite": resolve_sprite(sc.get("cornerLeftSprite")),
            "cornerRightSprite": resolve_sprite(sc.get("cornerRightSprite")),
            "badgePrimary": sc.get("badgePrimary"),
            "badgeSecondary": sc.get("badgeSecondary"),
            "word": sc.get("word"),
            "tagline": sc.get("tagline"),
            "repeatPrompt": sc.get("repeatPrompt"),
            "sprite": resolve_sprite(sc.get("sprite")),
            "ribbonItems": sc.get("ribbonItems"),
            "ribbonActiveIndex": sc.get("ribbonActiveIndex"),
            "popTimeSec": sc.get("popTimeSec", 0.12),
            "spriteTimeSec": sc.get("spriteTimeSec", 0.85),
            "wordTimeSec": sc.get("wordTimeSec", 1.15),
            "stanzaLines": sc.get("stanzaLines"),
            "wordTimings": sc.get("wordTimings")
            or (estimate_karaoke_timings(sc.get("stanzaLines", []), lead_in, vdur) if kind == "rhyme_stanza" else None),
            "actors": [
                {**a, "sprite": resolve_sprite(a["sprite"])} for a in sc.get("actors", [])
            ] if sc.get("actors") else None,
            "question": sc.get("question"),
            "choices": [
                {**c, "sprite": resolve_sprite(c["sprite"])} for c in sc.get("choices", [])
            ] if sc.get("choices") else None,
            "revealTimeSec": sc.get("revealTimeSec", dur * 0.6),
        }
        render_scenes.append(rsc)

        # SFX placement
        if kind in ("intro", "outro"):
            audio_events.append((sfx_fanfare, t + 0.05, 0.55))
        elif kind == "flashcard":
            audio_events.append((sfx_pop, t + rsc["popTimeSec"], 0.55))
            audio_events.append((sfx_sparkle, t + rsc["spriteTimeSec"], 0.45))
        elif kind == "quiz_reveal":
            audio_events.append((sfx_pop, t + 0.1, 0.5))
            audio_events.append((sfx_sparkle, t + rsc["revealTimeSec"], 0.55))

        if vwav:
            v_start = t + lead_in
            audio_events.append((read_wav_stereo(vwav), v_start, 1.05))
            voice_windows.append((v_start, v_start + vdur))

        t += dur

    manifest = {
        "fps": fps,
        "width": width,
        "height": height,
        "headerLabel": ep.get("headerLabel"),
        "totalDurationSec": round(t, 4),
        "scenes": render_scenes,
    }
    manifest_path = os.path.join(build_dir, "timeline_render.json")
    with open(manifest_path, "w") as f:
        json.dump(manifest, f, indent=2)

    # Mix master audio with smooth ducking
    total_samples = int(math.ceil(t * SAMPLE_RATE))
    ml, mr = [0.0] * total_samples, [0.0] * total_samples
    music_base = float(ep.get("musicVolume", 0.40))
    music_duck = float(ep.get("musicDuckVolume", 0.16))
    duck_env = [music_base] * total_samples
    pad = int(0.18 * SAMPLE_RATE)

    for vs, ve in voice_windows:
        i0 = max(0, int(vs * SAMPLE_RATE) - pad)
        i1 = min(total_samples, int(ve * SAMPLE_RATE) + pad)
        for idx in range(i0, i1):
            if idx < i0 + pad:
                u = (idx - i0) / max(1, pad)
                g = music_base + (music_duck - music_base) * 0.5 * (1.0 - math.cos(math.pi * u))
            elif idx > i1 - pad:
                u = (i1 - idx) / max(1, pad)
                g = music_base + (music_duck - music_base) * 0.5 * (1.0 - math.cos(math.pi * u))
            else:
                g = music_duck
            if g < duck_env[idx]:
                duck_env[idx] = g

    fade_out = int(1.5 * SAMPLE_RATE)
    for i in range(total_samples):
        fade = max(0.0, (total_samples - i) / fade_out) if i > total_samples - fade_out else 1.0
        g = duck_env[i] * fade
        ml[i] += mus_l[i % mus_len] * g
        mr[i] += mus_r[i % mus_len] * g

    for (sl, sr), s_start, gain in audio_events:
        mix_into(ml, mr, sl, sr, s_start, gain)

    for i in range(total_samples):
        ml[i] = math.tanh(ml[i] * 1.05) * 0.94
        mr[i] = math.tanh(mr[i] * 1.05) * 0.94

    master_wav = os.path.join(build_dir, "master_audio.wav")
    write_wav_stereo(master_wav, ml, mr)
    print(f"Prepared manifest ({t:.2f}s, {int(round(t * fps))} frames @ {width}x{height}) and audio -> {build_dir}")

    # Metadata
    slug = ep.get("slug", os.path.basename(ep_dir))
    suffix = "shorts_9x16" if aspect == "9:16" else "youtube_16x9"
    meta_path = os.path.join(out_dir, f"{slug}_{suffix}_metadata.txt")
    with open(meta_path, "w") as f:
        f.write(f"Title: {ep.get('title', slug)}\n\n")
        f.write(f"Description:\n{ep.get('description', '')}\n\n")
        f.write("Chapters:\n" + "\n".join(chapters) + "\n")

    if dry_run:
        return

    renderer = ensure_binaries()
    mp4_out = os.path.join(out_dir, f"{slug}_{suffix}.mp4")
    p_render = subprocess.Popen([renderer, manifest_path], stdout=subprocess.PIPE)
    subprocess.run(
        [
            "ffmpeg", "-y",
            "-f", "rawvideo", "-pix_fmt", "bgra", "-s", f"{width}x{height}", "-r", str(fps), "-i", "pipe:0",
            "-i", master_wav,
            "-c:v", "libx264", "-preset", "medium", "-crf", "18", "-pix_fmt", "yuv420p",
            "-c:a", "aac", "-b:a", "192k", "-shortest", "-movflags", "+faststart",
            mp4_out,
        ],
        stdin=p_render.stdout,
        check=True,
    )
    p_render.wait()
    if p_render.returncode != 0:
        raise RuntimeError(f"Renderer failed with exit code {p_render.returncode}")

    # Extract cover thumbnail from intro
    thumb_out = os.path.join(out_dir, f"{slug}_{suffix}_thumb.png")
    subprocess.run(
        ["ffmpeg", "-y", "-ss", "2.0", "-i", mp4_out, "-frames:v", "1", "-update", "1", thumb_out],
        check=True,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    print(f"Rendered -> {mp4_out}")


def main() -> None:
    ap = argparse.ArgumentParser(description="Build & render an episode for YouTube (16:9 or 9:16 Shorts).")
    ap.add_argument("episode_dir", help="Path to episode folder containing episode.json")
    ap.add_argument("--aspect", choices=["16:9", "9:16"], default="16:9")
    ap.add_argument("--tts", choices=["prerecorded", "elevenlabs", "openai", "edge", "say"], default="prerecorded")
    ap.add_argument("--dry-run", action="store_true", help="Build timeline & audio mix without rendering MP4")
    args = ap.parse_args()
    build_episode(args.episode_dir, args.aspect, args.tts, args.dry_run)


if __name__ == "__main__":
    main()
