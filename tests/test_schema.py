"""Tests for Stage 1: storyboard schema and semantic validation."""

from __future__ import annotations

import copy
import unittest
from pathlib import Path

from pipeline.validate import StoryboardValidationError, load_and_validate, validate_storyboard

PROJECT_ROOT = Path(__file__).resolve().parent.parent
SCHEMA_PATH = PROJECT_ROOT / "schema" / "storyboard.schema.json"
STORYBOARD_PATH = PROJECT_ROOT / "storyboard.json"


class TestStoryboardSchema(unittest.TestCase):
    def test_storyboard_is_valid_and_preserves_amharic(self) -> None:
        sb, summary = load_and_validate(STORYBOARD_PATH, schema_path=SCHEMA_PATH)
        self.assertIsInstance(summary["is_sample"], bool)
        self.assertEqual(summary["shot_count"], 10)
        self.assertGreaterEqual(summary["total_duration_s"], 60.0)
        self.assertLessEqual(summary["total_duration_s"], 90.0)
        amharic_text = sb["shots"][0]["narration"]["amharic"]
        self.assertTrue(any("\u1200" <= ch <= "\u137f" for ch in amharic_text))

    def test_duplicate_shot_id_fails(self) -> None:
        sb, _ = load_and_validate(STORYBOARD_PATH, schema_path=SCHEMA_PATH)
        bad = copy.deepcopy(sb)
        bad["shots"][1]["id"] = bad["shots"][0]["id"]
        with self.assertRaises(StoryboardValidationError) as ctx:
            validate_storyboard(bad, schema_path=SCHEMA_PATH, base_dir=PROJECT_ROOT)
        self.assertIn("Duplicate shot id", str(ctx.exception))

    def test_unknown_style_and_character_refs_fail(self) -> None:
        sb, _ = load_and_validate(STORYBOARD_PATH, schema_path=SCHEMA_PATH)
        bad = copy.deepcopy(sb)
        bad["shots"][0]["style_ref"] = "nonexistent_style"
        bad["shots"][0]["character_refs"] = ["nonexistent_char"]
        with self.assertRaises(StoryboardValidationError) as ctx:
            validate_storyboard(bad, schema_path=SCHEMA_PATH, base_dir=PROJECT_ROOT)
        msg = str(ctx.exception)
        self.assertIn("nonexistent_style", msg)
        self.assertIn("nonexistent_char", msg)

    def test_duration_out_of_bounds_fails(self) -> None:
        sb, _ = load_and_validate(STORYBOARD_PATH, schema_path=SCHEMA_PATH)
        too_short = copy.deepcopy(sb)
        too_short["shots"] = too_short["shots"][:2]
        with self.assertRaises(StoryboardValidationError) as ctx:
            validate_storyboard(too_short, schema_path=SCHEMA_PATH, base_dir=PROJECT_ROOT)
        self.assertIn("must be between 60s and 90s", str(ctx.exception))

        too_long = copy.deepcopy(sb)
        for shot in too_long["shots"]:
            shot["duration"] = 12.0
        with self.assertRaises(StoryboardValidationError):
            validate_storyboard(too_long, schema_path=SCHEMA_PATH, base_dir=PROJECT_ROOT)

    def test_missing_required_field_fails_schema(self) -> None:
        sb, _ = load_and_validate(STORYBOARD_PATH, schema_path=SCHEMA_PATH)
        bad = copy.deepcopy(sb)
        del bad["shots"][0]["motion_prompt"]
        with self.assertRaises(StoryboardValidationError) as ctx:
            validate_storyboard(bad, schema_path=SCHEMA_PATH, base_dir=PROJECT_ROOT)
        self.assertIn("motion_prompt", str(ctx.exception))

    def test_missing_character_reference_image_fails(self) -> None:
        sb, _ = load_and_validate(STORYBOARD_PATH, schema_path=SCHEMA_PATH)
        bad = copy.deepcopy(sb)
        first_char = next(iter(bad["characters"]))
        bad["characters"][first_char]["reference_image"] = "assets/does_not_exist.png"
        with self.assertRaises(StoryboardValidationError) as ctx:
            validate_storyboard(bad, schema_path=SCHEMA_PATH, base_dir=PROJECT_ROOT)
        self.assertIn("reference_image not found", str(ctx.exception))


if __name__ == "__main__":
    unittest.main()
