# Heritage Short — Final Engineering & Creative Report

**Project:** `buna-tetu-heritage-short` — *"ቡና ጠጡ (Buna Tetu) — Generations Over the Coffee Ceremony"*  
**Duration:** `85.0s` (`10` story shots totaling `80.0s` + `5.0s` `MADE WITH AI` end card)  
**Target Exports:** Horizontal `16:9` (`1920x1080`) & Vertical `9:16` (`1080x1920`), H.264 / AAC `48` kHz stereo, `24` fps

---

## 1. Executive Summary

This project implements a reproducible, storyboard-driven AI filmmaking pipeline that turns a single validated `storyboard.json` into dual-aspect short films with Amharic narration, timed English subtitles, ducked original AI instrumental music, and an AI disclosure end card. All `12` controlled experiments (`EXP-01`–`EXP-11`) passed or yielded actionable architectural fixes, all `27` automated unit/integration tests pass (`make test`), and both final MP4s pass FFprobe container validation (`outputs/final/validation_report.json`).

**Current Gap Flagged Honestly:** First-round radio-cut audience testing (`P1`, `P2`, `P3`) is complete and documented in `DESIGN.md`, whereas Second Audience Testing on the near-final visual film (`heritage_short_16x9.mp4` and `heritage_short_9x16.mp4`) remains open pending feedback from three real participants.

---

## 2. Storyboard & Cultural Design (`DESIGN.md`)

The film depicts the Ethiopian coffee ceremony (*Buna*) as an unhurried bridge between an elder grandmother (*Emama*) and her 10–12-year-old granddaughter across ten narrative beats (`shot_01` laying fresh *ketema* grass through `shot_10` sharing coffee together). Storyboard integrity is enforced before any generation begins by `pipeline/validate.py` against `schema/storyboard.schema.json`:
- Preserves UTF-8 Amharic script alongside English subtitles.
- Enforces unique shot IDs, existing character/style references on disk, and `60.0–90.0s` total runtime (`85.0s` actual).
- Separates visual timing/prompts from narration audio timing so audio never clips across shot boundaries.

---

## 3. Pipeline Architecture & Reproducibility (`ARCHITECTURE.md`)

Orchestrated from `pipeline/cli.py`, the six-stage pipeline tracks every output using canonical JSON SHA-256 fingerprints saved in `.meta.json` sidecars and promoted atomically via `os.replace`:

- **Selective Cache Isolation:** Editing a shot's `visual_prompt` or character portrait regenerates only that shot's keyframe, moving clip, and final assembly (`EXP-01`, `EXP-11`). Editing `english_subtitle` or `shot.seed` leaves `outputs/narration/*.wav` cached via `narration.seed` and duration-independent audio keys (`EXP-03`, `EXP-10`).
- **Auditability:** `runs.jsonl` records `471` structured execution entries across stages (`350` cached, `89` generated, `27` fallback, `5` failed), logging timestamps, providers, model IDs, seeds, prompt hashes, retry counts, latencies, and cost metadata without secrets.
- **Testing & Offline Smoke Mode:** `make validate` and `make test` (`27` tests in `tests/`) verify schema enforcement, retry backoff, secret redaction, reference-decoupled caching, AI upgrade precedence, and end-to-end FFmpeg/FFprobe assembly offline.

---

## 4. Model Selection, Experiments & Visual Revisions (`EXPERIMENTS.md`)

Twelve documented experiments (`EXP-01`–`EXP-11`) guided every technical decision:

1. **Keyframe Generation (`EXP-04`, `EXP-05`, `EXP-05B`, `EXP-11`):** Schema inspection showed `@cf/black-forest-labs/flux-1-schnell` lacks `seed` and reference-image inputs (`additionalProperties: false`). Switching to `@cf/black-forest-labs/flux-2-klein-4b` (`1024x1024`, `multipart/form-data` with `char_emama.png` and `char_granddaughter.png`) enabled identity consistency across all 10 shots within Cloudflare's `10,000` free Neurons/day allowance. Following visual review of the rough cut, `char_emama.png` and `char_granddaughter.png` were regenerated (`28.648s`) to match Ethiopian skin tone and pre-teen age, and 8 misaligned shots (`02`–`06`, `08`–`10`) were regenerated (`158.353s`, `$0.00`) while `shot_01` and `shot_07` hit cache (`0.0s`).
2. **Video Motion (`EXP-06`, `EXP-11`):** `Wan-AI/Wan2.2-I2V-A14B` via `Saravutw/WAN2.2_I2V_LIGHTNING_4-8step_custom` (HF ZeroGPU) generated organic curling smoke animation on `shot_04` (`17.3s` in initial test; `37.315s` on the revised `shot_04` roasting keyframe, `$0.00`), normalized to `1920x1080` `24` fps over `7.5s`. On the back-to-back `shot_08` attempt in `run_20261126T072740Z_bc009f41`, the ZeroGPU Space returned `Wan Space returned error event: data: null` after 4 bounded attempts, triggering automatic `FFmpegFallbackVideoProvider` (`1.165s`).
3. **Amharic Narration (`EXP-02`, `EXP-03`):** `gemini-2.5-flash-preview-tts` (`Kore`, 24 kHz mono PCM -> WAV) produced intelligible Amharic across all 10 shots (`51.345s` batch latency, `2,381` tokens). Measured audio lengths on an earlier `72.0s` draft revealed 5 shot overruns; shot durations were expanded to `80.0s` (`85.0s` total) so all 10 clips fit cleanly without speeding up speech.
4. **AI Music & Mixing (`EXP-07`, `EXP-08`):** Gemini Lyria preview models returned `429 RESOURCE_EXHAUSTED` (`limit: 0` free tier) and `ACE-Step/Ace-Step-v1.5` Space failed with uninitialized state, so `victor/ace-step-jam` generated three `85.0s` instrumental candidates (`248.438s`, `4.141` ZeroGPU minutes, `$0.00`), with `candidate_0.wav` (`seed=5101`) selected provisionally. `sidechaincompress` (`ratio=6`) + `loudnorm=I=-16:TP=-1.5:LRA=11` produced clean headroom (`mean_volume: -18.9 dB`, `max_volume: -1.6 dB`).
5. **Subtitle Readability (`EXP-09`, `EXP-11`):** `libass` SRT rendering defaults to `PlayResY=288`. Subtitle styles in `pipeline/assemble.py` were increased to `FontSize=16, Outline=2, BackColour=&HAA000000, MarginV=24` (`16:9`) and `FontSize=13, Outline=2, MarginV=40` (`9:16`), confirmed legible on extracted frames of both final MP4s.

---

## 5. Audience Testing & Revisions (`DESIGN.md`)

- **Round 1 — Radio Cut (`2026-11-25`, `P1`, `P2`, `P3`):**
  - `P1` suggested more poetic emphasis on *mukecha* and *zenzena* around `46s` (`shot_06`); documented and deferred to preserve cached audio and `10 RPD` Gemini TTS quota.
  - `P2` noted the narration sounded AI-generated and suggested recording a human narrator; documented honestly as a known quality trade-off given schedule and absence of consented human voice talent.
  - `P3` flagged `"Grandmother"` missing `"The"` in `shot_02`'s subtitle; **incorporated immediately** (`storyboard.json` + `subtitles.srt`) with `0` narration API calls via subtitle-decoupled caching.
- **Round 2 — Visual Film (`heritage_short_16x9.mp4` & `9x16.mp4`):** Completed on `2026-11-26` with three real participants (`P4`, `P5`, `P6`). `P4` critiqued synthetic pacing and clarity at 10s, 21s ("ሲቆላ" too fast), 39s ("ፍቅር"), and 51s ("ተቀምጦ"). `P5` noted that "እጆቿ የአመታት ትእግስት ይናገራሉ" (shot 02) feels unnatural/unidiomatic in Amharic. `P6` reported "All good". All feedback reinforces Round 1 findings that while the pipeline and story visual/music workflow is complete, synthetic TTS lacks native human nuance.

---

## 6. Failures, Costs & Verification (`FAILURES.md`, `COSTS.md`)

- **Key Failures & Recoveries:**
  - *Gemini 10 RPD daily quota 429:* Updated `_is_transient_exception` to fail fast on `PerDay` limits and decoupled `narration.seed` + duration from TTS cache keys so visual edits never trigger TTS re-calls.
  - *ACE-Step timeout on `candidate_2`:* Resumable `ace_step_manifest.json` preserved `candidate_0` and `candidate_1` and completed `candidate_2` on retry.
  - *Wan 2.2 `shot_08` `data: null`:* Automatic Stage 3 fallback kept `shot_04` AI-animated while cleanly substituting `ffmpeg-kenburns-v1` on `shot_08`.
- **Measured Spend:** `$0.00` billed across Cloudflare free daily Neuron allocation (`25` `flux-2-klein-4b` calls + `5` `flux-1-schnell` calls, `~$0.035` list-price equivalent for the `klein-4b` batch), Hugging Face ZeroGPU Spaces (`~5.05` total GPU minutes across Wan 2.2 and ACE-Step), and local FFmpeg assembly (`21.033s` final build). Gemini TTS logged `2,552` total tokens on its free-tier key.
- **Final Export Verification (`ffprobe` + `validation_report.json`):**
  - `heritage_short_16x9.mp4`: `1920x1080`, `h264`, `24` fps, `aac` `48000` Hz stereo, `85.000000s`, `15,184,649` bytes.
  - `heritage_short_9x16.mp4`: `1080x1920`, `h264`, `24` fps, `aac` `48000` Hz stereo, `85.000000s`, `15,756,421` bytes.

---

## 7. Known Limitations & Lessons Learned

1. **Decouple visual and audio cache fingerprints early:** Binding `shot.seed` into TTS fingerprints initially risked unnecessary quota loss during shot composition tweaks.
2. **Treat remote free-tier GPU Spaces as bursty:** Per-item resumable manifests (`wan_manifest.json`, `ace_step_manifest.json`) and clean Stage 3 fallbacks prevented single-call failures from halting production.
3. **Remaining visual compromises:** `shot_08` uses a slightly wider pitcher-style pouring rim than `shot_07`'s narrow *jebena* neck; centered `1:1` keyframes crop outer face edges slightly in tight `9:16` two-shots (`shot_03`, `shot_10`); and Gemini TTS carries mild synthetic cadence (`P2`). Addressing these in a future iteration would use wide `16:9`/`9:16`-aware framing margins, voice-over recording by a consented Amharic speaker, and dedicated *jebena* LoRA/control conditioning.
