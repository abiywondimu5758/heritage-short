"""Stage 1: Storyboard schema and semantic validation."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from jsonschema import Draft202012Validator

DEFAULT_SCHEMA_PATH = Path("schema/storyboard.schema.json")
MIN_TOTAL_DURATION_S = 60.0
MAX_TOTAL_DURATION_S = 90.0


class StoryboardValidationError(ValueError):
    """Raised when storyboard.json fails schema or semantic validation."""


def load_json_utf8(path: Path) -> dict[str, Any]:
    """Load a UTF-8 JSON file with clear contextual errors."""
    if not path.exists():
        raise StoryboardValidationError(f"Storyboard file not found: {path}")
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise StoryboardValidationError(f"Invalid JSON in {path}: {exc}") from exc


def validate_storyboard(
    storyboard: dict[str, Any],
    schema_path: Path = DEFAULT_SCHEMA_PATH,
    *,
    base_dir: Path | None = None,
    enforce_duration_bounds: bool = True,
) -> dict[str, Any]:
    """Validate storyboard against JSON Schema, unique IDs, references, and 60-90s duration."""
    if not schema_path.exists():
        raise StoryboardValidationError(f"Schema file not found: {schema_path}")
    schema = load_json_utf8(schema_path)
    validator = Draft202012Validator(schema)
    schema_errors = sorted(validator.iter_errors(storyboard), key=lambda err: list(err.path))
    if schema_errors:
        formatted = [
            f"{'.'.join(str(p) for p in err.path) or '<root>'}: {err.message}"
            for err in schema_errors
        ]
        raise StoryboardValidationError("Schema validation failed:\n- " + "\n- ".join(formatted))

    errors: list[str] = []
    styles = storyboard["styles"]
    characters = storyboard["characters"]
    shots = storyboard["shots"]
    end_card_duration = float(storyboard["end_card"]["duration"])

    # Validate character reference images exist when provided.
    root = base_dir or Path(".")
    for char_id, char_def in characters.items():
        ref_img = char_def.get("reference_image")
        if ref_img:
            ref_path = Path(ref_img)
            if not ref_path.is_absolute():
                ref_path = root / ref_path
            if not ref_path.exists():
                errors.append(f"Character '{char_id}' reference_image not found: {ref_path}")

    # Validate unique shot IDs and references.
    seen_ids: set[str] = set()
    shots_duration = 0.0
    for idx, shot in enumerate(shots):
        shot_id = shot["id"]
        if shot_id in seen_ids:
            errors.append(f"Duplicate shot id '{shot_id}' at index {idx}")
        seen_ids.add(shot_id)

        style_ref = shot["style_ref"]
        if style_ref not in styles:
            errors.append(f"Shot '{shot_id}' references unknown style_ref '{style_ref}'")

        for char_ref in shot.get("character_refs", []):
            if char_ref not in characters:
                errors.append(f"Shot '{shot_id}' references unknown character_ref '{char_ref}'")

        for extra_ref in shot.get("reference_images", []):
            ref_path = Path(extra_ref)
            if not ref_path.is_absolute():
                ref_path = root / ref_path
            if not ref_path.exists():
                errors.append(f"Shot '{shot_id}' reference_image not found: {ref_path}")

        shots_duration += float(shot["duration"])

    total_duration = shots_duration + end_card_duration
    if enforce_duration_bounds and not (MIN_TOTAL_DURATION_S <= total_duration <= MAX_TOTAL_DURATION_S):
        errors.append(
            f"Total film duration ({total_duration:.2f}s = {shots_duration:.2f}s shots + "
            f"{end_card_duration:.2f}s end card) must be between {MIN_TOTAL_DURATION_S:.0f}s "
            f"and {MAX_TOTAL_DURATION_S:.0f}s"
        )

    if errors:
        raise StoryboardValidationError("Semantic validation failed:\n- " + "\n- ".join(errors))

    return {
        "project_id": storyboard["project_id"],
        "is_sample": bool(storyboard["is_sample"]),
        "shot_count": len(shots),
        "shots_duration_s": round(shots_duration, 3),
        "end_card_duration_s": round(end_card_duration, 3),
        "total_duration_s": round(total_duration, 3),
    }


def load_and_validate(
    storyboard_path: Path = Path("storyboard.json"),
    schema_path: Path = DEFAULT_SCHEMA_PATH,
    *,
    enforce_duration_bounds: bool = True,
) -> tuple[dict[str, Any], dict[str, Any]]:
    """Load storyboard.json from disk and validate it; returns (storyboard, summary)."""
    storyboard = load_json_utf8(storyboard_path)
    summary = validate_storyboard(
        storyboard,
        schema_path=schema_path,
        base_dir=storyboard_path.resolve().parent,
        enforce_duration_bounds=enforce_duration_bounds,
    )
    return storyboard, summary
