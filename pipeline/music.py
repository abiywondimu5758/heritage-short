"""Stage 5: Instrumental music candidate generation and approved candidate selection."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from pipeline.cache import atomic_write_json, check_cache, compute_fingerprint, write_cache_meta
from pipeline.logging import RunLogger
from pipeline.providers.base import (
    MusicProvider,
    PermanentProviderError,
    ProviderResult,
    RetryPolicy,
    run_with_retries,
)


def run_music(
    storyboard: dict[str, Any],
    provider: MusicProvider,
    logger: RunLogger,
    *,
    total_duration_s: float,
    output_dir: Path = Path("outputs/music"),
    select_candidate: int | None = None,
    approved_by_user: bool = False,
    retry_policy: RetryPolicy | None = None,
) -> dict[str, Any]:
    """Generate instrumental music candidates and maintain selection metadata."""
    output_dir.mkdir(parents=True, exist_ok=True)
    music_cfg = storyboard["music"]
    prompt = music_cfg["prompt"]
    base_seed = int(music_cfg["seed"])
    bpm = int(music_cfg.get("bpm", 80))
    mood = str(music_cfg.get("mood", "reflective"))
    num_candidates = int(music_cfg.get("candidates", 3))

    candidate_records: list[dict[str, Any]] = []
    for idx in range(num_candidates):
        cand_seed = base_seed + idx
        out_path = output_dir / f"candidate_{idx}.wav"
        fingerprint = compute_fingerprint(
            {
                "stage": "music",
                "provider": provider.provider_name,
                "model_id": provider.model_id,
                "candidate_index": idx,
                "prompt": prompt,
                "seed": cand_seed,
                "bpm": bpm,
                "mood": mood,
                "duration_s": round(total_duration_s, 3),
            }
        )

        cached = check_cache(out_path, fingerprint)
        if cached is not None:
            logger.log(
                stage="music",
                shot_id=None,
                provider=provider.provider_name,
                model_id=provider.model_id,
                execution_status="cached",
                success=True,
                input_fingerprint=fingerprint,
                prompt=prompt,
                parameters={"candidate_index": idx, "bpm": bpm, "mood": mood, "duration_s": total_duration_s},
                seed=cand_seed,
                execution_time_s=0.0,
                actual_cost_usd=0.0,
                estimated_list_price_usd=0.0,
                estimation_basis="Cache hit (no music generation invocation)",
                output_path=out_path,
            )
            candidate_records.append(
                {
                    "index": idx,
                    "seed": cand_seed,
                    "path": str(out_path),
                    "provider": provider.provider_name,
                    "model_id": provider.model_id,
                }
            )
            continue

        try:
            res: ProviderResult
            res, retry_count, _ = run_with_retries(
                lambda i=idx, s=cand_seed, p=out_path: provider.generate_candidate(
                    candidate_index=i,
                    prompt=prompt,
                    duration_s=total_duration_s,
                    seed=s,
                    bpm=bpm,
                    mood=mood,
                    output_path=p,
                ),
                policy=retry_policy,
            )
            write_cache_meta(
                out_path,
                fingerprint=fingerprint,
                stage="music",
                provider=res.provider,
                model_id=res.model_id,
                metadata={"candidate_index": idx, "seed": cand_seed, "bpm": bpm, "duration_s": total_duration_s},
            )
            logger.log(
                stage="music",
                shot_id=None,
                provider=res.provider,
                model_id=res.model_id,
                execution_status="generated",
                success=True,
                input_fingerprint=fingerprint,
                prompt=prompt,
                parameters={"candidate_index": idx, "bpm": bpm, "mood": mood, "duration_s": total_duration_s},
                seed=cand_seed,
                execution_time_s=res.execution_time_s,
                resource_usage=res.resource_usage,
                actual_cost_usd=res.actual_cost_usd,
                estimated_list_price_usd=res.estimated_list_price_usd,
                estimation_basis=res.estimation_basis,
                retry_count=retry_count,
                output_path=out_path,
            )
            candidate_records.append(
                {
                    "index": idx,
                    "seed": cand_seed,
                    "path": str(out_path),
                    "provider": res.provider,
                    "model_id": res.model_id,
                }
            )
        except PermanentProviderError as exc:
            logger.log(
                stage="music",
                shot_id=None,
                provider=provider.provider_name,
                model_id=provider.model_id,
                execution_status="failed",
                success=False,
                input_fingerprint=fingerprint,
                prompt=prompt,
                parameters={"candidate_index": idx, "bpm": bpm, "mood": mood, "duration_s": total_duration_s},
                seed=cand_seed,
                error=str(exc),
                retry_count=retry_policy.max_retries if retry_policy else 3,
                output_path=None,
            )
            raise

    selection_path = output_dir / "selection.json"
    selected_idx = 0
    user_approved_flag = approved_by_user

    if select_candidate is not None:
        if not (0 <= select_candidate < len(candidate_records)):
            raise PermanentProviderError(
                f"Invalid music candidate index {select_candidate}; expected 0..{len(candidate_records) - 1}"
            )
        selected_idx = select_candidate
    elif selection_path.exists():
        existing = json.loads(selection_path.read_text(encoding="utf-8"))
        prev_idx = int(existing.get("selected_index", 0))
        if 0 <= prev_idx < len(candidate_records):
            selected_idx = prev_idx
            user_approved_flag = bool(existing.get("approved_by_user", False))

    chosen = candidate_records[selected_idx]
    selection_record = {
        "selected_index": selected_idx,
        "approved_by_user": user_approved_flag,
        "provider": chosen["provider"],
        "model_id": chosen["model_id"],
        "prompt": prompt,
        "seed": chosen["seed"],
        "bpm": bpm,
        "mood": mood,
        "duration_s": round(total_duration_s, 3),
        "artifact_path": chosen["path"],
        "candidates": candidate_records,
    }
    atomic_write_json(selection_path, selection_record)

    return {
        "candidates": [Path(c["path"]) for c in candidate_records],
        "selected_path": Path(chosen["path"]),
        "selection_path": selection_path,
        "selection": selection_record,
    }
