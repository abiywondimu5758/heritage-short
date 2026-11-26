"""Command-line entrypoint for the Heritage Short pipeline."""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

from dotenv import load_dotenv

from pipeline.assemble import run_assembly, run_radio_cut
from pipeline.keyframes import run_keyframes
from pipeline.logging import RunLogger
from pipeline.music import run_music
from pipeline.cache import compute_fingerprint
from pipeline.narration import measure_audio_duration_s, run_narration
from pipeline.references import build_contact_sheet, run_references
from pipeline.providers.ace_step import AceStepMusicProvider
from pipeline.providers.base import PermanentProviderError, RetryPolicy
from pipeline.providers.cloudflare import CloudflareFluxProvider
from pipeline.providers.gemini_tts import GeminiTTSProvider
from pipeline.providers.synthetic import (
    FFmpegFallbackVideoProvider,
    SyntheticImageProvider,
    SyntheticMusicProvider,
    SyntheticTTSProvider,
)
from pipeline.providers.wan import WanNotebookVideoProvider
from pipeline.shots import run_shots
from pipeline.validate import StoryboardValidationError, load_and_validate


def _resolve_tts_provider(choice: str, ffmpeg_bin: str):
    if choice == "synthetic":
        return SyntheticTTSProvider()
    if choice == "gemini_tts":
        return GeminiTTSProvider(ffmpeg_bin=ffmpeg_bin)
    raise PermanentProviderError(f"Unsupported TTS provider '{choice}'.")


def _resolve_image_provider(choice: str, model_id: str | None = None):
    if choice == "synthetic":
        return SyntheticImageProvider()
    if choice == "cloudflare":
        return CloudflareFluxProvider(model_id=model_id)
    raise PermanentProviderError(f"Unsupported image provider '{choice}'.")


def _resolve_video_provider(choice: str, ffmpeg_bin: str):
    if choice == "ffmpeg":
        return FFmpegFallbackVideoProvider(ffmpeg_bin=ffmpeg_bin)
    if choice == "wan":
        return WanNotebookVideoProvider()
    raise PermanentProviderError(f"Unsupported video provider '{choice}'.")


def _resolve_music_provider(choice: str):
    if choice == "synthetic":
        return SyntheticMusicProvider()
    if choice == "ace_step":
        return AceStepMusicProvider()
    raise PermanentProviderError(f"Unsupported music provider '{choice}'.")


def _resolve_providers(
    mode: str,
    ffmpeg_bin: str,
    fallback_video: bool,
    *,
    image_override: str | None = None,
    image_model: str | None = None,
    video_override: str | None = None,
    tts_override: str | None = None,
    music_override: str | None = None,
):
    if mode == "synthetic":
        img_prov = _resolve_image_provider(image_override or "synthetic", model_id=image_model)
        vid_prov = _resolve_video_provider(video_override or "ffmpeg", ffmpeg_bin)
        fb_vid_prov = FFmpegFallbackVideoProvider(ffmpeg_bin=ffmpeg_bin) if (fallback_video and video_override == "wan") else None
        tts_prov = _resolve_tts_provider(tts_override or "synthetic", ffmpeg_bin)
        music_prov = _resolve_music_provider(music_override or "synthetic")
    elif mode == "real":
        img_prov = _resolve_image_provider(image_override or "cloudflare", model_id=image_model)
        vid_prov = _resolve_video_provider(video_override or "wan", ffmpeg_bin)
        fb_vid_prov = FFmpegFallbackVideoProvider(ffmpeg_bin=ffmpeg_bin) if fallback_video else None
        tts_prov = _resolve_tts_provider(tts_override or "gemini_tts", ffmpeg_bin)
        music_prov = _resolve_music_provider(music_override or "ace_step")
    else:
        raise PermanentProviderError(f"Unsupported mode '{mode}'; choose 'synthetic' or 'real'.")
    return img_prov, vid_prov, fb_vid_prov, tts_prov, music_prov


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="pipeline",
        description="Heritage Short: Reproducible storyboard-driven AI filmmaking pipeline.",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    # validate
    p_val = sub.add_parser("validate", help="Validate storyboard.json against schema and duration rules.")
    p_val.add_argument("--storyboard", type=Path, default=Path("storyboard.json"))
    p_val.add_argument("--schema", type=Path, default=Path("schema/storyboard.schema.json"))

    # run
    p_run = sub.add_parser("run", help="Run the complete 6-stage filmmaking pipeline.")
    p_run.add_argument("--storyboard", type=Path, default=Path("storyboard.json"))
    p_run.add_argument("--schema", type=Path, default=Path("schema/storyboard.schema.json"))
    p_run.add_argument("--mode", choices=["synthetic", "real"], default=os.getenv("PIPELINE_MODE", "synthetic"))
    p_run.add_argument("--image-provider", choices=["synthetic", "cloudflare"], default=None)
    p_run.add_argument("--image-model", default=None)
    p_run.add_argument("--keyframe-width", type=int, default=None)
    p_run.add_argument("--keyframe-height", type=int, default=None)
    p_run.add_argument("--video-provider", choices=["ffmpeg", "wan"], default=None)
    p_run.add_argument("--ai-video-shots", default=None, help="Comma-separated shot IDs to generate with Wan 2.2 while others use FFmpeg.")
    p_run.add_argument("--tts-provider", choices=["synthetic", "gemini_tts"], default=None)
    p_run.add_argument("--music-provider", choices=["synthetic", "ace_step"], default=None)
    p_run.add_argument("--shots", help="Comma-separated shot IDs to target/regenerate.", default=None)
    p_run.add_argument("--select-music", type=int, default=None, help="Select approved music candidate index.")
    p_run.add_argument("--approve-music", action="store_true", help="Mark selected music candidate as user-approved.")
    p_run.add_argument("--fallback-video", action="store_true", default=True, help="Allow FFmpeg fallback if video provider unavailable.")
    p_run.add_argument("--no-fallback-video", dest="fallback_video", action="store_false")
    p_run.add_argument("--outputs-dir", type=Path, default=Path("outputs"))
    p_run.add_argument("--runs-log", type=Path, default=Path("runs.jsonl"))

    # radio-cut
    p_rc = sub.add_parser("radio-cut", help="Generate black-screen radio cut MP4 + WAV + SRT for audience test 1.")
    p_rc.add_argument("--storyboard", type=Path, default=Path("storyboard.json"))
    p_rc.add_argument("--schema", type=Path, default=Path("schema/storyboard.schema.json"))
    p_rc.add_argument("--mode", choices=["synthetic", "real"], default=os.getenv("PIPELINE_MODE", "synthetic"))
    p_rc.add_argument("--tts-provider", choices=["synthetic", "gemini_tts"], default=None)
    p_rc.add_argument("--with-music", action="store_true", default=False, help="Include licensed/synthetic placeholder music.")
    p_rc.add_argument("--music-path", type=Path, default=None, help="Optional explicit placeholder music WAV path.")
    p_rc.add_argument("--outputs-dir", type=Path, default=Path("outputs"))
    p_rc.add_argument("--runs-log", type=Path, default=Path("runs.jsonl"))

    # tts-models
    sub.add_parser("tts-models", help="List available Gemini TTS-capable models using GEMINI_API_KEY.")

    # image-models
    sub.add_parser("image-models", help="List available Cloudflare Workers AI Text-to-Image models.")

    # image-test
    p_it = sub.add_parser("image-test", help="Run a single-shot Cloudflare image smoke test with caching and logging.")
    p_it.add_argument("--storyboard", type=Path, default=Path("storyboard.json"))
    p_it.add_argument("--schema", type=Path, default=Path("schema/storyboard.schema.json"))
    p_it.add_argument("--shot-id", default="shot_01")
    p_it.add_argument("--steps", type=int, default=4)
    p_it.add_argument("--output-dir", type=Path, default=Path("outputs/tests"))
    p_it.add_argument("--runs-log", type=Path, default=Path("runs.jsonl"))

    # generate-references
    p_gr = sub.add_parser("generate-references", help="Generate character reference portraits and style sheet.")
    p_gr.add_argument("--storyboard", type=Path, default=Path("storyboard.json"))
    p_gr.add_argument("--schema", type=Path, default=Path("schema/storyboard.schema.json"))
    p_gr.add_argument("--mode", choices=["synthetic", "cloudflare"], default="cloudflare")
    p_gr.add_argument("--model", default=None, help="Override Cloudflare image model ID.")
    p_gr.add_argument("--steps", type=int, default=4)
    p_gr.add_argument("--chars-only", action="store_true", help="Regenerate only character portraits, preserving existing style sheet.")
    p_gr.add_argument("--output-dir", type=Path, default=Path("outputs/references"))
    p_gr.add_argument("--runs-log", type=Path, default=Path("runs.jsonl"))

    # generate-keyframes
    p_gk = sub.add_parser("generate-keyframes", help="Generate Stage 2 keyframes and a numbered contact sheet.")
    p_gk.add_argument("--storyboard", type=Path, default=Path("storyboard.json"))
    p_gk.add_argument("--schema", type=Path, default=Path("schema/storyboard.schema.json"))
    p_gk.add_argument("--mode", choices=["synthetic", "cloudflare"], default="cloudflare")
    p_gk.add_argument("--model", default=None, help="Override Cloudflare image model ID.")
    p_gk.add_argument("--shots", default=None, help="Comma-separated shot IDs to target/regenerate.")
    p_gk.add_argument("--steps", type=int, default=4)
    p_gk.add_argument("--width", type=int, default=1024)
    p_gk.add_argument("--height", type=int, default=1024)
    p_gk.add_argument("--output-dir", type=Path, default=Path("outputs/keyframes"))
    p_gk.add_argument("--runs-log", type=Path, default=Path("runs.jsonl"))

    # tts-test
    p_tt = sub.add_parser("tts-test", help="Synthesize a short Amharic test clip via Gemini TTS and log to runs.jsonl.")
    p_tt.add_argument("--text", default="ሰላም። ይህ የአማርኛ ድምፅ ሙከራ ነው።")
    p_tt.add_argument("--output", type=Path, default=Path("outputs/narration/tts_smoke_test.wav"))
    p_tt.add_argument("--model", default=None)
    p_tt.add_argument("--voice", default=None)
    p_tt.add_argument("--seed", type=int, default=42)
    p_tt.add_argument("--runs-log", type=Path, default=Path("runs.jsonl"))

    return parser


def main(argv: list[str] | None = None) -> int:
    load_dotenv()
    parser = build_parser()
    args = parser.parse_args(argv)

    ffmpeg_bin = os.getenv("FFMPEG_BIN", "ffmpeg")
    ffprobe_bin = os.getenv("FFPROBE_BIN", "ffprobe")

    if args.command == "tts-models":
        try:
            tts = GeminiTTSProvider(ffmpeg_bin=ffmpeg_bin)
            models = tts.list_available_tts_models()
            print(json.dumps({"tts_models": models}, indent=2, ensure_ascii=False))
            return 0
        except PermanentProviderError as exc:
            print(f"ERROR: {exc}", file=sys.stderr)
            return 1

    if args.command == "image-models":
        try:
            cf = CloudflareFluxProvider()
            models = cf.list_image_models()
            print(json.dumps({"image_models": models}, indent=2, ensure_ascii=False))
            return 0
        except Exception as exc:
            print(f"ERROR: {exc}", file=sys.stderr)
            return 1

    if args.command == "generate-keyframes":
        try:
            storyboard, _ = load_and_validate(args.storyboard, schema_path=args.schema)
        except StoryboardValidationError as exc:
            print(f"ERROR: {exc}", file=sys.stderr)
            return 2
        logger = RunLogger(log_path=args.runs_log)
        img_prov = (
            SyntheticImageProvider()
            if args.mode == "synthetic"
            else CloudflareFluxProvider(model_id=args.model, steps=args.steps)
        )
        shot_ids = {s.strip() for s in args.shots.split(",") if s.strip()} if args.shots else None
        try:
            kf_map = run_keyframes(
                storyboard,
                img_prov,
                logger,
                output_dir=args.output_dir,
                shot_ids=shot_ids,
                width=args.width,
                height=args.height,
                retry_policy=RetryPolicy(max_retries=2, initial_backoff_s=1.0, backoff_factor=2.0),
            )
            contact_items = [
                (f"{idx:02d}. {shot['id']}", kf_map[shot["id"]][0])
                for idx, shot in enumerate(storyboard["shots"], start=1)
                if shot["id"] in kf_map and kf_map[shot["id"]]
            ]
            sheet_path = build_contact_sheet(
                contact_items,
                args.output_dir / "keyframes_contact_sheet.png",
                columns=5,
                thumb_size=(384, 384),
                title=f"{storyboard['project_id']} — 10-Shot Keyframes ({img_prov.model_id})",
            )
            print(json.dumps({
                "status": "ok",
                "run_id": logger.run_id,
                "model_id": img_prov.model_id,
                "shots_count": len(kf_map),
                "keyframes": {k: [str(p) for p in v] for k, v in kf_map.items()},
                "contact_sheet": str(sheet_path),
            }, indent=2, ensure_ascii=False))
            return 0
        except Exception as exc:
            print(f"ERROR: {exc}", file=sys.stderr)
            return 1

    if args.command == "generate-references":
        try:
            storyboard, _ = load_and_validate(args.storyboard, schema_path=args.schema)
        except StoryboardValidationError as exc:
            print(f"ERROR: {exc}", file=sys.stderr)
            return 2
        logger = RunLogger(log_path=args.runs_log)
        img_prov = (
            SyntheticImageProvider()
            if args.mode == "synthetic"
            else CloudflareFluxProvider(model_id=args.model, steps=args.steps)
        )
        try:
            ref_res = run_references(
                storyboard,
                img_prov,
                logger,
                output_dir=args.output_dir,
                chars_only=args.chars_only,
                retry_policy=RetryPolicy(max_retries=2, initial_backoff_s=1.0, backoff_factor=2.0),
            )
            print(json.dumps({
                "status": "ok",
                "run_id": logger.run_id,
                "model_id": img_prov.model_id,
                "references": {k: str(v) for k, v in ref_res["references"].items()},
                "contact_sheet": str(ref_res["contact_sheet"]),
            }, indent=2, ensure_ascii=False))
            return 0
        except Exception as exc:
            print(f"ERROR: {exc}", file=sys.stderr)
            return 1

    if args.command == "generate-keyframes":
        try:
            storyboard, _ = load_and_validate(args.storyboard, schema_path=args.schema)
        except StoryboardValidationError as exc:
            print(f"ERROR: {exc}", file=sys.stderr)
            return 2
        logger = RunLogger(log_path=args.runs_log)
        img_prov = (
            SyntheticImageProvider()
            if args.mode == "synthetic"
            else CloudflareFluxProvider(model_id=args.model, steps=args.steps)
        )
        shot_ids = {s.strip() for s in args.shots.split(",") if s.strip()} if args.shots else None
        try:
            kf_map = run_keyframes(
                storyboard,
                img_prov,
                logger,
                output_dir=args.output_dir,
                shot_ids=shot_ids,
                width=args.width,
                height=args.height,
                retry_policy=RetryPolicy(max_retries=2, initial_backoff_s=1.0, backoff_factor=2.0),
            )
            contact_items = [
                (f"{idx:02d}. {shot['id']}", kf_map[shot["id"]][0])
                for idx, shot in enumerate(storyboard["shots"], start=1)
                if shot["id"] in kf_map and kf_map[shot["id"]]
            ]
            sheet_path = build_contact_sheet(
                contact_items,
                args.output_dir / "keyframes_contact_sheet.png",
                columns=5,
                thumb_size=(384, 384),
                title=f"{storyboard['project_id']} — 10-Shot Keyframes ({img_prov.model_id})",
            )
            print(json.dumps({
                "status": "ok",
                "run_id": logger.run_id,
                "model_id": img_prov.model_id,
                "shots_count": len(kf_map),
                "keyframes": {k: [str(p) for p in v] for k, v in kf_map.items()},
                "contact_sheet": str(sheet_path),
            }, indent=2, ensure_ascii=False))
            return 0
        except Exception as exc:
            print(f"ERROR: {exc}", file=sys.stderr)
            return 1

    if args.command == "image-test":
        try:
            storyboard, _ = load_and_validate(args.storyboard, schema_path=args.schema)
        except StoryboardValidationError as exc:
            print(f"ERROR: {exc}", file=sys.stderr)
            return 2

        shot_match = [s for s in storyboard["shots"] if s["id"] == args.shot_id]
        if not shot_match:
            print(f"ERROR: Shot '{args.shot_id}' not found in {args.storyboard}", file=sys.stderr)
            return 2
        single_sb = {**storyboard, "shots": [shot_match[0]]}
        logger = RunLogger(log_path=args.runs_log)
        cf = CloudflareFluxProvider(steps=args.steps)
        try:
            kf_map = run_keyframes(
                single_sb,
                cf,
                logger,
                output_dir=args.output_dir,
                chars_only=args.chars_only,
                retry_policy=RetryPolicy(max_retries=2, initial_backoff_s=1.0, backoff_factor=2.0),
            )
            out_file = kf_map[args.shot_id][0]
            meta_file = out_file.with_name(f"{out_file.name}.meta.json")
            meta = json.loads(meta_file.read_text(encoding="utf-8")) if meta_file.exists() else {}
            print(json.dumps({
                "status": "ok",
                "run_id": logger.run_id,
                "shot_id": args.shot_id,
                "model_id": cf.model_id,
                "output": str(out_file),
                "fingerprint": meta.get("fingerprint"),
                "artifact_sha256": meta.get("artifact_sha256"),
            }, indent=2, ensure_ascii=False))
            return 0
        except Exception as exc:
            print(f"ERROR: {exc}", file=sys.stderr)
            return 1

    if args.command == "generate-keyframes":
        try:
            storyboard, _ = load_and_validate(args.storyboard, schema_path=args.schema)
        except StoryboardValidationError as exc:
            print(f"ERROR: {exc}", file=sys.stderr)
            return 2
        logger = RunLogger(log_path=args.runs_log)
        img_prov = (
            SyntheticImageProvider()
            if args.mode == "synthetic"
            else CloudflareFluxProvider(model_id=args.model, steps=args.steps)
        )
        shot_ids = {s.strip() for s in args.shots.split(",") if s.strip()} if args.shots else None
        try:
            kf_map = run_keyframes(
                storyboard,
                img_prov,
                logger,
                output_dir=args.output_dir,
                shot_ids=shot_ids,
                width=args.width,
                height=args.height,
                retry_policy=RetryPolicy(max_retries=2, initial_backoff_s=1.0, backoff_factor=2.0),
            )
            contact_items = [
                (f"{idx:02d}. {shot['id']}", kf_map[shot["id"]][0])
                for idx, shot in enumerate(storyboard["shots"], start=1)
                if shot["id"] in kf_map and kf_map[shot["id"]]
            ]
            sheet_path = build_contact_sheet(
                contact_items,
                args.output_dir / "keyframes_contact_sheet.png",
                columns=5,
                thumb_size=(384, 384),
                title=f"{storyboard['project_id']} — 10-Shot Keyframes ({img_prov.model_id})",
            )
            print(json.dumps({
                "status": "ok",
                "run_id": logger.run_id,
                "model_id": img_prov.model_id,
                "shots_count": len(kf_map),
                "keyframes": {k: [str(p) for p in v] for k, v in kf_map.items()},
                "contact_sheet": str(sheet_path),
            }, indent=2, ensure_ascii=False))
            return 0
        except Exception as exc:
            print(f"ERROR: {exc}", file=sys.stderr)
            return 1

    if args.command == "generate-references":
        try:
            storyboard, _ = load_and_validate(args.storyboard, schema_path=args.schema)
        except StoryboardValidationError as exc:
            print(f"ERROR: {exc}", file=sys.stderr)
            return 2
        logger = RunLogger(log_path=args.runs_log)
        img_prov = (
            SyntheticImageProvider()
            if args.mode == "synthetic"
            else CloudflareFluxProvider(model_id=args.model, steps=args.steps)
        )
        try:
            ref_res = run_references(
                storyboard,
                img_prov,
                logger,
                output_dir=args.output_dir,
                chars_only=args.chars_only,
                retry_policy=RetryPolicy(max_retries=2, initial_backoff_s=1.0, backoff_factor=2.0),
            )
            print(json.dumps({
                "status": "ok",
                "run_id": logger.run_id,
                "model_id": img_prov.model_id,
                "references": {k: str(v) for k, v in ref_res["references"].items()},
                "contact_sheet": str(ref_res["contact_sheet"]),
            }, indent=2, ensure_ascii=False))
            return 0
        except Exception as exc:
            print(f"ERROR: {exc}", file=sys.stderr)
            return 1

    if args.command == "tts-test":
        logger = RunLogger(log_path=args.runs_log)
        tts = GeminiTTSProvider(model_id=args.model, voice_name=args.voice, ffmpeg_bin=ffmpeg_bin)
        fp = compute_fingerprint({"stage": "tts_test", "model": tts.model_id, "voice": tts.voice_name, "text": args.text, "seed": args.seed})
        try:
            res = tts.synthesize(
                shot_id="tts_smoke_test",
                text=args.text,
                target_max_duration_s=15.0,
                seed=args.seed,
                output_path=args.output,
            )
            dur_s = measure_audio_duration_s(args.output, ffprobe_bin=ffprobe_bin)
            logger.log(
                stage="tts_test",
                shot_id="tts_smoke_test",
                provider=res.provider,
                model_id=res.model_id,
                execution_status="generated",
                success=True,
                input_fingerprint=fp,
                prompt=args.text,
                parameters={"voice": tts.voice_name},
                seed=args.seed,
                execution_time_s=res.execution_time_s,
                resource_usage={**res.resource_usage, "measured_duration_s": dur_s},
                actual_cost_usd=res.actual_cost_usd,
                estimated_list_price_usd=res.estimated_list_price_usd,
                estimation_basis=res.estimation_basis,
                output_path=args.output,
            )
            print(json.dumps({
                "status": "ok",
                "model_id": res.model_id,
                "voice": tts.voice_name,
                "output": str(args.output),
                "duration_s": dur_s,
                "execution_time_s": round(res.execution_time_s, 3),
                "resource_usage": res.resource_usage,
            }, indent=2, ensure_ascii=False))
            return 0
        except Exception as exc:
            logger.log(
                stage="tts_test",
                shot_id="tts_smoke_test",
                provider=tts.provider_name,
                model_id=tts.model_id,
                execution_status="failed",
                success=False,
                input_fingerprint=fp,
                prompt=args.text,
                seed=args.seed,
                error=str(exc),
            )
            print(f"ERROR: {exc}", file=sys.stderr)
            return 1

    try:
        storyboard, summary = load_and_validate(args.storyboard, schema_path=args.schema)
    except StoryboardValidationError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2

    if args.command == "validate":
        print(json.dumps({"valid": True, **summary}, indent=2, ensure_ascii=False))
        return 0

    logger = RunLogger(log_path=args.runs_log)
    retry_policy = RetryPolicy(max_retries=3, initial_backoff_s=0.5, backoff_factor=2.0)

    try:
        img_prov, vid_prov, fb_vid_prov, tts_prov, music_prov = _resolve_providers(
            args.mode,
            ffmpeg_bin=ffmpeg_bin,
            fallback_video=getattr(args, "fallback_video", True),
            image_override=getattr(args, "image_provider", None),
            image_model=getattr(args, "image_model", None),
            video_override=getattr(args, "video_provider", None),
            tts_override=getattr(args, "tts_provider", None),
            music_override=getattr(args, "music_provider", None),
        )

        if args.command == "radio-cut":
            narr_res = run_narration(
                storyboard,
                tts_prov,
                logger,
                output_dir=args.outputs_dir / "narration",
                ffprobe_bin=ffprobe_bin,
                retry_policy=retry_policy,
            )
            selected_music = args.music_path
            if selected_music is None and args.with_music:
                music_res = run_music(
                    storyboard,
                    SyntheticMusicProvider(),
                    logger,
                    total_duration_s=summary["total_duration_s"],
                    output_dir=args.outputs_dir / "music",
                    retry_policy=retry_policy,
                )
                selected_music = music_res["selected_path"]

            radio_res = run_radio_cut(
                storyboard,
                narr_res["clips"],
                narr_res["srt_path"],
                logger,
                music_path=selected_music,
                output_dir=args.outputs_dir / "final",
                ffmpeg_bin=ffmpeg_bin,
                ffprobe_bin=ffprobe_bin,
            )
            print(json.dumps({
                "status": "ok",
                "run_id": logger.run_id,
                "radio_cut_mp4": str(radio_res["mp4"]),
                "radio_cut_wav": str(radio_res["wav"]),
                "srt": str(narr_res["srt_path"]),
                "duration_s": radio_res["validation"]["duration_s"],
            }, indent=2, ensure_ascii=False))
            return 0

        shot_ids = {s.strip() for s in args.shots.split(",") if s.strip()} if args.shots else None
        kf_w = args.keyframe_width or (1024 if img_prov.provider_name == "cloudflare" else 1920)
        kf_h = args.keyframe_height or (1024 if img_prov.provider_name == "cloudflare" else 1080)
        keyframes_map = run_keyframes(
            storyboard,
            img_prov,
            logger,
            output_dir=args.outputs_dir / "keyframes",
            shot_ids=shot_ids,
            width=kf_w,
            height=kf_h,
            retry_policy=retry_policy,
        )
        ai_video_shots = {s.strip() for s in args.ai_video_shots.split(",") if s.strip()} if getattr(args, "ai_video_shots", None) else None
        ai_vid_prov = WanNotebookVideoProvider(ffmpeg_bin=ffmpeg_bin, ffprobe_bin=ffprobe_bin) if ai_video_shots else None
        shots_map = run_shots(
            storyboard,
            vid_prov,
            keyframes_map,
            logger,
            output_dir=args.outputs_dir / "shots",
            shot_ids=shot_ids,
            fallback_provider=fb_vid_prov,
            ai_provider=ai_vid_prov,
            ai_video_shots=ai_video_shots,
            retry_policy=retry_policy,
        )
        narr_res = run_narration(
            storyboard,
            tts_prov,
            logger,
            output_dir=args.outputs_dir / "narration",
            shot_ids=shot_ids,
            ffprobe_bin=ffprobe_bin,
            retry_policy=retry_policy,
        )
        music_res = run_music(
            storyboard,
            music_prov,
            logger,
            total_duration_s=summary["total_duration_s"],
            output_dir=args.outputs_dir / "music",
            select_candidate=args.select_music,
            approved_by_user=args.approve_music,
            retry_policy=retry_policy,
        )
        assembly_res = run_assembly(
            storyboard,
            shots_map,
            narr_res["clips"],
            music_res["selected_path"],
            narr_res["srt_path"],
            logger,
            output_dir=args.outputs_dir / "final",
            ffmpeg_bin=ffmpeg_bin,
            ffprobe_bin=ffprobe_bin,
        )
        print(json.dumps({
            "status": "ok",
            "run_id": logger.run_id,
            "is_sample": summary["is_sample"],
            "total_duration_s": summary["total_duration_s"],
            "outputs": {
                "16x9": str(assembly_res["mp4_16x9"]),
                "9x16": str(assembly_res["mp4_9x16"]),
                "srt": str(narr_res["srt_path"]),
                "validation_report": str(assembly_res["report_path"]),
            },
        }, indent=2, ensure_ascii=False))
        return 0
    except PermanentProviderError as exc:
        print(f"PIPELINE ERROR: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
