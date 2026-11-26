"""Unit tests for ACE-Step music adapter, Wan 2.2 manifest adoption, and AI-video upgrade precedence."""

from __future__ import annotations

import base64
import io
import json
import tempfile
import unittest
import wave
from pathlib import Path

import httpx

from pipeline.logging import RunLogger
from pipeline.providers.ace_step import AceStepMusicProvider
from pipeline.providers.base import ProviderResult, VideoProvider
from pipeline.providers.synthetic import FFmpegFallbackVideoProvider, SyntheticImageProvider
from pipeline.keyframes import run_keyframes
from pipeline.shots import run_shots


def _make_wav_b64(duration_s: float = 1.0, rate: int = 24000) -> str:
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(rate)
        wf.writeframes(b"\x00\x00" * int(duration_s * rate))
    return "data:audio/wav;base64," + base64.b64encode(buf.getvalue()).decode("ascii")


class _MockAIUpgrader(VideoProvider):
    provider_name = "wan"
    model_id = "mock-wan-v1"

    def __init__(self) -> None:
        self.calls = 0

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
        self.calls += 1
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_bytes(b"wan-ai-video-bytes")
        return ProviderResult(
            artifact_path=output_path,
            provider=self.provider_name,
            model_id=self.model_id,
            execution_time_s=0.01,
            actual_cost_usd=0.0,
        )


class TestAIProvidersAndUpgradePrecedence(unittest.TestCase):
    def test_ace_step_space_mock_generates_normalized_wav_and_manifest(self) -> None:
        wav_data_uri = _make_wav_b64(1.5)
        sse_body = f"event: complete\ndata: {json.dumps([wav_data_uri])}\n\n"

        def handler(request: httpx.Request) -> httpx.Response:
            if request.url.path.endswith("/gradio_api/call/generate"):
                return httpx.Response(200, json={"event_id": "ev123"})
            if request.url.path.endswith("/gradio_api/call/generate/ev123"):
                return httpx.Response(200, text=sse_body, headers={"content-type": "text/event-stream"})
            return httpx.Response(404)

        client = httpx.Client(transport=httpx.MockTransport(handler))
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            prov = AceStepMusicProvider(
                manifest_path=root / "ace_manifest.json",
                artifacts_dir=root / "ace_artifacts",
                use_hf_space=True,
                client=client,
            )
            # Inject token via env/fallback monkeypatch for test isolation
            import pipeline.providers.ace_step as ace_mod

            orig_read = ace_mod._read_hf_token
            ace_mod._read_hf_token = lambda: "hf_test_secret_token"
            try:
                out = root / "candidate_0.wav"
                res = prov.generate_candidate(
                    candidate_index=0,
                    prompt="Gentle Tizita krar",
                    duration_s=1.5,
                    seed=5101,
                    bpm=72,
                    mood="warm",
                    output_path=out,
                )
            finally:
                ace_mod._read_hf_token = orig_read

            self.assertTrue(out.exists())
            self.assertEqual(res.provider, "ace_step")
            manifest = json.loads((root / "ace_manifest.json").read_text(encoding="utf-8"))
            self.assertEqual(manifest["candidates"]["candidate_0"]["status"], "completed")

    def test_ai_video_shot_upgrades_existing_ffmpeg_fallback_cache(self) -> None:
        sb = {
            "styles": {"s1": {"description": "Warm cinema"}},
            "characters": {},
            "shots": [
                {
                    "id": "shot_01",
                    "visual_prompt": "Grass",
                    "motion_prompt": "Slow zoom",
                    "duration": 2.0,
                    "seed": 1,
                    "style_ref": "s1",
                }
            ],
        }
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            logger = RunLogger(root / "runs.jsonl")
            kf = run_keyframes(sb, SyntheticImageProvider(), logger, output_dir=root / "kf", width=320, height=180)
            fb = FFmpegFallbackVideoProvider()
            run_shots(sb, fb, kf, logger, output_dir=root / "shots", width=320, height=180, fps=12)

            # Now request shot_01 with ai_provider -> must NOT stick to old FFmpeg fallback cache!
            ai = _MockAIUpgrader()
            res = run_shots(
                sb,
                fb,
                kf,
                logger,
                output_dir=root / "shots",
                ai_provider=ai,
                ai_video_shots={"shot_01"},
                width=320,
                height=180,
                fps=12,
            )
            self.assertEqual(ai.calls, 1)
            self.assertEqual(res["shot_01"].read_bytes(), b"wan-ai-video-bytes")


if __name__ == "__main__":
    unittest.main()
