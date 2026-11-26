"""Deterministic local synthetic providers and FFmpeg motion fallback."""

from __future__ import annotations

import math
import os
import random
import subprocess
import tempfile
import time
import wave
from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image, ImageDraw, ImageFont

from pipeline.providers.base import (
    ImageProvider,
    MusicProvider,
    PermanentProviderError,
    ProviderResult,
    TTSProvider,
    VideoProvider,
)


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


def _write_wav_mono(path: Path, samples: np.ndarray, sample_rate: int = 24000) -> None:
    """Atomically write normalized float32 [-1, 1] mono audio samples to a 16-bit WAV file."""
    path.parent.mkdir(parents=True, exist_ok=True)
    clipped = np.clip(samples, -0.98, 0.98)
    pcm = (clipped * 32767.0).astype(np.int16)

    fd, tmp_name = tempfile.mkstemp(prefix=f".tmp.{path.stem}.", suffix=".wav", dir=path.parent)
    os.close(fd)
    tmp_path = Path(tmp_name)
    try:
        with wave.open(str(tmp_path), "wb") as wf:
            wf.setnchannels(1)
            wf.setsampwidth(2)
            wf.setframerate(sample_rate)
            wf.writeframes(pcm.tobytes())
        os.replace(tmp_path, path)
    except BaseException:
        tmp_path.unlink(missing_ok=True)
        raise


class SyntheticImageProvider(ImageProvider):
    """Deterministic Pillow keyframe generator for Phase A offline verification."""

    provider_name = "synthetic"
    model_id = "synthetic-pillow-v1"

    def generate_keyframe(
        self,
        *,
        shot_id: str,
        prompt: str,
        negative_prompt: str,
        seed: int,
        width: int,
        height: int,
        output_path: Path,
        reference_images: list[Path] | None = None,
        extra_params: dict[str, Any] | None = None,
    ) -> ProviderResult:
        t0 = time.perf_counter()
        rng = random.Random(seed)

        # Warm Ethiopian highland earth/sunrise palette derived deterministically from seed
        palettes = [
            ((42, 28, 24), (196, 122, 62), (242, 206, 148)),
            ((24, 38, 44), (92, 134, 118), (228, 212, 174)),
            ((54, 30, 32), (174, 88, 64), (240, 218, 178)),
            ((36, 36, 46), (138, 118, 92), (235, 224, 198)),
        ]
        sky_top, mid_tone, highlight = palettes[seed % len(palettes)]

        # Build vertical gradient sky using numpy for speed
        y_norm = np.linspace(0.0, 1.0, height, dtype=np.float32)[:, None]
        top_arr = np.array(sky_top, dtype=np.float32)
        mid_arr = np.array(mid_tone, dtype=np.float32)
        grad = top_arr * (1.0 - y_norm) + mid_arr * y_norm
        img_arr = np.broadcast_to(grad[:, None, :], (height, width, 3)).astype(np.uint8).copy()

        image = Image.fromarray(img_arr, mode="RGB")
        draw = ImageDraw.Draw(image)

        # Sun / focal glow
        sun_x = int(width * rng.uniform(0.25, 0.75))
        sun_y = int(height * rng.uniform(0.22, 0.45))
        sun_r = int(min(width, height) * rng.uniform(0.08, 0.14))
        draw.ellipse(
            (sun_x - sun_r, sun_y - sun_r, sun_x + sun_r, sun_y + sun_r),
            fill=highlight,
        )

        # Layered highland ridge silhouettes
        for layer_idx in range(3):
            base_y = int(height * (0.56 + layer_idx * 0.11))
            pts = [(0, height)]
            steps = 12
            for step in range(steps + 1):
                px = int(width * step / steps)
                jitter = rng.randint(-int(height * 0.06), int(height * 0.05))
                pts.append((px, base_y + jitter))
            pts.append((width, height))
            shade = tuple(max(12, int(c * (0.55 - layer_idx * 0.14))) for c in mid_tone)
            draw.polygon(pts, fill=shade)

        # Traditional woven border accent bars (top & bottom safe framing)
        bar_h = max(8, height // 64)
        accent_colors = [(198, 148, 56), (156, 52, 42), (62, 118, 72)]
        seg_w = max(24, width // 24)
        for idx, x in enumerate(range(0, width, seg_w)):
            col = accent_colors[idx % len(accent_colors)]
            draw.rectangle((x, 0, x + seg_w - 2, bar_h), fill=col)
            draw.rectangle((x, height - bar_h, x + seg_w - 2, height), fill=col)

        # Clear phase-A metadata card centered within 9:16 + 16:9 safe zone
        title_font = _load_font(max(18, height // 30))
        body_font = _load_font(max(14, height // 46))
        box_w = int(width * 0.28) if width > height else int(width * 0.72)
        box_h = int(height * 0.16)
        badge_margin_x = (width - box_w) // 2
        badge_margin_y = int(height * 0.08)

        draw.rectangle(
            (badge_margin_x, badge_margin_y, badge_margin_x + box_w, badge_margin_y + box_h),
            fill=(20, 16, 14),
            outline=highlight,
            width=2,
        )
        draw.text(
            (badge_margin_x + 16, badge_margin_y + 14),
            f"[PHASE A] {shot_id.upper()} | seed={seed}",
            fill=highlight,
            font=title_font,
        )
        snippet = prompt[:46] + ("..." if len(prompt) > 46 else "")
        draw.text(
            (badge_margin_x + 16, badge_margin_y + int(height * 0.075)),
            snippet,
            fill=(235, 228, 215),
            font=body_font,
        )

        output_path.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp_name = tempfile.mkstemp(prefix=f".{output_path.name}.", suffix=".png.tmp", dir=output_path.parent)
        os.close(fd)
        tmp_path = Path(tmp_name)
        try:
            image.save(tmp_path, format="PNG")
            os.replace(tmp_path, output_path)
        except BaseException:
            tmp_path.unlink(missing_ok=True)
            raise

        elapsed = time.perf_counter() - t0
        return ProviderResult(
            artifact_path=output_path,
            provider=self.provider_name,
            model_id=self.model_id,
            execution_time_s=elapsed,
            resource_usage={"width": width, "height": height, "cpu_only": True},
            actual_cost_usd=0.0,
            estimated_list_price_usd=0.0,
            estimation_basis="Local synthetic Pillow image generation",
            is_fallback=False,
        )


class FFmpegFallbackVideoProvider(VideoProvider):
    """Stage 3 FFmpeg Ken Burns (pan/zoom) motion generator over keyframe still images."""

    provider_name = "ffmpeg"
    model_id = "ffmpeg-kenburns-v1"

    def __init__(self, ffmpeg_bin: str = "ffmpeg") -> None:
        self.ffmpeg_bin = ffmpeg_bin

    def generate_shot(
        self,
        *,
        shot_id: str,
        keyframe_paths: list[Path],
        motion_prompt: str,
        duration_s: float,
        seed: int,
        width: int,
        height: int,
        fps: int,
        camera: dict[str, Any] | None,
        output_path: Path,
    ) -> ProviderResult:
        if not keyframe_paths or not keyframe_paths[0].exists():
            raise PermanentProviderError(f"Missing keyframe for shot '{shot_id}': {keyframe_paths}")

        t0 = time.perf_counter()
        source_image = keyframe_paths[0]
        cam = camera or {}
        motion = cam.get("motion", "zoom_in")
        intensity = float(cam.get("intensity", 0.08))
        total_frames = max(1, int(round(duration_s * fps)))

        # Build smooth, jitter-free filtergraph using 2x oversampling before zoompan/crop
        over_w = width * 2
        over_h = height * 2
        zoom_delta = max(0.02, min(0.25, intensity))

        if motion == "zoom_out":
            start_z = 1.0 + zoom_delta
            z_expr = f"max(1.0,{start_z:.4f}-{zoom_delta:.4f}*on/{total_frames})"
            vf = (
                f"scale={over_w}:{over_h}:force_original_aspect_ratio=increase,"
                f"crop={over_w}:{over_h},"
                f"zoompan=z='{z_expr}':d={total_frames}:x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':"
                f"s={width}x{height}:fps={fps},format=yuv420p"
            )
        elif motion == "pan_left":
            pan_w = int(width * (1.0 + zoom_delta))
            pan_h = int(height * (1.0 + zoom_delta))
            vf = (
                f"scale={pan_w}:{pan_h}:force_original_aspect_ratio=increase,"
                f"crop={pan_w}:{pan_h},"
                f"crop={width}:{height}:x='(iw-{width})*(1-t/{duration_s:.3f})':y='(ih-{height})/2',"
                f"fps={fps},format=yuv420p"
            )
        elif motion == "pan_right":
            pan_w = int(width * (1.0 + zoom_delta))
            pan_h = int(height * (1.0 + zoom_delta))
            vf = (
                f"scale={pan_w}:{pan_h}:force_original_aspect_ratio=increase,"
                f"crop={pan_w}:{pan_h},"
                f"crop={width}:{height}:x='(iw-{width})*(t/{duration_s:.3f})':y='(ih-{height})/2',"
                f"fps={fps},format=yuv420p"
            )
        elif motion == "static":
            vf = (
                f"scale={width}:{height}:force_original_aspect_ratio=increase,"
                f"crop={width}:{height},fps={fps},format=yuv420p"
            )
        else:  # zoom_in default
            z_expr = f"1.0+{zoom_delta:.4f}*on/{total_frames}"
            vf = (
                f"scale={over_w}:{over_h}:force_original_aspect_ratio=increase,"
                f"crop={over_w}:{over_h},"
                f"zoompan=z='{z_expr}':d={total_frames}:x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':"
                f"s={width}x{height}:fps={fps},format=yuv420p"
            )

        output_path.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp_name = tempfile.mkstemp(prefix=f".tmp.{output_path.stem}.", suffix=".mp4", dir=output_path.parent)
        os.close(fd)
        tmp_path = Path(tmp_name)

        cmd = [
            self.ffmpeg_bin,
            "-y",
            "-loop",
            "1",
            "-i",
            str(source_image),
            "-vf",
            vf,
            "-t",
            f"{duration_s:.3f}",
            "-c:v",
            "libx264",
            "-preset",
            "veryfast",
            "-crf",
            "20",
            "-pix_fmt",
            "yuv420p",
            "-an",
            "-movflags",
            "+faststart",
            str(tmp_path),
        ]

        try:
            proc = subprocess.run(cmd, capture_output=True, text=True, check=False)
            if proc.returncode != 0:
                raise PermanentProviderError(
                    f"FFmpeg Ken Burns failed for shot '{shot_id}' (code {proc.returncode}): {proc.stderr[-500:]}"
                )
            os.replace(tmp_path, output_path)
        except BaseException:
            tmp_path.unlink(missing_ok=True)
            raise

        elapsed = time.perf_counter() - t0
        return ProviderResult(
            artifact_path=output_path,
            provider=self.provider_name,
            model_id=self.model_id,
            execution_time_s=elapsed,
            resource_usage={"duration_s": duration_s, "width": width, "height": height, "fps": fps, "motion": motion},
            actual_cost_usd=0.0,
            estimated_list_price_usd=0.0,
            estimation_basis="Local FFmpeg Ken Burns fallback/synthetic motion",
            is_fallback=True,
        )


class SyntheticTTSProvider(TTSProvider):
    """Deterministic local speech-cadence WAV generator preserving Amharic text metadata."""

    provider_name = "synthetic"
    model_id = "synthetic-tts-v1"

    def synthesize(
        self,
        *,
        shot_id: str,
        text: str,
        target_max_duration_s: float,
        seed: int,
        output_path: Path,
        pronunciation_notes: str | None = None,
    ) -> ProviderResult:
        t0 = time.perf_counter()
        sample_rate = 24000
        # Deterministic duration proportional to Unicode character count, leaving room inside shot
        char_count = max(8, len(text.strip()))
        raw_dur = 1.8 + char_count * 0.055
        duration_s = round(min(max(1.8, raw_dur), max(1.8, target_max_duration_s - 0.8)), 3)

        num_samples = int(duration_s * sample_rate)
        t = np.linspace(0.0, duration_s, num_samples, endpoint=False, dtype=np.float32)

        # Generate warm formant-like syllable envelope so ducking is clearly measurable & audible
        syllable_rate = 3.8 + (seed % 5) * 0.15
        envelope = 0.5 * (1.0 - np.cos(2.0 * np.pi * syllable_rate * t))
        # Fade in/out 60ms
        fade_len = min(int(0.06 * sample_rate), num_samples // 4)
        if fade_len > 0:
            envelope[:fade_len] *= np.linspace(0.0, 1.0, fade_len, dtype=np.float32)
            envelope[-fade_len:] *= np.linspace(1.0, 0.0, fade_len, dtype=np.float32)

        base_f0 = 145.0 + (seed % 7) * 6.0
        f0 = base_f0 + 14.0 * np.sin(2.0 * np.pi * 0.7 * t)
        phase = 2.0 * np.pi * np.cumsum(f0) / sample_rate
        signal = (
            0.55 * np.sin(phase)
            + 0.28 * np.sin(2.0 * phase)
            + 0.14 * np.sin(3.0 * phase)
        ) * envelope * 0.38

        _write_wav_mono(output_path, signal.astype(np.float32), sample_rate=sample_rate)
        elapsed = time.perf_counter() - t0
        return ProviderResult(
            artifact_path=output_path,
            provider=self.provider_name,
            model_id=self.model_id,
            execution_time_s=elapsed,
            resource_usage={"audio_duration_s": duration_s, "sample_rate": sample_rate, "char_count": len(text)},
            actual_cost_usd=0.0,
            estimated_list_price_usd=0.0,
            estimation_basis="Local synthetic cadence TTS placeholder",
            is_fallback=False,
        )


class SyntheticMusicProvider(MusicProvider):
    """Deterministic Ethiopian Tizita-inspired acoustic instrumental candidate generator.

    Produces original algorithmic acoustic-style music (Karplus-Strong plucked krar strings,
    warm breathy washint-style melody, and soft sustained drone with subtle room reflections)
    as a 100% original, royalty-free fallback when ACE-Step 1.5 GPU execution is unavailable.
    """

    provider_name = "synthetic"
    model_id = "synthetic-pentatonic-v2"

    @staticmethod
    def _karplus_strong(freq_hz: float, duration_s: float, sample_rate: int, rng: random.Random) -> np.ndarray:
        n_samples = max(16, int(duration_s * sample_rate))
        delay = max(2, int(round(sample_rate / max(40.0, freq_hz))))
        buf = np.array([rng.uniform(-1.0, 1.0) for _ in range(delay)], dtype=np.float32)
        # Warm low-pass initial excitation
        buf = np.convolve(buf, np.array([0.25, 0.5, 0.25], dtype=np.float32), mode="same")
        out = np.zeros(n_samples, dtype=np.float32)
        idx = 0
        decay_factor = 0.9945
        for i in range(n_samples):
            nxt = (idx + 1) % delay
            val = decay_factor * 0.5 * (buf[idx] + buf[nxt])
            out[i] = val
            buf[idx] = val
            idx = nxt
        return out

    def generate_candidate(
        self,
        *,
        candidate_index: int,
        prompt: str,
        duration_s: float,
        seed: int,
        bpm: int,
        mood: str,
        output_path: Path,
    ) -> ProviderResult:
        t0 = time.perf_counter()
        sample_rate = 24000
        num_samples = int(math.ceil(duration_s * sample_rate))
        t = np.linspace(0.0, duration_s, num_samples, endpoint=False, dtype=np.float32)

        # Ethiopian Tizita minor-like pentatonic scale (A3 root, 5-note krar voicing)
        scale_hz = [220.0, 246.94, 261.63, 329.63, 349.23, 440.0, 493.88, 523.25]
        rng = random.Random(seed)
        beat_dur = 60.0 / max(40, bpm)
        signal = np.zeros(num_samples, dtype=np.float32)

        # Warm soft harmonic drone pad (root + fifth)
        pad_env = 0.75 + 0.25 * np.sin(2.0 * np.pi * (1.0 / (8.0 * beat_dur)) * t)
        signal += (0.09 * np.sin(2.0 * np.pi * 110.0 * t) + 0.05 * np.sin(2.0 * np.pi * 164.81 * t)) * pad_env

        # Plucked krar-style arpeggios and gentle washint-like sustained notes
        cur_t = 0.2
        step_idx = 0
        while cur_t < duration_s - 0.5:
            freq = rng.choice(scale_hz[:6]) if step_idx % 2 == 0 else rng.choice(scale_hz[2:])
            note_dur = min(beat_dur * rng.choice([1.0, 1.5, 2.0, 3.0]), duration_s - cur_t)
            start_idx = int(cur_t * sample_rate)
            pluck = self._karplus_strong(freq, note_dur, sample_rate, rng)
            end_idx = min(num_samples, start_idx + len(pluck))
            signal[start_idx:end_idx] += 0.28 * pluck[: end_idx - start_idx]

            # Add occasional warm airy flute-like sustained phrase every 4th beat
            if step_idx % 4 == 1 and note_dur >= beat_dur:
                flute_len = min(int(note_dur * 1.4 * sample_rate), num_samples - start_idx)
                if flute_len > 200:
                    ft = np.linspace(0.0, flute_len / sample_rate, flute_len, endpoint=False, dtype=np.float32)
                    flute_freq = freq * (2.0 if freq < 270.0 else 1.0)
                    vibrato = 1.0 + 0.004 * np.sin(2.0 * np.pi * 4.8 * ft)
                    flute_env = np.sin(np.pi * ft / (flute_len / sample_rate)) ** 1.6
                    flute = (
                        0.7 * np.sin(2.0 * np.pi * flute_freq * vibrato * ft)
                        + 0.18 * np.sin(4.0 * np.pi * flute_freq * vibrato * ft)
                    ) * flute_env
                    signal[start_idx : start_idx + flute_len] += 0.085 * flute

            cur_t += beat_dur * rng.choice([0.75, 1.0, 1.5])
            step_idx += 1

        # Subtle warm room echo (65ms and 115ms taps)
        d1 = int(0.065 * sample_rate)
        d2 = int(0.115 * sample_rate)
        wet = signal.copy()
        if num_samples > d1:
            wet[d1:] += 0.22 * signal[:-d1]
        if num_samples > d2:
            wet[d2:] += 0.14 * signal[:-d2]
        signal = wet

        # Smooth 2.0s fade-in and 3.0s fade-out
        fade_in = min(int(2.0 * sample_rate), num_samples // 4)
        fade_out = min(int(3.0 * sample_rate), num_samples // 4)
        if fade_in > 0:
            signal[:fade_in] *= np.linspace(0.0, 1.0, fade_in, dtype=np.float32)
        if fade_out > 0:
            signal[-fade_out:] *= np.linspace(1.0, 0.0, fade_out, dtype=np.float32)

        # Gentle peak normalization
        peak = float(np.max(np.abs(signal)))
        if peak > 0:
            signal = signal * (0.68 / peak)

        _write_wav_mono(output_path, signal.astype(np.float32), sample_rate=sample_rate)
        elapsed = time.perf_counter() - t0
        return ProviderResult(
            artifact_path=output_path,
            provider=self.provider_name,
            model_id=self.model_id,
            execution_time_s=elapsed,
            resource_usage={"audio_duration_s": round(duration_s, 3), "sample_rate": sample_rate, "bpm": bpm},
            actual_cost_usd=0.0,
            estimated_list_price_usd=0.0,
            estimation_basis="Original algorithmic Karplus-Strong Tizita synthesis (royalty-free local fallback)",
            is_fallback=True,
        )
