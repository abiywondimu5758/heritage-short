"""Stage 2: Keyframe generation with deterministic content-addressed caching."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from pipeline.cache import check_cache, compute_fingerprint, write_cache_meta
from pipeline.logging import RunLogger
from pipeline.providers.base import (
    ImageProvider,
    PermanentProviderError,
    ProviderResult,
    RetryPolicy,
    run_with_retries,
)


def build_keyframe_prompt(storyboard: dict[str, Any], shot: dict[str, Any]) -> tuple[str, str, list[Path], dict[str, Path]]:
    """Assemble full visual prompt, negative prompt, and reference image dependencies for a shot."""
    style = storyboard["styles"][shot["style_ref"]]
    characters = storyboard["characters"]

    char_descriptions: list[str] = []
    ref_images: list[Path] = []
    file_deps: dict[str, Path] = {}

    char_refs = shot.get("character_refs", [])
    extra_ref_imgs = [Path(p) for p in shot.get("reference_images", [])]
    attached_refs: list[tuple[str, Path]] = []
    for char_id in char_refs:
        char_def = characters[char_id]
        ref_img = char_def.get("reference_image")
        if ref_img:
            ref_path = Path(ref_img)
            ref_images.append(ref_path)
            file_deps[f"char_ref_{char_id}"] = ref_path
            attached_refs.append((char_def["name"], ref_path))

    for idx, extra_path in enumerate(extra_ref_imgs):
        ref_images.append(extra_path)
        file_deps[f"shot_ref_{idx}"] = extra_path
        attached_refs.append((f"shot_reference_{idx}", extra_path))

    total_refs = len(attached_refs)
    slot_idx = 0
    for char_id in char_refs:
        char_def = characters[char_id]
        if char_def.get("reference_image"):
            ref_slot = "input_image" if total_refs == 1 else f"input_image_{slot_idx}"
            slot_idx += 1
            char_descriptions.append(
                f"{char_def['name']} (match exact face, hair, and clothing from {ref_slot}): {char_def['description']}"
            )
        else:
            char_descriptions.append(f"{char_def['name']}: {char_def['description']}")

    parts = [shot["visual_prompt"]]
    if extra_ref_imgs:
        extra_slots = [
            "input_image" if total_refs == 1 else f"input_image_{slot_idx + i}"
            for i in range(len(extra_ref_imgs))
        ]
        parts.append(
            f"Reference object/scene continuity: match the vessel and visual appearance from {', '.join(extra_slots)}."
        )
    parts.append(f"Style: {style['description']}")
    if style.get("palette"):
        parts.append(f"Palette: {style['palette']}")
    if char_descriptions:
        parts.append("Characters: " + " | ".join(char_descriptions))

    full_prompt = "\n".join(parts)
    negative_prompt = style.get("negative_prompt", "")
    return full_prompt, negative_prompt, ref_images, file_deps


def run_keyframes(
    storyboard: dict[str, Any],
    provider: ImageProvider,
    logger: RunLogger,
    *,
    output_dir: Path = Path("outputs/keyframes"),
    shot_ids: set[str] | None = None,
    width: int = 1920,
    height: int = 1080,
    retry_policy: RetryPolicy | None = None,
) -> dict[str, list[Path]]:
    """Generate or reuse cached keyframes for storyboard shots."""
    output_dir.mkdir(parents=True, exist_ok=True)
    results: dict[str, list[Path]] = {}

    for shot in storyboard["shots"]:
        shot_id = shot["id"]
        kf_count = int(shot.get("keyframe_count", 1))
        full_prompt, negative_prompt, ref_images, file_deps = build_keyframe_prompt(storyboard, shot)

        shot_paths: list[Path] = []
        for kf_idx in range(kf_count):
            kf_seed = int(shot["seed"]) + kf_idx
            out_path = output_dir / f"{shot_id}_kf{kf_idx}.png"

            if shot_ids is not None and shot_id not in shot_ids:
                if out_path.exists():
                    shot_paths.append(out_path)
                    continue
                # If filtering to a specific shot and another shot is missing, still generate missing dependency.

            payload = {
                "stage": "keyframes",
                "provider": provider.provider_name,
                "model_id": provider.model_id,
                "shot_id": shot_id,
                "keyframe_index": kf_idx,
                "prompt": full_prompt,
                "negative_prompt": negative_prompt,
                "seed": kf_seed,
                "width": width,
                "height": height,
            }
            fingerprint = compute_fingerprint(payload, file_deps=file_deps)

            cached = check_cache(out_path, fingerprint)
            if cached is not None:
                logger.log(
                    stage="keyframes",
                    shot_id=shot_id,
                    provider=provider.provider_name,
                    model_id=provider.model_id,
                    execution_status="cached",
                    success=True,
                    input_fingerprint=fingerprint,
                    prompt=full_prompt,
                    parameters={"width": width, "height": height, "keyframe_index": kf_idx},
                    seed=kf_seed,
                    execution_time_s=0.0,
                    actual_cost_usd=0.0,
                    estimated_list_price_usd=0.0,
                    estimation_basis="Cache hit (no model invocation)",
                    output_path=out_path,
                )
                shot_paths.append(out_path)
                continue

            try:
                res: ProviderResult
                res, retry_count, _errors = run_with_retries(
                    lambda idx=kf_idx, s=kf_seed, p=out_path: provider.generate_keyframe(
                        shot_id=shot_id,
                        prompt=full_prompt,
                        negative_prompt=negative_prompt,
                        seed=s,
                        width=width,
                        height=height,
                        output_path=p,
                        reference_images=ref_images,
                        extra_params={"keyframe_index": idx},
                    ),
                    policy=retry_policy,
                )
                write_cache_meta(
                    out_path,
                    fingerprint=fingerprint,
                    stage="keyframes",
                    provider=res.provider,
                    model_id=res.model_id,
                    metadata={"shot_id": shot_id, "keyframe_index": kf_idx, "seed": kf_seed},
                )
                logger.log(
                    stage="keyframes",
                    shot_id=shot_id,
                    provider=res.provider,
                    model_id=res.model_id,
                    execution_status="generated",
                    success=True,
                    input_fingerprint=fingerprint,
                    prompt=full_prompt,
                    parameters={"width": width, "height": height, "keyframe_index": kf_idx, **res.extra},
                    seed=kf_seed,
                    execution_time_s=res.execution_time_s,
                    resource_usage=res.resource_usage,
                    actual_cost_usd=res.actual_cost_usd,
                    estimated_list_price_usd=res.estimated_list_price_usd,
                    estimation_basis=res.estimation_basis,
                    retry_count=retry_count,
                    output_path=out_path,
                )
                shot_paths.append(out_path)
            except PermanentProviderError as exc:
                logger.log(
                    stage="keyframes",
                    shot_id=shot_id,
                    provider=provider.provider_name,
                    model_id=provider.model_id,
                    execution_status="failed",
                    success=False,
                    input_fingerprint=fingerprint,
                    prompt=full_prompt,
                    parameters={"width": width, "height": height, "keyframe_index": kf_idx},
                    seed=kf_seed,
                    error=str(exc),
                    retry_count=retry_policy.max_retries if retry_policy else 3,
                    output_path=None,
                )
                raise

        results[shot_id] = shot_paths

    return results
