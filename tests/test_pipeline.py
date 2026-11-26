"""Tests for selective cache invalidation, failure recovery, fallback video, and SRT timing."""

from __future__ import annotations

import copy
import json
import tempfile
import unittest
from pathlib import Path

from pipeline.keyframes import run_keyframes
from pipeline.logging import RunLogger
from pipeline.narration import run_narration
from pipeline.providers.base import (
    PermanentProviderError,
    ProviderResult,
    RetryPolicy,
    VideoProvider,
)
from pipeline.providers.synthetic import (
    FFmpegFallbackVideoProvider,
    SyntheticImageProvider,
    SyntheticTTSProvider,
)
from pipeline.shots import run_shots
from pipeline.validate import load_and_validate

PROJECT_ROOT = Path(__file__).resolve().parent.parent
SCHEMA_PATH = PROJECT_ROOT / "schema" / "storyboard.schema.json"
STORYBOARD_PATH = PROJECT_ROOT / "storyboard.json"


class _FlakyOrFailingVideoProvider(VideoProvider):
    """Test double that fails on a target shot until fixed or falls back."""

    provider_name = "mock_video"
    model_id = "mock-video-v1"

    def __init__(self, fail_shot_id: str | None = None) -> None:
        self.fail_shot_id = fail_shot_id
        self.calls: list[str] = []

    def generate_shot(
        self,
        *,
        shot_id: str,
        keyframe_paths: list[Path],
        motion_prompt: str,
        duration_s: float,
        seed: int,
        width: int,
        height: int,
        fps: int,
        camera,
        output_path: Path,
    ) -> ProviderResult:
        self.calls.append(shot_id)
        if shot_id == self.fail_shot_id:
            raise PermanentProviderError(f"Simulated permanent failure on {shot_id}")
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_bytes(f"video:{shot_id}:{seed}:{motion_prompt}".encode("utf-8"))
        return ProviderResult(
            artifact_path=output_path,
            provider=self.provider_name,
            model_id=self.model_id,
            execution_time_s=0.01,
            actual_cost_usd=0.0,
        )


def _mini_storyboard(num_shots: int = 3) -> dict:
    sb, _ = load_and_validate(STORYBOARD_PATH, schema_path=SCHEMA_PATH)
    mini = copy.deepcopy(sb)
    mini["shots"] = mini["shots"][:num_shots]
    for shot in mini["shots"]:
        shot["duration"] = 3.0
    return mini


class TestPipelineBehaviors(unittest.TestCase):
    def test_visual_prompt_change_regenerates_only_affected_shot(self) -> None:
        sb = _mini_storyboard(3)
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            logger = RunLogger(root / "runs.jsonl")
            img_prov = SyntheticImageProvider()
            vid_prov = _FlakyOrFailingVideoProvider()

            kf1 = run_keyframes(sb, img_prov, logger, output_dir=root / "kf", width=320, height=180)
            run_shots(sb, vid_prov, kf1, logger, output_dir=root / "shots", width=320, height=180, fps=12)
            self.assertEqual(len(vid_prov.calls), 3)

            # Second run with no changes -> 0 new video calls
            vid_prov.calls.clear()
            kf2 = run_keyframes(sb, img_prov, logger, output_dir=root / "kf", width=320, height=180)
            run_shots(sb, vid_prov, kf2, logger, output_dir=root / "shots", width=320, height=180, fps=12)
            self.assertEqual(vid_prov.calls, [])

            # Modify shot_02 visual_prompt -> only shot_02 keyframe & moving shot regenerate
            sb_edited = copy.deepcopy(sb)
            sb_edited["shots"][1]["visual_prompt"] = "Updated golden courtyard loom detail"
            kf3 = run_keyframes(sb_edited, img_prov, logger, output_dir=root / "kf", width=320, height=180)
            run_shots(sb_edited, vid_prov, kf3, logger, output_dir=root / "shots", width=320, height=180, fps=12)
            self.assertEqual(vid_prov.calls, ["shot_02"])

    def test_narration_change_regenerates_only_affected_clip_and_updates_srt(self) -> None:
        sb = _mini_storyboard(3)
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            logger = RunLogger(root / "runs.jsonl")
            tts = SyntheticTTSProvider()

            run_narration(sb, tts, logger, output_dir=root / "narr")
            sb_edited = copy.deepcopy(sb)
            sb_edited["shots"][0]["narration"]["amharic"] = "አዲስ የናሙና ትረካ።"
            sb_edited["shots"][0]["narration"]["pronunciation_overrides"] = {"ትረካ": "ት-ረ-ካ"}

            res2 = run_narration(sb_edited, tts, logger, output_dir=root / "narr")
            records = [json.loads(line) for line in (root / "runs.jsonl").read_text(encoding="utf-8").splitlines()]
            second_run = records[-3:]
            statuses = {r["shot_id"]: r["execution_status"] for r in second_run}
            self.assertEqual(statuses, {"shot_01": "generated", "shot_02": "cached", "shot_03": "cached"})

            # Approved JSON preserves original Amharic display text and records measured duration
            approved = json.loads(res2["approved_subtitles_path"].read_text(encoding="utf-8"))
            self.assertEqual(approved["entries"][0]["amharic"], "አዲስ የናሙና ትረካ።")
            self.assertGreater(approved["entries"][0]["measured_narration_duration_s"], 0.5)

    def test_failed_shot_preserves_completed_shots_and_resumes(self) -> None:
        sb = _mini_storyboard(3)
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            logger = RunLogger(root / "runs.jsonl")
            kf = run_keyframes(sb, SyntheticImageProvider(), logger, output_dir=root / "kf", width=320, height=180)

            failing_vid = _FlakyOrFailingVideoProvider(fail_shot_id="shot_02")
            with self.assertRaises(PermanentProviderError):
                run_shots(
                    sb,
                    failing_vid,
                    kf,
                    logger,
                    output_dir=root / "shots",
                    retry_policy=RetryPolicy(max_retries=1, initial_backoff_s=0.01),
                )
            # shot_01 succeeded and was cached; shot_02 failed
            self.assertTrue((root / "shots" / "shot_01.mp4").exists())
            self.assertFalse((root / "shots" / "shot_02.mp4").exists())

            # Resume with fixed provider -> shot_01 is cached, only shot_02 and shot_03 execute
            resumed_vid = _FlakyOrFailingVideoProvider(fail_shot_id=None)
            run_shots(sb, resumed_vid, kf, logger, output_dir=root / "shots")
            self.assertEqual(resumed_vid.calls, ["shot_02", "shot_03"])

    def test_unavailable_video_provider_uses_ffmpeg_fallback(self) -> None:
        sb = _mini_storyboard(1)
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            logger = RunLogger(root / "runs.jsonl")
            kf = run_keyframes(sb, SyntheticImageProvider(), logger, output_dir=root / "kf", width=640, height=360)
            failing = _FlakyOrFailingVideoProvider(fail_shot_id="shot_01")
            fallback = FFmpegFallbackVideoProvider()

            shots = run_shots(
                sb,
                failing,
                kf,
                logger,
                output_dir=root / "shots",
                fallback_provider=fallback,
                width=640,
                height=360,
                fps=12,
                retry_policy=RetryPolicy(max_retries=0),
            )
            self.assertTrue(shots["shot_01"].exists())
            records = [json.loads(line) for line in (root / "runs.jsonl").read_text(encoding="utf-8").splitlines()]
            self.assertEqual(records[-1]["execution_status"], "fallback")
            self.assertEqual(records[-1]["provider"], "ffmpeg")


if __name__ == "__main__":
    unittest.main()
