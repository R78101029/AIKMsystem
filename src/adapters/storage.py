"""本機內容定址不可變儲存轉接器（ADR-0004、ING-01）。"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class StoredBlob:
    """已寫入不可變儲存區之檔案中繼資料。"""

    sha256: str
    size_bytes: int
    relative_path: str
    deduplicated: bool


class LocalContentAddressedStorage:
    """以 SHA-256 雜湊分層存放不可修改副本（WORM 語意）。"""

    def __init__(self, base_dir: str | Path) -> None:
        self.base_dir = Path(base_dir)
        self.base_dir.mkdir(parents=True, exist_ok=True)

    def put_bytes(self, content: bytes, suffix: str = "") -> StoredBlob:
        """計算 SHA-256 並以兩層前綴分桶儲存；若同雜湊已存在則去重不覆寫。"""
        digest = hashlib.sha256(content).hexdigest()
        clean_suffix = suffix.lower() if suffix.startswith(".") or suffix == "" else f".{suffix.lower()}"
        rel_path = Path(digest[:2]) / digest[2:4] / f"{digest}{clean_suffix}"
        abs_path = self.base_dir / rel_path
        abs_path.parent.mkdir(parents=True, exist_ok=True)

        deduplicated = abs_path.exists()
        if not deduplicated:
            # 僅當目標不存在時寫入，確保既有副本不被覆寫
            abs_path.write_bytes(content)

        return StoredBlob(
            sha256=digest,
            size_bytes=len(content),
            relative_path=rel_path.as_posix(),
            deduplicated=deduplicated,
        )

    def read_bytes(self, relative_path: str) -> bytes:
        """依相對路徑讀取已存證據位元組並防止目錄穿越。"""
        target = (self.base_dir / relative_path).resolve()
        root = self.base_dir.resolve()
        if root not in target.parents and target != root:
            raise ValueError(f"拒絕存取儲存目錄外之路徑: {relative_path}")
        return target.read_bytes()
