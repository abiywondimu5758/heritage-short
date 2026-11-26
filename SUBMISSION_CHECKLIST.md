# Heritage Short — Final Submission Checklist

> **Do NOT submit until all manual items (`[ ]`) below are completed and public links are tested in an incognito browser window.**

## Assignment 1 — Engineering and Documentation (`5 / 6` Ready)

- [ ] **Public GitHub repository containing the working pipeline** — Repo initialized locally with updated `.gitignore` (excludes `.env`, `outputs/` heavy media/backups, while keeping required `outputs/references/` inputs). **Action needed:** Commit cleanly, push to GitHub, verify repository visibility is **Public**, and paste URL: `https://github.com/<USERNAME>/<REPO>`
- [x] **`storyboard.json` and its validation schema** — [storyboard.json](storyboard.json) and [schema/storyboard.schema.json](schema/storyboard.schema.json) pass `make validate` (`85.0s`, `10` shots, UTF-8 Amharic preserved).
- [x] **Pipeline source code, dependencies, setup instructions, and one-command execution** — [pipeline/](pipeline/), [tests/](tests/) (`27/27` passing), [requirements.txt](requirements.txt), [Makefile](Makefile), and updated GitHub-ready [README.md](README.md).
- [x] **`runs.jsonl` with genuine model-call and cache records** — [runs.jsonl](runs.jsonl) contains `471` real entries (`350` cached, `89` generated, `27` fallback, `5` failed) with zero leaked credentials.
- [x] **Required engineering docs complete and consistent** — [README.md](README.md), [DESIGN.md](DESIGN.md), [ARCHITECTURE.md](ARCHITECTURE.md), [EXPERIMENTS.md](EXPERIMENTS.md) (`12` real experiments `EXP-01`–`EXP-11`), [FAILURES.md](FAILURES.md), [COSTS.md](COSTS.md), and [ETHICS.md](ETHICS.md).
- [ ] **Required final report or reflection submitted as Document/PDF or accessible link** — Drafted and verified in [REPORT.md](REPORT.md). **Action needed:** Export `REPORT.md` to PDF (or upload as a public Google Doc / keep linked in repo depending on submission portal instructions) and paste link if separate upload is required: `<FINAL_REPORT_PDF_OR_LINK>`

---

## Assignment 2 — Film and Presentation (`2 / 6` Technically Ready, `4` Manual Steps Open)

- [ ] **Publicly viewable `9:16` film (`1080x1920`)** — Built and verified at [outputs/final/heritage_short_9x16.mp4](outputs/final/heritage_short_9x16.mp4) (`85.0s`, H.264/AAC, `15.76 MB`). **Action needed:** Upload MP4 (YouTube Unlisted/Public or Google Drive *"Anyone with the link — Viewer"*) and paste URL: `<PUBLIC_9X16_FILM_URL>`
- [ ] **Publicly viewable `16:9` film (`1920x1080`)** — Built and verified at [outputs/final/heritage_short_16x9.mp4](outputs/final/heritage_short_16x9.mp4) (`85.0s`, H.264/AAC, `15.18 MB`). **Action needed:** Upload MP4 (YouTube Unlisted/Public or Google Drive *"Anyone with the link — Viewer"*) and paste URL: `<PUBLIC_16X9_FILM_URL>`
- [x] **Second audience test with 3 real participants documented in `DESIGN.md`** — Round 1 (`P1`–`P3`) and Round 2 (`P4`–`P6`) are fully documented with real participant quotes and engineering decisions in [DESIGN.md](DESIGN.md) and [REPORT.md](REPORT.md).
- [ ] **Walkthrough video (`<= 5:00`) including selective regeneration of one shot** — Timed script prepared in [WALKTHROUGH_SCRIPT.md](WALKTHROUGH_SCRIPT.md). **Action needed:** Record screen + mic using `/tmp/walkthrough_demo` (never open `.env` on camera), upload publicly, and paste URL: `<PUBLIC_WALKTHROUGH_VIDEO_URL>`
- [ ] **Public post about the film and process clearly disclosing AI use** — **Action needed:** Publish post (LinkedIn / X / blog / YouTube description) summarizing the Ethiopian coffee ceremony theme, Amharic + English accessibility, reproducible pipeline, and explicit AI disclosure (Cloudflare FLUX.2 Klein 4B visuals, Wan 2.2 motion, Gemini TTS Amharic narration, ACE-Step music), then paste URL: `<PUBLIC_POST_URL>`
- [ ] **Final submission forms (both Assignment 1 and Assignment 2)** — **Action needed:** Submit all verified links to **both** Assignment 1 and Assignment 2 submission forms before deadline.

---

## Pre-Push Sanity Checks

```bash
make validate
make test
git status -sb   # Confirm .env and large outputs/ media backups are NOT staged
```
