#!/usr/bin/env python3
"""Unit and integration tests for the category-agnostic Video Studio pipeline."""

import os
import sys
import tempfile
import unittest

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO_ROOT, "studio"))
sys.path.insert(0, os.path.join(REPO_ROOT, "studio", "audio"))

import build_episode
import music_synth
import tts_provider


class TestTTSModulation(unittest.TestCase):
    def test_parse_inline_tags_and_count_up(self):
        text = "[excited]Hello![/excited] [count_up]One, two, three![/count_up] [serious]Focus now.[/serious]"
        segs = tts_provider.parse_narration_segments(text)
        self.assertEqual(len(segs), 5)
        self.assertEqual(segs[0]["style"], "excited")
        self.assertEqual(segs[0]["text"], "Hello!")
        # count_up produces ascending pitch staircase
        pitches = [segs[1]["pitch_hz"], segs[2]["pitch_hz"], segs[3]["pitch_hz"]]
        self.assertTrue(pitches[0] < pitches[1] < pitches[2])
        self.assertEqual([segs[1]["count_index"], segs[2]["count_index"], segs[3]["count_index"]], [0, 1, 2])
        self.assertEqual(segs[4]["style"], "serious")

    def test_strip_tags(self):
        self.assertEqual(
            tts_provider.strip_tags("[warm]Hi[/warm] [cheer]there![/cheer]"),
            "Hi there!",
        )


class TestShortsPartitioning(unittest.TestCase):
    def _bundle(self, idx: int, dur: float, kind: str = "flashcard", break_after: bool = False) -> dict:
        return {
            "id": f"s{idx}",
            "kind": kind,
            "chapter": f"Scene {idx}",
            "shortBreakAfter": break_after,
            "dur": dur,
            "rsc": {},
            "audio_events": [],
            "voice_windows": [],
        }

    def test_short_episode_not_split(self):
        bundles = [self._bundle(i, 8.0) for i in range(4)]
        parts = build_episode.partition_scenes_for_shorts(bundles, max_sec=52.0)
        self.assertEqual(len(parts), 1)
        self.assertEqual(len(parts[0]), 4)

    def test_long_episode_respects_max_duration_and_thematic_boundaries(self):
        bundles = [
            self._bundle(0, 8.5, "intro"),
            self._bundle(1, 7.0, "counting_card"),
            self._bundle(2, 7.0, "counting_card"),
            self._bundle(3, 7.5, "counting_card"),
            self._bundle(4, 9.0, "rhyme_stanza"),  # 39.0s cumulative
            self._bundle(5, 10.0, "counting_card"),
            self._bundle(6, 10.0, "counting_card"),
            self._bundle(7, 10.0, "counting_card"),
            self._bundle(8, 12.0, "counting_card"),  # 42.0s cumulative
            self._bundle(9, 12.0, "quiz_reveal"),
            self._bundle(10, 11.0, "rhyme_stanza"),
            self._bundle(11, 10.0, "outro"),       # 33.0s cumulative
        ]
        parts = build_episode.partition_scenes_for_shorts(bundles, max_sec=52.0, target_sec=44.0)
        self.assertEqual(len(parts), 3)
        for p in parts:
            self.assertLessEqual(sum(x["dur"] for x in p), 52.0)
        self.assertEqual(parts[0][-1]["kind"], "rhyme_stanza")
        self.assertEqual(parts[2][0]["kind"], "quiz_reveal")


class TestAssetResolutionAndBuild(unittest.TestCase):
    def test_resolve_sprite_prefers_episode_dir(self):
        with tempfile.TemporaryDirectory() as td:
            local_asset = os.path.join(td, "custom.png")
            with open(local_asset, "wb") as f:
                f.write(b"png")
            self.assertEqual(build_episode.resolve_sprite("custom.png", td), local_asset)
            self.assertEqual(
                build_episode.resolve_sprite("characters/mascots/star.png", td),
                os.path.join(REPO_ROOT, "characters/mascots/star.png"),
            )

    def test_resolve_music_path_none_and_custom(self):
        with tempfile.TemporaryDirectory() as td:
            self.assertIsNone(build_episode.resolve_music_path(None, td, td))
            self.assertIsNone(build_episode.resolve_music_path("", td, td))
            custom_wav = os.path.join(td, "bg.wav")
            with open(custom_wav, "wb") as f:
                f.write(b"RIFF")
            self.assertEqual(build_episode.resolve_music_path("bg.wav", td, "/nonexistent"), custom_wav)

    def test_swift_renderer_compiles(self):
        bin_path = build_episode.ensure_binaries()
        self.assertTrue(os.path.exists(bin_path))

    def test_music_library_exists(self):
        lib = os.path.join(REPO_ROOT, "music_library")
        music_synth.ensure_music_library(lib)
        for fname in ("marimba_playful.wav", "lullaby_music_box.wav", "counting_bounce.wav", "sfx_pop.wav", "sfx_boing.wav", "sfx_count_1.wav", "sfx_count_10.wav"):
            self.assertTrue(os.path.exists(os.path.join(lib, fname)), f"Missing {fname}")


if __name__ == "__main__":
    unittest.main()
