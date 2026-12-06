"""Tests for multi-format parsers, locator preservation, scan detection, and default docx builder."""

import io

import pytest
from docx import Document

from src.adapters.ocr_adapter import NullOcrAdapter
from src.adapters.parsers import (
    UnsupportedFileFormatError,
    build_default_self_assessment_docx,
    parse_document,
)
from tools.generate_ckd_demo_fixtures import (
    build_case_note_md,
    build_kpi_xlsx,
    build_meeting_with_scan_pdf,
    build_qip_pptx,
    build_sop_2024_docx,
)


class _StubOcrAdapter:
    def extract_text(self, image_bytes: bytes) -> str | None:
        assert len(image_bytes) > 0
        return "跨團隊會議紙本簽到表：陳志明醫師、林怡君個管師已親筆簽名"


def test_pdf_detects_pure_image_scan_page_without_silent_zero_text() -> None:
    res = parse_document(
        "meeting.pdf",
        build_meeting_with_scan_pdf(),
        ocr_adapter=NullOcrAdapter(),
    )
    assert res.page_count == 2
    assert res.has_image_only_pages is True
    assert res.image_page_numbers == [2]
    assert res.ocr_status == "needs_manual_summary"

    p1_chunks = [c for c in res.chunks if c.locator.get("page") == 1]
    p2_chunks = [c for c in res.chunks if c.locator.get("page") == 2]
    assert any("陳志明醫師" in c.text for c in p1_chunks)
    assert len(p2_chunks) == 1
    assert p2_chunks[0].is_image_only is True
    assert p2_chunks[0].locator["kind"] == "image_only_page"
    assert "待補摘要" in p2_chunks[0].text


def test_pdf_uses_ocr_adapter_when_available() -> None:
    res = parse_document(
        "meeting.pdf",
        build_meeting_with_scan_pdf(),
        ocr_adapter=_StubOcrAdapter(),
    )
    assert res.has_image_only_pages is True
    assert res.image_page_numbers == [2]
    assert res.ocr_status == "ocr_done"
    p2_chunks = [c for c in res.chunks if c.locator.get("page") == 2]
    assert p2_chunks[0].locator["kind"] == "pdf_ocr_text"
    assert "親筆簽名" in p2_chunks[0].text


def test_docx_pptx_xlsx_md_preserve_locators() -> None:
    docx_res = parse_document("sop.docx", build_sop_2024_docx())
    assert any(c.locator.get("kind") == "docx_text" and "section" in c.locator for c in docx_res.chunks)
    assert any(c.locator.get("kind") == "docx_table" and c.locator.get("table_index") == 1 for c in docx_res.chunks)

    pptx_res = parse_document("qip.pptx", build_qip_pptx())
    assert pptx_res.page_count == 2
    assert any(c.locator.get("slide") == 1 and c.locator.get("kind") == "slide_text" for c in pptx_res.chunks)
    assert any(c.locator.get("slide") == 2 and c.locator.get("kind") == "slide_table" for c in pptx_res.chunks)

    xlsx_res = parse_document("kpi.xlsx", build_kpi_xlsx())
    sheets = {c.locator.get("sheet") for c in xlsx_res.chunks}
    assert sheets == {"CKD_KPI_2025_2026", "SDM_Summary"}
    assert all("row_start" in c.locator and "row_end" in c.locator for c in xlsx_res.chunks)

    md_res = parse_document("notes.md", build_case_note_md())
    assert any(c.locator.get("kind") == "markdown_section" and "line_start" in c.locator for c in md_res.chunks)


def test_unsupported_extension_rejected() -> None:
    with pytest.raises(UnsupportedFileFormatError):
        parse_document("archive.exe", b"binary")


def test_build_default_self_assessment_docx_creates_3_column_table() -> None:
    raw = build_default_self_assessment_docx(
        "慢性腎臟病認證（示範）",
        [{"code": "1.1", "title": "組織架構", "criteria_guide": "跨團隊名冊"}],
    )
    doc = Document(io.BytesIO(raw))
    assert len(doc.tables) == 1
    assert len(doc.tables[0].columns) == 3
    assert doc.tables[0].rows[1].cells[0].text == "1.1"
    assert "組織架構" in doc.tables[0].rows[1].cells[1].text
