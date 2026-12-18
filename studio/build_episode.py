#!/usr/bin/env python3
"""Unified episode builder: voices -> timeline_render.json -> mixed audio -> MP4 + viral Reels + metadata."""

import argparse
import json
import math
import os
import re
import shutil
import struct
import subprocess
import sys
import wave

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO_ROOT, "studio", "audio"))

from music_synth import ensure_music_library
from tts_provider import synthesize_scene_voice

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


def resolve_sprite(path_rel: str | None, ep_dir: str | None = None) -> str | None:
    if not path_rel:
        return None
    if os.path.isabs(path_rel):
        return path_rel
    if ep_dir:
        ep_cand = os.path.join(ep_dir, path_rel)
        if os.path.exists(ep_cand):
            return ep_cand
    return os.path.join(REPO_ROOT, path_rel)


def resolve_music_path(music_spec: str | None, ep_dir: str, music_dir: str) -> str | None:
    if not music_spec:
        return None
    if os.path.isabs(music_spec):
        return music_spec
    for base in (ep_dir, REPO_ROOT, music_dir):
        cand = os.path.join(base, music_spec)
        if os.path.exists(cand):
            return cand
    return os.path.join(music_dir, music_spec)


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
        subprocess.run(["swiftc", "-O", "-module-cache-path", "/tmp/swift_module_cache", src_path, "-o", bin_path], check=True)
    return bin_path


def align_karaoke_timings(lines: list[str], raw_timings: list[dict], v_start_rel: float, v_dur: float) -> list[dict]:
    """Map stanza display words onto real TTS WordBoundary timestamps when available."""
    display_tokens: list[tuple[int, str]] = []
    for l_idx, line in enumerate(lines):
        for w in line.split():
            display_tokens.append((l_idx, w))

    if raw_timings and len(raw_timings) >= len(display_tokens) * 0.75:
        out = []
        n_raw = len(raw_timings)
        n_disp = max(1, len(display_tokens))
        for i, (l_idx, w) in enumerate(display_tokens):
            r_idx = min(n_raw - 1, int(round(i * (n_raw - 1) / max(1, n_disp - 1)))) if n_disp > 1 else 0
            rt = raw_timings[r_idx]
            out.append({
                "word": w,
                "startSec": round(v_start_rel + rt["startSec"], 3),
                "endSec": round(v_start_rel + rt["endSec"], 3),
                "lineIndex": l_idx,
            })
        return out
    return estimate_karaoke_timings(lines, v_start_rel, v_dur)


def fmt_ts(sec: float) -> str:
    total = int(round(sec))
    m, s = divmod(total, 60)
    return f"{m:02d}:{s:02d}"


def partition_scenes_for_shorts(
    bundles: list[dict],
    max_sec: float = 52.0,
    target_sec: float = 44.0,
    min_sec: float = 18.0,
) -> list[list[dict]]:
    """Partition scenes into balanced viral-length Shorts/Reels parts (<= max_sec) along clean scene boundaries."""
    n = len(bundles)
    if n == 0:
        return []
    total = sum(b["dur"] for b in bundles)
    if total <= max_sec:
        return [bundles]

    pref = [0.0] * (n + 1)
    for i, b in enumerate(bundles):
        pref[i + 1] = pref[i] + b["dur"]

    inf = float("inf")
    dp = [inf] * (n + 1)
    prev = [-1] * (n + 1)
    dp[0] = 0.0

    for j in range(1, n + 1):
        for i in range(j):
            if dp[i] == inf:
                continue
            chunk_dur = pref[j] - pref[i]
            # Allow single-scene chunk only if that single scene itself exceeds max_sec
            if chunk_dur > max_sec and j > i + 1:
                continue

            cost = (chunk_dur - target_sec) ** 2
            if chunk_dur < min_sec:
                cost += (min_sec - chunk_dur) ** 2 * 3.0

            last_sc = bundles[j - 1]
            first_sc = bundles[i]
            # Prefer clean thematic endings (songs/chants/quizzes/explicit break markers, or right before a quiz)
            if j < n and (
                last_sc["kind"] in ("rhyme_stanza", "quiz_reveal")
                or last_sc.get("shortBreakAfter")
                or bundles[j]["kind"] == "quiz_reveal"
            ):
                cost -= 140.0
            # Avoid starting a Reel cold on a transitional chant that celebrates the prior segment
            if i > 0 and first_sc["kind"] == "rhyme_stanza" and j > i + 1:
                cost += 65.0

            cand = dp[i] + cost
            if cand < dp[j]:
                dp[j] = cand
                prev[j] = i

    if prev[n] == -1:
        # Fallback greedy pack
        parts, cur, cur_d = [], [], 0.0
        for b in bundles:
            if cur and cur_d + b["dur"] > max_sec:
                parts.append(cur)
                cur, cur_d = [], 0.0
            cur.append(b)
            cur_d += b["dur"]
        if cur:
            parts.append(cur)
        return parts

    ranges = []
    cur = n
    while cur > 0:
        p = prev[cur]
        ranges.append((p, cur))
        cur = p
    ranges.reverse()
    return [bundles[a:b] for a, b in ranges]


def render_bundle_slice(
    ep: dict,
    bundles: list[dict],
    width: int,
    height: int,
    fps: int,
    mus_l: list[float],
    mus_r: list[float],
    part_build_dir: str,
    mp4_out: str,
    thumb_out: str,
    meta_out: str,
    title_override: str | None = None,
    extra_footer: str = "",
    dry_run: bool = False,
) -> float:
    """Assemble timeline_render.json, mix audio with clean fades, render MP4, thumbnail, and metadata."""
    os.makedirs(part_build_dir, exist_ok=True)
    os.makedirs(os.path.dirname(mp4_out), exist_ok=True)

    render_scenes = []
    audio_events = []
    voice_windows = []
    chapters = []

    t = 0.0
    for b in bundles:
        rsc = dict(b["rsc"])
        rsc["startSec"] = round(t, 4)
        render_scenes.append(rsc)
        chapters.append(f"{fmt_ts(t)} {b['chapter']}")

        for snd, rel_s, gain in b["audio_events"]:
            audio_events.append((snd, t + rel_s, gain))
        for vs, ve in b["voice_windows"]:
            voice_windows.append((t + vs, t + ve))
        t += b["dur"]

    manifest = {
        "fps": fps,
        "width": width,
        "height": height,
        "headerLabel": ep.get("headerLabel"),
        "fontName": ep.get("fontName"),
        "totalDurationSec": round(t, 4),
        "scenes": render_scenes,
    }
    manifest_path = os.path.join(part_build_dir, "timeline_render.json")
    with open(manifest_path, "w") as f:
        json.dump(manifest, f, indent=2)

    # Mix master audio with smooth ducking + clean fade-in/fade-out
    total_samples = int(math.ceil(t * SAMPLE_RATE))
    ml, mr = [0.0] * total_samples, [0.0] * total_samples
    music_base = float(ep.get("musicVolume", 0.40))
    music_duck = float(ep.get("musicDuckVolume", 0.16))
    mus_len = len(mus_l)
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

    fade_in = int(0.28 * SAMPLE_RATE)
    fade_out = int(0.95 * SAMPLE_RATE)
    if mus_len > 0:
        for i in range(total_samples):
            fi = min(1.0, i / max(1, fade_in)) if i < fade_in else 1.0
            fo = max(0.0, (total_samples - i) / max(1, fade_out)) if i > total_samples - fade_out else 1.0
            g = duck_env[i] * fi * fo
            ml[i] += mus_l[i % mus_len] * g
            mr[i] += mus_r[i % mus_len] * g

    for (sl, sr), s_start, gain in audio_events:
        mix_into(ml, mr, sl, sr, s_start, gain)

    for i in range(total_samples):
        ml[i] = math.tanh(ml[i] * 1.05) * 0.94
        mr[i] = math.tanh(mr[i] * 1.05) * 0.94

    master_wav = os.path.join(part_build_dir, "master_audio.wav")
    write_wav_stereo(master_wav, ml, mr)
    print(f"Prepared manifest ({t:.2f}s, {int(round(t * fps))} frames @ {width}x{height}) -> {part_build_dir}")

    title = title_override or ep.get("title", ep.get("slug", "Episode"))
    with open(meta_out, "w") as f:
        f.write(f"Title: {title}\n\n")
        f.write(f"Description:\n{ep.get('description', '')}\n\n")
        f.write("Chapters:\n" + "\n".join(chapters) + "\n")
        if extra_footer:
            f.write("\n" + extra_footer.strip() + "\n")

    if dry_run:
        return t

    renderer = ensure_binaries()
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

    thumb_ts = f"{min(2.0, max(0.5, t * 0.25)):.2f}"
    subprocess.run(
        ["ffmpeg", "-y", "-ss", thumb_ts, "-i", mp4_out, "-frames:v", "1", "-update", "1", thumb_out],
        check=True,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    print(f"Rendered -> {mp4_out}")
    return t


def export_files(files: list[str], dest_dir: str) -> None:
    try:
        os.makedirs(dest_dir, exist_ok=True)
        for src in files:
            if os.path.exists(src):
                shutil.copy2(src, os.path.join(dest_dir, os.path.basename(src)))
        print(f"Exported to Downloads -> {dest_dir}")
    except OSError as e:
        print(f"Note: could not export to {dest_dir} ({e}); files remain in episode output/")


def build_episode(
    episode_dir: str,
    aspect: str,
    tts_provider: str,
    dry_run: bool = False,
    export_dir: str | None = None,
    max_short_sec: float = 52.0,
) -> None:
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
    music_spec = ep["music"] if "music" in ep else "marimba_playful.wav"
    music_file = resolve_music_path(music_spec, ep_dir, music_dir)
    mus_l, mus_r = read_wav_stereo(music_file) if music_file else ([], [])
    sfx_pop = read_wav_stereo(os.path.join(music_dir, "sfx_pop.wav"))
    sfx_sparkle = read_wav_stereo(os.path.join(music_dir, "sfx_sparkle.wav"))
    sfx_fanfare = read_wav_stereo(os.path.join(music_dir, "sfx_fanfare.wav"))
    sfx_boing = read_wav_stereo(os.path.join(music_dir, "sfx_boing.wav"))
    sfx_counts = [read_wav_stereo(os.path.join(music_dir, f"sfx_count_{i}.wav")) for i in range(1, 11)]

    bundles: list[dict] = []
    for idx, sc in enumerate(ep["scenes"]):
        kind = sc["kind"]
        clip_id = sc.get("id", f"{idx:02d}_{kind}")
        narration = sc.get("narration", "")
        narration_segs = sc.get("narrationSegments")

        vdur = 0.0
        vwav = None
        raw_timings: list[dict] = []
        if narration or narration_segs or os.path.exists(os.path.join(voices_dir, f"{clip_id}.wav")):
            vwav, raw_timings = synthesize_scene_voice(
                clip_id, narration, voices_dir, wav_dir, tts_provider, voice_cfg, narration_segs
            )
            vdur = get_duration(vwav)

        pad_after = float(sc.get("padAfterSec", 1.2 if kind in ("flashcard", "counting_card", "grid_card") else 0.9))
        lead_in = float(sc.get("leadInSec", 0.30 if kind in ("intro", "outro", "rhyme_stanza") else 0.24))
        min_dur = float(sc.get("minDurationSec", 3.5))
        dur = max(min_dur, lead_in + vdur + pad_after)

        count_target = sc.get("countTarget") or (len(sc["sprites"]) if sc.get("sprites") else None)
        count_times = sc.get("countTimesSec")
        celebrate_t = sc.get("celebrateTimeSec")
        if kind in ("counting_card", "grid_card") and count_target:
            if not count_times:
                by_idx: dict[int, float] = {}
                for wt in raw_timings:
                    ci = wt.get("countIndex")
                    if ci is not None and ci not in by_idx:
                        by_idx[ci] = round(lead_in + float(wt["startSec"]), 3)
                if len(by_idx) >= count_target:
                    count_times = [by_idx[i] for i in range(count_target)]
                else:
                    span = max(1.2, vdur - 1.1)
                    step = span / max(1, count_target)
                    count_times = [round(lead_in + 0.8 + i * step, 3) for i in range(count_target)]
            if celebrate_t is None and count_times:
                celebrate_t = round(count_times[-1] + 0.30, 3)

        rsc = {
            "kind": kind,
            "startSec": 0.0,
            "durationSec": round(dur, 4),
            "skyTheme": sc.get("skyTheme", ep.get("defaultSkyTheme", "pastel")),
            "bgTop": sc.get("bgTop"),
            "bgBottom": sc.get("bgBottom"),
            "accent": sc.get("accent"),
            "titleLines": sc.get("titleLines"),
            "subtitle": sc.get("subtitle"),
            "ctaText": sc.get("ctaText"),
            "paradeSprites": [resolve_sprite(p, ep_dir) for p in sc.get("paradeSprites", [])],
            "cornerLeftSprite": resolve_sprite(sc.get("cornerLeftSprite"), ep_dir),
            "cornerRightSprite": resolve_sprite(sc.get("cornerRightSprite"), ep_dir),
            "badgePrimary": sc.get("badgePrimary"),
            "badgeSecondary": sc.get("badgeSecondary"),
            "word": sc.get("word"),
            "tagline": sc.get("tagline"),
            "repeatPrompt": sc.get("repeatPrompt"),
            "sprite": resolve_sprite(sc.get("sprite"), ep_dir),
            "presenterSprite": resolve_sprite(sc.get("presenterSprite"), ep_dir),
            "sprites": [resolve_sprite(p, ep_dir) for p in sc.get("sprites", [])] if sc.get("sprites") else None,
            "hideItemNumbers": sc.get("hideItemNumbers"),
            "ribbonItems": sc.get("ribbonItems"),
            "ribbonActiveIndex": sc.get("ribbonActiveIndex"),
            "popTimeSec": sc.get("popTimeSec", 0.12),
            "spriteTimeSec": sc.get("spriteTimeSec", 0.85),
            "wordTimeSec": sc.get("wordTimeSec", 1.15),
            "countTarget": count_target,
            "countTimesSec": count_times,
            "celebrateTimeSec": celebrate_t,
            "stanzaLines": sc.get("stanzaLines"),
            "wordTimings": sc.get("wordTimings")
            or (align_karaoke_timings(sc.get("stanzaLines", []), raw_timings, lead_in, vdur) if kind == "rhyme_stanza" else None),
            "actors": [
                {**a, "sprite": resolve_sprite(a["sprite"], ep_dir)} for a in sc.get("actors", [])
            ] if sc.get("actors") else None,
            "question": sc.get("question"),
            "questionSprites": [resolve_sprite(p, ep_dir) for p in sc.get("questionSprites", [])] if sc.get("questionSprites") else None,
            "choices": [
                {**c, "sprite": resolve_sprite(c.get("sprite") or "", ep_dir) or ""} for c in sc.get("choices", [])
            ] if sc.get("choices") else None,
            "revealTimeSec": sc.get("revealTimeSec", dur * 0.6),
        }

        rel_events = []
        if kind in ("intro", "outro"):
            rel_events.append((sfx_fanfare, 0.05, 0.55))
        elif kind == "flashcard":
            rel_events.append((sfx_pop, rsc["popTimeSec"], 0.55))
            rel_events.append((sfx_sparkle, rsc["spriteTimeSec"], 0.45))
        elif kind in ("counting_card", "grid_card"):
            rel_events.append((sfx_pop, rsc["popTimeSec"], 0.50))
            for ci, ct in enumerate(count_times or []):
                chime = sfx_counts[min(ci, len(sfx_counts) - 1)]
                rel_events.append((chime, ct, 0.44))
            if celebrate_t is not None:
                rel_events.append((sfx_sparkle, celebrate_t, 0.48))
        elif kind == "quiz_reveal":
            rel_events.append((sfx_boing, 0.1, 0.48))
            if sc.get("questionSprites"):
                for qi in range(len(sc["questionSprites"])):
                    rel_events.append((sfx_counts[min(qi, len(sfx_counts) - 1)], 0.25 + qi * 0.14, 0.30))
            rel_events.append((sfx_sparkle, rsc["revealTimeSec"], 0.58))

        rel_voices = []
        if vwav:
            rel_events.append((read_wav_stereo(vwav), lead_in, 1.35))
            rel_voices.append((lead_in, lead_in + vdur))

        bundles.append({
            "id": clip_id,
            "kind": kind,
            "chapter": sc.get("chapter", kind.title()),
            "shortBreakAfter": bool(sc.get("shortBreakAfter", False)),
            "dur": dur,
            "rsc": rsc,
            "audio_events": rel_events,
            "voice_windows": rel_voices,
        })

    slug = ep.get("slug", os.path.basename(ep_dir))
    default_export = os.environ.get(
        "VIDEO_STUDIO_EXPORT_DIR",
        os.environ.get("KIDS_VIDEO_EXPORT_DIR", os.path.expanduser("~/Downloads/VideoStudio")),
    )
    target_root = os.path.expanduser(export_dir) if export_dir is not None else default_export

    total_dur = sum(b["dur"] for b in bundles)
    should_split = (aspect == "9:16" and max_short_sec > 0 and total_dur > max_short_sec)

    if not should_split:
        suffix = "shorts_9x16" if aspect == "9:16" else "youtube_16x9"
        mp4_out = os.path.join(out_dir, f"{slug}_{suffix}.mp4")
        thumb_out = os.path.join(out_dir, f"{slug}_{suffix}_thumb.png")
        meta_out = os.path.join(out_dir, f"{slug}_{suffix}_metadata.txt")
        render_bundle_slice(
            ep, bundles, width, height, fps, mus_l, mus_r,
            build_dir, mp4_out, thumb_out, meta_out, dry_run=dry_run
        )
        if not dry_run and target_root:
            sub = "Reels" if aspect == "9:16" else ""
            dest = os.path.join(target_root, slug, sub) if sub else os.path.join(target_root, slug)
            export_files([mp4_out, thumb_out, meta_out], dest)
        return

    # Divide long 9:16 episodes into viral-length Reels/Shorts parts
    parts = partition_scenes_for_shorts(bundles, max_sec=max_short_sec, target_sec=min(44.0, max_short_sec * 0.85))
    shorts_out_dir = os.path.join(out_dir, "shorts")
    os.makedirs(shorts_out_dir, exist_ok=True)
    total_parts = len(parts)
    exported_files: list[str] = []

    print(f"Dividing {total_dur:.1f}s 9:16 episode into {total_parts} viral-length Reels (<= {max_short_sec:.0f}s each):")
    for p_idx, part in enumerate(parts, start=1):
        part_dur = sum(b["dur"] for b in part)
        ch_start = part[0]["chapter"]
        ch_end = part[-1]["chapter"]
        print(f"  Part {p_idx}/{total_parts}: {part_dur:.1f}s ({len(part)} scenes: {ch_start} -> {ch_end})")

        part_build = os.path.join(build_dir, f"part_{p_idx}_of_{total_parts}")
        mp4_out = os.path.join(shorts_out_dir, f"{slug}_reel_part{p_idx}_of_{total_parts}.mp4")
        thumb_out = os.path.join(shorts_out_dir, f"{slug}_reel_part{p_idx}_of_{total_parts}_thumb.png")
        meta_out = os.path.join(shorts_out_dir, f"{slug}_reel_part{p_idx}_of_{total_parts}_metadata.txt")

        base_title = ep.get("title", slug).split("|")[0].strip()
        part_title = f"{base_title} (Part {p_idx}/{total_parts}) #Shorts"
        tag_list = ep.get("hashtags") or ["#Shorts", "#Reels"]
        hashtags = "Hashtags:\n" + " ".join(tag_list)
        render_bundle_slice(
            ep, part, width, height, fps, mus_l, mus_r,
            part_build, mp4_out, thumb_out, meta_out,
            title_override=part_title, extra_footer=hashtags, dry_run=dry_run
        )
        exported_files.extend([mp4_out, thumb_out, meta_out])

    if not dry_run and target_root:
        export_files(exported_files, os.path.join(target_root, slug, "Reels"))


def main() -> None:
    ap = argparse.ArgumentParser(description="Build & render an episode for YouTube (16:9) or viral Shorts/Reels (9:16).")
    ap.add_argument("episode_dir", help="Path to episode folder containing episode.json")
    ap.add_argument("--aspect", choices=["16:9", "9:16"], default="16:9")
    ap.add_argument("--tts", choices=["prerecorded", "elevenlabs", "openai", "edge", "say"], default="prerecorded")
    ap.add_argument("--dry-run", action="store_true", help="Build timeline & audio mix without rendering MP4")
    ap.add_argument(
        "--export-dir",
        default=None,
        help="Destination folder for easy upload access (default: ~/Downloads/VideoStudio; pass '' to disable)",
    )
    ap.add_argument(
        "--max-short-sec",
        type=float,
        default=52.0,
        help="Max duration (sec) per 9:16 Reel/Short before auto-splitting along scene boundaries (default: 52; 0 disables splitting)",
    )
    args = ap.parse_args()
    build_episode(args.episode_dir, args.aspect, args.tts, args.dry_run, args.export_dir, args.max_short_sec)


if __name__ == "__main__":
    main()
