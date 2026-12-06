"""Multi-format document parser preserving exact locators and detecting scan pages."""

from __future__ import annotations

import io
from pathlib import Path
from typing import Any

import pymupdf
from docx import Document
from docx.oxml.table import CT_Tbl
from docx.oxml.text.paragraph import CT_P
from docx.table import Table
from docx.text.paragraph import Paragraph
from openpyxl import load_workbook
from pptx import Presentation

from src.adapters.models import ParsedChunk, ParseResult
from src.adapters.ocr_adapter import LocalOcrAdapter, OcrAdapter


class UnsupportedFileFormatError(ValueError):
    """Raised when uploaded file extension is outside supported formats."""


MIME_BY_EXT = {
    ".pdf": "application/pdf",
    ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    ".pptx": "application/vnd.openxmlformats-officedocument.presentationml.presentation",
    ".xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    ".md": "text/markdown",
    ".txt": "text/plain",
}


def parse_document(
    filename: str,
    content_bytes: bytes,
    ocr_adapter: OcrAdapter | None = None,
) -> ParseResult:
    """Parse PDF/DOCX/PPTX/XLSX/MD/TXT bytes into locator-preserving chunks."""
    ext = Path(filename).suffix.lower()
    if ext not in MIME_BY_EXT:
        raise UnsupportedFileFormatError(
            f"不支援的檔案格式：{ext or '(無副檔名)'}；目前支援 .pdf/.docx/.pptx/.xlsx/.md/.txt"
        )

    adapter = ocr_adapter if ocr_adapter is not None else LocalOcrAdapter()
    if ext == ".pdf":
        return _parse_pdf(content_bytes, adapter)
    if ext == ".docx":
        return _parse_docx(content_bytes)
    if ext == ".pptx":
        return _parse_pptx(content_bytes, adapter)
    if ext == ".xlsx":
        return _parse_xlsx(content_bytes)
    return _parse_markdown(content_bytes, MIME_BY_EXT[ext])


def _parse_pdf(content_bytes: bytes, ocr_adapter: OcrAdapter) -> ParseResult:
    doc = pymupdf.open(stream=content_bytes, filetype="pdf")
    chunks: list[ParsedChunk] = []
    image_pages: list[int] = []
    any_needs_manual = False
    seq = 1

    try:
        page_count = len(doc)
        for page_num, page in enumerate(doc, start=1):
            text = (page.get_text("text") or "").strip()
            tables: list[list[list[str | None]]] = []
            try:
                finder = page.find_tables()
                tables = [tbl.extract() for tbl in finder.tables] if finder else []
            except Exception:
                tables = []

            if len(text) >= 20:
                chunks.append(
                    ParsedChunk(
                        seq=seq,
                        text=text,
                        locator={"page": page_num, "kind": "pdf_text"},
                    )
                )
                seq += 1
                for t_idx, rows in enumerate(tables, start=1):
                    formatted = _format_table_rows(rows)
                    if formatted:
                        chunks.append(
                            ParsedChunk(
                                seq=seq,
                                text=formatted,
                                locator={"page": page_num, "kind": "pdf_table", "table_index": t_idx},
                            )
                        )
                        seq += 1
                continue

            # Pure-image or scanned page detection (ING-02)
            has_visual_content = len(page.get_images(full=True)) > 0 or len(text) < 20
            if has_visual_content:
                image_pages.append(page_num)
                pix = page.get_pixmap(dpi=150)
                ocr_text = ocr_adapter.extract_text(pix.tobytes("png"))
                if ocr_text and len(ocr_text.strip()) >= 10:
                    chunks.append(
                        ParsedChunk(
                            seq=seq,
                            text=ocr_text.strip(),
                            locator={"page": page_num, "kind": "pdf_ocr_text"},
                        )
                    )
                    seq += 1
                else:
                    any_needs_manual = True
                    chunks.append(
                        ParsedChunk(
                            seq=seq,
                            text=f"【影像佐證頁：第 {page_num} 頁為掃描影像或簽章頁，待補摘要或啟用 OCR】",
                            locator={
                                "page": page_num,
                                "kind": "image_only_page",
                                "needs_manual_summary": True,
                            },
                            is_image_only=True,
                        )
                    )
                    seq += 1
    finally:
        doc.close()

    if not image_pages:
        ocr_status = "not_needed"
    elif any_needs_manual:
        ocr_status = "needs_manual_summary"
    else:
        ocr_status = "ocr_done"

    return ParseResult(
        chunks=chunks,
        page_count=page_count,
        has_image_only_pages=bool(image_pages),
        image_page_numbers=image_pages,
        ocr_status=ocr_status,
        detected_mime=MIME_BY_EXT[".pdf"],
    )


def _parse_docx(content_bytes: bytes) -> ParseResult:
    doc = Document(io.BytesIO(content_bytes))
    chunks: list[ParsedChunk] = []
    current_section = "(文件開頭)"
    para_buffer: list[str] = []
    para_start = 1
    para_idx = 0
    table_idx = 0
    seq = 1

    def flush_paragraphs(end_idx: int) -> None:
        nonlocal seq, para_buffer, para_start
        joined = "\n".join(para_buffer).strip()
        if joined:
            chunks.append(
                ParsedChunk(
                    seq=seq,
                    text=joined,
                    locator={
                        "section": current_section,
                        "paragraph_index": para_start,
                        "paragraph_end": end_idx,
                        "kind": "docx_text",
                    },
                )
            )
            seq += 1
        para_buffer = []

    for child in doc.element.body.iterchildren():
        if isinstance(child, CT_P):
            para = Paragraph(child, doc)
            para_idx += 1
            text = (para.text or "").strip()
            if not text:
                continue
            style_name = (para.style.name if para.style else "") or ""
            if "Heading" in style_name or "標題" in style_name:
                flush_paragraphs(para_idx - 1)
                current_section = text
                para_start = para_idx
                para_buffer.append(text)
            else:
                if not para_buffer:
                    para_start = para_idx
                para_buffer.append(text)
        elif isinstance(child, CT_Tbl):
            flush_paragraphs(para_idx)
            table_idx += 1
            table = Table(child, doc)
            rows = [[cell.text.strip().replace("\n", " ") for cell in row.cells] for row in table.rows]
            formatted = _format_table_rows(rows)
            if formatted:
                chunks.append(
                    ParsedChunk(
                        seq=seq,
                        text=formatted,
                        locator={
                            "section": current_section,
                            "table_index": table_idx,
                            "kind": "docx_table",
                        },
                    )
                )
                seq += 1

    flush_paragraphs(para_idx)
    return ParseResult(
        chunks=chunks,
        page_count=max(1, table_idx + (1 if chunks else 0)),
        ocr_status="not_needed",
        detected_mime=MIME_BY_EXT[".docx"],
    )


def _parse_pptx(content_bytes: bytes, ocr_adapter: OcrAdapter) -> ParseResult:
    prs = Presentation(io.BytesIO(content_bytes))
    chunks: list[ParsedChunk] = []
    image_slides: list[int] = []
    any_needs_manual = False
    seq = 1

    for s_idx, slide in enumerate(prs.slides, start=1):
        title_text = ""
        if slide.shapes.title and slide.shapes.title.text:
            title_text = slide.shapes.title.text.strip()

        text_parts: list[str] = []
        table_idx = 0
        has_picture = False
        for shape in slide.shapes:
            if shape.shape_type == 13:  # MSO_SHAPE_TYPE.PICTURE
                has_picture = True
            if shape.has_text_frame:
                t = shape.text_frame.text.strip()
                if t:
                    text_parts.append(t)
            if shape.has_table:
                table_idx += 1
                rows = [
                    [cell.text.strip().replace("\n", " ") for cell in row.cells]
                    for row in shape.table.rows
                ]
                formatted = _format_table_rows(rows)
                if formatted:
                    chunks.append(
                        ParsedChunk(
                            seq=seq,
                            text=formatted,
                            locator={
                                "slide": s_idx,
                                "title": title_text,
                                "table_index": table_idx,
                                "kind": "slide_table",
                            },
                        )
                    )
                    seq += 1

        if slide.has_notes_slide and slide.notes_slide.notes_text_frame:
            notes = slide.notes_slide.notes_text_frame.text.strip()
            if notes:
                text_parts.append(f"[講者備忘稿] {notes}")

        joined = "\n".join(text_parts).strip()
        if joined:
            chunks.append(
                ParsedChunk(
                    seq=seq,
                    text=joined,
                    locator={"slide": s_idx, "title": title_text, "kind": "slide_text"},
                )
            )
            seq += 1
        elif has_picture:
            image_slides.append(s_idx)
            ocr_hit = False
            for shape in slide.shapes:
                if shape.shape_type == 13:
                    extracted = ocr_adapter.extract_text(shape.image.blob)
                    if extracted and len(extracted.strip()) >= 10:
                        ocr_hit = True
                        chunks.append(
                            ParsedChunk(
                                seq=seq,
                                text=extracted.strip(),
                                locator={"slide": s_idx, "title": title_text, "kind": "slide_ocr_text"},
                            )
                        )
                        seq += 1
            if not ocr_hit:
                any_needs_manual = True
                chunks.append(
                    ParsedChunk(
                        seq=seq,
                        text=f"【影像投影片：第 {s_idx} 張為純圖片投影片，待補摘要】",
                        locator={
                            "slide": s_idx,
                            "title": title_text,
                            "kind": "image_only_slide",
                            "needs_manual_summary": True,
                        },
                        is_image_only=True,
                    )
                )
                seq += 1

    ocr_status = "not_needed"
    if image_slides:
        ocr_status = "needs_manual_summary" if any_needs_manual else "ocr_done"

    return ParseResult(
        chunks=chunks,
        page_count=len(prs.slides),
        has_image_only_pages=bool(image_slides),
        image_page_numbers=image_slides,
        ocr_status=ocr_status,
        detected_mime=MIME_BY_EXT[".pptx"],
    )


def _parse_xlsx(content_bytes: bytes, chunk_rows: int = 25) -> ParseResult:
    wb = load_workbook(io.BytesIO(content_bytes), data_only=True, read_only=True)
    chunks: list[ParsedChunk] = []
    seq = 1
    try:
        sheet_names = wb.sheetnames
        for sheet_name in sheet_names:
            ws = wb[sheet_name]
            all_rows: list[tuple[int, list[str]]] = []
            for r_idx, row in enumerate(ws.iter_rows(values_only=True), start=1):
                vals = ["" if v is None else str(v).strip() for v in row]
                if any(vals):
                    all_rows.append((r_idx, vals))
            if not all_rows:
                continue
            header_idx, header_vals = all_rows[0]
            header_line = " | ".join(header_vals)
            data_rows = all_rows[1:]
            if not data_rows:
                chunks.append(
                    ParsedChunk(
                        seq=seq,
                        text=header_line,
                        locator={
                            "sheet": sheet_name,
                            "row_start": header_idx,
                            "row_end": header_idx,
                            "kind": "xlsx_rows",
                        },
                    )
                )
                seq += 1
                continue
            for i in range(0, len(data_rows), chunk_rows):
                batch = data_rows[i : i + chunk_rows]
                lines = [header_line] + [" | ".join(r[1]) for r in batch]
                chunks.append(
                    ParsedChunk(
                        seq=seq,
                        text="\n".join(lines),
                        locator={
                            "sheet": sheet_name,
                            "row_start": batch[0][0],
                            "row_end": batch[-1][0],
                            "kind": "xlsx_rows",
                        },
                    )
                )
                seq += 1
    finally:
        wb.close()

    return ParseResult(
        chunks=chunks,
        page_count=max(1, len(sheet_names)),
        ocr_status="not_needed",
        detected_mime=MIME_BY_EXT[".xlsx"],
    )


def _parse_markdown(content_bytes: bytes, mime_type: str) -> ParseResult:
    text = content_bytes.decode("utf-8", errors="replace")
    lines = text.splitlines()
    chunks: list[ParsedChunk] = []
    current_heading = "(全文)"
    buf: list[str] = []
    start_line = 1
    seq = 1

    def flush(end_line: int) -> None:
        nonlocal seq, buf
        joined = "\n".join(buf).strip()
        if joined:
            chunks.append(
                ParsedChunk(
                    seq=seq,
                    text=joined,
                    locator={
                        "heading": current_heading,
                        "line_start": start_line,
                        "line_end": end_line,
                        "kind": "markdown_section",
                    },
                )
            )
            seq += 1
        buf = []

    for idx, line in enumerate(lines, start=1):
        if line.lstrip().startswith("#"):
            flush(idx - 1)
            current_heading = line.lstrip("#").strip() or "(標題)"
            start_line = idx
            buf.append(line)
        else:
            if not buf:
                start_line = idx
            buf.append(line)

    flush(len(lines))
    return ParseResult(
        chunks=chunks,
        page_count=1,
        ocr_status="not_needed",
        detected_mime=mime_type,
    )


def _format_table_rows(rows: list[list[str | None]]) -> str:
    cleaned = []
    for row in rows:
        cells = [("" if c is None else str(c)).strip().replace("\n", " ") for c in row]
        if any(cells):
            cleaned.append(" | ".join(cells))
    return "\n".join(cleaned)


def build_default_self_assessment_docx(
    framework_name: str,
    standards: list[dict[str, Any]],
) -> bytes:
    """Build turnkey default 3-column Word self-assessment template (CERT-01 / SA-01)."""
    doc = Document()
    doc.add_heading(f"{framework_name} — 自評表預設範本", level=1)
    doc.add_paragraph("欄位說明：本範本由系統開箱自動產出，定稿後可直接匯出回填；如已取得正式空白範本亦可上傳替換。")

    table = doc.add_table(rows=1, cols=3)
    table.style = "Table Grid"
    hdr = table.rows[0].cells
    hdr[0].text = "條款編號"
    hdr[1].text = "基準項目與評核重點"
    hdr[2].text = "現況自評與佐證出處（自動帶入 [佐證編號 p.頁碼]）"

    for std in standards:
        row_cells = table.add_row().cells
        row_cells[0].text = str(std.get("code", ""))
        title = str(std.get("title", ""))
        guide = str(std.get("criteria_guide", ""))
        row_cells[1].text = f"{title}\n（重點：{guide}）" if guide else title
        row_cells[2].text = "【待 AI 撈取已確認圖譜證據後生成草稿】"

    buf = io.BytesIO()
    doc.save(buf)
    return buf.getvalue()
