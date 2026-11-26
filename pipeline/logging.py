"""Structured JSONL logging for model invocations, cache hits, and fallbacks."""

from __future__ import annotations

import json
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from pipeline.cache import sha256_text


class RunLogger:
    """Append-only structured JSONL logger writing to runs.jsonl."""

    def __init__(self, log_path: Path = Path("runs.jsonl"), run_id: str | None = None) -> None:
        self.log_path = log_path
        self.run_id = run_id or f"run_{datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')}_{uuid.uuid4().hex[:8]}"

    def log(
        self,
        *,
        stage: str,
        provider: str,
        model_id: str,
        execution_status: str,
        success: bool,
        input_fingerprint: str,
        shot_id: str | None = None,
        prompt: str | None = None,
        parameters: dict[str, Any] | None = None,
        seed: int | None = None,
        execution_time_s: float | None = None,
        resource_usage: dict[str, Any] | None = None,
        actual_cost_usd: float | None = None,
        estimated_list_price_usd: float | None = None,
        estimation_basis: str | None = None,
        error: str | None = None,
        retry_count: int = 0,
        output_path: str | Path | None = None,
    ) -> dict[str, Any]:
        """Record a single stage/shot invocation or cache hit."""
        record: dict[str, Any] = {
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "run_id": self.run_id,
            "stage": stage,
            "shot_id": shot_id,
            "execution_status": execution_status,
            "provider": provider,
            "model_id": model_id,
            "prompt": prompt,
            "prompt_hash": sha256_text(prompt) if prompt is not None else None,
            "parameters": parameters or {},
            "seed": seed,
            "input_fingerprint": input_fingerprint,
            "execution_time_s": round(execution_time_s, 4) if execution_time_s is not None else None,
            "resource_usage": resource_usage or {},
            "actual_cost_usd": actual_cost_usd,
            "estimated_list_price_usd": estimated_list_price_usd,
            "estimation_basis": estimation_basis,
            "success": success,
            "error": error,
            "retry_count": retry_count,
            "output_path": str(output_path) if output_path is not None else None,
        }
        self.log_path.parent.mkdir(parents=True, exist_ok=True)
        with self.log_path.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(record, ensure_ascii=False) + "\n")
        return record
