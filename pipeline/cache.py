"""Content-addressed caching and atomic file persistence utilities."""

from __future__ import annotations

import hashlib
import json
import os
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


def canonical_json(data: Any) -> str:
    """Serialize data deterministically for hashing and metadata storage."""
    return json.dumps(data, sort_keys=True, ensure_ascii=False, separators=(",", ":"))


def sha256_bytes(data: bytes) -> str:
    """Compute SHA-256 hex digest of raw bytes."""
    return hashlib.sha256(data).hexdigest()


def sha256_text(text: str) -> str:
    """Compute SHA-256 hex digest of UTF-8 text."""
    return sha256_bytes(text.encode("utf-8"))


def sha256_file(path: Path) -> str:
    """Compute SHA-256 hex digest of a file using streaming reads."""
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(65536), b""):
            digest.update(chunk)
    return digest.hexdigest()


def compute_fingerprint(
    payload: dict[str, Any],
    file_deps: dict[str, Path] | None = None,
) -> str:
    """Compute a deterministic SHA-256 fingerprint over parameters and upstream files."""
    dep_hashes: dict[str, str | None] = {}
    if file_deps:
        for key in sorted(file_deps):
            dep_path = file_deps[key]
            dep_hashes[key] = sha256_file(dep_path) if dep_path.exists() else None
    combined = {
        "payload": payload,
        "file_deps": dep_hashes,
    }
    return sha256_text(canonical_json(combined))


def atomic_replace_from_temp(tmp_path: Path, target_path: Path) -> None:
    """Atomically promote a temporary file into target_path."""
    target_path.parent.mkdir(parents=True, exist_ok=True)
    os.replace(tmp_path, target_path)


def atomic_write_bytes(path: Path, data: bytes) -> None:
    """Atomically write bytes to path using a same-directory temporary file."""
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=path.parent)
    tmp_path = Path(tmp_name)
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp_path, path)
    except BaseException:
        if tmp_path.exists():
            tmp_path.unlink(missing_ok=True)
        raise


def atomic_write_text(path: Path, text: str) -> None:
    """Atomically write UTF-8 text to path."""
    atomic_write_bytes(path, text.encode("utf-8"))


def atomic_write_json(path: Path, data: Any) -> None:
    """Atomically write pretty-printed UTF-8 JSON to path."""
    atomic_write_text(path, json.dumps(data, indent=2, ensure_ascii=False) + "\n")


def meta_path_for(artifact_path: Path) -> Path:
    """Return the sidecar metadata path for a cached artifact."""
    return artifact_path.with_name(f"{artifact_path.name}.meta.json")


def check_cache(artifact_path: Path, expected_fingerprint: str) -> dict[str, Any] | None:
    """Return cached metadata if artifact exists, matches fingerprint, and passes digest verification."""
    meta_path = meta_path_for(artifact_path)
    if not artifact_path.exists() or not meta_path.exists():
        return None
    if artifact_path.stat().st_size == 0:
        return None
    try:
        meta = json.loads(meta_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None

    if meta.get("fingerprint") != expected_fingerprint:
        return None

    recorded_digest = meta.get("artifact_sha256")
    if recorded_digest and sha256_file(artifact_path) != recorded_digest:
        return None

    return meta


def write_cache_meta(
    artifact_path: Path,
    fingerprint: str,
    stage: str,
    provider: str,
    model_id: str,
    metadata: dict[str, Any] | None = None,
) -> Path:
    """Persist sidecar cache metadata including the output artifact's SHA-256 digest."""
    meta_path = meta_path_for(artifact_path)
    record = {
        "fingerprint": fingerprint,
        "stage": stage,
        "provider": provider,
        "model_id": model_id,
        "artifact_path": str(artifact_path),
        "artifact_sha256": sha256_file(artifact_path),
        "created_at": datetime.now(timezone.utc).isoformat(),
        "metadata": metadata or {},
    }
    atomic_write_json(meta_path, record)
    return meta_path
