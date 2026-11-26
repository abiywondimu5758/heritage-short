# Heritage Short — Reproducible AI Filmmaking Pipeline

**Buna Tetu (`ቡና ጠጡ`) — Generations Over the Coffee Ceremony** is a storyboard-driven, content-addressed AI filmmaking pipeline written in Python. From a single validated `storyboard.json`, it produces an `85.0s` Ethiopian coffee ceremony short film in Amharic with timed English subtitles, sidechain-ducked original AI music, and a `MADE WITH AI` end card exported in both horizontal (`1920x1080`) and vertical (`1080x1920`) H.264/AAC MP4 formats.

> **Project Status:** Phase C Production Build Complete (`run_20261126T072740Z_bc009f41`) — validated `16:9` and `9:16` exports (`85.0s`), `12` documented experiments (`EXP-01`–`EXP-11`), First Audience Test (`P1`–`P3`) complete, and Second Audience Test (`outputs/final/heritage_short_16x9.mp4` & `9x16.mp4`) pending real participant responses before final submission.

---

## Architecture Overview

Every stage is orchestrated by `pipeline/cli.py` and isolates dependencies via SHA-256 `.meta.json` sidecar fingerprints:

1. **Validation (`pipeline/validate.py`):** Validates `storyboard.json` against `schema/storyboard.schema.json` (JSON Schema Draft 2020-12), unique shot IDs, style/character references on disk, and `[60.0s, 90.0s]` duration bounds.
2. **References & Keyframes (`pipeline/references.py`, `pipeline/keyframes.py`):** Generates or loads character/style sheets and `1024x1024` keyframes via `@cf/black-forest-labs/flux-2-klein-4b` (using `input_image` conditioning for `emama` and `granddaughter`) or offline `SyntheticImageProvider`.
3. **Moving Shots (`pipeline/shots.py`):** Hybrid execution using `Wan-AI/Wan2.2-I2V-A14B` (`Saravutw/WAN2.2_I2V_LIGHTNING_4-8step_custom` ZeroGPU Space) for targeted AI-motion shots and `FFmpegFallbackVideoProvider` (Ken Burns zoom/pan) as deterministic fallback.
4. **Narration & Subtitles (`pipeline/narration.py`):** Synthesizes Amharic WAV narration via `gemini-2.5-flash-preview-tts` (`Kore`) or offline `SyntheticTTSProvider`. Narration audio caching uses `narration.seed` and excludes `english_subtitle` and target duration so subtitle/timing edits preserve TTS caches.
5. **Music (`pipeline/music.py`):** Generates `85.0s` instrumental candidates via `ACE-Step/Ace-Step` (`victor/ace-step-jam` ZeroGPU Space) with resumable manifest tracking (`ace_step_manifest.json`) or `SyntheticMusicProvider`.
6. **Assembly & Verification (`pipeline/assemble.py`):** Applies FFmpeg `sidechaincompress` audio ducking, EBU R128 loudness normalization (`loudnorm=I=-16:TP=-1.5:LRA=11`), burned-in `libass` English subtitles, and a `5.0s` `MADE WITH AI` end card, then verifies both MP4s with `ffprobe`.

---

## Prerequisites

- **Python:** `3.10+`
- **FFmpeg & FFprobe:** Tested with FFmpeg `8.0.1` compiled with `libx264`, `aac`, `libass`, and `libfreetype` (required for `subtitles` filter and `drawtext` end card).
- **Make:** GNU Make (optional convenience wrapper).

## Installation

```bash
git clone <YOUR_GITHUB_REPO_URL>
cd heritage-short
python3 -m pip install -r requirements.txt
cp .env.example .env
```

Verify your local setup immediately (no API keys required):

```bash
make validate
make test
```

---

## Environment Variables

Copy `.env.example` to `.env` (`.env` is gitignored — **never commit credentials**). Offline `synthetic` mode requires **no credentials**.

| Variable | Stage | Default / Example | Required For |
| --- | --- | --- | --- |
| `PIPELINE_MODE` | CLI default | `synthetic` | Selecting default `synthetic` vs `real` mode |
| `CLOUDFLARE_ACCOUNT_ID` | Stage 2 | *(empty)* | Cloudflare Workers AI FLUX keyframes/refs |
| `CLOUDFLARE_API_TOKEN` | Stage 2 | *(empty)* | Cloudflare Workers AI authentication |
| `CLOUDFLARE_IMAGE_MODEL` | Stage 2 | `@cf/black-forest-labs/flux-2-klein-4b` | Keyframe model override |
| `GEMINI_API_KEY` | Stage 4 | *(empty)* | Google Gemini Amharic TTS |
| `GEMINI_TTS_MODEL` | Stage 4 | `gemini-2.5-flash-preview-tts` | Gemini TTS model |
| `GEMINI_TTS_VOICE` | Stage 4 | `Kore` | Gemini TTS voice preset |
| `GEMINI_TTS_LANGUAGE_CODE` | Stage 4 | *(optional)* | Optional BCP-47 language override |
| `HF_TOKEN` | Stages 3 & 5 | *(or `~/.cache/huggingface/token`)* | Hugging Face ZeroGPU Spaces (`Wan 2.2`, `ACE-Step`) |
| `WAN_MODEL_ID` | Stage 3 | `Wan-AI/Wan2.2-I2V-A14B` | Logged model identifier for Wan 2.2 |
| `WAN_SPACE_HOST` | Stage 3 | `https://saravutw-wan2-2-i2v-lightning-4-8step-custom.hf.space` | ZeroGPU I2V Space endpoint |
| `ACE_STEP_MODEL_ID` | Stage 5 | `ACE-Step/Ace-Step (victor/ace-step-jam)` | Logged model identifier for music |
| `ACE_STEP_SPACE_HOST` | Stage 5 | `https://victor-ace-step-jam.hf.space` | ZeroGPU ACE-Step Space endpoint |
| `FFMPEG_BIN` / `FFPROBE_BIN` | Assembly | `ffmpeg` / `ffprobe` | Custom binary paths if needed |

---

## Commands & One-Command Execution

> **Safety Note:** Running `make film` directly writes synthetic artifacts into `outputs/`. If you have already generated production assets in `outputs/`, pass `--outputs-dir /tmp/heritage_demo --runs-log /tmp/heritage_demo/runs.jsonl` when testing offline synthetic builds.

```bash
# 1. Validate storyboard.json (schema, reference images on disk, 60-90s duration)
make validate

# 2. Run all 27 unit and integration tests (offline)
make test

# 3. Full one-command offline synthetic pipeline (safe on a fresh clone; zero credentials)
make film

# 4. Safe isolated synthetic demo without overwriting existing outputs/
python3 -m pipeline.cli run --storyboard storyboard.json --mode synthetic \
  --outputs-dir /tmp/heritage_demo --runs-log /tmp/heritage_demo/runs.jsonl

# 5. Hybrid production pipeline (FLUX.2 keyframes + Wan 2.2 shot_04 + FFmpeg Ken Burns + Gemini TTS + ACE-Step)
make film-prod

# 6. Early narration-only review build (85.0s radio cut MP4/WAV + SRT)
make radio-cut

# 7. Target a single shot or switch music candidate without regenerating upstream assets
python3 -m pipeline.cli run --storyboard storyboard.json --mode synthetic --shots shot_03
python3 -m pipeline.cli run --storyboard storyboard.json --mode synthetic --select-music 1 --approve-music
```

---

## Reproducibility, Caching & Outputs

- **Deterministic Content Addressing:** Every generated image, shot clip, narration WAV, music candidate, and final MP4 writes a `.meta.json` sidecar storing a SHA-256 fingerprint of all relevant inputs and upstream file hashes via atomic `os.replace` writes.
- **Narration & Subtitle Isolation:** Updating `english_subtitle` or `shot.seed` preserves cached Gemini TTS WAVs (via `narration.seed` and duration-independent audio keys) while still rebuilding `outputs/narration/subtitles.srt` and the final MP4s.
- **Audit Log:** `runs.jsonl` appends every model call, cache hit, fallback event, retry count, measured latency, and cost note (`471` logged records across development and production runs).
- **Outputs Layout:**
  - `outputs/references/` — Character and style references referenced by `storyboard.json`
  - `outputs/keyframes/` — Per-shot keyframes + `keyframes_contact_sheet.png`
  - `outputs/shots/` — Per-shot moving clips + `wan_manifest.json`
  - `outputs/narration/` — Amharic WAVs, `subtitles_approved.json`, `subtitles.srt`
  - `outputs/music/` — Instrumental candidates (`candidate_0.wav`–`2.wav`) + `selection.json`
  - `outputs/final/` — `heritage_short_16x9.mp4`, `heritage_short_9x16.mp4`, `validation_report.json`

---

## Known Limitations

- **Voice Naturalness (`P2` Feedback):** `gemini-2.5-flash-preview-tts` pronounces Amharic intelligibly across all 10 shots, but Participant `P2` identified synthetic prosody relative to a native human voice actor.
- **Free-Tier Quotas & Remote Fallbacks:** Gemini TTS free tier enforces `10` requests/day (`PerDay` errors fail fast in `pipeline/providers/gemini_tts.py`). On Hugging Face ZeroGPU (`run_20261126T072740Z_bc009f41`), `shot_04` succeeded via Wan 2.2 (`37.315s`), whereas back-to-back `shot_08` failed with `Wan Space returned error event: data: null` after 4 attempts and fell back cleanly to `ffmpeg-kenburns-v1`.
- **Hosted Non-Determinism:** Remote cloud/ZeroGPU inference weights and kernels can vary slightly across runs even with fixed seeds; exact run metadata is captured in `runs.jsonl`.
- **Visual & Framing Compromises:** In `shot_08`, the pouring pot rendered with a wider pitcher-like rim compared with the slender spouted clay *jebena* in `shot_07`. Tight `9:16` center-crops of two-person compositions (`shot_03`, `shot_10`) place outer face margins close to vertical screen edges.
- **Pending Verification:** Second Audience Test (`DESIGN.md` Section 4) still requires responses from three real participants viewing the completed MP4s.

---

## AI Disclosure & Documentation

All exported films include a `5.0s` `MADE WITH AI` end card disclosing AI-generated visuals (`@cf/black-forest-labs/flux-2-klein-4b`), motion (`Wan 2.2` + FFmpeg), voice (`gemini-2.5-flash-preview-tts`), and music (`ACE-Step`).

- [REPORT.md](REPORT.md) — Verified final engineering & reflection report
- [DESIGN.md](DESIGN.md) — Storyboard creative brief & audience feedback logs
- [ARCHITECTURE.md](ARCHITECTURE.md) — Stage contracts, dependency graph, caching & recovery
- [EXPERIMENTS.md](EXPERIMENTS.md) — 12 controlled experiments (`EXP-01`–`EXP-11`)
- [FAILURES.md](FAILURES.md) — Actual failures, root causes & recoveries
- [COSTS.md](COSTS.md) — Measured latencies, GPU minutes & free-tier usage
- [ETHICS.md](ETHICS.md) — Consent, licensing, disclosure & secret hygiene
- [WALKTHROUGH_SCRIPT.md](WALKTHROUGH_SCRIPT.md) — Under-5-minute submission demo script
- [SUBMISSION_CHECKLIST.md](SUBMISSION_CHECKLIST.md) — Assignment 1 & 2 readiness tracker
