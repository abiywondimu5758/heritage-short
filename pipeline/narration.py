"""Stage 4: Amharic narration synthesis, pronunciation overrides, and duration-measured SRT subtitles."""

from __future__ import annotations

import json
import subprocess
import wave
from pathlib import Path
from typing import Any

from pipeline.cache import atomic_write_json, atomic_write_text, check_cache, compute_fingerprint, write_cache_meta
from pipeline.logging import RunLogger
from pipeline.providers.base import (
    PermanentProviderError,
    ProviderResult,
    RetryPolicy,
    TTSProvider,
    run_with_retries,
)


def measure_audio_duration_s(audio_path: Path, ffprobe_bin: str = "ffprobe") -> float:
    """Measure exact audio duration in seconds from WAV header or FFprobe."""
    if not audio_path.exists():
        raise PermanentProviderError(f"Narration audio not found: {audio_path}")
    if audio_path.suffix.lower() == ".wav":
        try:
            with wave.open(str(audio_path), "rb") as wf:
                frames = wf.getnframes()
                rate = wf.getframerate()
                if rate > 0:
                    return round(frames / float(rate), 3)
        except wave.Error:
            pass

    proc = subprocess.run(
        [
            ffprobe_bin,
            "-v",
            "error",
            "-show_entries",
            "format=duration",
            "-of",
            "default=noprint_wrappers=1:nokey=1",
            str(audio_path),
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    if proc.returncode != 0 or not proc.stdout.strip():
        raise PermanentProviderError(f"Unable to measure audio duration for {audio_path}: {proc.stderr}")
    return round(float(proc.stdout.strip()), 3)


def apply_pronunciation_overrides(text: str, overrides: dict[str, str] | None) -> str:
    """Apply per-shot pronunciation replacements while leaving displayed text intact."""
    if not overrides:
        return text
    updated = text
    for src, replacement in overrides.items():
        updated = updated.replace(src, replacement)
    return updated


def format_srt_timestamp(seconds: float) -> str:
    """Format seconds as SRT timestamp HH:MM:SS,mmm."""
    total_ms = max(0, int(round(seconds * 1000)))
    hours, rem = divmod(total_ms, 3_600_000)
    minutes, rem = divmod(rem, 60_000)
    secs, ms = divmod(rem, 1000)
    return f"{hours:02d}:{minutes:02d}:{secs:02d},{ms:03d}"


def build_subtitles_srt(
    storyboard: dict[str, Any],
    durations_s: dict[str, float],
    *,
    manual_overrides: dict[str, dict[str, float]] | None = None,
    default_lead_in_s: float = 0.2,
) -> tuple[str, list[dict[str, Any]]]:
    """Generate SRT subtitles timed strictly from measured narration clip durations and optional manual overrides."""
    srt_blocks: list[str] = []
    approved_entries: list[dict[str, Any]] = []
    timeline_cursor = 0.0

    for idx, shot in enumerate(storyboard["shots"], start=1):
        shot_id = shot["id"]
        shot_dur = float(shot["duration"])
        narration_obj = shot["narration"]
        actual_dur = durations_s[shot_id]

        # Priority: external manual_overrides > inline shot subtitle_timing_override > measured duration
        override = (manual_overrides or {}).get(shot_id) or narration_obj.get("subtitle_timing_override") or {}
        offset_s = float(override.get("offset_s", default_lead_in_s))
        max_avail = max(0.2, shot_dur - offset_s - 0.05)
        sub_dur = float(override.get("duration_s", min(actual_dur, max_avail)))

        start_s = timeline_cursor + offset_s
        end_s = min(timeline_cursor + shot_dur - 0.05, start_s + sub_dur)
        if end_s <= start_s:
            end_s = start_s + 0.5

        english_text = narration_obj["english_subtitle"].strip()
        srt_blocks.append(
            f"{idx}\n{format_srt_timestamp(start_s)} --> {format_srt_timestamp(end_s)}\n{english_text}\n"
        )
        approved_entries.append(
            {
                "index": idx,
                "shot_id": shot_id,
                "amharic": narration_obj["amharic"],
                "english_subtitle": english_text,
                "measured_narration_duration_s": actual_dur,
                "subtitle_start_s": round(start_s, 3),
                "subtitle_end_s": round(end_s, 3),
                "manual_override_applied": bool(override),
            }
        )
        timeline_cursor += shot_dur

    return "\n".join(srt_blocks) + "\n", approved_entries


def run_narration(
    storyboard: dict[str, Any],
    provider: TTSProvider,
    logger: RunLogger,
    *,
    output_dir: Path = Path("outputs/narration"),
    shot_ids: set[str] | None = None,
    timing_overrides_path: Path | None = None,
    ffprobe_bin: str = "ffprobe",
    retry_policy: RetryPolicy | None = None,
) -> dict[str, Any]:
    """Generate per-shot Amharic narration clips, approved English subtitles, and measured SRT."""
    output_dir.mkdir(parents=True, exist_ok=True)
    clips: dict[str, Path] = {}
    durations_s: dict[str, float] = {}

    for shot in storyboard["shots"]:
        shot_id = shot["id"]
        narration_obj = shot["narration"]
        amharic_text = narration_obj["amharic"]
        overrides = narration_obj.get("pronunciation_overrides")
        spoken_text = apply_pronunciation_overrides(amharic_text, overrides)
        notes = narration_obj.get("pronunciation_notes")
        shot_duration = float(shot["duration"])
        seed = int(narration_obj.get("seed", shot["seed"]))

        out_path = output_dir / f"{shot_id}.wav"
        if shot_ids is not None and shot_id not in shot_ids and out_path.exists():
            clips[shot_id] = out_path
            durations_s[shot_id] = measure_audio_duration_s(out_path, ffprobe_bin=ffprobe_bin)
            continue

        fp_payload: dict[str, Any] = {
            "stage": "narration",
            "provider": provider.provider_name,
            "model_id": provider.model_id,
            "shot_id": shot_id,
            "amharic": amharic_text,
            "spoken_text": spoken_text,
            "pronunciation_notes": notes,
            "pronunciation_overrides": overrides or {},
            "seed": seed,
        }
        if getattr(provider, "uses_target_duration", True):
            fp_payload["target_max_duration_s"] = shot_duration
        fingerprint = compute_fingerprint(fp_payload)

        cached = check_cache(out_path, fingerprint)
        if cached is not None:
            actual_dur = measure_audio_duration_s(out_path, ffprobe_bin=ffprobe_bin)
            logger.log(
                stage="narration",
                shot_id=shot_id,
                provider=provider.provider_name,
                model_id=provider.model_id,
                execution_status="cached",
                success=True,
                input_fingerprint=fingerprint,
                prompt=spoken_text,
                parameters={"target_max_duration_s": shot_duration},
                seed=seed,
                execution_time_s=0.0,
                resource_usage={"audio_duration_s": actual_dur},
                actual_cost_usd=0.0,
                estimated_list_price_usd=0.0,
                estimation_basis="Cache hit (no TTS invocation)",
                output_path=out_path,
            )
            clips[shot_id] = out_path
            durations_s[shot_id] = actual_dur
            continue

        try:
            res: ProviderResult
            res, retry_count, _ = run_with_retries(
                lambda s_id=shot_id, txt=spoken_text, max_d=shot_duration, s=seed, p=out_path, n=notes: provider.synthesize(
                    shot_id=s_id,
                    text=txt,
                    target_max_duration_s=max_d,
                    seed=s,
                    output_path=p,
                    pronunciation_notes=n,
                ),
                policy=retry_policy,
            )
            actual_dur = measure_audio_duration_s(out_path, ffprobe_bin=ffprobe_bin)
            write_cache_meta(
                out_path,
                fingerprint=fingerprint,
                stage="narration",
                provider=res.provider,
                model_id=res.model_id,
                metadata={"shot_id": shot_id, "measured_duration_s": actual_dur},
            )
            logger.log(
                stage="narration",
                shot_id=shot_id,
                provider=res.provider,
                model_id=res.model_id,
                execution_status="generated",
                success=True,
                input_fingerprint=fingerprint,
                prompt=spoken_text,
                parameters={"target_max_duration_s": shot_duration},
                seed=seed,
                execution_time_s=res.execution_time_s,
                resource_usage={**res.resource_usage, "measured_duration_s": actual_dur},
                actual_cost_usd=res.actual_cost_usd,
                estimated_list_price_usd=res.estimated_list_price_usd,
                estimation_basis=res.estimation_basis,
                retry_count=retry_count,
                output_path=out_path,
            )
            clips[shot_id] = out_path
            durations_s[shot_id] = actual_dur
        except PermanentProviderError as exc:
            logger.log(
                stage="narration",
                shot_id=shot_id,
                provider=provider.provider_name,
                model_id=provider.model_id,
                execution_status="failed",
                success=False,
                input_fingerprint=fingerprint,
                prompt=spoken_text,
                parameters={"target_max_duration_s": shot_duration},
                seed=seed,
                error=str(exc),
                retry_count=retry_policy.max_retries if retry_policy else 3,
                output_path=None,
            )
            raise

    overrides_map: dict[str, dict[str, float]] | None = None
    overrides_file = timing_overrides_path or (output_dir / "timing_overrides.json")
    if overrides_file.exists():
        overrides_map = json.loads(overrides_file.read_text(encoding="utf-8"))

    srt_content, approved_entries = build_subtitles_srt(
        storyboard,
        durations_s,
        manual_overrides=overrides_map,
    )
    srt_path = output_dir / "subtitles.srt"
    approved_path = output_dir / "subtitles_approved.json"
    atomic_write_text(srt_path, srt_content)
    atomic_write_json(approved_path, {"project_id": storyboard["project_id"], "entries": approved_entries})

    return {
        "clips": clips,
        "durations_s": durations_s,
        "srt_path": srt_path,
        "approved_subtitles_path": approved_path,
    }
