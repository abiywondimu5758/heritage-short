"""Unit tests for CloudflareFluxProvider error handling, image validation, secret redaction, and caching."""

from __future__ import annotations

import base64
import io
import json
import tempfile
import unittest
from pathlib import Path

import httpx
from PIL import Image

from pipeline.keyframes import run_keyframes
from pipeline.logging import RunLogger
from pipeline.providers.base import PermanentProviderError, RetryPolicy, TransientProviderError
from pipeline.providers.cloudflare import CloudflareFluxProvider


def _make_png_b64(width: int = 1024, height: int = 576) -> str:
    img = Image.new("RGB", (width, height), color=(180, 110, 60))
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return base64.b64encode(buf.getvalue()).decode("ascii")


class TestCloudflareFluxProvider(unittest.TestCase):
    def test_missing_credentials_raises_permanent_error(self) -> None:
        provider = CloudflareFluxProvider(account_id="", api_token="")
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(PermanentProviderError):
                provider.generate_keyframe(
                    shot_id="shot_01",
                    prompt="A sunny Ethiopian courtyard",
                    negative_prompt="",
                    seed=1,
                    width=1920,
                    height=1080,
                    output_path=Path(tmp) / "out.png",
                )

    def test_transient_429_retries_and_caches_without_re_calling_api(self) -> None:
        png_b64 = _make_png_b64(1024, 576)
        calls = {"count": 0}

        def handler(request: httpx.Request) -> httpx.Response:
            calls["count"] += 1
            if calls["count"] == 1:
                return httpx.Response(429, text="rate limit exceeded acct-secret tok-secret")
            return httpx.Response(200, json={"success": True, "result": {"image": png_b64}})

        client = httpx.Client(transport=httpx.MockTransport(handler))
        provider = CloudflareFluxProvider(
            account_id="acct-secret",
            api_token="tok-secret",
            steps=4,
            client=client,
        )
        sb = {
            "styles": {"s1": {"description": "Warm cinema", "palette": "ochre"}},
            "characters": {},
            "shots": [
                {
                    "id": "shot_01",
                    "visual_prompt": "Fresh ketema grass at dawn",
                    "seed": 2101,
                    "style_ref": "s1",
                    "keyframe_count": 1,
                }
            ],
        }

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            logger = RunLogger(root / "runs.jsonl")
            res1 = run_keyframes(
                sb,
                provider,
                logger,
                output_dir=root / "kf",
                retry_policy=RetryPolicy(max_retries=2, initial_backoff_s=0.01),
            )
            self.assertEqual(calls["count"], 2)
            out_png = res1["shot_01"][0]
            self.assertTrue(out_png.exists())
            with Image.open(out_png) as img:
                self.assertEqual(img.size, (1024, 576))
                self.assertEqual(img.format, "PNG")

            # Second identical run hits cache -> 0 new API calls
            res2 = run_keyframes(sb, provider, logger, output_dir=root / "kf")
            self.assertEqual(calls["count"], 2)
            self.assertEqual(res2["shot_01"][0], out_png)

            rows = [json.loads(line) for line in (root / "runs.jsonl").read_text(encoding="utf-8").splitlines()]
            self.assertEqual(rows[0]["execution_status"], "generated")
            self.assertEqual(rows[0]["retry_count"], 1)
            self.assertEqual(rows[1]["execution_status"], "cached")
            log_raw = (root / "runs.jsonl").read_text(encoding="utf-8")
            self.assertNotIn("tok-secret", log_raw)
            self.assertNotIn("acct-secret", log_raw)

    def test_permanent_auth_error_redacts_credentials_and_corrupt_image_fails(self) -> None:
        def auth_fail(request: httpx.Request) -> httpx.Response:
            return httpx.Response(403, text="Forbidden for acct-xyz tok-xyz")

        client_auth = httpx.Client(transport=httpx.MockTransport(auth_fail))
        prov_auth = CloudflareFluxProvider(account_id="acct-xyz", api_token="tok-xyz", client=client_auth)
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(PermanentProviderError) as ctx:
                prov_auth.generate_keyframe(
                    shot_id="shot_01",
                    prompt="test",
                    negative_prompt="",
                    seed=1,
                    width=1024,
                    height=1024,
                    output_path=Path(tmp) / "out.png",
                )
            self.assertNotIn("tok-xyz", str(ctx.exception))
            self.assertNotIn("acct-xyz", str(ctx.exception))
            self.assertIn("[REDACTED]", str(ctx.exception))

        bad_b64 = base64.b64encode(b"not-a-valid-png").decode("ascii")
        client_bad = httpx.Client(
            transport=httpx.MockTransport(
                lambda req: httpx.Response(200, json={"success": True, "result": {"image": bad_b64}})
            )
        )
        prov_bad = CloudflareFluxProvider(account_id="a", api_token="t", client=client_bad)
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "out.png"
            with self.assertRaises(PermanentProviderError):
                prov_bad.generate_keyframe(
                    shot_id="shot_01",
                    prompt="test",
                    negative_prompt="",
                    seed=1,
                    width=1024,
                    height=1024,
                    output_path=out,
                )
            self.assertFalse(out.exists())


if __name__ == "__main__":
    unittest.main()
