"""Phase C character/style reference generation and visual contact-sheet builder."""

from __future__ import annotations

import os
import tempfile
from pathlib import Path
from typing import Any

from PIL import Image, ImageDraw, ImageFont

from pipeline.cache import check_cache, compute_fingerprint, write_cache_meta
from pipeline.logging import RunLogger
from pipeline.providers.base import (
    ImageProvider,
    PermanentProviderError,
    ProviderResult,
    RetryPolicy,
    run_with_retries,
)


def _load_font(size: int) -> ImageFont.ImageFont | ImageFont.FreeTypeFont:
    for path in (
        "/System/Library/Fonts/Helvetica.ttc",
        "/System/Library/Fonts/Supplemental/Arial.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    ):
        if Path(path).exists():
            try:
                return ImageFont.truetype(path, size=size)
            except OSError:
                continue
    return ImageFont.load_default()


def build_contact_sheet(
    items: list[tuple[str, Path]],
    output_path: Path,
    *,
    columns: int = 3,
    thumb_size: tuple[int, int] = (512, 512),
    title: str = "Heritage Short — Visual Review Contact Sheet",
) -> Path:
    """Create a labeled grid contact sheet PNG from generated reference or keyframe images."""
    if not items:
        raise PermanentProviderError("Cannot build contact sheet with zero images.")

    cols = max(1, min(columns, len(items)))
    rows = (len(items) + cols - 1) // cols
    pad = 24
    header_h = 64
    label_h = 44
    cell_w, cell_h = thumb_size
    canvas_w = pad + cols * (cell_w + pad)
    canvas_h = header_h + pad + rows * (cell_h + label_h + pad)

    canvas = Image.new("RGB", (canvas_w, canvas_h), color=(20, 18, 22))
    draw = ImageDraw.Draw(canvas)
    title_font = _load_font(24)
    label_font = _load_font(18)

    draw.text((pad, 20), title, fill=(235, 195, 110), font=title_font)

    for idx, (label, img_path) in enumerate(items):
        row = idx // cols
        col = idx % cols
        x0 = pad + col * (cell_w + pad)
        y0 = header_h + pad + row * (cell_h + label_h + pad)

        with Image.open(img_path) as src:
            thumb = src.convert("RGB").copy()
            thumb.thumbnail((cell_w, cell_h), Image.Resampling.LANCZOS)

        offset_x = x0 + (cell_w - thumb.width) // 2
        offset_y = y0 + (cell_h - thumb.height) // 2
        draw.rectangle((x0 - 2, y0 - 2, x0 + cell_w + 2, y0 + cell_h + 2), outline=(90, 82, 74), width=2)
        canvas.paste(thumb, (offset_x, offset_y))
        draw.text((x0 + 4, y0 + cell_h + 10), label[:52], fill=(235, 230, 220), font=label_font)

    output_path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix=f".tmp.{output_path.stem}.", suffix=".png", dir=output_path.parent)
    os.close(fd)
    tmp_path = Path(tmp_name)
    try:
        canvas.save(tmp_path, format="PNG")
        os.replace(tmp_path, output_path)
    except BaseException:
        tmp_path.unlink(missing_ok=True)
        raise
    return output_path


def run_references(
    storyboard: dict[str, Any],
    provider: ImageProvider,
    logger: RunLogger,
    *,
    output_dir: Path = Path("outputs/references"),
    width: int = 1024,
    height: int = 1024,
    chars_only: bool = False,
    retry_policy: RetryPolicy | None = None,
) -> dict[str, Any]:
    """Generate cached character reference portraits and a style reference sheet."""
    output_dir.mkdir(parents=True, exist_ok=True)
    styles = storyboard["styles"]
    primary_style_id = next(iter(styles))
    primary_style = styles[primary_style_id]
    negative_prompt = primary_style.get("negative_prompt", "")

    targets: list[dict[str, Any]] = []
    for idx, (char_id, char_def) in enumerate(storyboard["characters"].items()):
        prompt = (
            f"Character reference portrait of {char_def['name']}. "
            f"{char_def['description']} "
            f"Centered medium portrait facing slightly toward natural morning window light, clear facial features, "
            f"neutral warm Ethiopian home backdrop. "
            f"Style: {primary_style['description']}. "
            f"Palette: {primary_style.get('palette', '')}."
        )
        targets.append(
            {
                "ref_id": f"char_{char_id}",
                "label": f"Character: {char_id}",
                "filename": f"char_{char_id}.png",
                "prompt": prompt,
                "seed": 3101 + idx,
            }
        )

    style_prompt = (
        f"Reference environment and cultural objects study for an Ethiopian Buna coffee ceremony: "
        f"traditional Ethiopian burnished black clay jebena with a rounded spherical belly, slender vertical neck, "
        f"curved side handle, and angled pouring spout (no kettle lid) resting on glowing charcoal embers, "
        f"small white handleless porcelain cini cups on a wooden rekebot tray, flat iron mitad roasting pan with beans, "
        f"carved wooden mukecha mortar and pestle, rising frankincense smoke, fresh green ketema grass on the floor. "
        f"Style: {primary_style['description']}. Palette: {primary_style.get('palette', '')}."
    )
    style_path = output_dir / f"style_{primary_style_id}.png"
    if not chars_only or not style_path.exists():
        targets.append(
            {
                "ref_id": f"style_{primary_style_id}",
                "label": f"Style Sheet: {primary_style_id}",
                "filename": f"style_{primary_style_id}.png",
                "prompt": style_prompt,
                "seed": 3201,
            }
        )

    generated_refs: dict[str, Path] = {}
    contact_items: list[tuple[str, Path]] = []

    for item in targets:
        ref_id = item["ref_id"]
        out_path = output_dir / item["filename"]
        fingerprint = compute_fingerprint(
            {
                "stage": "references",
                "provider": provider.provider_name,
                "model_id": provider.model_id,
                "ref_id": ref_id,
                "prompt": item["prompt"],
                "negative_prompt": negative_prompt,
                "seed": item["seed"],
                "width": width,
                "height": height,
            }
        )

        cached = check_cache(out_path, fingerprint)
        if cached is not None:
            logger.log(
                stage="references",
                shot_id=ref_id,
                provider=provider.provider_name,
                model_id=provider.model_id,
                execution_status="cached",
                success=True,
                input_fingerprint=fingerprint,
                prompt=item["prompt"],
                parameters={"width": width, "height": height},
                seed=item["seed"],
                execution_time_s=0.0,
                actual_cost_usd=0.0,
                estimated_list_price_usd=0.0,
                estimation_basis="Cache hit (reference image unchanged)",
                output_path=out_path,
            )
            generated_refs[ref_id] = out_path
            contact_items.append((item["label"], out_path))
            continue

        try:
            res: ProviderResult
            res, retry_count, _ = run_with_retries(
                lambda p_txt=item["prompt"], s=item["seed"], out=out_path, r_id=ref_id: provider.generate_keyframe(
                    shot_id=r_id,
                    prompt=p_txt,
                    negative_prompt=negative_prompt,
                    seed=s,
                    width=width,
                    height=height,
                    output_path=out,
                ),
                policy=retry_policy,
            )
            write_cache_meta(
                out_path,
                fingerprint=fingerprint,
                stage="references",
                provider=res.provider,
                model_id=res.model_id,
                metadata={"ref_id": ref_id, "seed": item["seed"]},
            )
            logger.log(
                stage="references",
                shot_id=ref_id,
                provider=res.provider,
                model_id=res.model_id,
                execution_status="generated",
                success=True,
                input_fingerprint=fingerprint,
                prompt=item["prompt"],
                parameters={"width": width, "height": height},
                seed=item["seed"],
                execution_time_s=res.execution_time_s,
                resource_usage=res.resource_usage,
                actual_cost_usd=res.actual_cost_usd,
                estimated_list_price_usd=res.estimated_list_price_usd,
                estimation_basis=res.estimation_basis,
                retry_count=retry_count,
                output_path=out_path,
            )
            generated_refs[ref_id] = out_path
            contact_items.append((item["label"], out_path))
        except PermanentProviderError as exc:
            logger.log(
                stage="references",
                shot_id=ref_id,
                provider=provider.provider_name,
                model_id=provider.model_id,
                execution_status="failed",
                success=False,
                input_fingerprint=fingerprint,
                prompt=item["prompt"],
                parameters={"width": width, "height": height},
                seed=item["seed"],
                error=str(exc),
                retry_count=retry_policy.max_retries if retry_policy else 3,
                output_path=None,
            )
            raise

    if chars_only and style_path.exists():
        generated_refs[f"style_{primary_style_id}"] = style_path
        contact_items.append((f"Style Sheet: {primary_style_id}", style_path))

    contact_sheet_path = build_contact_sheet(
        contact_items,
        output_dir / "reference_sheet.png",
        columns=3,
        title=f"{storyboard['project_id']} — Character & Style References",
    )
    return {
        "references": generated_refs,
        "contact_sheet": contact_sheet_path,
    }
