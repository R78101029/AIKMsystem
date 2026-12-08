"""驗證多格式文件解析與 locator 保留（ING-02、SA-01、SA-04）。"""

from __future__ import annotations

import io

from docx import Document as DocxDocument

from src.adapters.parsers import parse_document_bytes
from tests.fixtures.ckd_synthetic_factory import (
    build_blank_self_assessment_docx,
    build_case_discussion_pdf_with_pii,
    build_filled_self_assessment_docx,
    build_indicator_xlsx,
    build_presentation_pptx,
)


def test_parse_docx_deduplicates_horizontal_and_vertical_merged_cells() -> None:
    doc = DocxDocument()
    tbl = doc.add_table(rows=3, cols=3)
    # 第 0 列：水平合併前兩欄
    tbl.cell(0, 0).merge(tbl.cell(0, 1))
    tbl.cell(0, 0).text = "條款資訊"
    tbl.cell(0, 2).text = "實績數據"
    # 第 1~2 列：第一欄垂直合併為條款代碼 1.1.1
    tbl.cell(1, 0).merge(tbl.cell(2, 0))
    tbl.cell(1, 0).text = "1.1.1"
    tbl.cell(1, 1).text = "門診場域"
    tbl.cell(1, 2).text = "95%"
    tbl.cell(2, 1).text = "HD 場域"
    tbl.cell(2, 2).text = "98%"

    buf = io.BytesIO()
    doc.save(buf)
    parsed = parse_document_bytes("merged.docx", buf.getvalue())

    tbl_chunks = [c for c in parsed.chunks if c.locator.get("kind") == "docx_table"]
    assert len(tbl_chunks) == 3
    # 水平合併表頭不得重複出現「條款資訊 | 條款資訊」
    assert tbl_chunks[0].text == "條款資訊 | 實績數據"
    # 第 2 列垂直合併格不應重複「1.1.1」，但 locator 仍繼承 1.1.1
    assert tbl_chunks[2].text.startswith(" | HD 場域")
    assert tbl_chunks[2].locator["clause_code"] == "1.1.1"
    assert tbl_chunks[2].locator["table_headers"] == ["條款資訊", "實績數據"]


def test_parse_docx_extracts_clauses_tables_and_residual_comments() -> None:
    raw = build_filled_self_assessment_docx(with_comment=True)
    parsed = parse_document_bytes("demo_sa.docx", raw)

    assert "1.1.1" in parsed.detected_clauses
    assert "1.4.2" in parsed.detected_clauses
    assert "2.2.11" in parsed.detected_clauses
    assert "3.3.2" in parsed.detected_clauses

    table_chunks = [c for c in parsed.chunks if c.locator.get("kind") == "docx_table"]
    assert len(table_chunks) == 3
    assert table_chunks[1].locator["row_index"] == 1
    assert table_chunks[1].locator["clause_code"] == "2.2.11"

    assert len(parsed.comments) == 1
    assert "2.2.11" in parsed.comments[0].text


def test_parse_blank_self_assessment_docx() -> None:
    raw = build_blank_self_assessment_docx()
    parsed = parse_document_bytes("blank_sa.docx", raw)
    assert set(parsed.detected_clauses) == {"1.1.1", "1.4.2", "3.3.2"}


def test_parse_pdf_preserves_page_locators() -> None:
    raw, _ = build_case_discussion_pdf_with_pii()
    parsed = parse_document_bytes("case_meeting.pdf", raw)
    pages = [c.locator["page"] for c in parsed.chunks if c.locator.get("kind") == "pdf"]
    assert pages == [1, 2]
    assert "2.2.2" in parsed.detected_clauses


def test_parse_pptx_preserves_slide_locators() -> None:
    raw = build_presentation_pptx()
    parsed = parse_document_bytes("ckd_deck.pptx", raw)
    slides = [c.locator["slide"] for c in parsed.chunks]
    assert slides == [1, 2]
    assert "1.1.1" in parsed.detected_clauses
    assert "3.3.2" in parsed.detected_clauses


def test_parse_xlsx_preserves_sheet_and_row_range() -> None:
    raw = build_indicator_xlsx()
    parsed = parse_document_bytes("indicators.xlsx", raw)
    assert len(parsed.chunks) == 1
    loc = parsed.chunks[0].locator
    assert loc["kind"] == "xlsx"
    assert loc["sheet"] == "115Q3指標"
    assert loc["row_start"] == 1
    assert loc["row_end"] == 3


def test_parse_markdown_preserves_heading_and_lines() -> None:
    md_bytes = "# 1.4.2 演練紀錄\n\n完成停水停電桌上演練。\n".encode("utf-8")
    parsed = parse_document_bytes("notes.md", md_bytes)
    assert len(parsed.chunks) == 1
    assert parsed.chunks[0].locator["line_start"] == 1
    assert "1.4.2" in parsed.detected_clauses
