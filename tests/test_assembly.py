"""Tests for Stage 6: FFmpeg assembly, dual-aspect export, ducking, and FFprobe validation."""

from __future__ import annotations

import copy
import tempfile
import unittest
from pathlib import Path

from pipeline.assemble import run_assembly, run_radio_cut, validate_output_video
from pipeline.keyframes import run_keyframes
from pipeline.logging import RunLogger
from pipeline.music import run_music
from pipeline.narration import run_narration
from pipeline.providers.base import PermanentProviderError
from pipeline.providers.synthetic import (
    FFmpegFallbackVideoProvider,
    SyntheticImageProvider,
    SyntheticMusicProvider,
    SyntheticTTSProvider,
)
from pipeline.shots import run_shots
from pipeline.validate import load_and_validate

PROJECT_ROOT = Path(__file__).resolve().parent.parent
SCHEMA_PATH = PROJECT_ROOT / "schema" / "storyboard.schema.json"
STORYBOARD_PATH = PROJECT_ROOT / "storyboard.json"


class TestAssemblyAndFFprobe(unittest.TestCase):
    def test_end_to_end_mini_assembly_produces_valid_16x9_and_9x16_mp4(self) -> None:
        sb, _ = load_and_validate(STORYBOARD_PATH, schema_path=SCHEMA_PATH)
        mini = copy.deepcopy(sb)
        mini["shots"] = mini["shots"][:2]
        for s in mini["shots"]:
            s["duration"] = 3.0
        mini["end_card"]["duration"] = 2.0
        total_dur = 8.0

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            logger = RunLogger(root / "runs.jsonl")

            kf = run_keyframes(mini, SyntheticImageProvider(), logger, output_dir=root / "kf", width=640, height=360)
            shots = run_shots(
                mini,
                FFmpegFallbackVideoProvider(),
                kf,
                logger,
                output_dir=root / "shots",
                width=640,
                height=360,
                fps=24,
            )
            narr = run_narration(mini, SyntheticTTSProvider(), logger, output_dir=root / "narr")
            music = run_music(
                mini,
                SyntheticMusicProvider(),
                logger,
                total_duration_s=total_dur,
                output_dir=root / "music",
            )
            radio = run_radio_cut(
                mini,
                narr["clips"],
                narr["srt_path"],
                logger,
                output_dir=root / "final",
                enforce_duration_bounds=False,
            )
            self.assertTrue(radio["wav"].exists())
            self.assertTrue(radio["mp4"].exists())
            self.assertEqual(radio["validation"]["width"], 1920)
            self.assertEqual(radio["validation"]["height"], 1080)
            self.assertEqual(radio["validation"]["video_codec"], "h264")
            self.assertEqual(radio["validation"]["audio_codec"], "aac")

            assembled = run_assembly(
                mini,
                shots,
                narr["clips"],
                music["selected_path"],
                narr["srt_path"],
                logger,
                output_dir=root / "final",
                enforce_duration_bounds=False,
            )

            v16 = validate_output_video(
                assembled["mp4_16x9"],
                expected_width=1920,
                expected_height=1080,
                min_duration_s=7.5,
                max_duration_s=8.5,
            )
            v9 = validate_output_video(
                assembled["mp4_9x16"],
                expected_width=1080,
                expected_height=1920,
                min_duration_s=7.5,
                max_duration_s=8.5,
            )
            self.assertEqual(v16["video_codec"], "h264")
            self.assertEqual(v16["audio_codec"], "aac")
            self.assertEqual(v9["video_codec"], "h264")
            self.assertEqual(v9["audio_codec"], "aac")

            # Strict 60-90s validation rejects the 8s mini clip
            with self.assertRaises(PermanentProviderError):
                validate_output_video(
                    assembled["mp4_16x9"],
                    expected_width=1920,
                    expected_height=1080,
                    min_duration_s=60.0,
                    max_duration_s=90.0,
                )


if __name__ == "__main__":
    unittest.main()
