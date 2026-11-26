"""Stage 6: FFmpeg assembly, audio ducking, loudness normalization, subtitles, end card, and FFprobe validation."""

from __future__ import annotations

import json
import os
import subprocess
import tempfile
import textwrap
import time
from pathlib import Path
from typing import Any

from PIL import Image, ImageDraw, ImageFont

from pipeline.cache import atomic_write_json, check_cache, compute_fingerprint, write_cache_meta
from pipeline.logging import RunLogger
from pipeline.providers.base import PermanentProviderError


def _load_font(size: int) -> ImageFont.ImageFont | ImageFont.FreeTypeFont:
    candidates = [
        "/System/Library/Fonts/Helvetica.ttc",
        "/System/Library/Fonts/Supplemental/Arial.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    ]
    for path in candidates:
        if Path(path).exists():
            try:
                return ImageFont.truetype(path, size=size)
            except OSError:
                continue
    return ImageFont.load_default()


def _run_subprocess(cmd: list[str], label: str) -> None:
    proc = subprocess.run(cmd, capture_output=True, text=True, check=False)
    if proc.returncode != 0:
        raise PermanentProviderError(
            f"{label} failed (exit {proc.returncode}):\n{proc.stderr[-1200:]}"
        )


def _escape_ffmpeg_filter_path(path: Path) -> str:
    return str(path.resolve()).replace("\\", "/").replace(":", "\\:").replace("'", "\\'")


def render_end_card_image(
    end_card: dict[str, Any],
    width: int,
    height: int,
    output_path: Path,
    *,
    is_sample: bool = False,
) -> Path:
    """Render an explicit AI-disclosure end card PNG sized natively for target resolution."""
    img = Image.new("RGB", (width, height), color=(16, 14, 18))
    draw = ImageDraw.Draw(img)

    margin_x = int(width * 0.1)
    title_font = _load_font(max(36, min(width, height) // 16))
    body_font = _load_font(max(22, min(width, height) // 30))
    small_font = _load_font(max(18, min(width, height) // 38))

    accent = (228, 178, 86)
    draw.rectangle(
        (margin_x, int(height * 0.18), width - margin_x, int(height * 0.82)),
        outline=accent,
        width=3,
    )

    y = int(height * 0.25)
    title_text = end_card["title"]
    draw.text((margin_x + 40, y), title_text, fill=accent, font=title_font)
    y += int(height * 0.1)

    wrap_chars = 52 if width > height else 32
    for line in textwrap.wrap(end_card["disclosure_text"], width=wrap_chars):
        draw.text((margin_x + 40, y), line, fill=(240, 236, 228), font=body_font)
        y += int(height * 0.055)

    y += int(height * 0.04)
    credits = list(end_card.get("credits", []))
    if is_sample and not any("sample" in c.lower() for c in credits):
        credits.append("SAMPLE CONTENT — Phase A Verification")
    for credit in credits:
        for line in textwrap.wrap(credit, width=wrap_chars + 8):
            draw.text((margin_x + 40, y), line, fill=(186, 180, 170), font=small_font)
            y += int(height * 0.042)

    output_path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix=f".{output_path.name}.", suffix=".png.tmp", dir=output_path.parent)
    os.close(fd)
    tmp_path = Path(tmp_name)
    try:
        img.save(tmp_path, format="PNG")
        os.replace(tmp_path, output_path)
    except BaseException:
        tmp_path.unlink(missing_ok=True)
        raise
    return output_path


def build_master_audio(
    storyboard: dict[str, Any],
    narration_clips: dict[str, Path],
    music_path: Path | None,
    output_wav: Path,
    *,
    ffmpeg_bin: str = "ffmpeg",
    narration_lead_in_s: float = 0.2,
) -> Path:
    """Synchronize per-shot narration, mix with music using sidechain ducking, and normalize loudness."""
    shots = storyboard["shots"]
    end_card_dur = float(storyboard["end_card"]["duration"])
    shots_total = sum(float(s["duration"]) for s in shots)
    total_dur = shots_total + end_card_dur

    cmd: list[str] = [ffmpeg_bin, "-y"]
    filter_parts: list[str] = []
    narr_labels: list[str] = []

    cursor_s = 0.0
    for idx, shot in enumerate(shots):
        shot_id = shot["id"]
        clip_path = narration_clips[shot_id]
        cmd.extend(["-i", str(clip_path)])
        delay_ms = int(round((cursor_s + narration_lead_in_s) * 1000))
        label = f"n{idx}"
        filter_parts.append(
            f"[{idx}:a]aresample=48000,aformat=sample_fmts=fltp:channel_layouts=stereo,"
            f"adelay={delay_ms}|{delay_ms},apad=whole_dur={total_dur:.3f}[{label}]"
        )
        narr_labels.append(f"[{label}]")
        cursor_s += float(shot["duration"])

    narr_inputs = "".join(narr_labels)
    if len(narr_labels) > 1:
        filter_parts.append(
            f"{narr_inputs}amix=inputs={len(narr_labels)}:normalize=0:duration=first[narr_raw]"
        )
    else:
        filter_parts.append(f"{narr_inputs}anull[narr_raw]")

    if music_path is not None:
        music_idx = len(shots)
        cmd.extend(["-i", str(music_path)])
        fade_start = max(0.0, total_dur - 2.0)
        filter_parts.append(
            f"[{music_idx}:a]aresample=48000,aformat=sample_fmts=fltp:channel_layouts=stereo,"
            f"apad=whole_dur={total_dur:.3f},atrim=0:{total_dur:.3f},"
            f"volume=0.55,afade=t=out:st={fade_start:.3f}:d=2.0[music_pad]"
        )
        filter_parts.append("[narr_raw]asplit=2[narr_sc][narr_mix]")
        filter_parts.append(
            "[music_pad][narr_sc]sidechaincompress=threshold=0.015:ratio=6:attack=80:release=450:makeup=1[music_ducked]"
        )
        filter_parts.append(
            "[music_ducked][narr_mix]amix=inputs=2:normalize=0:duration=first,"
            "loudnorm=I=-16:TP=-1.5:LRA=11[aout]"
        )
    else:
        filter_parts.append("[narr_raw]loudnorm=I=-16:TP=-1.5:LRA=11[aout]")

    output_wav.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix=f".tmp.{output_wav.stem}.", suffix=".wav", dir=output_wav.parent)
    os.close(fd)
    tmp_path = Path(tmp_name)

    cmd.extend(
        [
            "-filter_complex",
            ";".join(filter_parts),
            "-map",
            "[aout]",
            "-t",
            f"{total_dur:.3f}",
            "-ar",
            "48000",
            "-ac",
            "2",
            "-c:a",
            "pcm_s16le",
            str(tmp_path),
        ]
    )

    try:
        _run_subprocess(cmd, "Master audio ducking & normalization")
        os.replace(tmp_path, output_wav)
    except BaseException:
        tmp_path.unlink(missing_ok=True)
        raise
    return output_wav


def render_aspect_variant(
    storyboard: dict[str, Any],
    shot_videos: dict[str, Path],
    master_audio_wav: Path,
    srt_path: Path,
    end_card_png: Path,
    output_mp4: Path,
    *,
    width: int,
    height: int,
    fps: int = 24,
    ffmpeg_bin: str = "ffmpeg",
) -> Path:
    """Assemble video timeline, end card, burned-in safe-area subtitles, and master audio into H.264/AAC MP4."""
    shots = storyboard["shots"]
    end_card_dur = float(storyboard["end_card"]["duration"])
    total_dur = sum(float(s["duration"]) for s in shots) + end_card_dur

    cmd: list[str] = [ffmpeg_bin, "-y"]
    filter_parts: list[str] = []
    concat_labels: list[str] = []

    for idx, shot in enumerate(shots):
        shot_id = shot["id"]
        shot_dur = float(shot["duration"])
        cmd.extend(["-i", str(shot_videos[shot_id])])
        lbl = f"v{idx}"
        filter_parts.append(
            f"[{idx}:v]scale={width}:{height}:force_original_aspect_ratio=increase,"
            f"crop={width}:{height},fps={fps},setsar=1,trim=0:{shot_dur:.3f},setpts=PTS-STARTPTS,"
            f"format=yuv420p[{lbl}]"
        )
        concat_labels.append(f"[{lbl}]")

    end_idx = len(shots)
    cmd.extend(["-loop", "1", "-t", f"{end_card_dur:.3f}", "-i", str(end_card_png)])
    filter_parts.append(
        f"[{end_idx}:v]scale={width}:{height},fps={fps},setsar=1,setpts=PTS-STARTPTS,format=yuv420p[vend]"
    )
    concat_labels.append("[vend]")

    audio_idx = end_idx + 1
    cmd.extend(["-i", str(master_audio_wav)])

    n_segs = len(shots) + 1
    escaped_srt = _escape_ffmpeg_filter_path(srt_path)
    # libass defaults SRT PlayResY to 288 when no ASS header is present.
    if width >= height:
        style = (
            "FontName=Arial,FontSize=16,PrimaryColour=&H00FFFFFF,OutlineColour=&H00000000,"
            "BackColour=&HAA000000,BorderStyle=3,Outline=2,Shadow=0,Alignment=2,"
            "MarginV=24,MarginL=24,MarginR=24"
        )
    else:
        style = (
            "FontName=Arial,FontSize=13,PrimaryColour=&H00FFFFFF,OutlineColour=&H00000000,"
            "BackColour=&HAA000000,BorderStyle=3,Outline=2,Shadow=0,Alignment=2,"
            "MarginV=40,MarginL=20,MarginR=20"
        )

    filter_parts.append(
        f"{''.join(concat_labels)}concat=n={n_segs}:v=1:a=0[vconcat];"
        f"[vconcat]subtitles='{escaped_srt}':force_style='{style}',format=yuv420p[vout]"
    )

    output_mp4.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix=f".tmp.{output_mp4.stem}.", suffix=".mp4", dir=output_mp4.parent)
    os.close(fd)
    tmp_path = Path(tmp_name)

    cmd.extend(
        [
            "-filter_complex",
            ";".join(filter_parts),
            "-map",
            "[vout]",
            "-map",
            f"{audio_idx}:a",
            "-t",
            f"{total_dur:.3f}",
            "-c:v",
            "libx264",
            "-preset",
            "veryfast",
            "-crf",
            "20",
            "-pix_fmt",
            "yuv420p",
            "-c:a",
            "aac",
            "-b:a",
            "192k",
            "-movflags",
            "+faststart",
            str(tmp_path),
        ]
    )

    try:
        _run_subprocess(cmd, f"FFmpeg assembly ({width}x{height})")
        os.replace(tmp_path, output_mp4)
    except BaseException:
        tmp_path.unlink(missing_ok=True)
        raise
    return output_mp4


def validate_output_video(
    video_path: Path,
    *,
    expected_width: int,
    expected_height: int,
    min_duration_s: float = 60.0,
    max_duration_s: float = 90.0,
    ffprobe_bin: str = "ffprobe",
) -> dict[str, Any]:
    """Inspect an exported MP4 using FFprobe and enforce resolution, codec, audio, and duration rules."""
    if not video_path.exists():
        raise PermanentProviderError(f"Output video missing: {video_path}")

    proc = subprocess.run(
        [
            ffprobe_bin,
            "-v",
            "error",
            "-show_format",
            "-show_streams",
            "-of",
            "json",
            str(video_path),
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    if proc.returncode != 0:
        raise PermanentProviderError(f"FFprobe failed on {video_path}: {proc.stderr}")

    info = json.loads(proc.stdout)
    streams = info.get("streams", [])
    fmt = info.get("format", {})

    video_streams = [s for s in streams if s.get("codec_type") == "video"]
    audio_streams = [s for s in streams if s.get("codec_type") == "audio"]
    if not video_streams:
        raise PermanentProviderError(f"No video stream found in {video_path}")
    if not audio_streams:
        raise PermanentProviderError(f"No audio stream found in {video_path}")

    vs = video_streams[0]
    aus = audio_streams[0]
    width = int(vs.get("width", 0))
    height = int(vs.get("height", 0))
    v_codec = vs.get("codec_name")
    a_codec = aus.get("codec_name")
    duration_s = float(fmt.get("duration", 0.0))

    errors: list[str] = []
    if v_codec != "h264":
        errors.append(f"Expected video codec h264, got {v_codec}")
    if a_codec != "aac":
        errors.append(f"Expected audio codec aac, got {a_codec}")
    if width != expected_width or height != expected_height:
        errors.append(f"Expected resolution {expected_width}x{expected_height}, got {width}x{height}")
    if not (min_duration_s <= duration_s <= max_duration_s):
        errors.append(
            f"Duration {duration_s:.2f}s outside [{min_duration_s:.1f}, {max_duration_s:.1f}]s"
        )

    if errors:
        raise PermanentProviderError(
            f"FFprobe validation failed for {video_path}:\n- " + "\n- ".join(errors)
        )

    return {
        "path": str(video_path),
        "file_size_bytes": video_path.stat().st_size,
        "duration_s": round(duration_s, 3),
        "video_codec": v_codec,
        "width": width,
        "height": height,
        "audio_codec": a_codec,
        "audio_channels": int(aus.get("channels", 0)),
        "audio_sample_rate": int(aus.get("sample_rate", 0)),
        "valid": True,
    }


def run_assembly(
    storyboard: dict[str, Any],
    shot_videos: dict[str, Path],
    narration_clips: dict[str, Path],
    music_path: Path | None,
    srt_path: Path,
    logger: RunLogger,
    *,
    output_dir: Path = Path("outputs/final"),
    ffmpeg_bin: str = "ffmpeg",
    ffprobe_bin: str = "ffprobe",
    enforce_duration_bounds: bool = True,
) -> dict[str, Any]:
    """Assemble 16:9 and 9:16 MP4 films with caching and FFprobe validation."""
    output_dir.mkdir(parents=True, exist_ok=True)
    out_16x9 = output_dir / "heritage_short_16x9.mp4"
    out_9x16 = output_dir / "heritage_short_9x16.mp4"
    report_path = output_dir / "validation_report.json"

    file_deps: dict[str, Path] = {
        "srt": srt_path,
        **{f"shot_{k}": v for k, v in sorted(shot_videos.items())},
        **{f"narr_{k}": v for k, v in sorted(narration_clips.items())},
    }
    if music_path is not None:
        file_deps["music"] = music_path

    fingerprint = compute_fingerprint(
        {
            "stage": "assemble",
            "end_card": storyboard["end_card"],
            "shot_durations": [
                {"id": s["id"], "duration": s["duration"]} for s in storyboard["shots"]
            ],
            "formats": ["1920x1080", "1080x1920"],
        },
        file_deps=file_deps,
    )

    cached_16 = check_cache(out_16x9, fingerprint)
    cached_9 = check_cache(out_9x16, fingerprint)
    if cached_16 is not None and cached_9 is not None and report_path.exists():
        logger.log(
            stage="assemble",
            shot_id=None,
            provider="ffmpeg",
            model_id="ffmpeg-assembly-v1",
            execution_status="cached",
            success=True,
            input_fingerprint=fingerprint,
            parameters={"formats": ["1920x1080", "1080x1920"]},
            execution_time_s=0.0,
            actual_cost_usd=0.0,
            estimated_list_price_usd=0.0,
            estimation_basis="Cache hit (final MP4 exports unchanged)",
            output_path=out_16x9,
        )
        return {
            "mp4_16x9": out_16x9,
            "mp4_9x16": out_9x16,
            "validation_report": json.loads(report_path.read_text(encoding="utf-8")),
            "report_path": report_path,
        }

    t0 = time.perf_counter()
    master_wav = output_dir / "master_mix.wav"
    build_master_audio(
        storyboard,
        narration_clips,
        music_path,
        master_wav,
        ffmpeg_bin=ffmpeg_bin,
    )

    end_16_png = output_dir / "end_card_16x9.png"
    end_9_png = output_dir / "end_card_9x16.png"
    is_sample = bool(storyboard.get("is_sample", False))
    render_end_card_image(storyboard["end_card"], 1920, 1080, end_16_png, is_sample=is_sample)
    render_end_card_image(storyboard["end_card"], 1080, 1920, end_9_png, is_sample=is_sample)

    render_aspect_variant(
        storyboard,
        shot_videos,
        master_wav,
        srt_path,
        end_16_png,
        out_16x9,
        width=1920,
        height=1080,
        ffmpeg_bin=ffmpeg_bin,
    )
    render_aspect_variant(
        storyboard,
        shot_videos,
        master_wav,
        srt_path,
        end_9_png,
        out_9x16,
        width=1080,
        height=1920,
        ffmpeg_bin=ffmpeg_bin,
    )

    min_d = 60.0 if enforce_duration_bounds else 1.0
    max_d = 90.0 if enforce_duration_bounds else 600.0
    val_16 = validate_output_video(
        out_16x9,
        expected_width=1920,
        expected_height=1080,
        min_duration_s=min_d,
        max_duration_s=max_d,
        ffprobe_bin=ffprobe_bin,
    )
    val_9 = validate_output_video(
        out_9x16,
        expected_width=1080,
        expected_height=1920,
        min_duration_s=min_d,
        max_duration_s=max_d,
        ffprobe_bin=ffprobe_bin,
    )

    report = {
        "project_id": storyboard["project_id"],
        "is_sample": is_sample,
        "fingerprint": fingerprint,
        "outputs": {
            "16x9": val_16,
            "9x16": val_9,
        },
    }
    atomic_write_json(report_path, report)
    write_cache_meta(out_16x9, fingerprint=fingerprint, stage="assemble", provider="ffmpeg", model_id="ffmpeg-assembly-v1")
    write_cache_meta(out_9x16, fingerprint=fingerprint, stage="assemble", provider="ffmpeg", model_id="ffmpeg-assembly-v1")

    elapsed = time.perf_counter() - t0
    logger.log(
        stage="assemble",
        shot_id=None,
        provider="ffmpeg",
        model_id="ffmpeg-assembly-v1",
        execution_status="generated",
        success=True,
        input_fingerprint=fingerprint,
        parameters={"formats": ["1920x1080", "1080x1920"]},
        execution_time_s=elapsed,
        resource_usage={"16x9_duration_s": val_16["duration_s"], "9x16_duration_s": val_9["duration_s"]},
        actual_cost_usd=0.0,
        estimated_list_price_usd=0.0,
        estimation_basis="Local FFmpeg H.264/AAC assembly & FFprobe validation",
        output_path=out_16x9,
    )

    return {
        "mp4_16x9": out_16x9,
        "mp4_9x16": out_9x16,
        "validation_report": report,
        "report_path": report_path,
    }


def run_radio_cut(
    storyboard: dict[str, Any],
    narration_clips: dict[str, Path],
    srt_path: Path,
    logger: RunLogger,
    *,
    music_path: Path | None = None,
    output_dir: Path = Path("outputs/final"),
    ffmpeg_bin: str = "ffmpeg",
    ffprobe_bin: str = "ffprobe",
    enforce_duration_bounds: bool = True,
) -> dict[str, Any]:
    """Export a black-screen radio cut MP4 (with burned-in English subtitles and audio) plus WAV."""
    output_dir.mkdir(parents=True, exist_ok=True)
    radio_wav = output_dir / "radio_cut.wav"
    radio_mp4 = output_dir / "radio_cut.mp4"
    report_path = output_dir / "radio_cut_validation.json"

    shots = storyboard["shots"]
    end_card_dur = float(storyboard["end_card"]["duration"])
    total_dur = sum(float(s["duration"]) for s in shots) + end_card_dur

    file_deps: dict[str, Path] = {
        "srt": srt_path,
        **{f"narr_{k}": v for k, v in sorted(narration_clips.items())},
    }
    if music_path is not None:
        file_deps["music"] = music_path

    fingerprint = compute_fingerprint(
        {
            "stage": "radio_cut",
            "shots": [{"id": s["id"], "duration": s["duration"]} for s in shots],
            "end_card_duration": end_card_dur,
            "resolution": "1920x1080",
            "has_music": music_path is not None,
        },
        file_deps=file_deps,
    )

    if check_cache(radio_mp4, fingerprint) is not None and radio_wav.exists() and report_path.exists():
        logger.log(
            stage="radio_cut",
            shot_id=None,
            provider="ffmpeg",
            model_id="ffmpeg-radio-cut-v1",
            execution_status="cached",
            success=True,
            input_fingerprint=fingerprint,
            parameters={"resolution": "1920x1080", "has_music": music_path is not None},
            execution_time_s=0.0,
            actual_cost_usd=0.0,
            estimated_list_price_usd=0.0,
            estimation_basis="Cache hit (radio_cut.mp4 unchanged)",
            output_path=radio_mp4,
        )
        return {
            "wav": radio_wav,
            "mp4": radio_mp4,
            "validation": json.loads(report_path.read_text(encoding="utf-8")),
            "report_path": report_path,
        }

    t0 = time.perf_counter()
    build_master_audio(
        storyboard,
        narration_clips,
        music_path=music_path,
        output_wav=radio_wav,
        ffmpeg_bin=ffmpeg_bin,
    )

    escaped_srt = _escape_ffmpeg_filter_path(srt_path)
    style = (
        "FontName=Arial,FontSize=15,PrimaryColour=&H00FFFFFF,OutlineColour=&H00000000,"
        "BackColour=&H88000000,BorderStyle=3,Outline=1,Shadow=0,Alignment=2,"
        "MarginV=28,MarginL=28,MarginR=28"
    )
    fd, tmp_name = tempfile.mkstemp(prefix=".tmp.radio_cut.", suffix=".mp4", dir=output_dir)
    os.close(fd)
    tmp_mp4 = Path(tmp_name)

    cmd = [
        ffmpeg_bin,
        "-y",
        "-f",
        "lavfi",
        "-i",
        f"color=c=black:s=1920x1080:r=24:d={total_dur:.3f}",
        "-i",
        str(radio_wav),
        "-vf",
        f"subtitles='{escaped_srt}':force_style='{style}',format=yuv420p",
        "-map",
        "0:v",
        "-map",
        "1:a",
        "-t",
        f"{total_dur:.3f}",
        "-c:v",
        "libx264",
        "-preset",
        "veryfast",
        "-crf",
        "20",
        "-pix_fmt",
        "yuv420p",
        "-c:a",
        "aac",
        "-b:a",
        "192k",
        "-movflags",
        "+faststart",
        str(tmp_mp4),
    ]
    try:
        _run_subprocess(cmd, "FFmpeg radio-cut MP4 assembly")
        os.replace(tmp_mp4, radio_mp4)
    except BaseException:
        tmp_mp4.unlink(missing_ok=True)
        raise

    min_d = 60.0 if enforce_duration_bounds else 1.0
    max_d = 90.0 if enforce_duration_bounds else 600.0
    validation = validate_output_video(
        radio_mp4,
        expected_width=1920,
        expected_height=1080,
        min_duration_s=min_d,
        max_duration_s=max_d,
        ffprobe_bin=ffprobe_bin,
    )
    atomic_write_json(report_path, validation)
    write_cache_meta(
        radio_mp4,
        fingerprint=fingerprint,
        stage="radio_cut",
        provider="ffmpeg",
        model_id="ffmpeg-radio-cut-v1",
        metadata={"has_music": music_path is not None},
    )

    elapsed = time.perf_counter() - t0
    logger.log(
        stage="radio_cut",
        shot_id=None,
        provider="ffmpeg",
        model_id="ffmpeg-radio-cut-v1",
        execution_status="generated",
        success=True,
        input_fingerprint=fingerprint,
        parameters={"resolution": "1920x1080", "has_music": music_path is not None},
        execution_time_s=elapsed,
        resource_usage={"duration_s": validation["duration_s"]},
        actual_cost_usd=0.0,
        estimated_list_price_usd=0.0,
        estimation_basis="Local black-screen radio cut MP4 + subtitles",
        output_path=radio_mp4,
    )
    return {
        "wav": radio_wav,
        "mp4": radio_mp4,
        "validation": validation,
        "report_path": report_path,
    }
