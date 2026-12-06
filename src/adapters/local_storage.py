"""Immutable content-addressed local storage adapter (ADR-0004)."""

from __future__ import annotations

import hashlib
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol


@dataclass(slots=True, frozen=True)
class StoredBlob:
    """Metadata returned after storing an immutable binary file."""

    storage_key: str
    sha256: str
    size_bytes: int


class StorageAdapter(Protocol):
    """Abstract storage interface for immutable artifact blobs."""

    def save_bytes(self, filename: str, data: bytes) -> StoredBlob:
        """Persist bytes immutably by SHA-256 and return StoredBlob."""

    def read_bytes(self, storage_key: str) -> bytes:
        """Read raw bytes back for export or rapid on-site lookup."""


class LocalStorageAdapter:
    """Content-addressed local disk blob store under configurable directory."""

    def __init__(self, base_dir: Path | str) -> None:
        self.base_dir = Path(base_dir)
        self.base_dir.mkdir(parents=True, exist_ok=True)

    def save_bytes(self, filename: str, data: bytes) -> StoredBlob:
        sha256 = hashlib.sha256(data).hexdigest()
        ext = Path(filename).suffix.lower() or ".bin"
        rel_key = f"{sha256[:2]}/{sha256}{ext}"
        target = self.base_dir / rel_key
        target.parent.mkdir(parents=True, exist_ok=True)
        if not target.exists():
            target.write_bytes(data)
        return StoredBlob(storage_key=rel_key, sha256=sha256, size_bytes=len(data))

    def read_bytes(self, storage_key: str) -> bytes:
        target = (self.base_dir / storage_key).resolve()
        root = self.base_dir.resolve()
        if root not in target.parents and target != root:
            raise ValueError("Invalid storage key traversal")
        return target.read_bytes()
