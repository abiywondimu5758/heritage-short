# Ethics, Consent, Licensing, and Provenance

## 1. Consent for Identifiable Likeness or Voice

- **Status:** No identifiable real person's likeness or voice is used in `buna-tetu-heritage-short` (synthetic / fictional archetypes only).
- **Rule:** Consent must **never** be marked as obtained unless explicitly confirmed in writing by the project creator.

| Subject / Asset | Usage Type | Consent Confirmed? | Confirmation Reference | Notes |
| --- | --- | --- | --- | --- |
| `emama` | Fictional elder archetype | No (Fictional character) | N/A | Do not base on any real person without explicit consent |
| `granddaughter` | Fictional youth archetype | No (Fictional character) | N/A | Do not base on any real person without explicit consent |

## 2. Model & Output Licensing

| Component | Model / Tool | License / Terms | Commercial / Attribution Notes |
| --- | --- | --- | --- |
| Phase A Assets | Pillow / NumPy / FFmpeg | Open-source (HPND / BSD / GPL-LGPL) | Local deterministic synthetic outputs |
| Stage 2 (References) | Cloudflare `@cf/black-forest-labs/flux-1-schnell` (`style`) & `flux-2-klein-4b` (`emama`, `granddaughter`) | Black Forest Labs Terms | Character & style reference sheets (`$0.00` free Neurons) |
| Stage 2 (Keyframes) | Cloudflare `@cf/black-forest-labs/flux-2-klein-4b` | Black Forest Labs Terms (`https://bfl.ai/legal/terms-of-service`) | Reference-conditioned keyframes (`$0.00` free Neurons) |
| Stage 3 (Video Motion) | Wan 2.2 (`Saravutw/WAN2.2_I2V_LIGHTNING_4-8step_custom`) + FFmpeg Ken Burns | Apache-2.0 (Wan 2.2) / FFmpeg GPL-LGPL | `shot_04` uses Wan 2.2 I2V; remaining 9 shots use FFmpeg Ken Burns |
| Stage 4 (Narration) | Google `gemini-2.5-flash-preview-tts` (`Kore`) | Google Gemini API Terms | Free-tier Amharic TTS; human recording deferred (`P2` logged) |
| Stage 5 (AI Music) | `ACE-Step/Ace-Step` (`victor/ace-step-jam` ZeroGPU Space) | Apache-2.0 (ACE-Step) | 3 original `85.0s` instrumental candidates; zero copyrighted recordings |

## 3. AI Disclosure

- Every exported video (`16:9` and `9:16`) concludes with an explicit `MADE WITH AI` end card stating that visuals, motion, voice synthesis, and music were generated with AI tools from a reproducible storyboard.

## 4. Data Privacy & Secrets

- API credentials (`CLOUDFLARE_API_TOKEN`, `GEMINI_API_KEY`, `KAGGLE_KEY`) are loaded strictly from environment variables / `.env` (gitignored) and never committed to source control or logged into `runs.jsonl`.
- Audience feedback in `DESIGN.md` must anonymize participant names unless explicit permission is recorded.

## 5. Attribution & Provenance

- `runs.jsonl` records every generation call, model identifier, seed, input fingerprint, and output artifact path for full auditability.
