"""Tests for deterministic content-addressed caching, atomic writes, and retry policy."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from pipeline.cache import (
    atomic_write_bytes,
    check_cache,
    compute_fingerprint,
    write_cache_meta,
)
from pipeline.providers.base import (
    PermanentProviderError,
    RetryPolicy,
    TransientProviderError,
    run_with_retries,
)


class TestCacheAndRetries(unittest.TestCase):
    def test_fingerprint_is_order_independent_and_dependency_sensitive(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            dep = Path(tmp) / "ref.bin"
            dep.write_bytes(b"v1")

            fp1 = compute_fingerprint({"b": 2, "a": 1}, file_deps={"ref": dep})
            fp2 = compute_fingerprint({"a": 1, "b": 2}, file_deps={"ref": dep})
            self.assertEqual(fp1, fp2)

            dep.write_bytes(b"v2")
            fp3 = compute_fingerprint({"a": 1, "b": 2}, file_deps={"ref": dep})
            self.assertNotEqual(fp1, fp3)

    def test_atomic_write_and_integrity_check(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / "artifact.bin"
            atomic_write_bytes(target, b"hello-heritage")
            self.assertEqual(target.read_bytes(), b"hello-heritage")
            self.assertEqual(list(Path(tmp).glob("*.tmp")), [])

            fp = compute_fingerprint({"id": "x"})
            write_cache_meta(target, fingerprint=fp, stage="test", provider="local", model_id="m1")
            self.assertIsNotNone(check_cache(target, fp))
            self.assertIsNone(check_cache(target, "wrong-fingerprint"))

            # Corrupt artifact on disk -> digest mismatch invalidates cache
            target.write_bytes(b"corrupted")
            self.assertIsNone(check_cache(target, fp))

    def test_retry_policy_recovers_from_transient_failures(self) -> None:
        attempts = {"count": 0}
        sleeps: list[float] = []

        def flaky() -> str:
            attempts["count"] += 1
            if attempts["count"] < 3:
                raise TransientProviderError("rate limited")
            return "ok"

        result, retries, errors = run_with_retries(
            flaky,
            policy=RetryPolicy(max_retries=3, initial_backoff_s=0.1, backoff_factor=2.0),
            sleep_fn=sleeps.append,
        )
        self.assertEqual(result, "ok")
        self.assertEqual(retries, 2)
        self.assertEqual(len(errors), 2)
        self.assertEqual(sleeps, [0.1, 0.2])

    def test_retry_policy_stops_immediately_on_permanent_error(self) -> None:
        attempts = {"count": 0}

        def broken() -> str:
            attempts["count"] += 1
            raise PermanentProviderError("invalid API key")

        with self.assertRaises(PermanentProviderError):
            run_with_retries(broken, policy=RetryPolicy(max_retries=3), sleep_fn=lambda _: None)
        self.assertEqual(attempts["count"], 1)

    def test_retry_policy_exhaustion_raises_permanent_error(self) -> None:
        def always_transient() -> str:
            raise TransientProviderError("503 unavailable")

        with self.assertRaises(PermanentProviderError) as ctx:
            run_with_retries(
                always_transient,
                policy=RetryPolicy(max_retries=2, initial_backoff_s=0.01),
                sleep_fn=lambda _: None,
            )
        self.assertIn("3 attempts", str(ctx.exception))


if __name__ == "__main__":
    unittest.main()
