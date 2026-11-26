PYTHON ?= python3
STORYBOARD ?= storyboard.json
MODE ?= synthetic

.PHONY: help validate film film-prod radio-cut test clean

help:
	@echo "Heritage Short - Reproducible AI Filmmaking Pipeline"
	@echo ""
	@echo "Targets:"
	@echo "  make validate   Validate storyboard.json against schema and duration/reference rules"
	@echo "  make film       Run the complete end-to-end filmmaking pipeline (MODE=$(MODE))"
	@echo "  make film-prod  Run the hybrid production pipeline (FLUX.2 + Wan2.2 shot_04 + Gemini TTS + ACE-Step)"
	@echo "  make radio-cut  Generate radio cut MP4/WAV + SRT for audience review"
	@echo "  make test       Run automated unit and integration tests"
	@echo "  make clean      Remove generated outputs while preserving .gitkeep and runs.jsonl"

validate:
	$(PYTHON) -m pipeline.cli validate --storyboard $(STORYBOARD)

film:
	$(PYTHON) -m pipeline.cli run --storyboard $(STORYBOARD) --mode $(MODE)

film-prod:
	$(PYTHON) -m pipeline.cli run --storyboard $(STORYBOARD) --mode synthetic --image-provider cloudflare --image-model @cf/black-forest-labs/flux-2-klein-4b --keyframe-width 1024 --keyframe-height 1024 --video-provider ffmpeg --ai-video-shots shot_04 --tts-provider gemini_tts --music-provider ace_step

radio-cut:
	$(PYTHON) -m pipeline.cli radio-cut --storyboard $(STORYBOARD) --mode $(MODE)

test:
	$(PYTHON) -m unittest discover -s tests -v

clean:
	find outputs -type f ! -name '.gitkeep' -delete
