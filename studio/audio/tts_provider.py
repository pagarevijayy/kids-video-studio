#!/usr/bin/env python3
"""Pluggable TTS generator supporting ElevenLabs, OpenAI, Edge-TTS, macOS say, and prerecorded audio."""

import json
import os
import subprocess
import urllib.request

SAMPLE_RATE = 44100


def normalize_to_wav(src: str, dst: str, apply_eq: bool = True) -> None:
    os.makedirs(os.path.dirname(dst), exist_ok=True)
    af = (
        "highpass=f=85,equalizer=f=3200:t=q:w=1.2:g=2.5,"
        "acompressor=threshold=-16dB:ratio=3:attack=5:release=60,alimiter=limit=0.92"
        if apply_eq
        else "alimiter=limit=0.95"
    )
    subprocess.run(
        ["ffmpeg", "-y", "-i", src, "-af", af, "-ar", str(SAMPLE_RATE), "-ac", "2", "-c:a", "pcm_s16le", dst],
        check=True,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )


def synth_elevenlabs(text: str, out_raw: str, voice_id: str) -> None:
    api_key = os.environ.get("ELEVENLABS_API_KEY")
    if not api_key:
        raise RuntimeError("Set ELEVENLABS_API_KEY to use --tts elevenlabs")
    url = f"https://api.elevenlabs.io/v1/text-to-speech/{voice_id}"
    payload = json.dumps({
        "text": text,
        "model_id": os.environ.get("ELEVENLABS_MODEL_ID", "eleven_multilingual_v2"),
        "voice_settings": {"stability": 0.45, "similarity_boost": 0.78, "style": 0.35},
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
        "input": text,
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


def synth_edge(text: str, out_raw: str, voice: str) -> None:
    subprocess.run(
        ["edge-tts", "--voice", voice, "--text", text, "--write-media", out_raw],
        check=True,
    )


def synth_say(text: str, out_raw: str, voice: str, rate: str) -> None:
    subprocess.run(["say", "-v", voice, "-r", rate, "-o", out_raw, text], check=True)


def synthesize_line(
    clip_id: str,
    text: str,
    voices_dir: str,
    wav_dir: str,
    provider: str,
    voice_cfg: dict,
) -> str:
    """Return normalized 44.1kHz stereo WAV path for clip_id."""
    out_wav = os.path.join(wav_dir, f"{clip_id}.wav")

    # 1. Always check prerecorded human/cached audio first if provider == prerecorded
    for ext in (".wav", ".mp3", ".m4a", ".aiff"):
        cand = os.path.join(voices_dir, f"{clip_id}{ext}")
        if os.path.exists(cand) and os.path.getsize(cand) > 4096:
            if provider == "prerecorded" or not text.strip():
                normalize_to_wav(cand, out_wav)
                return out_wav

    if provider == "prerecorded":
        raise FileNotFoundError(
            f"Prerecorded clip missing for '{clip_id}' in {voices_dir} (expected {clip_id}.wav/.mp3)"
        )

    # Reuse already-synthesized raw clip if cached under voices/raw_<provider>/
    raw_dir = os.path.join(voices_dir, f"raw_{provider}")
    os.makedirs(raw_dir, exist_ok=True)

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
                voice_cfg.get("openai_instructions", "Speak warmly, clearly, and playfully like a children's storyteller."),
            )
    elif provider == "edge":
        raw_path = os.path.join(raw_dir, f"{clip_id}.mp3")
        if not os.path.exists(raw_path):
            synth_edge(text, raw_path, voice_cfg.get("edge_voice", "en-US-AnaNeural"))
    elif provider == "say":
        raw_path = os.path.join(raw_dir, f"{clip_id}.aiff")
        if not os.path.exists(raw_path):
            synth_say(text, raw_path, voice_cfg.get("say_voice", "Samantha"), str(voice_cfg.get("say_rate", 170)))
    else:
        raise ValueError(f"Unknown TTS provider: {provider}")

    normalize_to_wav(raw_path, out_wav)
    return out_wav
