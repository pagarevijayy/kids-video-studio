---
description: Creative variety guidelines for episodes in kids-video-studio — rotate styles and formats so consecutive videos never repeat back-to-back, while allowing smart reuse to save tokens.
---

# Episode Design & Creative Variety Rules

Every new video should feel fresh compared to the previous one—**never repeat the same format, background, layout, or audio feel back-to-back**. To save tokens and assets, you **may reuse** existing backgrounds, scene layouts, characters, and music tracks across episodes, as long as you **rotate and vary them randomly** so no two consecutive episodes share the same formula.

## Required Checklist Before Creating a New Episode

1. **Check the Previous Episode(s) First**
   - Inspect the most recent `episodes/*/episode.json` (and `studio/renderer/render_episode.swift`) before designing a new episode.
   - Ensure your choices for backdrop, scene structure, characters, and music are **different from the immediately preceding episode** (no back-to-back repeats).

2. **Rotate Backgrounds & Visual Worlds**
   - Do NOT use the same backdrop (`skyTheme` / `bgTop` / `bgBottom` / scenery) as the last episode.
   - Rotate across existing themes (`night`, `sunset`, `clean`/`studio`, `dark`/`tech`, `sunny`, `pastel`) or introduce new themed worlds in `render_episode.swift` (e.g., underwater, space, classroom, forest, chalkboard) and pick them randomly rather than defaulting to the same one.

3. **Vary Layouts & Scene Flow (No Back-to-Back Template)**
   - Do NOT reuse the exact same scene sequence as the previous episode (e.g., don't repeat `intro -> flashcard loop -> rhyme_stanza -> quiz -> outro` twice in a row).
   - Randomly rotate or remix formats: `counting_card` / `grid_card`, `rhyme_stanza` story/song episodes, `quiz_reveal`-driven trivia games, dual-character `presenterSprite` flashcards, side-by-side comparisons, or new scene `kind` layouts when appropriate.

4. **Smart Character & Art Reuse**
   - Existing sprites in `characters/` (`mascots/`, `fruits/`, `kid_leo/`, `body_parts/`, etc.) and existing music in `music_library/` can be reused to save tokens—just avoid reusing the exact same lead character/art pairing back-to-back, and generate new sprites only when the topic calls for them or to keep the lineup fresh.

5. **Rotate Music & Voice Casting**
   - Pick a different backing track from `music_library/` (or add a new track in `studio/audio/music_synth.py` when helpful) and vary voice pairings/modulation (`edge_voice`, `edge_cohost_voice`, pitch/rate presets) so consecutive videos sound distinct.
