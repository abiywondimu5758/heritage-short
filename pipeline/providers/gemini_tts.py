"""Stage 4 provider adapter for Google Gemini TTS."""

from __future__ import annotations

import os
import re
import subprocess
import tempfile
import time
import wave
from pathlib import Path
from typing import Any

from google import genai
from google.genai import types

from pipeline.providers.base import (
    PermanentProviderError,
    ProviderResult,
    TTSProvider,
    TransientProviderError,
)


def _extract_sample_rate(mime_type: str | None, default: int = 24000) -> int:
    if not mime_type:
        return default
    match = re.search(r"rate=(\d+)", mime_type)
    if match:
        return int(match.group(1))
    return default


def _sanitize_error(message: str, api_key: str) -> str:
    if api_key and api_key in message:
        return message.replace(api_key, "[REDACTED]")
    return message


def _is_transient_exception(exc: Exception) -> bool:
    status_code = getattr(exc, "status_code", None) or getattr(exc, "code", None)
    if status_code in {408, 429, 500, 502, 503, 504}:
        return True
    text = str(exc).lower()
    transient_markers = (
        "429",
        "rate limit",
        "resource_exhausted",
        "quota",
        "500",
        "502",
        "503",
        "504",
        "timeout",
        "timed out",
        "temporarily unavailable",
        "connection reset",
        "connection error",
    )
    if any(
        m in text
        for m in (
            "billing",
            "permission_denied",
            "api_key_invalid",
            "401",
            "403",
            "not found",
            "404",
            "perday",
            "per day limit exceeded",
        )
    ):
        return False
    return any(marker in text for marker in transient_markers)


def _write_pcm_as_wav(pcm_bytes: bytes, output_path: Path, sample_rate: int = 24000) -> None:
    output_path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix=f".tmp.{output_path.stem}.", suffix=".wav", dir=output_path.parent)
    os.close(fd)
    tmp_path = Path(tmp_name)
    try:
        with wave.open(str(tmp_path), "wb") as wf:
            wf.setnchannels(1)
            wf.setsampwidth(2)
            wf.setframerate(sample_rate)
            wf.writeframes(pcm_bytes)
        os.replace(tmp_path, output_path)
    except BaseException:
        tmp_path.unlink(missing_ok=True)
        raise


def _convert_audio_bytes_to_wav(
    audio_bytes: bytes,
    mime_type: str,
    output_path: Path,
    ffmpeg_bin: str = "ffmpeg",
) -> None:
    ext = ".bin"
    if "mpeg" in mime_type or "mp3" in mime_type:
        ext = ".mp3"
    elif "ogg" in mime_type:
        ext = ".ogg"
    elif "flac" in mime_type:
        ext = ".flac"

    output_path.parent.mkdir(parents=True, exist_ok=True)
    fd_in, tmp_in_name = tempfile.mkstemp(prefix=".tmp.tts_in.", suffix=ext, dir=output_path.parent)
    fd_out, tmp_out_name = tempfile.mkstemp(prefix=f".tmp.{output_path.stem}.", suffix=".wav", dir=output_path.parent)
    os.close(fd_in)
    os.close(fd_out)
    tmp_in = Path(tmp_in_name)
    tmp_out = Path(tmp_out_name)
    try:
        tmp_in.write_bytes(audio_bytes)
        proc = subprocess.run(
            [ffmpeg_bin, "-y", "-i", str(tmp_in), "-ar", "24000", "-ac", "1", "-c:a", "pcm_s16le", str(tmp_out)],
            capture_output=True,
            text=True,
            check=False,
        )
        if proc.returncode != 0:
            raise PermanentProviderError(f"FFmpeg WAV conversion failed for {mime_type}: {proc.stderr[-400:]}")
        os.replace(tmp_out, output_path)
    except BaseException:
        tmp_out.unlink(missing_ok=True)
        raise
    finally:
        tmp_in.unlink(missing_ok=True)


class GeminiTTSProvider(TTSProvider):
    """Google Gemini API TTS narration provider."""

    provider_name = "gemini_tts"
    uses_target_duration = False

    def __init__(
        self,
        api_key: str | None = None,
        model_id: str | None = None,
        voice_name: str | None = None,
        language_code: str | None = None,
        ffmpeg_bin: str = "ffmpeg",
        client: Any | None = None,
    ) -> None:
        self.api_key = api_key if api_key is not None else os.getenv("GEMINI_API_KEY", "")
        self.model_id = model_id or os.getenv("GEMINI_TTS_MODEL", "gemini-2.5-flash-preview-tts")
        self.voice_name = voice_name or os.getenv("GEMINI_TTS_VOICE", "Kore")
        self.language_code = language_code if language_code is not None else (os.getenv("GEMINI_TTS_LANGUAGE_CODE") or None)
        self.ffmpeg_bin = ffmpeg_bin
        self._client = client

    def _get_client(self) -> Any:
        if self._client is not None:
            return self._client
        if not self.api_key:
            raise PermanentProviderError(
                "GEMINI_API_KEY is not set in environment or .env. "
                "Add GEMINI_API_KEY to .env before running Gemini TTS."
            )
        self._client = genai.Client(api_key=self.api_key)
        return self._client

    def list_available_tts_models(self) -> list[dict[str, Any]]:
        """Query Gemini API for available models, highlighting TTS-capable models."""
        client = self._get_client()
        try:
            models = list(client.models.list())
        except Exception as exc:
            msg = _sanitize_error(str(exc), self.api_key)
            if _is_transient_exception(exc):
                raise TransientProviderError(f"Transient error listing Gemini models: {msg}") from exc
            raise PermanentProviderError(f"Failed to list Gemini models: {msg}") from exc

        results: list[dict[str, Any]] = []
        for model in models:
            name = getattr(model, "name", "") or ""
            display_name = getattr(model, "display_name", "") or ""
            actions = list(getattr(model, "supported_actions", None) or [])
            if "tts" in name.lower() or "tts" in display_name.lower() or "audio" in name.lower():
                results.append(
                    {
                        "name": name,
                        "display_name": display_name,
                        "supported_actions": actions,
                    }
                )
        return results

    def synthesize(
        self,
        *,
        shot_id: str,
        text: str,
        target_max_duration_s: float,
        seed: int,
        output_path: Path,
        pronunciation_notes: str | None = None,
    ) -> ProviderResult:
        client = self._get_client()
        t0 = time.perf_counter()

        # Construct clear TTS prompt preserving Amharic Unicode verbatim.
        if pronunciation_notes:
            tts_prompt = (
                f"Speak the following Amharic narration clearly and naturally "
                f"(delivery guidance: {pronunciation_notes}):\n{text}"
            )
        else:
            tts_prompt = f"Speak the following Amharic narration clearly and naturally:\n{text}"

        speech_kwargs: dict[str, Any] = {
            "voice_config": types.VoiceConfig(
                prebuilt_voice_config=types.PrebuiltVoiceConfig(voice_name=self.voice_name)
            )
        }
        if self.language_code:
            speech_kwargs["language_code"] = self.language_code

        config = types.GenerateContentConfig(
            response_modalities=["AUDIO"],
            speech_config=types.SpeechConfig(**speech_kwargs),
            seed=seed,
        )

        try:
            response = client.models.generate_content(
                model=self.model_id,
                contents=tts_prompt,
                config=config,
            )
        except Exception as exc:
            msg = _sanitize_error(str(exc), self.api_key)
            if _is_transient_exception(exc):
                raise TransientProviderError(f"Gemini TTS transient failure on '{shot_id}': {msg}") from exc
            raise PermanentProviderError(f"Gemini TTS permanent failure on '{shot_id}': {msg}") from exc

        audio_bytes: bytes | None = None
        mime_type: str = "audio/L16;rate=24000"
        candidates = getattr(response, "candidates", None) or []
        for cand in candidates:
            content = getattr(cand, "content", None)
            parts = getattr(content, "parts", None) or []
            for part in parts:
                inline = getattr(part, "inline_data", None)
                if inline and getattr(inline, "data", None):
                    audio_bytes = inline.data
                    mime_type = getattr(inline, "mime_type", None) or mime_type
                    break
            if audio_bytes is not None:
                break

        if not audio_bytes:
            raise PermanentProviderError(
                f"Gemini TTS returned no audio data for shot '{shot_id}' using model '{self.model_id}'."
            )

        mime_lower = mime_type.lower()
        if "wav" in mime_lower:
            output_path.parent.mkdir(parents=True, exist_ok=True)
            fd, tmp_name = tempfile.mkstemp(prefix=f".tmp.{output_path.stem}.", suffix=".wav", dir=output_path.parent)
            os.close(fd)
            tmp_path = Path(tmp_name)
            try:
                tmp_path.write_bytes(audio_bytes)
                os.replace(tmp_path, output_path)
            except BaseException:
                tmp_path.unlink(missing_ok=True)
                raise
        elif "pcm" in mime_lower or "l16" in mime_lower:
            sample_rate = _extract_sample_rate(mime_type, default=24000)
            _write_pcm_as_wav(audio_bytes, output_path, sample_rate=sample_rate)
        else:
            _convert_audio_bytes_to_wav(audio_bytes, mime_lower, output_path, ffmpeg_bin=self.ffmpeg_bin)

        elapsed = time.perf_counter() - t0
        usage = getattr(response, "usage_metadata", None)
        resource_usage: dict[str, Any] = {
            "voice_name": self.voice_name,
            "mime_type": mime_type,
            "char_count": len(text),
        }
        if usage is not None:
            for key in ("prompt_token_count", "candidates_token_count", "total_token_count"):
                val = getattr(usage, key, None)
                if val is not None:
                    resource_usage[key] = int(val)

        return ProviderResult(
            artifact_path=output_path,
            provider=self.provider_name,
            model_id=self.model_id,
            execution_time_s=elapsed,
            resource_usage=resource_usage,
            actual_cost_usd=None,
            estimated_list_price_usd=None,
            estimation_basis="Verify Gemini API tier (free vs paid) in COSTS.md",
            is_fallback=False,
        )
