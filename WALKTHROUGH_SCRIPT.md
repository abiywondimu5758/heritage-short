# Walkthrough Recording Script (Target: ~4 min 30 sec, Max 5:00)

> **Pre-Recording Safety Checklist:**
> - **DO NOT open `.env` or print environment variables on screen.**
> - **DO NOT run `make film` against `outputs/`** during the live recording, or it will overwrite your production AI MP4s with synthetic placeholders. Use `--outputs-dir /tmp/walkthrough_demo --runs-log /tmp/walkthrough_demo/runs.jsonl` (or inspect pre-populated `outputs/` and demo selective regeneration cleanly in `/tmp/walkthrough_demo`).
> - Keep these windows ready: VS Code / terminal in repo root, `outputs/keyframes/keyframes_contact_sheet.png`, `outputs/final/heritage_short_16x9.mp4`, and `outputs/final/heritage_short_9x16.mp4`.

---

## 0:00 – 0:40 | Intro, Storyboard & Validation (`~40s`)

- **On Screen:** Show `storyboard.json` (lines 1–65: Amharic text + English subtitle + character refs + `shot_01`) and run `make validate` and `make test` in terminal:
  ```bash
  make validate
  make test
  ```
- **Say:**  
  *"Hi, this is Heritage Short — Buna Tetu (`ቡና ጠጡ`), an 85-second Ethiopian coffee ceremony short film built with a reproducible Python pipeline. Everything starts from `storyboard.json`, validated against a JSON Schema for UTF-8 Amharic text, reference files on disk, and our 60-to-90-second duration limit (`80s` story + `5s` AI disclosure). `make test` confirms all 27 unit and integration tests pass offline."*

---

## 0:40 – 1:35 | Architecture, Model Stack & Real Assets (`~55s`)

- **On Screen:** Briefly show `ARCHITECTURE.md` dependency diagram (Section 4), `outputs/keyframes/keyframes_contact_sheet.png`, `outputs/shots/shot_04.mp4`, and a quick 5-second clip from `heritage_short_16x9.mp4` and `heritage_short_9x16.mp4`.
- **Say:**  
  *"The pipeline has six stages orchestrated from `pipeline/cli.py`: validation, reference-conditioned keyframes via Cloudflare FLUX.2 Klein 4B (`1024x1024`), hybrid moving shots using Wan 2.2 I2V on `shot_04` with FFmpeg Ken Burns fallback, Amharic narration via Gemini 2.5 Flash TTS, original instrumental music via ACE-Step on ZeroGPU, and FFmpeg assembly with sidechain ducking, burned-in subtitles, and dual `16:9` and `9:16` exports."*

---

## 1:35 – 3:10 | Live Demo: Edit Shot, Selective Regeneration & Cache Reuse (`~1m 35s`)

> **Safe Demo Prep (run once BEFORE hitting record, off-camera):**
> ```bash
> mkdir -p /tmp/outputs && ln -sfn "$PWD/outputs/references" /tmp/outputs/references
> cp storyboard.json /tmp/demo_storyboard.json
> python3 -m pipeline.cli run --storyboard /tmp/demo_storyboard.json --mode synthetic \
>   --outputs-dir /tmp/walkthrough_demo --runs-log /tmp/walkthrough_demo/runs.jsonl
> ```
> Then **on camera** edit `shot_03.visual_prompt` in `/tmp/demo_storyboard.json` (or show changing one word) and run:
> ```bash
> python3 -m pipeline.cli run --storyboard /tmp/demo_storyboard.json --mode synthetic \
>   --outputs-dir /tmp/walkthrough_demo --runs-log /tmp/walkthrough_demo/runs.jsonl
> tail -n 34 /tmp/walkthrough_demo/runs.jsonl | python3 -c "import sys,json; [print(f'{r[\"stage\"]:10} {str(r.get(\"shot_id\") or \"-\"):8} {r[\"execution_status\"]}') for r in map(json.loads, sys.stdin)]"
> ```

- **On Screen:** Edit a visible word near the start of `shot_03.visual_prompt` inside `/tmp/demo_storyboard.json` (e.g. `"Medium two-shot"` → `"Warm sunlit two-shot"`), run the command above, and point at `runs.jsonl` showing `cached` vs `generated`.
- **Say:**  
  *"Every artifact writes a SHA-256 fingerprint sidecar (`.meta.json`). Here I prepared an isolated demo directory so I don't touch our final AI renders or burn free-tier quota. Watch what happens when I edit only `shot_03`'s `visual_prompt` and re-run: in `runs.jsonl`, shots 01, 02, and 04–10 hit cache in zero seconds, all 10 narration clips and music tracks hit cache, and ONLY `shot_03` keyframe, `shot_03` moving clip, and final assembly regenerate. And when we updated `shot_02`'s English subtitle after Round 1 feedback (`P3`), `narration.seed` and duration-decoupled fingerprints kept Gemini TTS 100% cached."*

---

## 3:10 – 4:10 | Failures, Recovery & Real Audience Trade-Offs (`~60s`)

- **On Screen:** Open `FAILURES.md` and `DESIGN.md` (Round 1 table + `EXP-11` / `run_20261126T072740Z_bc009f41` summary).
- **Say:**  
  *"Two real failures shaped the engineering. First, Gemini TTS's free tier has a strict 10-requests-per-day cap: early retries wasted attempts, so we added fail-fast `PerDay` quota detection and separated visual seeds from `narration.seed`. Second, during our final hybrid run, Wan 2.2 animated the coffee smoke in `shot_04`, while back-to-back `shot_08` hit `data: null` on the ZeroGPU Space after 4 retries and automatically fell back to FFmpeg Ken Burns without blocking the build. Similarly, resumable manifests let ACE-Step finish `candidate_2` after a network timeout."*
  *"On creative feedback, we revised character skin tones and granddaughter age, fixed `shot_02`–`shot_10` action alignment, and enlarged mobile subtitles, while honestly documenting `P2`'s feedback that AI TTS still sounds slightly synthetic compared to a native human speaker."*

---

## 4:10 – 4:35 | Wrap-Up & Costs (`~25s`)

- **On Screen:** Show `COSTS.md` and `outputs/final/heritage_short_16x9.mp4` (`85s` end card).
- **Say:**  
  *"Total direct model spend stayed at zero dollars inside Cloudflare's free Neuron quota and Hugging Face ZeroGPU, with everything logged in `runs.jsonl` and disclosed in a 5-second `MADE WITH AI` end card. Links to the repo, both `16:9` and `9:16` exports, and full reports are in the submission. Thank you."*
