"""Stage 2 provider adapter for Cloudflare Workers AI (FLUX)."""

from __future__ import annotations

import base64
import io
import os
import tempfile
import time
from pathlib import Path
from typing import Any

import httpx
from PIL import Image, UnidentifiedImageError

from pipeline.providers.base import (
    ImageProvider,
    PermanentProviderError,
    ProviderResult,
    TransientProviderError,
)


def _sanitize_secrets(text: str, *secrets: str) -> str:
    cleaned = text
    for secret in secrets:
        if secret and secret in cleaned:
            cleaned = cleaned.replace(secret, "[REDACTED]")
    return cleaned


def _is_transient_status(status_code: int) -> bool:
    return status_code in {408, 429, 500, 502, 503, 504}


class CloudflareFluxProvider(ImageProvider):
    """Cloudflare Workers AI FLUX keyframe provider."""

    provider_name = "cloudflare"

    def __init__(
        self,
        account_id: str | None = None,
        api_token: str | None = None,
        model_id: str | None = None,
        steps: int = 4,
        timeout_s: float = 60.0,
        client: httpx.Client | None = None,
    ) -> None:
        self.account_id = account_id if account_id is not None else os.getenv("CLOUDFLARE_ACCOUNT_ID", "")
        self.api_token = api_token if api_token is not None else os.getenv("CLOUDFLARE_API_TOKEN", "")
        self.model_id = model_id or os.getenv("CLOUDFLARE_IMAGE_MODEL", "@cf/black-forest-labs/flux-1-schnell")
        self.steps = steps
        self.timeout_s = timeout_s
        self._client = client

    def _require_credentials(self) -> tuple[str, str]:
        if not self.account_id or not self.api_token:
            raise PermanentProviderError(
                "Cloudflare Workers AI credentials missing: set CLOUDFLARE_ACCOUNT_ID and "
                "CLOUDFLARE_API_TOKEN in .env before running Cloudflare image generation."
            )
        return self.account_id, self.api_token

    def _http_client(self) -> tuple[httpx.Client, bool]:
        if self._client is not None:
            return self._client, False
        return httpx.Client(timeout=self.timeout_s), True

    def list_image_models(self) -> list[dict[str, Any]]:
        """Query Cloudflare Workers AI for available Text-to-Image models."""
        acct, tok = self._require_credentials()
        url = f"https://api.cloudflare.com/client/v4/accounts/{acct}/ai/models/search"
        headers = {"Authorization": f"Bearer {tok}"}
        client, should_close = self._http_client()
        try:
            resp = client.get(url, params={"task": "Text-to-Image", "per_page": 100}, headers=headers)
        except httpx.HTTPError as exc:
            raise TransientProviderError(
                _sanitize_secrets(f"Network error querying Cloudflare models: {exc}", acct, tok)
            ) from exc
        finally:
            if should_close:
                client.close()

        if _is_transient_status(resp.status_code):
            raise TransientProviderError(f"Cloudflare models search returned HTTP {resp.status_code}")
        if resp.status_code >= 400:
            raise PermanentProviderError(
                _sanitize_secrets(f"Cloudflare models search failed (HTTP {resp.status_code}): {resp.text[:400]}", acct, tok)
            )
        payload = resp.json()
        return [
            {
                "name": m.get("name"),
                "properties": m.get("properties", []),
            }
            for m in payload.get("result", [])
        ]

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
        acct, tok = self._require_credentials()
        t0 = time.perf_counter()

        url = f"https://api.cloudflare.com/client/v4/accounts/{acct}/ai/run/{self.model_id}"
        headers = {"Authorization": f"Bearer {tok}"}

        # flux-1-schnell schema strictly accepts only prompt (<=2048 chars) and steps (1..8).
        is_flux_2 = "flux-2" in self.model_id.lower()
        steps = int((extra_params or {}).get("steps", self.steps))
        trimmed_prompt = prompt.strip()[:2048]

        client, should_close = self._http_client()
        opened_files: list[Any] = []
        try:
            if is_flux_2:
                data: dict[str, Any] = {
                    "prompt": trimmed_prompt,
                    "seed": str(seed),
                    "width": str(width),
                    "height": str(height),
                }
                if "klein" not in self.model_id.lower():
                    data["steps"] = str(steps)
                files: list[tuple[str, tuple[str, Any, str]]] = []
                for idx, ref_path in enumerate((reference_images or [])[:4]):
                    if ref_path.exists():
                        fh = ref_path.open("rb")
                        opened_files.append(fh)
                        field_name = "input_image" if len(reference_images or []) == 1 else f"input_image_{idx}"
                        files.append((field_name, (ref_path.name, fh, "image/png")))
                resp = client.post(url, headers=headers, data=data, files=files or None)
            else:
                steps = max(1, min(8, steps))
                resp = client.post(
                    url,
                    headers=headers,
                    json={"prompt": trimmed_prompt, "steps": steps},
                )
        except httpx.TimeoutException as exc:
            raise TransientProviderError(
                _sanitize_secrets(f"Cloudflare timeout on '{shot_id}': {exc}", acct, tok)
            ) from exc
        except httpx.HTTPError as exc:
            raise TransientProviderError(
                _sanitize_secrets(f"Cloudflare network error on '{shot_id}': {exc}", acct, tok)
            ) from exc
        finally:
            for fh in opened_files:
                fh.close()
            if should_close:
                client.close()

        if _is_transient_status(resp.status_code):
            body_preview = _sanitize_secrets(resp.text[:300], acct, tok)
            raise TransientProviderError(
                f"Cloudflare transient HTTP {resp.status_code} on '{shot_id}': {body_preview}"
            )
        if resp.status_code >= 400:
            body_preview = _sanitize_secrets(resp.text[:400], acct, tok)
            raise PermanentProviderError(
                f"Cloudflare permanent HTTP {resp.status_code} on '{shot_id}': {body_preview}"
            )

        content_type = resp.headers.get("content-type", "").lower()
        raw_bytes: bytes
        if "application/json" in content_type or resp.text.lstrip().startswith("{"):
            try:
                body = resp.json()
            except ValueError as exc:
                raise PermanentProviderError(f"Invalid JSON from Cloudflare for '{shot_id}': {exc}") from exc
            if body.get("success") is False:
                err_msg = _sanitize_secrets(str(body.get("errors") or body), acct, tok)
                raise PermanentProviderError(f"Cloudflare API reported failure for '{shot_id}': {err_msg}")
            b64_img = (body.get("result") or {}).get("image")
            if not b64_img:
                raise PermanentProviderError(f"Cloudflare response missing result.image for '{shot_id}'")
            try:
                raw_bytes = base64.b64decode(b64_img, validate=True)
            except Exception as exc:
                raise PermanentProviderError(f"Failed to decode base64 image for '{shot_id}': {exc}") from exc
        else:
            raw_bytes = resp.content

        # Verify image integrity and dimensions before promoting atomically
        try:
            with Image.open(io.BytesIO(raw_bytes)) as img_verify:
                img_verify.verify()
            with Image.open(io.BytesIO(raw_bytes)) as img:
                actual_w, actual_h = img.size
                img_format = img.format or "UNKNOWN"
                output_path.parent.mkdir(parents=True, exist_ok=True)
                fd, tmp_name = tempfile.mkstemp(
                    prefix=f".tmp.{output_path.stem}.",
                    suffix=".png",
                    dir=output_path.parent,
                )
                os.close(fd)
                tmp_path = Path(tmp_name)
                try:
                    img.convert("RGB").save(tmp_path, format="PNG")
                    os.replace(tmp_path, output_path)
                except BaseException:
                    tmp_path.unlink(missing_ok=True)
                    raise
        except (UnidentifiedImageError, OSError) as exc:
            raise PermanentProviderError(f"Corrupt or non-image output from Cloudflare for '{shot_id}': {exc}") from exc

        elapsed = time.perf_counter() - t0
        return ProviderResult(
            artifact_path=output_path,
            provider=self.provider_name,
            model_id=self.model_id,
            execution_time_s=elapsed,
            resource_usage={
                "steps": steps,
                "source_format": img_format,
                "actual_width": actual_w,
                "actual_height": actual_h,
                "output_bytes": output_path.stat().st_size,
                "seed_supported": is_flux_2,
                "reference_images_supported": is_flux_2,
                "prompt_chars": len(trimmed_prompt),
            },
            actual_cost_usd=0.0,
            estimated_list_price_usd=None,
            estimation_basis="Cloudflare Workers AI free daily Neuron allocation (10,000 Neurons/day)",
            is_fallback=False,
            extra={
                "steps": steps,
                "seed_supported": is_flux_2,
                "reference_images_supported": is_flux_2,
            },
        )
