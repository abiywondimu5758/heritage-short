"""Stage 5 resumable notebook and HF Space adapter for ACE-Step music generation."""

from __future__ import annotations

import base64
import json
import os
import shutil
import subprocess
import tempfile
import time
import wave
from pathlib import Path
from typing import Any

import httpx

from pipeline.cache import atomic_write_json
from pipeline.providers.base import (
    MusicProvider,
    PermanentProviderError,
    ProviderResult,
    TransientProviderError,
)


def _read_hf_token() -> str:
    env_tok = os.getenv("HF_TOKEN", "").strip()
    if env_tok:
        return env_tok
    tok_file = Path.home() / ".cache" / "huggingface" / "token"
    if tok_file.exists():
        return tok_file.read_text(encoding="utf-8").strip()
    return ""


def _sanitize_secrets(text: str, *secrets: str) -> str:
    cleaned = text
    for s in secrets:
        if s and s in cleaned:
            cleaned = cleaned.replace(s, "[REDACTED]")
    return cleaned


def _normalize_audio_to_wav(raw_bytes: bytes, output_path: Path, ffmpeg_bin: str = "ffmpeg") -> float:
    """Validate/convert generated audio bytes into a 24 kHz 16-bit WAV and return measured duration."""
    output_path.parent.mkdir(parents=True, exist_ok=True)
    is_wav = raw_bytes[:4] == b"RIFF" and raw_bytes[8:12] == b"WAVE"
    fd_in, tmp_in_name = tempfile.mkstemp(prefix=".tmp.ace_in.", suffix=".wav" if is_wav else ".bin", dir=output_path.parent)
    fd_out, tmp_out_name = tempfile.mkstemp(prefix=f".tmp.{output_path.stem}.", suffix=".wav", dir=output_path.parent)
    os.close(fd_in)
    os.close(fd_out)
    tmp_in = Path(tmp_in_name)
    tmp_out = Path(tmp_out_name)
    try:
        tmp_in.write_bytes(raw_bytes)
        proc = subprocess.run(
            [ffmpeg_bin, "-y", "-i", str(tmp_in), "-ar", "24000", "-ac", "1", "-c:a", "pcm_s16le", str(tmp_out)],
            capture_output=True,
            text=True,
            check=False,
        )
        if proc.returncode != 0:
            raise PermanentProviderError(f"FFmpeg WAV normalization failed for ACE-Step output: {proc.stderr[-400:]}")
        with wave.open(str(tmp_out), "rb") as wf:
            dur = wf.getnframes() / float(wf.getframerate())
        os.replace(tmp_out, output_path)
        return round(dur, 3)
    except BaseException:
        tmp_out.unlink(missing_ok=True)
        raise
    finally:
        tmp_in.unlink(missing_ok=True)


class AceStepMusicProvider(MusicProvider):
    """Resumable notebook/HF-Space adapter for ACE-Step instrumental music generation."""

    provider_name = "ace_step"

    def __init__(
        self,
        manifest_path: Path = Path("outputs/music/ace_step_manifest.json"),
        artifacts_dir: Path = Path("outputs/music/ace_step_artifacts"),
        model_id: str | None = None,
        space_host: str | None = None,
        use_hf_space: bool = True,
        infer_steps: int = 8,
        guidance_scale: float = 7.0,
        ffmpeg_bin: str = "ffmpeg",
        client: httpx.Client | None = None,
    ) -> None:
        self.manifest_path = manifest_path
        self.artifacts_dir = artifacts_dir
        self.space_host = space_host or os.getenv("ACE_STEP_SPACE_HOST", "https://victor-ace-step-jam.hf.space")
        self.model_id = model_id or os.getenv("ACE_STEP_MODEL_ID", "ACE-Step/Ace-Step (victor/ace-step-jam)")
        self.use_hf_space = use_hf_space
        self.infer_steps = infer_steps
        self.guidance_scale = guidance_scale
        self.ffmpeg_bin = ffmpeg_bin
        self._client = client

    def _load_manifest(self) -> dict[str, Any]:
        if self.manifest_path.exists():
            return json.loads(self.manifest_path.read_text(encoding="utf-8"))
        return {"model_id": self.model_id, "candidates": {}}

    def _invoke_hf_space(
        self,
        *,
        prompt: str,
        duration_s: float,
        seed: int,
        bpm: int,
        token: str,
    ) -> bytes:
        headers = {"Authorization": f"Bearer {token}"} if token else {}
        enriched_prompt = f"{prompt}, {bpm} BPM, pure instrumental, no vocals"
        payload = {
            "data": [
                enriched_prompt,
                "[inst]",
                float(duration_s),
                int(self.infer_steps),
                float(self.guidance_scale),
                int(seed),
                "",
                0.8,
            ]
        }
        client = self._client or httpx.Client(timeout=240.0)
        close_after = self._client is None
        try:
            post_resp = client.post(f"{self.space_host}/gradio_api/call/generate", json=payload, headers=headers)
            if post_resp.status_code in {408, 429, 500, 502, 503, 504}:
                raise TransientProviderError(_sanitize_secrets(f"ACE-Step Space HTTP {post_resp.status_code}", token))
            if post_resp.status_code >= 400:
                raise PermanentProviderError(_sanitize_secrets(f"ACE-Step Space HTTP {post_resp.status_code}: {post_resp.text[:300]}", token))
            event_id = post_resp.json().get("event_id")
            if not event_id:
                raise PermanentProviderError("ACE-Step Space did not return event_id")

            result_item: Any = None
            last_event = ""
            with client.stream("GET", f"{self.space_host}/gradio_api/call/generate/{event_id}", headers=headers) as stream:
                for line in stream.iter_lines():
                    if line.startswith("event:"):
                        last_event = line.split(":", 1)[1].strip()
                    elif line.startswith("data:") and last_event == "complete":
                        parsed = json.loads(line.split(":", 1)[1].strip())
                        result_item = parsed[0] if isinstance(parsed, list) and parsed else parsed
                    elif line.startswith("data:") and last_event == "error":
                        raise TransientProviderError(f"ACE-Step Space returned error event: {line[:200]}")

            if isinstance(result_item, str) and result_item.startswith("data:audio"):
                _, b64 = result_item.split(",", 1)
                return base64.b64decode(b64)
            if isinstance(result_item, dict) and result_item.get("url"):
                dl = client.get(result_item["url"], headers=headers)
                if dl.status_code != 200:
                    raise TransientProviderError(f"Failed downloading ACE-Step audio: HTTP {dl.status_code}")
                return dl.content
            raise PermanentProviderError(f"Unexpected ACE-Step Space output payload: {str(result_item)[:200]}")
        except httpx.HTTPError as exc:
            raise TransientProviderError(_sanitize_secrets(f"Network error calling ACE-Step Space: {exc}", token)) from exc
        finally:
            if close_after:
                client.close()

    def generate_candidate(
        self,
        *,
        candidate_index: int,
        prompt: str,
        duration_s: float,
        seed: int,
        bpm: int,
        mood: str,
        output_path: Path,
    ) -> ProviderResult:
        t0 = time.perf_counter()
        manifest = self._load_manifest()
        key = f"candidate_{candidate_index}"
        entry = manifest.setdefault("candidates", {}).get(key)

        if entry and entry.get("status") == "completed" and entry.get("seed") == seed:
            src = Path(entry.get("artifact_path", ""))
            if src.exists() and src.stat().st_size > 0:
                output_path.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(src, output_path)
                return ProviderResult(
                    artifact_path=output_path,
                    provider=self.provider_name,
                    model_id=self.model_id,
                    execution_time_s=time.perf_counter() - t0,
                    resource_usage={"gpu_minutes": entry.get("gpu_minutes"), "bpm": bpm, "infer_steps": self.infer_steps},
                    actual_cost_usd=0.0,
                    estimated_list_price_usd=entry.get("estimated_list_price_usd"),
                    estimation_basis="ACE-Step manifest artifact reuse",
                    is_fallback=False,
                )

        token = _read_hf_token()
        if self.use_hf_space and token:
            raw_bytes = self._invoke_hf_space(
                prompt=prompt,
                duration_s=duration_s,
                seed=seed,
                bpm=bpm,
                token=token,
            )
            artifact_wav = self.artifacts_dir / f"{key}.wav"
            measured_dur = _normalize_audio_to_wav(raw_bytes, artifact_wav, ffmpeg_bin=self.ffmpeg_bin)
            output_path.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(artifact_wav, output_path)
            elapsed = time.perf_counter() - t0
            gpu_mins = round(elapsed / 60.0, 4)

            manifest["candidates"][key] = {
                "candidate_index": candidate_index,
                "status": "completed",
                "model_id": self.model_id,
                "space_host": self.space_host,
                "prompt": prompt,
                "duration_s": measured_dur,
                "seed": seed,
                "bpm": bpm,
                "mood": mood,
                "infer_steps": self.infer_steps,
                "guidance_scale": self.guidance_scale,
                "gpu_minutes": gpu_mins,
                "artifact_path": str(artifact_wav),
            }
            atomic_write_json(self.manifest_path, manifest)

            return ProviderResult(
                artifact_path=output_path,
                provider=self.provider_name,
                model_id=self.model_id,
                execution_time_s=elapsed,
                resource_usage={
                    "audio_duration_s": measured_dur,
                    "bpm": bpm,
                    "infer_steps": self.infer_steps,
                    "guidance_scale": self.guidance_scale,
                    "gpu_minutes": gpu_mins,
                    "hf_zerogpu_space": self.space_host,
                },
                actual_cost_usd=0.0,
                estimated_list_price_usd=None,
                estimation_basis="Hugging Face ZeroGPU Space free execution (ACE-Step)",
                is_fallback=False,
            )

        manifest["candidates"][key] = {
            "candidate_index": candidate_index,
            "status": "pending",
            "model_id": self.model_id,
            "prompt": prompt,
            "duration_s": duration_s,
            "seed": seed,
            "bpm": bpm,
            "mood": mood,
            "artifact_path": str(self.artifacts_dir / f"{key}.wav"),
        }
        atomic_write_json(self.manifest_path, manifest)

        raise TransientProviderError(
            f"ACE-Step candidate {candidate_index} not yet generated. "
            f"Job written to {self.manifest_path}; run notebooks/music_generation.ipynb or authenticate HF_TOKEN."
        )
