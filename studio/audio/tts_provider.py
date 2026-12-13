#!/usr/bin/env python3
"""Pluggable expressive TTS generator with phrase-level pitch/rate modulation and word timings.

Supports Edge-TTS (free neural voices + prosody modulation + WordBoundary timings),
OpenAI gpt-4o-mini-tts, ElevenLabs, macOS say (+ Rubberband pitch shaping), and prerecorded clips.
"""

import asyncio
import hashlib
import json
import os
import re
import subprocess
import urllib.request

SAMPLE_RATE = 44100

# Universal expressive prosody presets (relative Hz / % offsets from voice_config base)
STYLE_PRESETS = {
    "warm": {"pitch_hz": 4, "rate_pct": -2, "volume_pct": 0, "pause_ms": 140, "role": "host"},
    "neutral": {"pitch_hz": 0, "rate_pct": 0, "volume_pct": 0, "pause_ms": 130, "role": "host"},
    "excited": {"pitch_hz": 16, "rate_pct": 6, "volume_pct": 8, "pause_ms": 170, "role": "host"},
    "cheer": {"pitch_hz": 22, "rate_pct": 8, "volume_pct": 10, "pause_ms": 200, "role": "host"},
    "clear": {"pitch_hz": 6, "rate_pct": -10, "volume_pct": 2, "pause_ms": 200, "role": "host"},
    "question": {"pitch_hz": 12, "rate_pct": 1, "volume_pct": 4, "pause_ms": 240, "role": "host"},
    "playful": {"pitch_hz": 14, "rate_pct": 5, "volume_pct": 5, "pause_ms": 150, "role": "host"},
    "gentle": {"pitch_hz": 2, "rate_pct": -8, "volume_pct": -2, "pause_ms": 180, "role": "host"},
    "serious": {"pitch_hz": -4, "rate_pct": -4, "volume_pct": 2, "pause_ms": 180, "role": "host"},
    "dramatic": {"pitch_hz": -6, "rate_pct": -8, "volume_pct": 6, "pause_ms": 240, "role": "host"},
    "fast": {"pitch_hz": 4, "rate_pct": 12, "volume_pct": 4, "pause_ms": 100, "role": "host"},
    "cohost": {"pitch_hz": 10, "rate_pct": 3, "volume_pct": 4, "pause_ms": 160, "role": "cohost"},
    "sing": {"pitch_hz": 14, "rate_pct": -4, "volume_pct": 6, "pause_ms": 160, "role": "host"},
}

TAG_RE = re.compile(r"\[([a-z_]+)\](.*?)\[/\1\]", re.DOTALL)


def strip_tags(text: str) -> str:
    return re.sub(r"\[/?[a-z_]+\]", "", text).strip()


def parse_narration_segments(text: str, segments: list[dict] | None = None) -> list[dict]:
    """Parse explicit segments or inline [style]...[/style] tags into structured beats."""
    if segments:
        return [dict(s) for s in segments]
    if not text or not text.strip():
        return []

    out: list[dict] = []
    pos = 0
    for m in TAG_RE.finditer(text):
        before = text[pos:m.start()].strip()
        if before:
            out.append({"text": before, "style": "warm"})
        style = m.group(1)
        body = m.group(2).strip()
        if body:
            if style == "count_up":
                # Split "One, two, three!" into ascending-pitch counting beats
                items = [x.strip() for x in re.split(r"[,;]+|\s+(?=\d)", body) if x.strip()]
                total = max(1, len(items))
                for idx, item in enumerate(items):
                    # Musical ascending pitch staircase from -2Hz up to +24Hz
                    frac = idx / max(1, total - 1) if total > 1 else 1.0
                    pitch = int(round(-2 + 26 * frac))
                    is_last = idx == total - 1
                    out.append({
                        "text": item if item.endswith(("!", "?", ".")) else f"{item}{'!' if is_last else ','}",
                        "style": "cheer" if is_last else "playful",
                        "pitch_hz": pitch,
                        "rate_pct": 4 if is_last else -4,
                        "pause_ms": 220 if is_last else 135,
                        "count_index": idx,
                    })
            else:
                out.append({"text": body, "style": style})
        pos = m.end()

    tail = text[pos:].strip()
    if tail:
        out.append({"text": tail, "style": "warm"})

    if not out:
        out.append({"text": text.strip(), "style": "warm"})
    return out


def normalize_to_wav(src: str, dst: str, apply_eq: bool = True, trim_silence: bool = False) -> None:
    os.makedirs(os.path.dirname(dst), exist_ok=True)
    filters = []
    if trim_silence:
        # Trim leading dead air & long trailing silence while preserving natural breath
        filters.append("silenceremove=start_periods=1:start_duration=0:start_threshold=-45dB")
        filters.append("areverse,silenceremove=start_periods=1:start_duration=0:start_threshold=-45dB,areverse")
    if apply_eq:
        filters.append(
            "highpass=f=85,equalizer=f=240:t=q:w=1.1:g=1.5,equalizer=f=3400:t=q:w=1.2:g=3.0,"
            "acompressor=threshold=-18dB:ratio=3.2:attack=5:release=60:makeup=2.2,alimiter=limit=0.92"
        )
    else:
        filters.append("alimiter=limit=0.95")

    subprocess.run(
        ["ffmpeg", "-y", "-i", src, "-af", ",".join(filters), "-ar", str(SAMPLE_RATE), "-ac", "2", "-c:a", "pcm_s16le", dst],
        check=True,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )


def get_wav_duration(path: str) -> float:
    out = subprocess.check_output(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "default=noprint_wrappers=1:nokey=1", path],
        text=True,
    ).strip()
    return float(out)


def _fmt_signed(val: int, unit: str) -> str:
    return f"+{val}{unit}" if val >= 0 else f"{val}{unit}"


async def _edge_synth_async(text: str, out_mp3: str, voice: str, pitch_hz: int, rate_pct: int, volume_pct: int) -> list[dict]:
    import edge_tts

    comm = edge_tts.Communicate(
        text,
        voice=voice,
        pitch=_fmt_signed(pitch_hz, "Hz"),
        rate=_fmt_signed(rate_pct, "%"),
        volume=_fmt_signed(volume_pct, "%"),
        boundary="WordBoundary",
    )
    timings: list[dict] = []
    audio_chunks = bytearray()
    async for chunk in comm.stream():
        ctype = chunk.get("type")
        if ctype == "audio":
            audio_chunks.extend(chunk["data"])
        elif ctype == "WordBoundary":
            timings.append({
                "word": chunk["text"],
                "startSec": round(chunk["offset"] / 1e7, 4),
                "durationSec": round(chunk["duration"] / 1e7, 4),
            })
    with open(out_mp3, "wb") as f:
        f.write(audio_chunks)
    return timings


def _lead_silence_sec(wav_path: str) -> float:
    """Detect how much leading silence was present in raw audio before trimming, if needed."""
    return 0.0


def synth_edge_segment(
    text: str,
    cache_dir: str,
    voice: str,
    pitch_hz: int,
    rate_pct: int,
    volume_pct: int,
) -> tuple[str, list[dict]]:
    """Synthesize one expressive Edge-TTS segment with caching, returning (trimmed_wav, word_timings)."""
    os.makedirs(cache_dir, exist_ok=True)
    key = hashlib.sha1(f"{voice}|{pitch_hz}|{rate_pct}|{volume_pct}|{text}".encode("utf-8")).hexdigest()[:16]
    raw_mp3 = os.path.join(cache_dir, f"seg_{key}.mp3")
    meta_json = os.path.join(cache_dir, f"seg_{key}.json")
    raw_wav = os.path.join(cache_dir, f"seg_{key}_raw.wav")
    trim_wav = os.path.join(cache_dir, f"seg_{key}_trim.wav")

    if not (os.path.exists(raw_mp3) and os.path.exists(meta_json)):
        timings = asyncio.run(_edge_synth_async(text, raw_mp3, voice, pitch_hz, rate_pct, volume_pct))
        with open(meta_json, "w") as f:
            json.dump(timings, f)
    else:
        with open(meta_json) as f:
            timings = json.load(f)

    if not os.path.exists(raw_wav):
        normalize_to_wav(raw_mp3, raw_wav, apply_eq=False, trim_silence=False)
    if not os.path.exists(trim_wav):
        normalize_to_wav(raw_mp3, trim_wav, apply_eq=False, trim_silence=True)

    # Shift word timings by amount of leading silence removed (approx raw_dur - trim_dur if trailing minimal,
    # better: measure first non-silent sample in raw_wav directly)
    lead_offset = _detect_leading_silence_wav(raw_wav)
    adjusted = []
    for wt in timings:
        s = max(0.0, wt["startSec"] - lead_offset)
        adjusted.append({
            "word": wt["word"],
            "startSec": round(s, 4),
            "endSec": round(s + wt["durationSec"], 4),
        })
    return trim_wav, adjusted


def _detect_leading_silence_wav(wav_path: str, threshold: int = 185) -> float:
    import struct
    import wave

    with wave.open(wav_path, "rb") as wf:
        sr = wf.getframerate()
        raw = wf.readframes(wf.getnframes())
    n = len(raw) // 4
    samples = struct.unpack(f"<{n * 2}h", raw)
    for i in range(n):
        if abs(samples[2 * i]) > threshold or abs(samples[2 * i + 1]) > threshold:
            return i / sr
    return 0.0


def _concat_wavs_with_pauses(segments: list[tuple[str, int]], out_wav: str) -> list[float]:
    """Concatenate trimmed segment WAVs with exact ms pauses, returning startSec of each segment."""
    import struct
    import wave

    os.makedirs(os.path.dirname(out_wav), exist_ok=True)
    combined = bytearray()
    starts: list[float] = []
    cursor_samples = 0

    for idx, (wav_path, pause_ms) in enumerate(segments):
        starts.append(cursor_samples / SAMPLE_RATE)
        with wave.open(wav_path, "rb") as wf:
            frames = wf.readframes(wf.getnframes())
        combined.extend(frames)
        cursor_samples += len(frames) // 4

        if idx < len(segments) - 1 and pause_ms > 0:
            pad_samples = int(SAMPLE_RATE * (pause_ms / 1000.0))
            combined.extend(b"\x00" * (pad_samples * 4))
            cursor_samples += pad_samples

    tmp_wav = out_wav + ".tmp.wav"
    with wave.open(tmp_wav, "wb") as wf:
        wf.setnchannels(2)
        wf.setsampwidth(2)
        wf.setframerate(SAMPLE_RATE)
        wf.writeframes(bytes(combined))

    normalize_to_wav(tmp_wav, out_wav, apply_eq=True, trim_silence=False)
    os.remove(tmp_wav)
    return starts


def synth_elevenlabs(text: str, out_raw: str, voice_id: str) -> None:
    api_key = os.environ.get("ELEVENLABS_API_KEY")
    if not api_key:
        raise RuntimeError("Set ELEVENLABS_API_KEY to use --tts elevenlabs")
    url = f"https://api.elevenlabs.io/v1/text-to-speech/{voice_id}"
    payload = json.dumps({
        "text": strip_tags(text),
        "model_id": os.environ.get("ELEVENLABS_MODEL_ID", "eleven_multilingual_v2"),
        "voice_settings": {"stability": 0.32, "similarity_boost": 0.78, "style": 0.62, "use_speaker_boost": True},
    }).encode("utf-8")
    req = urllib.request.Request(
        url,
        data=payload,
        headers={
            "xi-api-key": api_key,
            "Content-Type": "application/json",
            "Accept": "audio/mpeg",
        },
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=60) as resp:
        with open(out_raw, "wb") as f:
            f.write(resp.read())


def synth_openai(text: str, out_raw: str, voice: str, instructions: str) -> None:
    api_key = os.environ.get("OPENAI_API_KEY")
    if not api_key:
        raise RuntimeError("Set OPENAI_API_KEY to use --tts openai")
    url = "https://api.openai.com/v1/audio/speech"
    payload = json.dumps({
        "model": os.environ.get("OPENAI_TTS_MODEL", "gpt-4o-mini-tts"),
        "input": strip_tags(text),
        "voice": voice,
        "instructions": instructions,
        "response_format": "wav",
    }).encode("utf-8")
    req = urllib.request.Request(
        url,
        data=payload,
        headers={
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
        },
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=60) as resp:
        with open(out_raw, "wb") as f:
            f.write(resp.read())


def synth_edge(text: str, out_raw: str, voice: str, pitch_hz: int = 6, rate_pct: int = 0) -> None:
    subprocess.run(
        [
            "edge-tts",
            "--voice", voice,
            "--pitch", _fmt_signed(pitch_hz, "Hz"),
            "--rate", _fmt_signed(rate_pct, "%"),
            "--text", strip_tags(text),
            "--write-media", out_raw,
        ],
        check=True,
    )


def synth_say(text: str, out_raw: str, voice: str, rate: str, pitch_semitones: float = 1.5) -> None:
    clean = strip_tags(text)
    raw_aiff = out_raw + ".base.aiff"
    subprocess.run(["say", "-v", voice, "-r", rate, "-o", raw_aiff, f"[[pmod 14]] {clean}"], check=True)
    # Use rubberband if available for cleaner pitch lift without chipmunk artifacts
    if abs(pitch_semitones) > 0.05 and subprocess.run(["which", "rubberband"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL).returncode == 0:
        tmp_wav = out_raw + ".base.wav"
        subprocess.run(["ffmpeg", "-y", "-i", raw_aiff, tmp_wav], check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        subprocess.run(["rubberband", "-p", str(pitch_semitones), "-F", tmp_wav, out_raw], check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        os.remove(tmp_wav)
        os.remove(raw_aiff)
    else:
        os.rename(raw_aiff, out_raw)


def synthesize_scene_voice(
    clip_id: str,
    text: str,
    voices_dir: str,
    wav_dir: str,
    provider: str,
    voice_cfg: dict,
    narration_segments: list[dict] | None = None,
) -> tuple[str, list[dict]]:
    """Return (normalized 44.1kHz stereo WAV path, list of word/segment timing dicts)."""
    out_wav = os.path.join(wav_dir, f"{clip_id}.wav")
    timings_out = os.path.join(wav_dir, f"{clip_id}_timings.json")

    # 1. Always check prerecorded human/cached audio first if provider == prerecorded
    for ext in (".wav", ".mp3", ".m4a", ".aiff"):
        cand = os.path.join(voices_dir, f"{clip_id}{ext}")
        if os.path.exists(cand) and os.path.getsize(cand) > 4096:
            if provider == "prerecorded" or (not text.strip() and not narration_segments):
                normalize_to_wav(cand, out_wav)
                saved_timings = []
                cand_json = os.path.join(voices_dir, f"{clip_id}_timings.json")
                if os.path.exists(cand_json):
                    with open(cand_json) as f:
                        saved_timings = json.load(f)
                return out_wav, saved_timings

    if provider == "prerecorded":
        raise FileNotFoundError(
            f"Prerecorded clip missing for '{clip_id}' in {voices_dir} (expected {clip_id}.wav/.mp3)"
        )

    raw_dir = os.path.join(voices_dir, f"raw_{provider}")
    os.makedirs(raw_dir, exist_ok=True)

    # Edge-TTS supports multi-beat expressive voice modulation + exact word timings
    if provider == "edge":
        host_voice = voice_cfg.get("edge_voice", "en-US-AvaMultilingualNeural")
        cohost_voice = voice_cfg.get("edge_cohost_voice", "en-US-AndrewMultilingualNeural")
        base_pitch = int(voice_cfg.get("edge_base_pitch_hz", 0))
        base_rate = int(voice_cfg.get("edge_base_rate_pct", 0))
        default_style = voice_cfg.get("default_style", "warm")
        style_overrides = voice_cfg.get("style_overrides", {})

        beats = parse_narration_segments(text, narration_segments)
        seg_wavs: list[tuple[str, int]] = []
        seg_timings: list[list[dict]] = []

        for b in beats:
            style = b.get("style", default_style)
            preset = {**STYLE_PRESETS.get(style, STYLE_PRESETS["warm"]), **style_overrides.get(style, {})}
            role = b.get("role", preset.get("role", "host"))
            voice = b.get("voice") or (cohost_voice if role == "cohost" else host_voice)
            pitch_hz = int(b.get("pitch_hz", preset["pitch_hz"])) + base_pitch
            rate_pct = int(b.get("rate_pct", preset["rate_pct"])) + base_rate
            volume_pct = int(b.get("volume_pct", preset.get("volume_pct", 0)))
            pause_ms = int(b.get("pause_ms", preset.get("pause_ms", 140)))

            swav, wtimings = synth_edge_segment(b["text"], raw_dir, voice, pitch_hz, rate_pct, volume_pct)
            for wt in wtimings:
                wt["style"] = style
                if "count_index" in b:
                    wt["countIndex"] = b["count_index"]
            seg_wavs.append((swav, pause_ms))
            seg_timings.append(wtimings)

        starts = _concat_wavs_with_pauses(seg_wavs, out_wav)
        all_timings: list[dict] = []
        for s_off, wlist in zip(starts, seg_timings):
            for wt in wlist:
                entry = {
                    "word": wt["word"],
                    "startSec": round(s_off + wt["startSec"], 4),
                    "endSec": round(s_off + wt["endSec"], 4),
                    "style": wt.get("style", "warm"),
                }
                if "countIndex" in wt:
                    entry["countIndex"] = wt["countIndex"]
                all_timings.append(entry)

        with open(timings_out, "w") as f:
            json.dump(all_timings, f, indent=2)
        return out_wav, all_timings

    # Other providers
    if provider == "elevenlabs":
        raw_path = os.path.join(raw_dir, f"{clip_id}.mp3")
        if not os.path.exists(raw_path):
            synth_elevenlabs(text, raw_path, voice_cfg.get("elevenlabs_voice_id", "EXAVITQu4vr4xnSDxMaL"))
    elif provider == "openai":
        raw_path = os.path.join(raw_dir, f"{clip_id}.wav")
        if not os.path.exists(raw_path):
            synth_openai(
                text,
                raw_path,
                voice_cfg.get("openai_voice", "coral"),
                voice_cfg.get("openai_instructions", "Speak clearly with natural warmth, dynamic pacing, and engaging vocal modulation."),
            )
    elif provider == "say":
        raw_path = os.path.join(raw_dir, f"{clip_id}.wav")
        if not os.path.exists(raw_path):
            synth_say(text, raw_path, voice_cfg.get("say_voice", "Samantha"), str(voice_cfg.get("say_rate", 175)))
    else:
        raise ValueError(f"Unknown TTS provider: {provider}")

    normalize_to_wav(raw_path, out_wav)
    return out_wav, []


def synthesize_line(
    clip_id: str,
    text: str,
    voices_dir: str,
    wav_dir: str,
    provider: str,
    voice_cfg: dict,
) -> str:
    """Backwards-compatible wrapper returning only the normalized WAV path."""
    wav_path, _ = synthesize_scene_voice(clip_id, text, voices_dir, wav_dir, provider, voice_cfg)
    return wav_path
