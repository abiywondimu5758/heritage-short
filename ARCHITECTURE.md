# Architecture — Heritage Short Pipeline

## 1. Overview

The Heritage Short pipeline is a deterministic, content-addressed, storyboard-driven AI filmmaking system written in Python and orchestrated via `pipeline/cli.py` (invoked directly or via `make film`).

Every artifact is derived from a single validated `storyboard.json` and tracked with SHA-256 input fingerprints, atomic file writes, and structured JSONL model-call logging (`runs.jsonl`).

## 2. Stage Inputs and Outputs

| Stage | Module | Inputs | Outputs |
| --- | --- | --- | --- |
| 1. Validation | `pipeline/validate.py` | `storyboard.json`, `schema/storyboard.schema.json` | Validated `Storyboard` model, duration/ref checks |
| 2. Keyframes | `pipeline/keyframes.py` | Shot `visual_prompt`, `seed`, `style_ref`, `character_refs`, ref images | `outputs/keyframes/<shot_id>_kf<idx>.png` + `.meta.json` |
| 3. Moving Shots | `pipeline/shots.py` | Upstream keyframe PNG(s) + hash, `motion_prompt`, `duration`, `camera` | `outputs/shots/<shot_id>.mp4` + `.meta.json` (+ Kaggle/Colab manifest) |
| 4. Narration & SRT | `pipeline/narration.py` | `narration.amharic`, `pronunciation_overrides`, `english_subtitle`, `subtitle_timing_override` | `outputs/narration/<shot_id>.wav`, `subtitles.srt`, `subtitles_approved.json` |
| 5. Music | `pipeline/music.py` | `music.prompt`, `seed`, `bpm`, `candidates`, total duration, selection manifest | `outputs/music/candidate_<idx>.wav`, `selection.json` |
| 6. Assembly | `pipeline/assemble.py` | All shot MP4s, narration WAVs, selected music WAV, `subtitles.srt`, `end_card` | `outputs/final/heritage_short_16x9.mp4`, `heritage_short_9x16.mp4`, `validation_report.json` |

## 3. Schema Contracts

`schema/storyboard.schema.json` (JSON Schema Draft 2020-12) enforces:
- Top-level `schema_version`, `project_id`, `title`, `is_sample`, `characters`, `styles`, `music`, `end_card`, and `shots`.
- Per-shot required fields: `id`, `narrative_purpose`, `narration` (`amharic`, `english_subtitle`), `duration`, `visual_prompt`, `motion_prompt`, `seed`, `style_ref`, `music_cue`.

Semantic validation in `pipeline/validate.py` additionally enforces:
- Unique `shot.id` values across the storyboard.
- Referential integrity: every `shot.style_ref` must exist in `styles`, and every entry in `shot.character_refs` must exist in `characters`.
- Any non-null `character.reference_image` file must exist on disk.
- Total film duration (`sum(shot.duration) + end_card.duration`) must be within `[60.0, 90.0]` seconds.

## 4. Dependency Graph & Cache Invalidation

```text
storyboard.json
  ├──► Stage 2 (Keyframes per shot) ──► Stage 3 (Moving Shot per shot) ──┐
  ├──► Stage 4 (Narration WAV per shot) ──► Timed SRT (actual durations) ┼──► Stage 6 (FFmpeg 16:9 & 9:16 + FFprobe)
  └──► Stage 5 (Music Candidates & Selection) ───────────────────────────┘
```

Each artifact has a `.meta.json` sidecar storing its deterministic SHA-256 `fingerprint` computed from canonical JSON (`sort_keys=True`, `ensure_ascii=False`) of:
- Stage name and provider/model identifier
- All relevant shot/music/style/character parameters and seeds
- SHA-256 digests of upstream artifact files (e.g., keyframe PNG bytes feed Stage 3; shot MP4s, narration WAVs, music WAV, and SRT feed Stage 6)

**Isolation guarantees:**
- Editing `shot_03.visual_prompt` changes only `shot_03` keyframe -> `shot_03` moving shot -> Stage 6 assembly. All other shots, all narration, and music remain cached.
- Editing `shot_03.narration.amharic` changes only `shot_03` narration WAV -> `subtitles.srt` -> Stage 6 assembly. Keyframes, moving shots, and music remain cached.
- All outputs and `.meta.json` files are written to temporary files in the target directory and promoted via `os.replace`, preventing partial writes on interruption.

## 5. Retry, Recovery, and Provider Substitution

- **Bounded Retries:** `pipeline/providers/base.py` separates `TransientProviderError` (rate limits, 5xx, timeouts) from `PermanentProviderError` (invalid credentials, missing required config, bad schema). Transient errors retry with exponential backoff up to `max_retries` (default 3) and record every attempt in `runs.jsonl`.
- **Resumable Remote Execution:** `pipeline/providers/wan.py` and `pipeline/providers/ace_step.py` serialize job manifests (`*_manifest.json`) tracking per-item status (`pending`, `submitted`, `completed`, `failed`), enabling Kaggle/Colab notebooks to resume without re-running completed shots.
- **Fallback Mode:** When video-generation providers are unavailable or `--fallback-video` is enabled, Stage 3 falls back transparently to `FFmpegFallbackVideoProvider` (Ken Burns zoom/pan over generated keyframes), logging `execution_status: "fallback"` in `runs.jsonl`.

## 6. Reproducibility, Active Integrations & Limitations

- **Active Film Providers:** Stage 2 uses `@cf/black-forest-labs/flux-2-klein-4b` (`1024x1024`, conditioned on `char_emama.png` / `char_granddaughter.png`); Stage 3 uses hybrid motion (`Wan-AI/Wan2.2-I2V-A14B` via `Saravutw/WAN2.2_I2V_LIGHTNING_4-8step_custom` on `shot_04` with `wan_manifest.json` and `FFmpegFallbackVideoProvider` on the remaining 9 shots); Stage 4 uses `gemini-2.5-flash-preview-tts` (`Kore`) with optional `narration.seed` decoupling; Stage 5 uses `ACE-Step/Ace-Step` (`victor/ace-step-jam` ZeroGPU Space) with `ace_step_manifest.json` resumable caching and `SyntheticMusicProvider` (`synthetic-pentatonic-v2`) as offline fallback.
- **Cloudflare `@cf/black-forest-labs/flux-1-schnell`:** Verified schema (`additionalProperties: false`) accepts only `prompt` (≤2048 chars) and `steps` (`1`–`8`), with no `seed` or reference-image support.
- **Cloud inference providers** (Cloudflare FLUX, Gemini TTS) may update hosted weights or non-deterministic kernels even with fixed seeds. Exact model identifiers and timestamps are logged in `runs.jsonl`.
- FFmpeg encoding across different hardware encoders/CPU architectures may vary slightly at the bitstream level; H.264/AAC container compliance, streams, resolutions, and durations are verified via `ffprobe`.
- Audio/video sync depends on real TTS audio duration not exceeding the corresponding `shot.duration` (enforced/checked during assembly).
