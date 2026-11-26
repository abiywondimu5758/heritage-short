# Experiments Log

> **Rule:** Never fabricate experimental results, latencies, or model outputs. Record only directly observed experiments. Templates below are ready for Phase B/C/D experiments.

## Experiment Template

- **ID:** `EXP-XX`
- **Date:** `YYYY-MM-DD`
- **Hypothesis:** What measurable improvement or behavior change is expected?
- **Controlled Change:** Exact single variable changed (everything else held constant).
- **Model and Parameters:** Provider, exact model ID, seed, resolution/sample rate, key parameters.
- **Result:** Pass / Fail / Inconclusive.
- **Measurement or Observed Evidence:** Actual command, duration, FFprobe metric, audio/visual observation, or `runs.jsonl` entry.
- **Decision:** Keep / Revert / Iterate.

---

## EXP-01: Phase A Baseline Synthetic Pipeline & Selective Cache Reuse
- **Hypothesis:** Content-addressed SHA-256 fingerprinting will reuse 100% of unchanged artifacts on repeated runs and regenerate only affected downstream stages when one shot's narration changes.
- **Controlled Change:** Run `make film` on `buna-tetu-heritage-short`, then edit only `shot_04.narration.amharic` on a test storyboard and re-run `python3 -m pipeline.cli run --mode synthetic`.
- **Model and Parameters:** `synthetic-pillow-v1`, `ffmpeg-kenburns-v1`, `synthetic-tts-v1`, `synthetic-pentatonic-v1`, `ffmpeg-assembly-v1` (24 fps, `1920x1080` + `1080x1920`).
- **Result:** Pass.
- **Measurement or Observed Evidence:** `runs.jsonl` `run_20261125T112020Z_25404d89` generated 24 + 10 fallback artifacts; `run_20261125T112057Z_54262098` logged `{'cached': 32, 'generated': 2}` with only `('narration', 'shot_04')` and `('assemble', None)` regenerated. `make test` passed `20/20` tests.
- **Decision:** Keep content-addressed sidecar `.meta.json` caching.

## EXP-02: Amharic Gemini TTS Pronunciation & Unicode Fidelity
- **Hypothesis:** `gemini-2.5-flash-preview-tts` (voice `Kore`) can pronounce natural Amharic narration including Ethiopian cultural terms (`ቄጠማ`, `ጀበና`, `ሲኒዎች`, `ቡና ጠጡ`) intelligibly from UTF-8 text.
- **Controlled Change:** Run live smoke test (`tts-test`) on `shot_01` Amharic text, then synthesize all 10 shots (`run_20261125T113515Z_cce30311`).
- **Model and Parameters:** `gemini-2.5-flash-preview-tts`, voice `Kore`, `response_modalities=["AUDIO"]`, 24 kHz 16-bit mono PCM -> WAV.
- **Result:** Pass.
- **Measurement or Observed Evidence:** Smoke test took `4.548s` (`171` tokens, `5.091s` audio). All 10 shots succeeded in `51.345s` total latency (`2,381` tokens; `shot_10` recovered after 3 bounded retries). Direct audio playback of `tts_smoke_test.wav`, `shot_08.wav`, and `shot_09.wav` confirmed clear, natural Amharic pronunciation.
- **Decision:** Keep `gemini-2.5-flash-preview-tts` (`Kore`) for Stage 4 narration.

## EXP-03: Gemini TTS Speaking Rate vs. Shot Duration Alignment
- **Hypothesis:** Measuring actual generated WAV durations and adjusting storyboard shot durations (with duration-independent TTS caching) prevents narration overruns without re-calling Gemini TTS.
- **Controlled Change:** Adjust `shot_02` (`7.0->9.5s`), `shot_03` (`7.0->7.8s`), `shot_05` (`7.0->9.2s`), `shot_08` (`7.5->8.8s`), and `shot_10` (`7.0->8.2s`), and set `GeminiTTSProvider.uses_target_duration = False`.
- **Model and Parameters:** `gemini-2.5-flash-preview-tts` (`Kore`) + `ffmpeg-radio-cut-v1` (`1920x1080`, H.264/AAC).
- **Result:** Pass (also uncovered 10 RPD free-tier quota limit on `gemini-2.5-flash-tts`).
- **Measurement or Observed Evidence:** Initial `72.0s` shots had 5 overruns (`shot_02` `8.491s`, `shot_03` `6.891s+0.2s`, `shot_05` `8.331s`, `shot_08` `8.051s`, `shot_10` `7.291s`). Adjusted storyboard totaled `85.0s` (`80.0s` shots + `5.0s` end card), and FFprobe verified `outputs/final/radio_cut.mp4` at `85.000000s` (`2,081,379` bytes) with all 10 clips fitting inside their shot durations.
- **Decision:** Keep measured-duration alignment and duration-independent TTS cache keys; fail fast on daily `PerDay` quota 429s.

## EXP-04: Cloudflare `@cf/black-forest-labs/flux-1-schnell` Schema & Smoke Test
- **Hypothesis:** `@cf/black-forest-labs/flux-1-schnell` can generate authentic Ethiopian coffee-ceremony imagery on the free tier (`shot_01`), and its schema reveals whether reference-image conditioning is supported.
- **Controlled Change:** Inspect `/ai/models/schema` and run 1 live `image-test` on `shot_01` (`steps=4`), then re-run to verify caching.
- **Model and Parameters:** `@cf/black-forest-labs/flux-1-schnell`, `steps=4` (`additionalProperties: false`: only `prompt` and `steps` accepted).
- **Result:** Partial Pass (great visual quality, but no reference-image or seed support).
- **Measurement or Observed Evidence:** `run_20261125T120544Z_02a6900d` generated `outputs/tests/shot_01_kf0.png` (`1024x1024` RGB PNG, `1,293,452` bytes) in `2.848s` (`$0.00` free Neuron allocation). Second run `run_20261125T120602Z_c229dc50` hit cache (`0.0s`).
- **Decision:** Do not use `flux-1-schnell` alone for multi-shot character consistency (`emama`, `granddaughter`); evaluate `flux-2-klein-4b` vs free GPU fallback (`EXP-05`).

## EXP-05: Reference-Conditioned Image Model Selection (`flux-2-klein-4b` vs `flux-2-klein-9b` vs `flux-1-schnell`)
- **Hypothesis:** `@cf/black-forest-labs/flux-2-klein-4b` works within the existing Cloudflare free Neuron allocation and preserves `emama` and `granddaughter` visual identity across multi-character scenes far better than unconditioned `flux-1-schnell`.
- **Controlled Change:** Tested 1 reference-conditioned generation on `@cf/black-forest-labs/flux-2-klein-4b` (`shot_05`, `seed=2105`, `1024x1024`, `multipart/form-data` with `char_emama.png` and `char_granddaughter.png`), after confirming `flux-1-schnell` lacks reference inputs and `flux-2-klein-4b` costs ~12x fewer Neurons than `flux-2-klein-9b`.
- **Model and Parameters:** `@cf/black-forest-labs/flux-2-klein-4b` (fixed 4-step inference, `width=1024`, `height=1024`, `seed=2105`, `input_image_0` + `input_image_1`).
- **Result:** Pass (within free allocation; strong identity preservation, minor smoke-placement prompt artifact).
- **Measurement or Observed Evidence:** Succeeded on existing Cloudflare account in `10.517s` (`outputs/tests/flux2_klein_4b_shot05_test.png`, `1024x1024` RGB PNG, `1,513,944` bytes, `$0.00` billed within 10,000 free Neurons/day; `~126–150` estimated Neurons / `~$0.0014` equivalent). Visual inspection confirmed accurate preservation of Emama's netela scarf, silver hair, and facial likeness, and the granddaughter's braided hair, green hair clip, and cream dress; smoke wisps appeared slightly close to Emama's mouth, addressable via prompt wording.
- **Decision:** Use `@cf/black-forest-labs/flux-2-klein-4b` for the 10-shot keyframe batch.

## EXP-05B: 10-Shot Reference-Conditioned Keyframe Batch (`flux-2-klein-4b`)
- **Hypothesis:** Locking `char_emama.png` and `char_granddaughter.png` as `input_image` references on `@cf/black-forest-labs/flux-2-klein-4b` yields consistent character identity across all 10 shots within the free Neuron quota, and explicit shape prompts fix `shot_05` smoke and `shot_07`/`shot_08` *jebena* geometry.
- **Controlled Change:** Generated all 10 keyframes (`1024x1024`, `seed=2101..2110`) via `generate-keyframes` (`run_20261125T190153Z_d0f50b9d`), then ran a second pass (`run_20261125T190444Z_610392f2`) to verify cache reuse.
- **Model and Parameters:** `@cf/black-forest-labs/flux-2-klein-4b`, `width=1024`, `height=1024`, `seed=2101..2110`, `input_image` / `input_image_0..1` conditioning.
- **Result:** 10/10 generated without errors; 7/10 visually strong (`shot_01`, `shot_02`, `shot_03`, `shot_04`, `shot_05`, `shot_07`, `shot_09`), 2–3 flagged for selective regeneration (`shot_06` extra person/arms, `shot_08` wide-rim teapot instead of narrow-necked *jebena*, `shot_10` missing coffee cups in hands).
- **Measurement or Observed Evidence:** Total latency `152.321s` (`11.220s`–`21.849s` per shot, `0` retries, `$0.00` billed within 10,000 free Neurons/day); `PIL.Image.verify()` passed 10/10 (`1024x1024` RGB PNG). Second run `run_20261125T190444Z_610392f2` hit cache `10/10` (`0` API calls).
- **Decision:** Present `keyframes_contact_sheet.png` for creator visual review and selectively regenerate only approved problem shots (`shot_06`, `shot_08`, and optionally `shot_10` / `shot_03`).

## EXP-06: Wan 2.2 Image-to-Video Integration (`shot_04`) & Hybrid FFmpeg Fallback
- **Hypothesis:** Generating genuine Wan 2.2 I2V motion on `shot_04` (roasting coffee beans & rising smoke) via a Hugging Face ZeroGPU Space and retiming cleanly into the 10-shot timeline upgrades motion realism while keeping FFmpeg Ken Burns on the remaining 9 shots.
- **Controlled Change:** Generated `shot_04_raw.mp4` (`640x640`, `16` fps, `4.0625s`) via `Saravutw/WAN2.2_I2V_LIGHTNING_4-8step_custom` (`/generate_video`, `steps=4`, `seed=2104`), registered it in `outputs/shots/wan_manifest.json`, fixed `pipeline/shots.py` so `--ai-video-shots shot_04` supersedes prior fallback caches, and normalized to `7.5s` `1920x1080` `24` fps.
- **Model and Parameters:** `Wan-AI/Wan2.2-I2V-A14B (Saravutw/WAN2.2_I2V_LIGHTNING_4-8step_custom)` (`shot_04`) + `ffmpeg-kenburns-v1` (`shot_01`–`03`, `05`–`10`).
- **Result:** Pass.
- **Measurement or Observed Evidence:** ZeroGPU inference completed in `17.3s` (`0.2883` GPU minutes, `$0.00`). Direct video frame inspection of `shot_04_raw.mp4` confirmed organic smoke curling upward over stable roasted beans. In `run_20261126T061036Z_4e245d6b`, `shot_04` adopted the Wan 2.2 clip (`0.664s` normalize/copy) while the other 9 shots reused cached FFmpeg Ken Burns clips.
- **Decision:** Keep hybrid Stage 3 (`shot_04` = Wan 2.2 I2V, remaining 9 shots = FFmpeg Ken Burns fallback).

## EXP-07: ACE-Step AI Music Generation (`victor/ace-step-jam`) vs. Gemini Lyria 3 / Official Space
- **Hypothesis:** Generating 3 `85.0s` instrumental candidates on an accessible ACE-Step ZeroGPU Space produces a genuine AI-generated score within the free allocation, replacing algorithmic synthesis.
- **Controlled Change:** Audited `lyria-3-clip-preview` / `lyria-3-pro-preview` (blocked: `limit: 0` free tier `429`), `ACE-Step/Ace-Step-v1.5` (Space uninitialized `gr.State`), and `victor/ace-step-jam` (`/generate`, `infer_step=8`, `guidance_scale=7.0`, `seeds=5101..5103`).
- **Model and Parameters:** `ACE-Step/Ace-Step (victor/ace-step-jam)`, `duration=85.0s`, `infer_step=8`, `guidance_scale=7.0`, `lyrics="[inst]"`, `bpm=72`.
- **Result:** Pass (resumable manifest recovered seamlessly after a transient network timeout on `candidate_2`).
- **Measurement or Observed Evidence:** `candidate_0.wav` (`181.422s`, `3.024` GPU min), `candidate_1.wav` (`34.917s`, `0.582` GPU min), and `candidate_2.wav` (`32.099s`, `0.535` GPU min) completed (`$0.00`). Direct playback verified all 3 tracks are pure instrumental (`candidate_0`: strings/woodwind pad; `candidate_1`: plucked motif + flute; `candidate_2`: krar/harp + expressive flute).
- **Decision:** Use ACE-Step AI candidates (`candidate_0.wav`–`2.wav`) in the rough cut and present all 3 for creator selection.

## EXP-08: Sidechain Audio Ducking & Loudness Normalization
- **Hypothesis:** FFmpeg `sidechaincompress` (`threshold=0.015`, `ratio=6`, `attack=80`, `release=450`) followed by `loudnorm=I=-16:TP=-1.5:LRA=11` keeps Amharic narration clear above the AI music score without clipping.
- **Controlled Change:** Assembled `outputs/final/master_mix.wav` mixing 10 Gemini TTS WAV clips with ACE-Step `candidate_0.wav`, then measured volume via FFmpeg `volumedetect`.
- **Model and Parameters:** `ffmpeg-assembly-v1` (`48` kHz stereo, `aac` `192k`).
- **Result:** Pass.
- **Measurement or Observed Evidence:** `ffmpeg -i outputs/final/master_mix.wav -af volumedetect` measured `mean_volume: -18.9 dB` and `max_volume: -1.5 dB` (`0` clipping).
- **Decision:** Retain current ducking and `loudnorm` parameters.

## EXP-09: Dual-Aspect (16:9 & 9:16) Framing & Subtitle Safe-Area Inspection
- **Hypothesis:** Centering key subjects inside `1024x1024` keyframes preserves visibility in both `1920x1080` and `1080x1920` crops while keeping burned-in subtitles inside platform safe areas.
- **Controlled Change:** Exported both `heritage_short_16x9.mp4` and `heritage_short_9x16.mp4` (`run_20261126T043009Z_a6208ddf`), validated with FFprobe, and visually inspected extracted frames at `58.0s` (`shot_08`) and `82.0s` (end card).
- **Model and Parameters:** `ffmpeg-assembly-v1` (`1920x1080` `MarginV=22` `FontSize=14`; `1080x1920` `MarginV=36` `FontSize=10`).
- **Result:** Partial Pass (`16:9` and end cards clean; `9:16` center-crop on `shot_08` clips left side of *jebena* spout).
- **Measurement or Observed Evidence:** FFprobe validated both MP4s (`85.0s`, `h264`, `aac`). Visual check of `rough_9x16_s08.png` showed readable safe-area subtitles and clear Emama portrait, with the *jebena* spout near the left crop boundary.
- **Decision:** Keep rough cut for Second Audience Test review; consider wider framing or pad/offset crop on `shot_08` for `9:16` in final polish if participants flag it.

## EXP-10: Radio-Cut Audience Feedback (P1, P2, P3) & Subtitle-Only Cache Preservation
- **Hypothesis:** Applying P3's English subtitle correction (`shot_02`) updates `subtitles.srt` and `radio_cut.mp4` while reusing 100% of cached Gemini TTS narration WAVs (`0` API calls).
- **Controlled Change:** Updated `shot_02.narration.english_subtitle` (`"Grandmother..."` → `"The grandmother..."`) in `storyboard.json` after collecting feedback from 3 real participants (`P1`, `P2`, `P3` on `2026-11-25`). Deferred `P1` (`shot_06` narration proposal) and `P2` (human voice recording) pending creator decision.
- **Model and Parameters:** `gemini-2.5-flash-preview-tts` (cached) + `ffmpeg-radio-cut-v1` (`1920x1080`, `24` fps).
- **Result:** Pass.
- **Measurement or Observed Evidence:** `run_20261125T182849Z_631f6e14` logged all 10 narration clips (`shot_01`–`shot_10`) as `cached` (`0` Gemini API calls), rebuilt `outputs/narration/subtitles.srt` (`00:00:07,200 --> 00:00:15,691`: `"The grandmother washes the green coffee beans..."`) and `outputs/final/radio_cut.mp4` (`85.0s`). `make test` passed `25/25` tests (`4.543s`).
- **Decision:** Keep subtitle-only changes decoupled from TTS audio cache fingerprints.

## EXP-11: Visual-Narration Alignment Revision, Character Consistency & Mobile Subtitle Readability
- **Hypothesis:** Regenerating `char_emama.png` (medium-to-deep brown Ethiopian complexion) and `char_granddaughter.png` (10–12-year-old age), refining prompts on `shot_02`, `03`, `04`, `06`, `08`, `10`, and increasing `libass` subtitle font/outline/box padding improves visual-narration match and mobile legibility while preserving `shot_01`, `shot_07`, all 10 Gemini TTS recordings, and ACE-Step `candidate_0`.
- **Controlled Change:** Updated `characters.emama` and `characters.granddaughter` + prompts for `shot_02`, `03`, `04`, `06`, `08`, `10` in `storyboard.json`; regenerated 2 char refs (`--chars-only`), 8 affected keyframes (`run_20261126T072246Z_fbf7e0b3`), and ran hybrid Wan 2.2 assembly (`--ai-video-shots shot_04,shot_08`, `run_20261126T072740Z_bc009f41`) with `FontSize=16/Outline=2` (`16:9`) and `FontSize=13/Outline=2/MarginV=40` (`9:16`).
- **Model and Parameters:** `@cf/black-forest-labs/flux-2-klein-4b` (`1024x1024`), `Wan-AI/Wan2.2-I2V-A14B (Saravutw/WAN2.2_I2V_LIGHTNING_4-8step_custom)`, `gemini-2.5-flash-preview-tts` (cached), `ACE-Step/Ace-Step` `candidate_0` (cached), `ffmpeg-assembly-v1`.
- **Result:** Pass (with documented `shot_08` Wan 2.2 ZeroGPU fallback to FFmpeg Ken Burns).
- **Measurement or Observed Evidence:** `shot_01` and `shot_07` hit keyframe cache (`0.0s`); 8 updated keyframes regenerated in `158.353s` (`$0.00`). In `run_20261126T072740Z_bc009f41`, `10/10` keyframes, `10/10` Gemini TTS clips, and `3/3` ACE-Step tracks were `cached` (`0` API calls). `shot_04` Wan 2.2 succeeded in `37.315s` (`$0.00`, organic curling smoke verified in `shot_04.mp4`), while `shot_08` returned `Wan Space returned error event: data: null` after 4 attempts and fell back cleanly to `ffmpeg-kenburns-v1` (`1.165s`). Both `heritage_short_16x9.mp4` (`15,184,649` bytes, `1920x1080`) and `heritage_short_9x16.mp4` (`15,756,421` bytes, `1080x1920`) passed FFprobe validation (`85.0s`, `mean_volume: -18.9 dB`, `max_volume: -1.6 dB`). Extracted frame inspection confirmed clear mobile/desktop subtitles and indoor room continuity in `shot_10`, with minor notes (`shot_08` pot rim more open/pitcher-like than `shot_07` narrow *jebena* neck; tight `9:16` edge crops on `shot_03` and `shot_10` two-shots).
- **Decision:** Keep revised exports and v2 backups (`outputs/final/v2_backup/`); keep `Makefile` `film-prod` pinned to `--ai-video-shots shot_04`.
