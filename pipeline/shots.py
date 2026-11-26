"""Stage 3: Moving-shot video generation with caching, retries, and FFmpeg fallback."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from pipeline.cache import check_cache, compute_fingerprint, write_cache_meta
from pipeline.logging import RunLogger
from pipeline.providers.base import (
    PermanentProviderError,
    ProviderResult,
    RetryPolicy,
    VideoProvider,
    run_with_retries,
)


def run_shots(
    storyboard: dict[str, Any],
    provider: VideoProvider,
    keyframes_map: dict[str, list[Path]],
    logger: RunLogger,
    *,
    output_dir: Path = Path("outputs/shots"),
    shot_ids: set[str] | None = None,
    fallback_provider: VideoProvider | None = None,
    ai_provider: VideoProvider | None = None,
    ai_video_shots: set[str] | None = None,
    width: int = 1920,
    height: int = 1080,
    fps: int = 24,
    retry_policy: RetryPolicy | None = None,
) -> dict[str, Path]:
    """Generate or reuse cached moving video clips for each shot."""
    output_dir.mkdir(parents=True, exist_ok=True)
    results: dict[str, Path] = {}

    for shot in storyboard["shots"]:
        shot_id = shot["id"]
        kf_paths = keyframes_map.get(shot_id, [])
        if not kf_paths:
            raise PermanentProviderError(f"No keyframes available for shot '{shot_id}'")

        out_path = output_dir / f"{shot_id}.mp4"
        if shot_ids is not None and shot_id not in shot_ids and out_path.exists():
            results[shot_id] = out_path
            continue

        file_deps = {f"kf_{i}": p for i, p in enumerate(kf_paths)}
        duration_s = float(shot["duration"])
        seed = int(shot["seed"])
        camera = shot.get("camera") or {}

        active_provider = (
            ai_provider
            if (ai_provider is not None and ai_video_shots and shot_id in ai_video_shots)
            else provider
        )
        active_fallback = (
            provider
            if (active_provider is ai_provider and fallback_provider is None)
            else fallback_provider
        )

        def _fingerprint_for(prov: VideoProvider) -> str:
            return compute_fingerprint(
                {
                    "stage": "shots",
                    "provider": prov.provider_name,
                    "model_id": prov.model_id,
                    "shot_id": shot_id,
                    "motion_prompt": shot["motion_prompt"],
                    "duration_s": duration_s,
                    "seed": seed,
                    "width": width,
                    "height": height,
                    "fps": fps,
                    "camera": camera,
                },
                file_deps=file_deps,
            )

        primary_fp = _fingerprint_for(active_provider)
        active_fp = primary_fp
        cached_prov = active_provider
        cached = check_cache(out_path, primary_fp)

        if cached is not None:
            logger.log(
                stage="shots",
                shot_id=shot_id,
                provider=cached_prov.provider_name,
                model_id=cached_prov.model_id,
                execution_status="cached",
                success=True,
                input_fingerprint=active_fp,
                prompt=shot["motion_prompt"],
                parameters={"duration_s": duration_s, "width": width, "height": height, "fps": fps, "camera": camera},
                seed=seed,
                execution_time_s=0.0,
                actual_cost_usd=0.0,
                estimated_list_price_usd=0.0,
                estimation_basis="Cache hit (no video generation invocation)",
                output_path=out_path,
            )
            results[shot_id] = out_path
            continue

        try:
            res: ProviderResult
            res, retry_count, _errors = run_with_retries(
                lambda ap=active_provider: ap.generate_shot(
                    shot_id=shot_id,
                    keyframe_paths=kf_paths,
                    motion_prompt=shot["motion_prompt"],
                    duration_s=duration_s,
                    seed=seed,
                    width=width,
                    height=height,
                    fps=fps,
                    camera=camera,
                    output_path=out_path,
                ),
                policy=retry_policy,
            )
            exec_status = "fallback" if res.is_fallback else "generated"
            fp_used = _fingerprint_for(active_provider)
            write_cache_meta(
                out_path,
                fingerprint=fp_used,
                stage="shots",
                provider=res.provider,
                model_id=res.model_id,
                metadata={"shot_id": shot_id, "duration_s": duration_s, "is_fallback": res.is_fallback},
            )
            logger.log(
                stage="shots",
                shot_id=shot_id,
                provider=res.provider,
                model_id=res.model_id,
                execution_status=exec_status,
                success=True,
                input_fingerprint=fp_used,
                prompt=shot["motion_prompt"],
                parameters={"duration_s": duration_s, "width": width, "height": height, "fps": fps, "camera": camera},
                seed=seed,
                execution_time_s=res.execution_time_s,
                resource_usage=res.resource_usage,
                actual_cost_usd=res.actual_cost_usd,
                estimated_list_price_usd=res.estimated_list_price_usd,
                estimation_basis=res.estimation_basis,
                retry_count=retry_count,
                output_path=out_path,
            )
            results[shot_id] = out_path
        except PermanentProviderError as primary_exc:
            logger.log(
                stage="shots",
                shot_id=shot_id,
                provider=active_provider.provider_name,
                model_id=active_provider.model_id,
                execution_status="failed",
                success=False,
                input_fingerprint=primary_fp,
                prompt=shot["motion_prompt"],
                parameters={"duration_s": duration_s, "width": width, "height": height, "fps": fps},
                seed=seed,
                error=str(primary_exc),
                retry_count=retry_policy.max_retries if retry_policy else 3,
                output_path=None,
            )
            if active_fallback is None:
                raise

            fallback_fp = _fingerprint_for(active_fallback)
            if check_cache(out_path, fallback_fp) is not None:
                logger.log(
                    stage="shots",
                    shot_id=shot_id,
                    provider=active_fallback.provider_name,
                    model_id=active_fallback.model_id,
                    execution_status="cached",
                    success=True,
                    input_fingerprint=fallback_fp,
                    prompt=shot["motion_prompt"],
                    parameters={"duration_s": duration_s, "width": width, "height": height, "fps": fps, "camera": camera},
                    seed=seed,
                    execution_time_s=0.0,
                    actual_cost_usd=0.0,
                    estimated_list_price_usd=0.0,
                    estimation_basis="Fallback cache hit after primary video provider failure",
                    output_path=out_path,
                )
                results[shot_id] = out_path
                continue

            fb_res, fb_retries, _ = run_with_retries(
                lambda af=active_fallback: af.generate_shot(
                    shot_id=shot_id,
                    keyframe_paths=kf_paths,
                    motion_prompt=shot["motion_prompt"],
                    duration_s=duration_s,
                    seed=seed,
                    width=width,
                    height=height,
                    fps=fps,
                    camera=camera,
                    output_path=out_path,
                ),
                policy=retry_policy,
            )
            write_cache_meta(
                out_path,
                fingerprint=fallback_fp,
                stage="shots",
                provider=fb_res.provider,
                model_id=fb_res.model_id,
                metadata={"shot_id": shot_id, "duration_s": duration_s, "is_fallback": True},
            )
            logger.log(
                stage="shots",
                shot_id=shot_id,
                provider=fb_res.provider,
                model_id=fb_res.model_id,
                execution_status="fallback",
                success=True,
                input_fingerprint=fallback_fp,
                prompt=shot["motion_prompt"],
                parameters={"duration_s": duration_s, "width": width, "height": height, "fps": fps, "camera": camera},
                seed=seed,
                execution_time_s=fb_res.execution_time_s,
                resource_usage=fb_res.resource_usage,
                actual_cost_usd=fb_res.actual_cost_usd,
                estimated_list_price_usd=fb_res.estimated_list_price_usd,
                estimation_basis=fb_res.estimation_basis,
                retry_count=fb_retries,
                output_path=out_path,
            )
            results[shot_id] = out_path

    return results
