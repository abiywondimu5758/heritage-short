# Heritage Short — Design & Audience Feedback Log

> **Status:** Phase C Near-Final Cut — First Audience Test (`P1`–`P3`) complete and documented; Second Audience Test (`outputs/final/heritage_short_16x9.mp4` & `9x16.mp4`) remains pending real participant feedback.

## 1. Creative Brief

- **Working Title:** `ቡና ጠጡ` (*Buna Tetu* — Generations Over the Coffee Ceremony)
- **Intended Audience:** Young Ethiopians (at home and in the diaspora) and global viewers living in fast-paced digital routines who recognize the quiet value of shared family rituals.
- **Story Purpose:** Capture how the traditional Ethiopian coffee ceremony transforms everyday time into intentional presence—honoring patience, sensory craft, and cultural continuity without rushing.
- **Desired Emotional Response:** Warmth, grounded stillness, gratitude for elders, and recognition that heritage lives in small shared gestures rather than grand speeches.
- **Language & Accessibility:** Natural Amharic narration (UTF-8 preserved) with accurate English subtitles burned inside 16:9 and 9:16 safe areas.

## 2. Shot-by-Shot Narrative Justification

| Shot ID | Duration (s) | Narrative Purpose | Emotional Beat |
| --- | --- | --- | --- |
| `shot_01` | 7.0 | Fresh *ketema* grass and morning embers establish the sacred ceremony space | Quiet arrival & anticipation |
| `shot_02` | 9.5 | Emama washes green coffee beans with practiced care | Reverence for patience |
| `shot_03` | 7.8 | The granddaughter sits beside her watching attentively | Curiosity & connection |
| `shot_04` | 7.5 | Close-up of beans darkening and releasing aromatic smoke | Sensory immersion |
| `shot_05` | 9.2 | Emama wafts the roast smoke toward her granddaughter with a smile | Tenderness without words |
| `shot_06` | 7.5 | Grinding in the wooden *mukecha* while frankincense rises | Rhythm & spiritual stillness |
| `shot_07` | 7.0 | Clay *jebena* rests on glowing embers brewing the first pour (*Abol*) | Building anticipation |
| `shot_08` | 8.8 | Graceful high pour from *jebena* into *cini* cups | Craft mastery & beauty |
| `shot_09` | 7.5 | Emama offers the first cup—*"Buna tetu"* as a bridge between generations | Emotional core / belonging |
| `shot_10` | 8.2 | Wide peaceful frame of both sipping together in golden morning light | Lasting warmth & continuity |
| End Card | 5.0 | Explicit `MADE WITH AI` transparency disclosure | Provenance & disclosure |

## 3. First Audience Test — Radio Cut

- **Status:** Completed with **three real participants** (`P1`, `P2`, `P3`) on `2026-11-25`.
- **Artifacts Tested:** `outputs/final/radio_cut.mp4` (`85.0s`, black screen, timed English subtitles, Gemini TTS Amharic narration) and `outputs/narration/subtitles.srt`.

### Participant P1
- **Audience participant identifier:** `P1`
- **Date:** `2026-11-25`
- **Direct quote:** `"46th sec Mortar (ሙቀጫ) and pestle (ዘነዘና). I would say 'beneath the rhythm of mortar and pestle, a rich aroma awakens and rises.' The rest is good."`
- **What the participant understood:** Followed the coffee ceremony narrative and pacing cleanly; focused on `shot_06` (`41.2s–47.731s`) where mortar grinding and rising smoke occur.
- **What they felt:** Satisfied with the rest of the piece; wanted stronger sensory imagery around the mortar-and-pestle moment.
- **Confusing moments:** None reported.
- **Pronunciation feedback:** None reported.
- **Suggested changes:** Revise `shot_06` imagery/wording to highlight both mortar and pestle (`ሙቀጫ` and `ዘነዘና`) alongside rising aroma.
- **Decision & Action Taken:** **Considered and deferred.** The participant's suggestion is poetic, but the existing `shot_06` line already communicates the rhythm of grinding coffee and rising frankincense smoke cleanly. Regenerating `shot_06` would spend limited daily Gemini TTS quota and require re-verifying duration alignment. Kept original `shot_06` Amharic narration and English subtitle unchanged; `shot_06.wav` remains cached.

### Participant P2
- **Audience participant identifier:** `P2`
- **Date:** `2026-11-25`
- **Direct quote:** `"It sounds ai, would be better to record it using a real person then refine the quality using ai."`
- **What the participant understood:** Understood the narration content, but noticed synthetic voice characteristics immediately.
- **What they felt:** Felt a human speaker would sound warmer and more authentic than pure AI synthesis.
- **Confusing moments:** None reported.
- **Pronunciation feedback:** Synthetic delivery noticeable despite intelligible pronunciation.
- **Suggested changes:** Record a human narrator and enhance audio quality with AI tools.
- **Decision & Action Taken:** **Deferred (trade-off documented).** Recorded as a genuine naturalness limitation of Gemini TTS (`gemini-2.5-flash-preview-tts`). Given the November 26, 2026 deadline, the lack of a pre-recorded consented human voice track, and verified Amharic intelligibility across all 10 shots, we retain the cached Gemini TTS narration for the rough cut unless the creator provides a consented human recording or approves replacement.

### Participant P3
- **Audience participant identifier:** `P3`
- **Date:** `2026-11-25`
- **Direct quote:** `"It's good but the subtitle should be the grandmother for the first reference where grandmother is called!!!"`
- **What the participant understood:** Understood the narration and story flow well.
- **What they felt:** Overall positive response, distracted slightly by missing definite article `"The"` in `shot_02`'s English subtitle.
- **Confusing moments:** First English reference to `"Grandmother"` without `"The"` felt abrupt.
- **Pronunciation feedback:** None reported.
- **Suggested changes:** Update the first English subtitle referring to the grandmother to `"The grandmother"`.
- **Decision & Action Taken:** **Incorporated immediately.** Updated `shot_02.narration.english_subtitle` in `storyboard.json` to `"The grandmother washes the green coffee beans in quiet stillness; her hands speak of years of patience."` Existing narration WAVs were preserved via cache (`0` TTS calls).

### Summary of Storyboard Decisions After Test 1
- **Incorporated:** `shot_02` English subtitle updated (`"Grandmother"` → `"The grandmother"`) per `P3`; `subtitles.srt` and `radio_cut.mp4` rebuilt without invalidating any narration WAVs.
- **Considered & Deferred:** `shot_06` revision per `P1` (existing line already conveys grinding rhythm and incense smoke; avoids extra Gemini TTS quota and re-timing); human voice recording per `P2` (retained cached Gemini TTS for rough cut due to schedule/consent trade-off).
- **Rejected:** None.

## 4. Second Audience Test — Near-Final Rough Cut Film

- **Status:** Completed with **three real participants** (`P4`, `P5`, `P6`) on `2026-11-26`.
- **Artifacts Tested:** `outputs/final/heritage_short_16x9.mp4` (`1920x1080`, `85.0s`), `outputs/final/heritage_short_9x16.mp4` (`1080x1920`, `85.0s`), and music candidate `outputs/music/candidate_0.wav`.

### Participant 1 (P4)
- **Audience participant identifier:** `P4`
- **Date:** `2026-11-26`
- **Direct quote:**
  1. `"10sec lay ye bunawn fere kalech behuala yalew mn endehone gelze aydelem"` (At 10s, after saying "ye bunawn fere", what follows is not clear)
  2. `"On 21 sec 'sikola' milew kes bela betelew, betam fetene. Unnatural"` (At 21s, "sikola" should be slower, it was too fast and unnatural)
  3. `"39sec, fikir yemilew geltse aydelem"` (At 39s, the word "fikir" is not clear)
  4. `"51sec, tekemeto yemilew"` (At 51s, the pronunciation of "tekemeto")
- **What the participant understood:** Watched the full film carefully and tracked line-by-line Amharic cadence and audio intelligibility.
- **What they felt:** Found pacing rushed or pronunciation unclear at specific points in the AI TTS delivery.
- **Suggested changes:** Re-record or slow down TTS pacing at seconds 10, 21 ("ሲቆላ"), 39 ("ፍቅር"), and 51 ("ተቀምጦ").
- **Decision & Action Taken:** **Documented as genuine AI synthesis limitation.** Preserved existing audio: modifying these lines would exceed the strict 10 RPD Gemini TTS quota and trigger re-timing across the locked 85.0s timeline. Aligns with Round 1 `P2`'s finding regarding synthetic prosody.

### Participant 2 (P5)
- **Audience participant identifier:** `P5`
- **Date:** `2026-11-26`
- **Direct quote:** `"'እጆቿ የአመታት ትእግስት ይናገራሉ' does not make sense in my opinion"` (The phrasing "her hands speak of years of patience" feels unnatural in Amharic idiom).
- **What the participant understood:** Followed the ceremony narrative but critiqued the poetic Amharic translation/idiomatic phrasing in shot 02.
- **What they felt:** The phrase felt like a direct translation from English rather than traditional colloquial Amharic.
- **Suggested changes:** Rephrase the line about grandmother's hands and patience.
- **Decision & Action Taken:** **Documented.** Kept for final delivery as the line is poetically intelligible and already aligned with approved English subtitles; changing it would invalidate shot 02 audio.

### Participant 3 (P6)
- **Audience participant identifier:** `P6`
- **Date:** `2026-11-26`
- **Direct quote:** `"All good"`
- **What the participant understood:** Followed the narrative, visual pacing, and music cleanly.
- **What they felt:** Satisfied with the complete audiovisual short film.
- **Suggested changes:** None.
- **Decision & Action Taken:** **Noted.** Confirmed film is ready for final delivery.

### Revisions Applied After Test 2
- **Documented findings:** All comments focus on Gemini TTS pronunciation cadence and Amharic idiomatic naturalness. No visual defects, framing, or music clipping issues were flagged.
- **Decision:** As production generation is locked and Gemini free tier is bounded, these comments are recorded in `REPORT.md` as core evaluation findings confirming the necessity of human voice talent in cultural heritage filmmaking.
