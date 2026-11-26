"""Unit tests for GeminiTTSProvider using mocked Gemini SDK client (no paid/live API calls)."""

from __future__ import annotations

import json
import tempfile
import unittest
import wave
from pathlib import Path
from types import SimpleNamespace

from pipeline.logging import RunLogger
from pipeline.narration import run_narration
from pipeline.providers.base import PermanentProviderError, RetryPolicy, TransientProviderError
from pipeline.providers.gemini_tts import GeminiTTSProvider


class _MockModels:
    def __init__(self, pcm_bytes: bytes, *, fail_exc: Exception | None = None, fail_times: int = 0) -> None:
        self.pcm_bytes = pcm_bytes
        self.fail_exc = fail_exc
        self.fail_times = fail_times
        self.calls = 0
        self.prompts: list[str] = []

    def list(self):
        return [
            SimpleNamespace(name="models/gemini-2.5-flash", display_name="Gemini 2.5 Flash", supported_actions=["generateContent"]),
            SimpleNamespace(name="models/gemini-2.5-flash-preview-tts", display_name="Gemini 2.5 Flash Preview TTS", supported_actions=["generateContent"]),
        ]

    def generate_content(self, *, model: str, contents: str, config):
        self.calls += 1
        self.prompts.append(contents)
        if self.fail_exc is not None and self.calls <= self.fail_times:
            raise self.fail_exc
        part = SimpleNamespace(
            inline_data=SimpleNamespace(
                data=self.pcm_bytes,
                mime_type="audio/L16;rate=24000",
            )
        )
        return SimpleNamespace(
            candidates=[SimpleNamespace(content=SimpleNamespace(parts=[part]))],
            usage_metadata=SimpleNamespace(prompt_token_count=12, candidates_token_count=48, total_token_count=60),
        )


class _MockClient:
    def __init__(self, models: _MockModels) -> None:
        self.models = models


class _FakeRateLimitError(Exception):
    status_code = 429


class _FakeAuthError(Exception):
    status_code = 403


class TestGeminiTTSProvider(unittest.TestCase):
    def test_missing_api_key_raises_permanent_error(self) -> None:
        provider = GeminiTTSProvider(api_key="")
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(PermanentProviderError):
                provider.synthesize(
                    shot_id="shot_01",
                    text="ሰላም።",
                    target_max_duration_s=5.0,
                    seed=1,
                    output_path=Path(tmp) / "out.wav",
                )

    def test_list_available_tts_models_filters_tts(self) -> None:
        mock_client = _MockClient(_MockModels(b"\x00\x00" * 2400))
        provider = GeminiTTSProvider(api_key="test-secret-key", client=mock_client)
        models = provider.list_available_tts_models()
        self.assertEqual(len(models), 1)
        self.assertEqual(models[0]["name"], "models/gemini-2.5-flash-preview-tts")

    def test_pcm_response_writes_valid_wav_and_redacts_secret_in_logs(self) -> None:
        pcm = b"\x10\x00" * 24000  # 1.0s @ 24kHz 16-bit mono
        mock_models = _MockModels(pcm)
        provider = GeminiTTSProvider(api_key="super-secret-xyz", client=_MockClient(mock_models))

        sb = {
            "project_id": "tts-unit-test",
            "shots": [
                {
                    "id": "shot_01",
                    "duration": 5.0,
                    "seed": 7,
                    "narration": {
                        "amharic": "ሰላም። ይህ የሙከራ ትረካ ነው።",
                        "english_subtitle": "Hello. This is a test narration.",
                    },
                }
            ],
        }

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            logger = RunLogger(root / "runs.jsonl")
            res = run_narration(sb, provider, logger, output_dir=root / "narr")
            wav_path = res["clips"]["shot_01"]
            self.assertTrue(wav_path.exists())
            with wave.open(str(wav_path), "rb") as wf:
                self.assertEqual(wf.getframerate(), 24000)
                self.assertEqual(wf.getnchannels(), 1)
                self.assertAlmostEqual(res["durations_s"]["shot_01"], 1.0, places=2)

            log_text = (root / "runs.jsonl").read_text(encoding="utf-8")
            self.assertNotIn("super-secret-xyz", log_text)
            record = json.loads(log_text.splitlines()[0])
            self.assertEqual(record["provider"], "gemini_tts")
            self.assertEqual(record["resource_usage"]["total_token_count"], 60)

    def test_transient_429_retries_and_permanent_403_redacts_key(self) -> None:
        pcm = b"\x00\x00" * 12000
        transient_models = _MockModels(pcm, fail_exc=_FakeRateLimitError("429 quota exceeded"), fail_times=1)
        provider = GeminiTTSProvider(api_key="secret-token-123", client=_MockClient(transient_models))

        sb = {
            "project_id": "tts-retry-test",
            "shots": [
                {
                    "id": "shot_01",
                    "duration": 4.0,
                    "seed": 3,
                    "narration": {
                        "amharic": "ሙከራ።",
                        "english_subtitle": "Test.",
                    },
                }
            ],
        }
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            logger = RunLogger(root / "runs.jsonl")
            # First attempt raises TransientProviderError inside synthesize; run_narration retries
            res = run_narration(
                sb,
                provider,
                logger,
                output_dir=root / "narr",
                retry_policy=RetryPolicy(max_retries=2, initial_backoff_s=0.01),
            )
            self.assertEqual(transient_models.calls, 2)
            self.assertTrue(res["clips"]["shot_01"].exists())

        perm_models = _MockModels(pcm, fail_exc=_FakeAuthError("403 forbidden for key secret-token-123"), fail_times=5)
        perm_provider = GeminiTTSProvider(api_key="secret-token-123", client=_MockClient(perm_models))
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(PermanentProviderError) as ctx:
                perm_provider.synthesize(
                    shot_id="shot_01",
                    text="ሙከራ።",
                    target_max_duration_s=4.0,
                    seed=3,
                    output_path=Path(tmp) / "out.wav",
                )
            self.assertNotIn("secret-token-123", str(ctx.exception))
            self.assertIn("[REDACTED]", str(ctx.exception))


if __name__ == "__main__":
    unittest.main()
