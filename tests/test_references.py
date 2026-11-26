"""Tests for character/style reference workflow, contact sheets, and subtitle-only cache preservation."""

from __future__ import annotations

import copy
import json
import tempfile
import unittest
from pathlib import Path

from PIL import Image

from pipeline.logging import RunLogger
from pipeline.narration import run_narration
from pipeline.providers.synthetic import SyntheticImageProvider, SyntheticTTSProvider
from pipeline.references import run_references
from pipeline.validate import load_and_validate

PROJECT_ROOT = Path(__file__).resolve().parent.parent
SCHEMA_PATH = PROJECT_ROOT / "schema" / "storyboard.schema.json"
STORYBOARD_PATH = PROJECT_ROOT / "storyboard.json"


class TestReferencesAndSubtitleDecoupling(unittest.TestCase):
    def test_references_and_contact_sheet_cache_cleanly(self) -> None:
        sb, _ = load_and_validate(STORYBOARD_PATH, schema_path=SCHEMA_PATH)
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            logger = RunLogger(root / "runs.jsonl")
            prov = SyntheticImageProvider()

            res1 = run_references(sb, prov, logger, output_dir=root / "refs", width=256, height=256)
            self.assertEqual(len(res1["references"]), 3)
            self.assertTrue(res1["contact_sheet"].exists())
            with Image.open(res1["contact_sheet"]) as sheet:
                self.assertEqual(sheet.format, "PNG")

            # Second identical run reuses all 3 reference images from cache
            run_references(sb, prov, logger, output_dir=root / "refs", width=256, height=256)
            rows = [json.loads(line) for line in (root / "runs.jsonl").read_text(encoding="utf-8").splitlines()]
            self.assertEqual([r["execution_status"] for r in rows[-3:]], ["cached", "cached", "cached"])

    def test_english_subtitle_edit_preserves_tts_audio_cache(self) -> None:
        sb, _ = load_and_validate(STORYBOARD_PATH, schema_path=SCHEMA_PATH)
        mini = copy.deepcopy(sb)
        mini["shots"] = mini["shots"][:2]
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            logger = RunLogger(root / "runs.jsonl")
            tts = SyntheticTTSProvider()

            run_narration(mini, tts, logger, output_dir=root / "narr")
            mini_sub_edit = copy.deepcopy(mini)
            mini_sub_edit["shots"][1]["narration"]["english_subtitle"] = "Updated subtitle text only."

            res2 = run_narration(mini_sub_edit, tts, logger, output_dir=root / "narr")
            rows = [json.loads(line) for line in (root / "runs.jsonl").read_text(encoding="utf-8").splitlines()]
            self.assertEqual([r["execution_status"] for r in rows[-2:]], ["cached", "cached"])
            self.assertIn("Updated subtitle text only.", res2["srt_path"].read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
