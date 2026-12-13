# Video Studio (Code-Driven Video Generation Pipeline)

A declarative, category-agnostic **Video-as-Code** engine that compiles structured `episode.json` scripts into broadcast-ready **16:9 YouTube** videos and **auto-segmented viral 9:16 Reels / Shorts** with expressive modulated narration, procedural audio mixing, and 30 fps CoreGraphics animation.

Built as an extensible software engineering pipeline for creators, educators, agencies, and automated content workflows across any niche (kids education, explainers, product showcases, quizzes, storytelling, and social reels).

---

## Architecture

```text
episode.json + assets/
   │
   ├──► studio/audio/tts_provider.py       # Multi-beat expressive TTS ([excited], [count_up], [serious]...)
   │                                       # + WordBoundary timestamp extraction & broadcast EQ/compression
   ├──► studio/audio/music_synth.py        # Procedural backing tracks & musical SFX library
   │
   ├──► studio/build_episode.py            # Timeline compiler, DP viral Reels splitter (<= 52s),
   │                                       # smooth cosine voice-ducking mixer, FFmpeg muxer & exporter
   └──► studio/renderer/render_episode.swift  # Native 30fps Swift CoreGraphics/CoreText renderer
                                           # streaming raw BGRA frames -> libx264 MP4 + thumbnails
```

## Key Capabilities

- **Category-Agnostic Scene Engine (`episode.json`)**:
  - `intro` / `outro`: Animated themes (`clean`/`studio`, `dark`/`tech`, `sunny`, `pastel`, `sunset`, `night`), typography, configurable fonts (`fontName`), cast parades, and CTA pills.
  - `flashcard`: Spring-pop badge card, squash-and-stretch hero visual, progress ribbon, tagline, and callout.
  - `counting_card` / `grid_card`: Responsive `1–N` sprite grid with timed pop-ins synced to voice timestamps, optional item badges (`hideItemNumbers`), and multi-sprite support (`sprites`).
  - `rhyme_stanza`: Multi-actor animated stage with **WordBoundary-synced karaoke highlighting**.
  - `quiz_reveal`: Interactive question with optional countable visual prompts (`questionSprites`), number/image choices, and timed spotlight reveal.
- **Expressive Voice Modulation (`tts_provider.py`)**:
  - Pluggable providers: **`edge`** (free Microsoft neural voices + native pitch/rate/volume modulation + `WordBoundary` sync), **`openai`** (`gpt-4o-mini-tts`), **`elevenlabs`**, **`say`** (macOS + Rubberband pitch shaping), and **`prerecorded`**.
  - Inline prosody tags (`[warm]`, `[excited]`, `[cheer]`, `[clear]`, `[question]`, `[serious]`, `[dramatic]`, `[fast]`, `[cohost]`, `[sing]`, `[count_up]`) plus per-episode `style_overrides` in `voice_config`.
- **Automatic Viral Shorts / Reels Splitting**:
  - `9:16` episodes longer than `--max-short-sec` (default `52s`) are automatically partitioned via dynamic programming along clean thematic scene boundaries into balanced Reels (`~30–52s`), each with clean music fade-in/out, thumbnail, chapters, and `#Shorts` metadata.
- **Dual Output + Creator-Friendly Export**:
  - Saves renders inside `episodes/<name>/output/` and automatically copies ready-to-upload MP4s, thumbnails, and metadata into `~/Downloads/VideoStudio/<slug>/` (override via `--export-dir` or `VIDEO_STUDIO_EXPORT_DIR`).

---

## Repository Layout

```text
kids-video-studio/
├── studio/
│   ├── sprites/split_grid.swift & extract_sprite.swift   # Slice 2x2 sheets & flood-fill transparent PNGs
│   ├── audio/music_synth.py & tts_provider.py            # Procedural music/SFX & expressive TTS engine
│   ├── renderer/render_episode.swift                     # Unified 30fps Swift CoreGraphics engine (16:9 & 9:16)
│   └── build_episode.py                                  # CLI orchestrator, audio mixer, Reels splitter & exporter
├── characters/                                           # Reusable transparent 3D character sprites
├── music_library/                                        # Generated backing tracks & SFX WAVs
├── episodes/
│   ├── 001_abc_yummy_fruits/                             # A–Z Fruits flashcard series
│   ├── 002_twinkle_star_poem/                            # Nursery rhyme + karaoke lyrics + quiz
│   └── 003_counting_1_to_10/                             # Interactive 1–10 counting + song + quiz
├── tests/test_studio.py                                  # Unit & build pipeline tests
└── requirements.txt
```

---

## Setup & Usage

```zsh
# 1. Create virtual environment and install Python dependencies
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt

# 2. Render 16:9 YouTube (full episode)
.venv/bin/python studio/build_episode.py episodes/003_counting_1_to_10 --aspect 16:9 --tts edge

# 3. Render 9:16 Shorts/Reels (auto-splits long episodes into <=52s viral Reels)
.venv/bin/python studio/build_episode.py episodes/003_counting_1_to_10 --aspect 9:16 --tts edge

# Optional: disable Reels splitting or customize export directory
.venv/bin/python studio/build_episode.py episodes/003_counting_1_to_10 --aspect 9:16 --tts edge --max-short-sec 0 --export-dir ~/Downloads/VideoStudio

# 4. Other TTS providers
export OPENAI_API_KEY="..."
.venv/bin/python studio/build_episode.py episodes/002_twinkle_star_poem --aspect 16:9 --tts openai

export ELEVENLABS_API_KEY="..."
.venv/bin/python studio/build_episode.py episodes/002_twinkle_star_poem --aspect 16:9 --tts elevenlabs
```

## Running Tests

```zsh
.venv/bin/python -m unittest discover -s tests -v
```
