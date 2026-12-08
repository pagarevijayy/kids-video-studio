# Kids Video Studio

Reusable, code-driven animation & audio pipeline for creating long-form YouTube kids videos (`16:9` 1080p) and YouTube Shorts (`9:16` 1080×1920).

## Repository Layout

```text
kids-video-studio/
├── studio/
│   ├── sprites/split_grid.swift & extract_sprite.swift   # Slice 2x2 sheets & flood-fill transparent PNGs
│   ├── audio/music_synth.py & tts_provider.py            # Music beds, SFX, pluggable TTS (ElevenLabs/OpenAI/Edge/human)
│   ├── renderer/render_episode.swift                     # Unified 30fps Swift CoreGraphics engine (16:9 & 9:16)
│   └── build_episode.py                                  # Single CLI to mix audio, render frames & export MP4 + metadata
├── characters/                                           # Reusable transparent 3D character sprites
├── music_library/                                        # Generated kids backing tracks & SFX
└── episodes/
    ├── 001_abc_yummy_fruits/                             # A–Z Fruits flashcard series
    └── 002_twinkle_star_poem/                            # Nursery rhyme poem + karaoke lyrics + quiz template
```

## Quick Start

Render an episode for **YouTube 16:9** or **YouTube Shorts 9:16**:

```zsh
# 1. Using already recorded / cached clips in episodes/<name>/voices/
python3 studio/build_episode.py episodes/001_abc_yummy_fruits --aspect 16:9 --tts prerecorded
python3 studio/build_episode.py episodes/001_abc_yummy_fruits --aspect 9:16 --tts prerecorded

# 2. Using a natural voice provider (recommended for new episodes)
export ELEVENLABS_API_KEY="..."
python3 studio/build_episode.py episodes/002_twinkle_star_poem --aspect 16:9 --tts elevenlabs

# Or OpenAI gpt-4o-mini-tts:
export OPENAI_API_KEY="..."
python3 studio/build_episode.py episodes/002_twinkle_star_poem --aspect 9:16 --tts openai

# Or free Microsoft Edge neural voice (requires `pip install edge-tts`):
python3 studio/build_episode.py episodes/002_twinkle_star_poem --aspect 16:9 --tts edge
```

## Supported Scene Templates (`episode.json`)

- `intro`: Animated sunbeams/starry sky, title lines, subtitle pill, corner mascots, character parade.
- `flashcard`: Top progress ribbon, spring-pop badge card, squash-and-stretch character bounce, word banner, tagline, repeat prompt.
- `rhyme_stanza`: Multi-character animated stage + word-by-word karaoke highlighted lyrics (great for poems & nursery rhymes).
- `quiz_reveal`: Interactive question, bouncing choices, spotlight answer reveal.
- `outro`: Confetti celebration, dancing cast, YouTube CTA pill.
