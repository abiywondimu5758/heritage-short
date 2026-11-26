# Costs & Resource Usage

> **Policy:** Distinguish actual measured API charges and GPU minutes from list-price estimates. Never fabricate latency, GPU time, or spend. Do not run paid API calls without explicit creator approval.

## Summary by Stage

| Stage | Provider / Model | Mode | Calls | Measured Latency (s) | Measured GPU Minutes | Actual Cost (USD) | Estimated List-Price Equivalent (USD) | Notes |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Keyframes (Refs & Smoke) | Cloudflare Workers AI (`@cf/black-forest-labs/flux-1-schnell`) | Phase B/C (1 smoke + 4 ref gens) | 5 | 2.848s (`shot_01`), 12.657s (3 refs), 2.561s (style regen) | 0 | $0.00 (free daily Neuron allocation) | Not separately billed within 10,000 free Neurons/day | `1024x1024` outputs; `char_emama` + `char_granddaughter` cached on 2nd run (`0.0s`) |
| Keyframes (10-Shot Batch + Regen) | Cloudflare Workers AI (`@cf/black-forest-labs/flux-2-klein-4b`) | Phase C (initial + 2 char refs + 8 aligned shots) | 25 | 415.265s total (`228.264s` initial + `28.648s` 2 char refs + `158.353s` 8 shots) | 0 | $0.00 (within 10,000 free Neurons/day) | ~$0.035 list-price eq. (~3,200 Neurons est. across 25 calls) | `1024x1024` RGB PNGs; `shot_01` & `shot_07` preserved via cache (`0.0s`); `10/10` cached in final assembly |
| Moving Shots (AI Video) | Wan 2.2 (`Saravutw/WAN2.2_I2V_LIGHTNING_4-8step_custom`) | Phase C (`shot_04` I2V v1 + revised `shot_04`) | 2 (+ 1 failed `shot_08`) | 17.3s (`v1`) + 37.315s (`v2`) remote | ~0.91 est. | $0.00 (HF ZeroGPU Space) | ~$0.10–$0.20 est. commercial I2V | Revised `shot_04` retimed to `1920x1080` `7.5s` `24`fps; `shot_08` fell back to FFmpeg |
| Moving Shots (Fallback) | FFmpeg Ken Burns (`ffmpeg-kenburns-v1`) | Phase C (9 shots: `01–03`, `05–10`) | 9 | Local CPU | 0 | $0.00 | $0.00 (local) | Used for remaining 9 shots cleanly |
| Narration | Gemini TTS (`gemini-2.5-flash-preview-tts`, voice `Kore`) | Phase B/C (live test + 10 shots) | 11 | 4.548s (smoke) + 51.345s (10 shots) | 0 | Unbilled / verify API tier | Not estimated (2,552 total tokens logged in `runs.jsonl`) | `10/10` cached in final assembly run (`0` extra calls) |
| Music (AI Model) | ACE-Step (`victor/ace-step-jam` ZeroGPU Space) | Phase C (3 candidates, `85.0s` each) | 3 | 248.438s (`181.422s` + `34.917s` + `32.099s`) | 4.1406 | $0.00 (HF ZeroGPU Space) | Not estimated | Resumed `candidate_2` cleanly after timeout; `candidate_0..2` all cached on re-run |
| Assembly | FFmpeg (`ffmpeg-assembly-v1`) | Phase C (final 16:9 + 9:16 revision) | 1 | 21.033s | 0 | $0.00 | $0.00 (local) | Exported `1920x1080` (`15,184,649` bytes) & `1080x1920` (`15,756,421` bytes), `85.0s` each |

*(Updated from `runs.jsonl` after verified pipeline runs and Phase B integrations.)*

## Reference Pricing Estimates (Unverified / Not Yet Invoked)

- **`@cf/black-forest-labs/flux-2-klein-4b` (estimated list-price / Neuron rate from Cloudflare docs):** `26.05` Neurons (`$0.000287`) per 512×512 output tile + `5.37` Neurons (`$0.000059`) per 512×512 input tile (~`126` Neurons / `~$0.0014` per 1024×1024 image with one 1024×1024 reference). Marked `partner: true` in `/models/search`.
- **`@cf/black-forest-labs/flux-2-klein-9b` (estimated list-price / Neuron rate from Cloudflare docs):** `1,363.64` Neurons (`$0.015`) per first output MP + `181.82` Neurons (`$0.002`) per input image MP (~`1,545` Neurons / `~$0.017` per 1024×1024 image with one 1024×1024 reference). Marked `partner: true` in `/models/search`.
- **Cloudflare Platform Free Allocation:** `10,000` Neurons/day free; `$0.011` per `1,000` Neurons beyond daily free allocation on Paid plans.
