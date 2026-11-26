"""Stage 3 resumable notebook and HF Space adapter for Wan 2.2 image-to-video generation."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import tempfile
import time
from pathlib import Path
from typing import Any

import httpx

from pipeline.cache import atomic_write_json, sha256_file
from pipeline.providers.base import PermanentProviderError, ProviderResult, TransientProviderError, VideoProvider


def _read_hf_token() -> str:
    env_tok = os.getenv("HF_TOKEN", "").strip()
    if env_tok:
        return env_tok
    tok_file = Path.home() / ".cache" / "huggingface" / "token"
    if tok_file.exists():
        return tok_file.read_text(encoding="utf-8").strip()
    return ""


def _probe_duration_s(video_path: Path, ffprobe_bin: str = "ffprobe") -> float:
    proc = subprocess.run(
        [
            ffprobe_bin,
            "-v",
            "error",
            "-show_entries",
            "format=duration",
            "-of",
            "default=noprint_wrappers=1:nokey=1",
            str(video_path),
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    if proc.returncode != 0 or not proc.stdout.strip():
        raise PermanentProviderError(f"FFprobe failed measuring {video_path}: {proc.stderr}")
    return float(proc.stdout.strip())


def normalize_wan_clip_to_shot(
    raw_mp4: Path,
    output_mp4: Path,
    *,
    target_duration_s: float,
    width: int,
    height: int,
    fps: int,
    ffmpeg_bin: str = "ffmpeg",
    ffprobe_bin: str = "ffprobe",
) -> Path:
    """Retime and scale a raw Wan 2.2 output clip atomically to exact storyboard shot timing."""
    raw_dur = _probe_duration_s(raw_mp4, ffprobe_bin=ffprobe_bin)
    pts_ratio = target_duration_s / max(0.5, raw_dur)
    output_mp4.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix=f".tmp.{output_mp4.stem}.", suffix=".mp4", dir=output_mp4.parent)
    os.close(fd)
    tmp_path = Path(tmp_name)

    vf = (
        f"setpts={pts_ratio:.5f}*PTS,"
        f"scale={width}:{height}:force_original_aspect_ratio=increase,"
        f"crop={width}:{height},fps={fps},format=yuv420p"
    )
    cmd = [
        ffmpeg_bin,
        "-y",
        "-i",
        str(raw_mp4),
        "-vf",
        vf,
        "-t",
        f"{target_duration_s:.3f}",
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
            raise PermanentProviderError(f"FFmpeg Wan normalization failed: {proc.stderr[-400:]}")
        os.replace(tmp_path, output_mp4)
        return output_mp4
    except BaseException:
        tmp_path.unlink(missing_ok=True)
        raise


class WanNotebookVideoProvider(VideoProvider):
    """Resumable Kaggle/Colab notebook & HF Space adapter for Wan 2.2 I2V."""

    provider_name = "wan"

    def __init__(
        self,
        manifest_path: Path = Path("outputs/shots/wan_manifest.json"),
        artifacts_dir: Path = Path("outputs/shots/wan_artifacts"),
        model_id: str | None = None,
        space_host: str | None = None,
        use_hf_space: bool = True,
        ffmpeg_bin: str = "ffmpeg",
        ffprobe_bin: str = "ffprobe",
    ) -> None:
        self.manifest_path = manifest_path
        self.artifacts_dir = artifacts_dir
        self.space_host = space_host or os.getenv(
            "WAN_SPACE_HOST", "https://saravutw-wan2-2-i2v-lightning-4-8step-custom.hf.space"
        )
        self.model_id = model_id or os.getenv("WAN_MODEL_ID", "Wan-AI/Wan2.2-I2V-A14B")
        self.use_hf_space = use_hf_space
        self.ffmpeg_bin = ffmpeg_bin
        self.ffprobe_bin = ffprobe_bin

    def _load_manifest(self) -> dict[str, Any]:
        if self.manifest_path.exists():
            return json.loads(self.manifest_path.read_text(encoding="utf-8"))
        return {"model_id": self.model_id, "jobs": {}}

    def _invoke_hf_space(
        self,
        *,
        keyframe_path: Path,
        motion_prompt: str,
        seed: int,
        raw_out_path: Path,
        token: str,
    ) -> float:
        headers = {"Authorization": f"Bearer {token}"} if token else {}
        t0 = time.perf_counter()
        with httpx.Client(timeout=240.0, headers=headers) as client:
            with keyframe_path.open("rb") as fh:
                up = client.post(
                    f"{self.space_host}/gradio_api/upload",
                    files={"files": (keyframe_path.name, fh, "image/png")},
                )
            if up.status_code >= 400:
                raise TransientProviderError(f"Wan Space upload HTTP {up.status_code}")
            remote_path = up.json()[0]

            info = client.get(f"{self.space_host}/gradio_api/info").json()
            wan_params = info["named_endpoints"]["/generate_video"]["parameters"]
            wdata = [p.get("parameter_default") for p in wan_params]
            wdata[0] = {
                "path": remote_path,
                "orig_name": keyframe_path.name,
                "mime_type": "image/png",
                "is_stream": False,
                "meta": {"_type": "gradio.FileData"},
            }
            wdata[2] = motion_prompt
            wdata[3] = 4
            wdata[5] = 4.0
            wdata[8] = seed
            wdata[9] = False

            call_r = client.post(f"{self.space_host}/gradio_api/call/generate_video", json={"data": wdata})
            if call_r.status_code >= 400:
                raise TransientProviderError(f"Wan Space call HTTP {call_r.status_code}")
            ev = call_r.json()["event_id"]

            video_url: str | None = None
            last_event = ""
            with client.stream("GET", f"{self.space_host}/gradio_api/call/generate_video/{ev}") as s:
                for line in s.iter_lines():
                    if line.startswith("event:"):
                        last_event = line.split(":", 1)[1].strip()
                    elif line.startswith("data:") and last_event == "complete":
                        parsed = json.loads(line.split(":", 1)[1].strip())
                        item = parsed[0] if isinstance(parsed, list) and parsed else parsed
                        if isinstance(item, dict):
                            video_url = item.get("url")
                    elif line.startswith("data:") and last_event == "error":
                        raise TransientProviderError(f"Wan Space returned error event: {line[:200]}")

            if not video_url:
                raise TransientProviderError("Wan Space completed without returning video URL")
            dl = client.get(video_url)
            if dl.status_code != 200 or not dl.content:
                raise TransientProviderError(f"Failed downloading Wan Space video: HTTP {dl.status_code}")
            raw_out_path.parent.mkdir(parents=True, exist_ok=True)
            raw_out_path.write_bytes(dl.content)
        return time.perf_counter() - t0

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
        t0 = time.perf_counter()
        if not keyframe_paths or not keyframe_paths[0].exists():
            raise PermanentProviderError(f"Missing keyframe for Wan 2.2 shot '{shot_id}'")

        manifest = self._load_manifest()
        keyframe_sha = sha256_file(keyframe_paths[0])
        job = manifest.setdefault("jobs", {}).get(shot_id)

        # If a completed artifact matching the keyframe digest exists, normalize/adopt it!
        if (
            job
            and job.get("status") == "completed"
            and job.get("keyframe_sha256") == keyframe_sha
            and job.get("artifact_path")
        ):
            src = Path(job["artifact_path"])
            if src.exists() and src.stat().st_size > 0:
                normalize_wan_clip_to_shot(
                    src,
                    output_path,
                    target_duration_s=duration_s,
                    width=width,
                    height=height,
                    fps=fps,
                    ffmpeg_bin=self.ffmpeg_bin,
                    ffprobe_bin=self.ffprobe_bin,
                )
                return ProviderResult(
                    artifact_path=output_path,
                    provider=self.provider_name,
                    model_id=job.get("model_id", self.model_id),
                    execution_time_s=time.perf_counter() - t0,
                    resource_usage={"gpu_minutes": job.get("gpu_minutes"), "remote_artifact": True},
                    actual_cost_usd=0.0,
                    estimated_list_price_usd=job.get("estimated_list_price_usd"),
                    estimation_basis="Wan 2.2 ZeroGPU/notebook execution (retimed cleanly to shot duration)",
                    is_fallback=False,
                )

        token = _read_hf_token()
        if self.use_hf_space and token:
            raw_path = self.artifacts_dir / f"{shot_id}_raw.mp4"
            gpu_secs = self._invoke_hf_space(
                keyframe_path=keyframe_paths[0],
                motion_prompt=motion_prompt,
                seed=seed,
                raw_out_path=raw_path,
                token=token,
            )
            normalized_path = self.artifacts_dir / f"{shot_id}.mp4"
            normalize_wan_clip_to_shot(
                raw_path,
                normalized_path,
                target_duration_s=duration_s,
                width=width,
                height=height,
                fps=fps,
                ffmpeg_bin=self.ffmpeg_bin,
                ffprobe_bin=self.ffprobe_bin,
            )
            output_path.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(normalized_path, output_path)
            gpu_mins = round(gpu_secs / 60.0, 4)

            manifest["jobs"][shot_id] = {
                "shot_id": shot_id,
                "status": "completed",
                "model_id": f"{self.model_id} (Saravutw/WAN2.2_I2V_LIGHTNING_4-8step_custom)",
                "keyframe_path": str(keyframe_paths[0]),
                "keyframe_sha256": keyframe_sha,
                "motion_prompt": motion_prompt,
                "duration_s": duration_s,
                "seed": seed,
                "width": width,
                "height": height,
                "fps": fps,
                "camera": camera or {},
                "gpu_minutes": gpu_mins,
                "raw_artifact_path": str(raw_path),
                "artifact_path": str(normalized_path),
            }
            atomic_write_json(self.manifest_path, manifest)

            return ProviderResult(
                artifact_path=output_path,
                provider=self.provider_name,
                model_id=manifest["jobs"][shot_id]["model_id"],
                execution_time_s=time.perf_counter() - t0,
                resource_usage={"duration_s": duration_s, "gpu_minutes": gpu_mins, "hf_zerogpu_space": self.space_host},
                actual_cost_usd=0.0,
                estimated_list_price_usd=None,
                estimation_basis="Hugging Face ZeroGPU Space free execution (Wan 2.2 I2V Lightning)",
                is_fallback=False,
            )

        manifest["jobs"][shot_id] = {
            "shot_id": shot_id,
            "status": "pending",
            "model_id": self.model_id,
            "keyframe_path": str(keyframe_paths[0]),
            "keyframe_sha256": keyframe_sha,
            "motion_prompt": motion_prompt,
            "duration_s": duration_s,
            "seed": seed,
            "width": width,
            "height": height,
            "fps": fps,
            "camera": camera or {},
            "artifact_path": str(self.artifacts_dir / f"{shot_id}.mp4"),
        }
        atomic_write_json(self.manifest_path, manifest)

        raise TransientProviderError(
            f"Wan 2.2 remote artifact not yet available for '{shot_id}'. "
            f"Job written to {self.manifest_path}; run notebooks/wan_kaggle.ipynb or enable FFmpeg fallback."
        )
