"""Shared download, SHA-256 checksum, byte-budget, and manifest utilities."""

from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import httpx

REPO_ROOT = Path(__file__).resolve().parents[2]
DATA_DIR = REPO_ROOT / "data"
MANIFEST_PATH = REPO_ROOT / "manifests" / "audit_downloads.jsonl"

HARD_BUDGET_BYTES = 2_000_000_000  # Strict < 2 GB total across data/
SINGLE_FILE_WARN_BYTES = 500_000_000  # Refuse single files > 500 MB without explicit override


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def current_data_bytes() -> int:
    if not DATA_DIR.exists():
        return 0
    return sum(p.stat().st_size for p in DATA_DIR.rglob("*") if p.is_file())


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def load_manifest_entries() -> dict[str, dict[str, Any]]:
    entries: dict[str, dict[str, Any]] = {}
    if not MANIFEST_PATH.exists():
        return entries
    with MANIFEST_PATH.open("r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            obj = json.loads(line)
            entries[obj["local_path"]] = obj
    return entries


def record_manifest_entry(entry: dict[str, Any]) -> None:
    MANIFEST_PATH.parent.mkdir(parents=True, exist_ok=True)
    existing = load_manifest_entries()
    existing[entry["local_path"]] = entry
    with MANIFEST_PATH.open("w", encoding="utf-8") as f:
        for key in sorted(existing.keys()):
            f.write(json.dumps(existing[key], ensure_ascii=False) + "\n")


def stream_download(
    client: httpx.Client,
    *,
    url: str,
    dest: Path,
    source: str,
    artifact_name: str,
    version: str,
    license_claimed: str,
    expected_size: int | None = None,
    max_single_bytes: int = SINGLE_FILE_WARN_BYTES,
    overwrite: bool = False,
) -> dict[str, Any]:
    """Download URL to dest with strict size budget, atomic write, and SHA-256 manifest entry."""
    rel_path = str(dest.relative_to(REPO_ROOT))
    dest.parent.mkdir(parents=True, exist_ok=True)

    if dest.exists() and not overwrite:
        size_bytes = dest.stat().st_size
        digest = sha256_file(dest)
        existing = load_manifest_entries().get(rel_path)
        if existing and existing.get("sha256") == digest:
            return existing
        entry = {
            "source": source,
            "artifact_name": artifact_name,
            "url": url,
            "version": version,
            "size_bytes": size_bytes,
            "sha256": digest,
            "retrieved_at_utc": utc_now(),
            "license_claimed": license_claimed,
            "local_path": rel_path,
            "note": "existing file verified locally",
        }
        record_manifest_entry(entry)
        return entry

    used = current_data_bytes()
    if expected_size is not None:
        if expected_size > max_single_bytes:
            raise RuntimeError(
                f"Refusing {artifact_name}: expected size {expected_size:,} B exceeds single-file cap {max_single_bytes:,} B"
            )
        if used + expected_size >= HARD_BUDGET_BYTES:
            raise RuntimeError(
                f"Refusing {artifact_name}: used ({used:,} B) + expected ({expected_size:,} B) >= hard budget ({HARD_BUDGET_BYTES:,} B)"
            )

    tmp = dest.with_suffix(dest.suffix + ".part")
    h = hashlib.sha256()
    written = 0
    try:
        with client.stream("GET", url, follow_redirects=True) as resp:
            resp.raise_for_status()
            cl_header = resp.headers.get("content-length")
            if cl_header and cl_header.isdigit():
                cl = int(cl_header)
                if cl > max_single_bytes:
                    raise RuntimeError(
                        f"Refusing {artifact_name}: Content-Length {cl:,} B exceeds single-file cap {max_single_bytes:,} B"
                    )
                if used + cl >= HARD_BUDGET_BYTES:
                    raise RuntimeError(
                        f"Refusing {artifact_name}: used ({used:,} B) + Content-Length ({cl:,} B) >= hard budget ({HARD_BUDGET_BYTES:,} B)"
                    )
            with tmp.open("wb") as f:
                for chunk in resp.iter_bytes(chunk_size=1024 * 256):
                    written += len(chunk)
                    if written > max_single_bytes:
                        raise RuntimeError(
                            f"Aborted {artifact_name}: streamed bytes exceeded single-file cap {max_single_bytes:,} B"
                        )
                    if used + written >= HARD_BUDGET_BYTES:
                        raise RuntimeError(
                            f"Aborted {artifact_name}: cumulative data/ size would exceed hard budget {HARD_BUDGET_BYTES:,} B"
                        )
                    h.update(chunk)
                    f.write(chunk)
            final_url = str(resp.url)
        tmp.replace(dest)
    except Exception:
        if tmp.exists():
            tmp.unlink()
        raise

    entry = {
        "source": source,
        "artifact_name": artifact_name,
        "url": url,
        "final_url": final_url,
        "version": version,
        "size_bytes": written,
        "sha256": h.hexdigest(),
        "retrieved_at_utc": utc_now(),
        "license_claimed": license_claimed,
        "local_path": rel_path,
    }
    record_manifest_entry(entry)
    return entry
