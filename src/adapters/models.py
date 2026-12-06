"""Typed models returned by document parsing adapters."""

from dataclasses import dataclass, field
from typing import Any


@dataclass(slots=True)
class ParsedChunk:
    """Single parsed segment preserving exact source locator metadata."""

    seq: int
    text: str
    locator: dict[str, Any]
    is_image_only: bool = False


@dataclass(slots=True)
class ParseResult:
    """Structured parse output across PDF/DOCX/PPTX/XLSX/Markdown documents."""

    chunks: list[ParsedChunk] = field(default_factory=list)
    page_count: int = 0
    has_image_only_pages: bool = False
    image_page_numbers: list[int] = field(default_factory=list)
    ocr_status: str = "not_needed"
    detected_mime: str = "application/octet-stream"

    @property
    def full_text(self) -> str:
        return "\n".join(c.text for c in self.chunks if not c.is_image_only and c.text)
