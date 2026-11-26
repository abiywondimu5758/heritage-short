"""Provider abstractions, retry policies, and error classes."""

from __future__ import annotations

import time
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, TypeVar

T = TypeVar("T")


class ProviderError(RuntimeError):
    """Base error for provider failures."""


class TransientProviderError(ProviderError):
    """Retryable transient failure (network timeout, rate limit, 5xx)."""


class PermanentProviderError(ProviderError):
    """Non-retryable failure (missing credentials, invalid input, unsupported model)."""


@dataclass(frozen=True)
class RetryPolicy:
    """Bounded exponential backoff retry configuration."""

    max_retries: int = 3
    initial_backoff_s: float = 0.5
    backoff_factor: float = 2.0


@dataclass
class ProviderResult:
    """Standard result returned by every pipeline provider call."""

    artifact_path: Path
    provider: str
    model_id: str
    execution_time_s: float
    resource_usage: dict[str, Any] = field(default_factory=dict)
    actual_cost_usd: float | None = None
    estimated_list_price_usd: float | None = None
    estimation_basis: str | None = None
    is_fallback: bool = False
    extra: dict[str, Any] = field(default_factory=dict)


def run_with_retries(
    fn: Callable[[], T],
    policy: RetryPolicy | None = None,
    sleep_fn: Callable[[float], None] = time.sleep,
) -> tuple[T, int, list[str]]:
    """Execute fn with bounded retries on TransientProviderError.

    Returns (result, retry_count, recorded_errors).
    Raises PermanentProviderError immediately on permanent failures or once retries exhaust.
    """
    active_policy = policy or RetryPolicy()
    recorded_errors: list[str] = []
    delay = active_policy.initial_backoff_s

    for attempt in range(active_policy.max_retries + 1):
        try:
            return fn(), attempt, recorded_errors
        except PermanentProviderError:
            raise
        except TransientProviderError as exc:
            recorded_errors.append(f"attempt {attempt + 1}: {exc}")
            if attempt >= active_policy.max_retries:
                raise PermanentProviderError(
                    f"Transient provider failure persisted after {attempt + 1} attempts: "
                    + "; ".join(recorded_errors)
                ) from exc
            sleep_fn(delay)
            delay *= active_policy.backoff_factor

    raise AssertionError("Unreachable retry loop exit")


class ImageProvider(ABC):
    """Stage 2 provider interface for keyframe image generation."""

    provider_name: str
    model_id: str

    @abstractmethod
    def generate_keyframe(
        self,
        *,
        shot_id: str,
        prompt: str,
        negative_prompt: str,
        seed: int,
        width: int,
        height: int,
        output_path: Path,
        reference_images: list[Path] | None = None,
        extra_params: dict[str, Any] | None = None,
    ) -> ProviderResult:
        """Generate a keyframe image at output_path."""


class VideoProvider(ABC):
    """Stage 3 provider interface for moving-shot generation."""

    provider_name: str
    model_id: str

    @abstractmethod
    def generate_shot(
        self,
        *,
        shot_id: str,
        keyframe_paths: list[Path],
        motion_prompt: str,
        duration_s: float,
        seed: int,
        width: int,
        height: int,
        fps: int,
        camera: dict[str, Any] | None,
        output_path: Path,
    ) -> ProviderResult:
        """Generate a moving video clip at output_path."""


class TTSProvider(ABC):
    """Stage 4 provider interface for Amharic narration synthesis."""

    provider_name: str
    model_id: str
    uses_target_duration: bool = True

    @abstractmethod
    def synthesize(
        self,
        *,
        shot_id: str,
        text: str,
        target_max_duration_s: float,
        seed: int,
        output_path: Path,
        pronunciation_notes: str | None = None,
    ) -> ProviderResult:
        """Synthesize narration audio as a WAV file at output_path."""


class MusicProvider(ABC):
    """Stage 5 provider interface for instrumental score generation."""

    provider_name: str
    model_id: str

    @abstractmethod
    def generate_candidate(
        self,
        *,
        candidate_index: int,
        prompt: str,
        duration_s: float,
        seed: int,
        bpm: int,
        mood: str,
        output_path: Path,
    ) -> ProviderResult:
        """Generate one instrumental music candidate WAV at output_path."""
