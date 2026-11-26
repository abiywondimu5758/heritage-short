# Failures & Recovery Log

> Record actual failures encountered during development, integration, and production, along with root cause, attempted fixes, and verified outcomes. Do not invent failures.

## Entry Template

- **Date:** `YYYY-MM-DD`
- **Stage / Provider:**
- **Symptom / Error Message:**
- **Root Cause:**
- **Attempted Fix:**
- **Outcome:**

---

*(Documented actual failures below.)*

- **Date:** `2026-11-25`
- **Stage / Provider:** Stage 4 / `gemini_tts` (`gemini-2.5-flash-preview-tts`)
- **Symptom / Error Message:** Initial `shot_10` TTS synthesis encountered transient API errors requiring `3` bounded retries (`runs.jsonl`, `run_20261125T113515Z_cce30311`), and initial shot durations (`7.0s`–`7.5s`) were shorter than measured Amharic TTS audio on `shot_02` (`8.491s`), `shot_03` (`6.891s + 0.2s`), `shot_05` (`8.331s`), `shot_08` (`8.051s`), and `shot_10` (`7.291s`).
- **Root Cause:** Transient upstream rate/service error on `shot_10`, plus estimated shot durations underestimating natural Amharic TTS speaking pace.
- **Attempted Fix:** Bounded exponential backoff (`RetryPolicy(max_retries=3)`) recovered `shot_10` automatically; updated shot durations in `storyboard.json` (`80.0s` shots + `5.0s` end card = `85.0s` total) based on measured WAV durations and excluded `target_max_duration_s` from `GeminiTTSProvider`'s cache fingerprint so duration tweaks do not invalidate existing TTS audio.
- **Outcome:** Resolved — `shot_10` succeeded on retry and all 10 shots fit within their storyboard durations.

- **Date:** `2026-11-25`
- **Stage / Provider:** Stage 4 / `gemini_tts` (`gemini-2.5-flash-preview-tts`)
- **Symptom / Error Message:** `429 RESOURCE_EXHAUSTED` on `shot_05` during a full re-run after changing `narration.py`'s cache fingerprint (`GenerateRequestsPerDayPerProjectPerModel-FreeTier`, limit `10` requests/day, `retryDelay: 73266s`).
- **Root Cause:** Free-tier Gemini TTS allows 10 requests/day on `gemini-2.5-flash-tts`, and `_is_transient_exception` treated daily-quota 429s as transient, causing 4 wasted retry attempts against a 20-hour reset window.
- **Attempted Fix:** Updated `_is_transient_exception` in `pipeline/providers/gemini_tts.py` to treat `perday` / `per day limit exceeded` quota errors as `PermanentProviderError` (fail fast with actionable message), and migrated sidecar `.meta.json` fingerprints for the already-generated `shot_05`–`shot_10` WAVs to the duration-independent schema.
- **Outcome:** Resolved — `radio_cut.mp4` (`85.0s`) assembled from all 10 genuine Gemini TTS WAVs with 100% cache reuse and zero wasted quota.

- **Date:** `2026-11-26`
- **Stage / Provider:** Stage 2 & Stage 4 / `cloudflare` (`flux-2-klein-4b`) + `gemini_tts` (`shot_08`)
- **Symptom / Error Message:** (1) Selective regeneration of `shot_08` using `shot_07_kf0.png` + `char_emama.png` produced a floating pot pouring two streams in front of Emama's face. (2) Updating `shot_08.seed` (`2108` → `2208`) to fix the visual composition unexpectedly invalidated `shot_08.wav`'s Gemini TTS cache and hit sandbox DNS error `[Errno 8]`.
- **Root Cause:** Blending two tight close-up references compressed spatial depth in `shot_08`; additionally, `pipeline/narration.py` coupled TTS cache keys to the top-level visual `shot.seed`.
- **Attempted Fix:** Replaced `shot_08` prompt with a waist-up three-quarter pouring composition (`seed=2208`, `char_emama.png` only) and added optional `narration.seed` (`2108`) in `schema/storyboard.schema.json` and `pipeline/narration.py` so visual seed changes never invalidate cached TTS audio.
- **Outcome:** Resolved — `shot_08_kf0.png` shows Emama gripping the tall-necked *jebena* cleanly, and `shot_08.wav` remained cached (`0` Gemini TTS calls).

- **Date:** `2026-11-26`
- **Stage / Provider:** Stage 3 (`Wan-AI/Wan2.2-I2V-A14B`) & Stage 5 (`ACE-Step/Ace-Step1.5` / Gemini `lyria-3-*`)
- **Symptom / Error Message:** `Wan-AI/Wan2.2-I2V-A14B` HF Inference Providers only exposed paid endpoints (`fal-ai`, `wavespeed`); Gemini `lyria-3-clip-preview` / `lyria-3-pro-preview` returned `429 RESOURCE_EXHAUSTED` (`limit: 0` free tier); `ACE-Step/Ace-Step-v1.5` Space returned `"Model not fully initialized"` (`gr.State`); and `victor/ace-step-jam` timed out on `candidate_2` after completing `candidate_0` and `candidate_1`.
- **Root Cause:** Free-tier limits and uninitialized Gradio session state on official Space, plus a transient network read timeout during `candidate_2` on ZeroGPU.
- **Attempted Fix:** Integrated `Saravutw/WAN2.2_I2V_LIGHTNING_4-8step_custom` (`shot_04` I2V, `17.3s`) + `FFmpegFallbackVideoProvider` (`shot_01–03`, `05–10`), and integrated `victor/ace-step-jam` ACE-Step Space with resumable `ace_step_manifest.json` caching. Re-running the pipeline reused `candidate_0` and `candidate_1` from cache and completed `candidate_2` (`32.099s`).
- **Outcome:** Resolved — `heritage_short_16x9.mp4` and `heritage_short_9x16.mp4` (`85.0s`) assembled with real AI keyframes (`flux-2-klein-4b`), real AI narration (`gemini-2.5-flash-preview-tts`), real AI motion on `shot_04` (`Wan 2.2`), and real AI music (`ACE-Step`).

- **Date:** `2026-11-26`
- **Stage / Provider:** Stage 3 / `wan` (`Saravutw/WAN2.2_I2V_LIGHTNING_4-8step_custom`, `shot_08`)
- **Symptom / Error Message:** During the visual-narration revision run (`run_20261126T072740Z_bc009f41`), `shot_04` succeeded via Wan 2.2 (`37.315s`), whereas `shot_08` failed all 4 bounded attempts with `Wan Space returned error event: data: null`.
- **Root Cause:** Free HF ZeroGPU Space (`Saravutw/WAN2.2_I2V_LIGHTNING_4-8step_custom`) returned an empty SSE error event (`data: null`) on the back-to-back second ZeroGPU request (rate/GPU allocation or transient Space rejection).
- **Attempted Fix:** Pipeline's automatic Stage 3 fallback handler caught the exhausted `wan` error and rendered `shot_08` using `FFmpegFallbackVideoProvider` (`ffmpeg-kenburns-v1`, `1.165s`), per the approved fallback plan.
- **Outcome:** Resolved via automatic fallback — `shot_04` retains Wan 2.2 AI motion, `shot_08` renders cleanly via FFmpeg Ken Burns, and both `85.0s` exports succeeded without blocking assembly.
