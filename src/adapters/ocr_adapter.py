"""Pluggable lightweight local OCR adapter for image-only scan pages (ING-02)."""

from __future__ import annotations

import shutil
import subprocess
import tempfile
from pathlib import Path
from typing import Protocol


class OcrAdapter(Protocol):
    """Protocol for OCR extraction on rendered scan page images."""

    def extract_text(self, image_bytes: bytes) -> str | None:
        """Return extracted text or None if unavailable / unreadable."""


class NullOcrAdapter:
    """No-op OCR adapter that forces explicit image-only placeholder flagging."""

    def extract_text(self, image_bytes: bytes) -> str | None:  # noqa: ARG002
        return None


class LocalOcrAdapter:
    """Tries optional rapidocr_onnxruntime or tesseract binary cleanly."""

    def __init__(self) -> None:
        self._rapid_engine: object | None = None
        self._rapid_checked = False

    def _get_rapidocr(self) -> object | None:
        if not self._rapid_checked:
            self._rapid_checked = True
            try:
                from rapidocr_onnxruntime import RapidOCR  # type: ignore[import-not-found]

                self._rapid_engine = RapidOCR()
            except Exception:
                self._rapid_engine = None
        return self._rapid_engine

    def extract_text(self, image_bytes: bytes) -> str | None:
        if not image_bytes:
            return None

        rapid = self._get_rapidocr()
        if rapid is not None:
            try:
                result, _ = rapid(image_bytes)  # type: ignore[misc]
                if result:
                    lines = [item[1] for item in result if len(item) > 1 and item[1]]
                    joined = "\n".join(lines).strip()
                    if joined:
                        return joined
            except Exception:
                pass

        tesseract_bin = shutil.which("tesseract")
        if tesseract_bin:
            try:
                with tempfile.NamedTemporaryFile(suffix=".png") as tmp:
                    Path(tmp.name).write_bytes(image_bytes)
                    proc = subprocess.run(
                        [tesseract_bin, tmp.name, "stdout", "-l", "chi_tra+eng"],
                        capture_output=True,
                        text=True,
                        timeout=15,
                        check=False,
                    )
                    if proc.returncode != 0:
                        proc = subprocess.run(
                            [tesseract_bin, tmp.name, "stdout"],
                            capture_output=True,
                            text=True,
                            timeout=15,
                            check=False,
                        )
                    out = (proc.stdout or "").strip()
                    if out:
                        return out
            except Exception:
                return None

        return None
