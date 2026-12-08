"""多格式認證文件結構化解析器（保留頁碼／投影片／表格／圖表數值／內嵌截圖 SHA-256／掃描 OCR）。"""

from __future__ import annotations

import csv
import hashlib
import io
import mimetypes
import posixpath
import re
import zipfile
import xml.etree.ElementTree as ET
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import openpyxl
import pymupdf
from docx import Document as DocxDocument
from docx.table import Table as DocxTable
from docx.text.paragraph import Paragraph as DocxParagraph
from pptx import Presentation

# 偵測 1.1.1 ~ 3.3.5 等三層疾病認證條款代碼
CLAUSE_CODE_RE = re.compile(r"(?:^|[\s【\[:(])([1-9]\.\d+\.\d+)(?=$|[\s】\]:)：、.])")
WORD_NS = {"w": "http://schemas.openxmlformats.org/wordprocessingml/2006/main"}
OOXML_NS = {
    "a": "http://schemas.openxmlformats.org/drawingml/2006/main",
    "c": "http://schemas.openxmlformats.org/drawingml/2006/chart",
    "r": "http://schemas.openxmlformats.org/officeDocument/2006/relationships",
    "wp": "http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing",
    "rel": "http://schemas.openxmlformats.org/package/2006/relationships",
}

OcrProvider = Callable[[bytes, int], str]


@dataclass
class DocxComment:
    """Word 檔內殘留之審閱註解（供 SA-04 完稿閘門清查）。"""

    comment_id: str
    author: str
    date: str
    text: str


@dataclass
class EmbeddedMediaItem:
    """文件內嵌截圖、圖片與獨立影像佐證物件（ING-05 原檔溯源）。"""

    media_path: str
    media_sha256: str
    mime_type: str
    size_bytes: int
    clause_code: str | None = None
    locator: dict[str, Any] = field(default_factory=dict)
    caption_text: str = ""


@dataclass
class ParsedChunk:
    """保留結構化定位資訊（locator）之文件切段。"""

    seq: int
    text: str
    locator: dict[str, Any]


@dataclass
class ParsedDocument:
    """文件解析後之完整結構化輸出。"""

    filename: str
    extension: str
    mime_type: str
    raw_sha256: str
    content_fingerprint: str
    size_bytes: int
    chunks: list[ParsedChunk] = field(default_factory=list)
    comments: list[DocxComment] = field(default_factory=list)
    embedded_media_count: int = 0
    embedded_media: list[EmbeddedMediaItem] = field(default_factory=list)
    scanned_pages: list[int] = field(default_factory=list)
    detected_clauses: list[str] = field(default_factory=list)


def compute_content_fingerprint(texts: list[str]) -> str:
    """將各切段文字正規化空白後計算 SHA-256 指紋，供 SSOT 實質零差異偵測。"""
    normalized_lines: list[str] = []
    for chunk_text in texts:
        collapsed = re.sub(r"\s+", " ", chunk_text).strip()
        if collapsed:
            normalized_lines.append(collapsed)
    canonical = "\n".join(normalized_lines).encode("utf-8")
    return hashlib.sha256(canonical).hexdigest()


def _detect_clause_code(text: str) -> str | None:
    match = CLAUSE_CODE_RE.search(text.strip())
    return match.group(1) if match else None


def _detect_all_clause_codes(text: str) -> list[str]:
    seen: list[str] = []
    for match in CLAUSE_CODE_RE.finditer(text):
        code = match.group(1)
        if code not in seen:
            seen.append(code)
    return seen


def _is_vertical_merge_continuation(cell: Any) -> bool:
    """依 OpenXML <w:tcPr><w:vMerge> 判斷是否為上方垂直合併延續格。"""
    tc_pr = cell._tc.find("w:tcPr", WORD_NS)
    if tc_pr is None:
        return False
    v_merge = tc_pr.find("w:vMerge", WORD_NS)
    if v_merge is None:
        return False
    val = v_merge.attrib.get(f"{{{WORD_NS['w']}}}val")
    return val != "restart"


def _parse_rels_map(zf: zipfile.ZipFile, rels_path: str, base_dir: str) -> dict[str, str]:
    """解析 OOXML .rels 檔案，將 rId 映射為壓縮包內正規化路徑。"""
    if rels_path not in zf.namelist():
        return {}
    mapping: dict[str, str] = {}
    root = ET.fromstring(zf.read(rels_path))
    for rel in root:
        rid = rel.attrib.get("Id", "")
        target = rel.attrib.get("Target", "")
        mode = rel.attrib.get("TargetMode", "")
        if not rid or not target or mode == "External":
            continue
        norm = target.lstrip("/") if target.startswith("/") else posixpath.normpath(posixpath.join(base_dir, target))
        mapping[rid] = norm
    return mapping


def _extract_chart_xml_summary(xml_bytes: bytes) -> tuple[str, list[dict[str, Any]]]:
    """從 OOXML <c:chart> 解析圖表標題、類別與數值序列（ING-03）。"""
    root = ET.fromstring(xml_bytes)
    title_parts = [t.text.strip() for t in root.findall(".//c:title//a:t", OOXML_NS) if t.text and t.text.strip()]
    title = "".join(title_parts) or "未命名圖表"

    series_data: list[dict[str, Any]] = []
    lines: list[str] = []
    for ser in root.findall(".//c:plotArea//c:ser", OOXML_NS):
        ser_name = (ser.findtext("./c:tx//c:v", default="", namespaces=OOXML_NS) or "").strip()
        if not ser_name:
            ser_name = "".join(
                t.text.strip() for t in ser.findall("./c:tx//a:t", OOXML_NS) if t.text and t.text.strip()
            )
        cats = [
            (pt.text or "").strip()
            for pt in ser.findall("./c:cat//c:pt/c:v", OOXML_NS)
            if (pt.text or "").strip()
        ]
        val_elems = ser.findall("./c:val//c:pt/c:v", OOXML_NS) or ser.findall("./c:yVal//c:pt/c:v", OOXML_NS)
        vals = [(pt.text or "").strip() for pt in val_elems if (pt.text or "").strip()]
        if not vals:
            continue

        pairs: list[str] = []
        points: list[dict[str, str]] = []
        for idx, raw_v in enumerate(vals):
            cat = cats[idx] if idx < len(cats) else f"#{idx + 1}"
            fmt_v = raw_v
            try:
                f_val = float(raw_v)
                is_rate = "率" in title or "率" in ser_name or "%" in title or "%" in ser_name
                if is_rate:
                    if 0.0 < f_val <= 1.0:
                        fmt_v = f"{f_val * 100:.1f}%"
                    elif 0.0 <= f_val <= 100.0:
                        fmt_v = f"{f_val:.1f}%"
            except ValueError:
                pass
            pairs.append(f"{cat}={fmt_v}")
            points.append({"label": cat, "value": fmt_v})
        series_data.append({"title": title, "series": ser_name or "數列", "points": points})
        lines.append(f"[圖表數據] {title}｜{ser_name or '數列'}: {', '.join(pairs)}")

    return "\n".join(lines), series_data


def _parse_pdf(content: bytes, *, ocr_provider: OcrProvider | None = None) -> tuple[list[ParsedChunk], list[EmbeddedMediaItem], list[int]]:
    chunks: list[ParsedChunk] = []
    media_items: list[EmbeddedMediaItem] = []
    scanned_pages: list[int] = []
    seq = 1
    with pymupdf.open(stream=content, filetype="pdf") as doc:
        seen_xrefs: set[int] = set()
        for page_idx, page in enumerate(doc, start=1):
            imgs = page.get_images(full=True)
            first_img_bytes: bytes | None = None
            for img_info in imgs:
                xref = int(img_info[0])
                try:
                    extracted = doc.extract_image(xref)
                    img_bytes = extracted.get("image", b"")
                    if first_img_bytes is None and img_bytes:
                        first_img_bytes = img_bytes
                    if xref not in seen_xrefs and img_bytes:
                        seen_xrefs.add(xref)
                        ext_name = extracted.get("ext", "png")
                        media_items.append(
                            EmbeddedMediaItem(
                                media_path=f"pdf/page{page_idx}_xref{xref}.{ext_name}",
                                media_sha256=hashlib.sha256(img_bytes).hexdigest(),
                                mime_type=f"image/{ext_name}",
                                size_bytes=len(img_bytes),
                                locator={"kind": "pdf_image", "page": page_idx, "xref": xref},
                                caption_text=f"PDF 第 {page_idx} 頁內嵌影像",
                            )
                        )
                except Exception:
                    pass

            page_text = (page.get_text("text") or "").strip()
            if page_text:
                clause_codes = _detect_all_clause_codes(page_text)
                locator: dict[str, Any] = {
                    "kind": "pdf",
                    "page": page_idx,
                    "block_type": "text",
                }
                if clause_codes:
                    locator["clause_codes"] = clause_codes
                    locator["clause_code"] = clause_codes[0]
                chunks.append(ParsedChunk(seq=seq, text=page_text, locator=locator))
                seq += 1
            elif imgs:
                scanned_pages.append(page_idx)
                ocr_text = ocr_provider(first_img_bytes or b"", page_idx).strip() if ocr_provider else ""
                if ocr_text:
                    clause_codes = _detect_all_clause_codes(ocr_text)
                    loc: dict[str, Any] = {"kind": "pdf_ocr", "page": page_idx, "ocr": True}
                    if clause_codes:
                        loc["clause_codes"] = clause_codes
                        loc["clause_code"] = clause_codes[0]
                    chunks.append(ParsedChunk(seq=seq, text=ocr_text, locator=loc))
                else:
                    chunks.append(
                        ParsedChunk(
                            seq=seq,
                            text=f"[掃描影像頁 p.{page_idx}：偵測到純影像無文字圖層，待啟用地端 OCR 或檢附原檔]",
                            locator={"kind": "pdf_scanned_notice", "page": page_idx, "ocr_needed": True},
                        )
                    )
                seq += 1

            # 抽取頁內表格內容並記錄表頭供後續表頭感知遮蔽使用
            try:
                tables = page.find_tables()
                for tbl_idx, tbl in enumerate(tables.tables):
                    rows_cells: list[list[str]] = []
                    for row in tbl.extract():
                        cells = [str(c or "").replace("\n", " ").strip() for c in row]
                        if any(cells):
                            rows_cells.append(cells)
                    if rows_cells:
                        headers = rows_cells[0]
                        rows_text = [" | ".join(r) for r in rows_cells]
                        chunks.append(
                            ParsedChunk(
                                seq=seq,
                                text="\n".join(rows_text),
                                locator={
                                    "kind": "pdf_table",
                                    "page": page_idx,
                                    "table_index": tbl_idx,
                                    "table_headers": headers,
                                },
                            )
                        )
                        seq += 1
            except Exception:
                pass
    return chunks, media_items, scanned_pages


def _extract_docx_comments(zf: zipfile.ZipFile) -> list[DocxComment]:
    comments: list[DocxComment] = []
    if "word/comments.xml" in zf.namelist():
        root = ET.fromstring(zf.read("word/comments.xml"))
        for elem in root.findall("w:comment", WORD_NS):
            cid = elem.attrib.get(f"{{{WORD_NS['w']}}}id", "")
            author = elem.attrib.get(f"{{{WORD_NS['w']}}}author", "")
            date = elem.attrib.get(f"{{{WORD_NS['w']}}}date", "")
            text_parts = [t.text for t in elem.findall(".//w:t", WORD_NS) if t.text]
            comment_text = "".join(text_parts).strip()
            if comment_text:
                comments.append(DocxComment(comment_id=cid, author=author, date=date, text=comment_text))
    return comments


def _inspect_docx_element_media(
    *,
    element: Any,
    zf: zipfile.ZipFile,
    rels: dict[str, str],
    clause_code: str | None,
    caption_hint: str,
    base_locator: dict[str, Any],
    media_out: list[EmbeddedMediaItem],
    seen_media_keys: set[tuple[str, str | None]],
) -> list[tuple[str, list[dict[str, Any]]]]:
    """擷取段落或儲存格內嵌入之圖片 SHA-256 與 DrawingML 圖表數值。"""
    charts_found: list[tuple[str, list[dict[str, Any]]]] = []
    names_set = set(zf.namelist())
    doc_pr_texts = [
        (dp.attrib.get("descr") or dp.attrib.get("title") or dp.attrib.get("name") or "").strip()
        for dp in element.findall(".//wp:docPr", OOXML_NS)
    ]
    combined_caption = " ".join([x for x in [caption_hint, *doc_pr_texts] if x]).strip()[:120]

    for blip in element.findall(".//a:blip", OOXML_NS):
        rid = blip.attrib.get(f"{{{OOXML_NS['r']}}}embed", "")
        target = rels.get(rid, "")
        if target and target in names_set:
            key = (target, clause_code)
            if key in seen_media_keys:
                continue
            seen_media_keys.add(key)
            raw = zf.read(target)
            mime, _ = mimetypes.guess_type(target)
            media_out.append(
                EmbeddedMediaItem(
                    media_path=target,
                    media_sha256=hashlib.sha256(raw).hexdigest(),
                    mime_type=mime or "image/png",
                    size_bytes=len(raw),
                    clause_code=clause_code,
                    locator={**base_locator, "clause_code": clause_code},
                    caption_text=combined_caption or Path(target).name,
                )
            )

    for chart_el in element.findall(".//c:chart", OOXML_NS):
        rid = chart_el.attrib.get(f"{{{OOXML_NS['r']}}}id", "")
        target = rels.get(rid, "")
        if target and target in names_set:
            try:
                summary, series = _extract_chart_xml_summary(zf.read(target))
                if summary:
                    charts_found.append((summary, series))
            except Exception:
                pass
    return charts_found


def _parse_docx(content: bytes) -> tuple[list[ParsedChunk], list[DocxComment], list[EmbeddedMediaItem]]:
    doc = DocxDocument(io.BytesIO(content))
    chunks: list[ParsedChunk] = []
    media_items: list[EmbeddedMediaItem] = []
    seen_media_keys: set[tuple[str, str | None]] = set()
    seq = 1
    para_idx = 0
    table_idx = 0
    current_heading = ""
    current_clause: str | None = None

    with zipfile.ZipFile(io.BytesIO(content)) as zf:
        comments = _extract_docx_comments(zf)
        rels = _parse_rels_map(zf, "word/_rels/document.xml.rels", "word")

        for child in doc.element.body.iterchildren():
            tag = child.tag
            if tag.endswith("}p"):
                para = DocxParagraph(child, doc)
                text = para.text.strip()
                style_name = para.style.name if para.style else ""
                detected_list = _detect_all_clause_codes(text) if text else []
                if detected_list:
                    current_clause = detected_list[0]
                if text and ("Heading" in style_name or detected_list):
                    current_heading = text[:80]

                locator: dict[str, Any] = {"kind": "docx", "paragraph_index": para_idx}
                if current_heading:
                    locator["section_heading"] = current_heading
                if detected_list:
                    locator["clause_codes"] = detected_list
                    locator["clause_code"] = detected_list[0]
                elif current_clause:
                    locator["clause_code"] = current_clause

                if text:
                    chunks.append(ParsedChunk(seq=seq, text=text, locator=locator))
                    seq += 1

                charts = _inspect_docx_element_media(
                    element=child,
                    zf=zf,
                    rels=rels,
                    clause_code=locator.get("clause_code"),
                    caption_hint=text,
                    base_locator={"kind": "docx", "paragraph_index": para_idx},
                    media_out=media_items,
                    seen_media_keys=seen_media_keys,
                )
                for c_txt, c_series in charts:
                    chunks.append(
                        ParsedChunk(
                            seq=seq,
                            text=c_txt,
                            locator={
                                "kind": "docx_chart",
                                "paragraph_index": para_idx,
                                "clause_code": locator.get("clause_code"),
                                "has_chart": True,
                                "chart_series": c_series,
                            },
                        )
                    )
                    seq += 1
                para_idx += 1
            elif tag.endswith("}tbl"):
                tbl = DocxTable(child, doc)
                seen_tcs_across_rows: set[Any] = set()
                table_headers: list[str] = []

                for r_idx, row in enumerate(tbl.rows):
                    seen_tcs_in_row: set[Any] = set()
                    dedup_cells: list[str] = []
                    inherited_clause: str | None = None

                    for cell in row.cells:
                        if cell._tc in seen_tcs_in_row:
                            continue
                        seen_tcs_in_row.add(cell._tc)

                        cell_text = re.sub(r"\s+", " ", cell.text).strip()
                        if cell._tc in seen_tcs_across_rows or _is_vertical_merge_continuation(cell):
                            merged_clause = _detect_clause_code(cell_text)
                            if merged_clause and len(cell_text) <= 24 and not inherited_clause:
                                inherited_clause = merged_clause
                            dedup_cells.append("")
                        else:
                            seen_tcs_across_rows.add(cell._tc)
                            dedup_cells.append(cell_text)

                    if r_idx == 0 and any(dedup_cells):
                        table_headers = list(dedup_cells)

                    row_text = " | ".join(dedup_cells)
                    row_codes = _detect_all_clause_codes(row_text)
                    if inherited_clause and inherited_clause not in row_codes:
                        row_codes = [inherited_clause] + row_codes
                    if row_codes:
                        current_clause = row_codes[0]

                    locator = {
                        "kind": "docx_table",
                        "table_index": table_idx,
                        "row_index": r_idx,
                    }
                    if table_headers:
                        locator["table_headers"] = table_headers
                    if current_heading:
                        locator["section_heading"] = current_heading
                    if row_codes:
                        locator["clause_codes"] = row_codes
                        locator["clause_code"] = row_codes[0]
                    elif current_clause:
                        locator["clause_code"] = current_clause

                    if any(dedup_cells):
                        chunks.append(ParsedChunk(seq=seq, text=row_text, locator=locator))
                        seq += 1

                    row_charts = _inspect_docx_element_media(
                        element=row._tr,
                        zf=zf,
                        rels=rels,
                        clause_code=locator.get("clause_code"),
                        caption_hint=row_text,
                        base_locator={"kind": "docx_table", "table_index": table_idx, "row_index": r_idx},
                        media_out=media_items,
                        seen_media_keys=seen_media_keys,
                    )
                    for c_txt, c_series in row_charts:
                        chunks.append(
                            ParsedChunk(
                                seq=seq,
                                text=c_txt,
                                locator={
                                    "kind": "docx_chart",
                                    "table_index": table_idx,
                                    "row_index": r_idx,
                                    "clause_code": locator.get("clause_code"),
                                    "has_chart": True,
                                    "chart_series": c_series,
                                },
                            )
                        )
                        seq += 1
                table_idx += 1

    return chunks, comments, media_items


def _parse_pptx(content: bytes) -> tuple[list[ParsedChunk], list[EmbeddedMediaItem]]:
    prs = Presentation(io.BytesIO(content))
    chunks: list[ParsedChunk] = []
    media_items: list[EmbeddedMediaItem] = []
    seq = 1

    with zipfile.ZipFile(io.BytesIO(content)) as zf:
        names_set = set(zf.namelist())
        for slide_idx, slide in enumerate(prs.slides, start=1):
            slide_texts: list[str] = []
            for shape in slide.shapes:
                if getattr(shape, "has_text_frame", False):
                    txt = shape.text_frame.text.strip()
                    if txt:
                        slide_texts.append(txt)
                if getattr(shape, "has_table", False):
                    for row in shape.table.rows:
                        cells = [re.sub(r"\s+", " ", c.text).strip() for c in row.cells]
                        if any(cells):
                            slide_texts.append(" | ".join(cells))
            if slide.has_notes_slide and slide.notes_slide.notes_text_frame:
                notes = slide.notes_slide.notes_text_frame.text.strip()
                if notes:
                    slide_texts.append(f"[講者備忘] {notes}")

            rels = _parse_rels_map(zf, f"ppt/slides/_rels/slide{slide_idx}.xml.rels", "ppt/slides")
            slide_charts_series: list[dict[str, Any]] = []
            slide_clause_hint = None
            pre_codes = _detect_all_clause_codes("\n".join(slide_texts))
            if pre_codes:
                slide_clause_hint = pre_codes[0]

            for target in rels.values():
                if target not in names_set:
                    continue
                if target.startswith("ppt/charts/") and target.endswith(".xml"):
                    try:
                        c_summary, c_series = _extract_chart_xml_summary(zf.read(target))
                        if c_summary:
                            slide_texts.append(c_summary)
                            slide_charts_series.extend(c_series)
                    except Exception:
                        pass
                elif target.startswith("ppt/media/"):
                    raw = zf.read(target)
                    mime, _ = mimetypes.guess_type(target)
                    media_items.append(
                        EmbeddedMediaItem(
                            media_path=target,
                            media_sha256=hashlib.sha256(raw).hexdigest(),
                            mime_type=mime or "image/png",
                            size_bytes=len(raw),
                            clause_code=slide_clause_hint,
                            locator={"kind": "pptx_media", "slide": slide_idx, "clause_code": slide_clause_hint},
                            caption_text=(slide_texts[0][:100] if slide_texts else Path(target).name),
                        )
                    )

            combined = "\n".join(slide_texts).strip()
            if combined:
                locator: dict[str, Any] = {"kind": "pptx", "slide": slide_idx}
                clause_codes = _detect_all_clause_codes(combined)
                if clause_codes:
                    locator["clause_codes"] = clause_codes
                    locator["clause_code"] = clause_codes[0]
                if slide_charts_series:
                    locator["has_chart"] = True
                    locator["chart_series"] = slide_charts_series
                chunks.append(ParsedChunk(seq=seq, text=combined, locator=locator))
                seq += 1
    return chunks, media_items


def _parse_xlsx(content: bytes) -> list[ParsedChunk]:
    wb = openpyxl.load_workbook(io.BytesIO(content), data_only=True, read_only=True)
    chunks: list[ParsedChunk] = []
    seq = 1
    try:
        for sheet_name in wb.sheetnames:
            ws = wb[sheet_name]
            batch: list[str] = []
            batch_start = 1
            headers: list[str] = []
            for r_idx, row in enumerate(ws.iter_rows(values_only=True), start=1):
                cells = [str(v).strip() if v is not None else "" for v in row]
                if not any(cells):
                    continue
                if not headers:
                    headers = cells
                if not batch:
                    batch_start = r_idx
                batch.append(" | ".join(cells))
                if len(batch) >= 25:
                    chunks.append(
                        ParsedChunk(
                            seq=seq,
                            text="\n".join(batch),
                            locator={
                                "kind": "xlsx",
                                "sheet": sheet_name,
                                "row_start": batch_start,
                                "row_end": r_idx,
                                "table_headers": headers,
                            },
                        )
                    )
                    seq += 1
                    batch = []
            if batch:
                chunks.append(
                    ParsedChunk(
                        seq=seq,
                        text="\n".join(batch),
                        locator={
                            "kind": "xlsx",
                            "sheet": sheet_name,
                            "row_start": batch_start,
                            "row_end": batch_start + len(batch) - 1,
                            "table_headers": headers,
                        },
                    )
                )
                seq += 1
    finally:
        wb.close()
    return chunks


def _parse_csv(content: bytes) -> list[ParsedChunk]:
    text = content.decode("utf-8-sig", errors="replace")
    reader = csv.reader(io.StringIO(text))
    chunks: list[ParsedChunk] = []
    seq = 1
    batch: list[str] = []
    batch_start = 1
    headers: list[str] = []
    for r_idx, row in enumerate(reader, start=1):
        cells = [c.strip() for c in row]
        if not any(cells):
            continue
        if not headers:
            headers = cells
        if not batch:
            batch_start = r_idx
        batch.append(" | ".join(cells))
        if len(batch) >= 30:
            chunks.append(
                ParsedChunk(
                    seq=seq,
                    text="\n".join(batch),
                    locator={
                        "kind": "csv",
                        "row_start": batch_start,
                        "row_end": r_idx,
                        "table_headers": headers,
                    },
                )
            )
            seq += 1
            batch = []
    if batch:
        chunks.append(
            ParsedChunk(
                seq=seq,
                text="\n".join(batch),
                locator={
                    "kind": "csv",
                    "row_start": batch_start,
                    "row_end": batch_start + len(batch) - 1,
                    "table_headers": headers,
                },
            )
        )
    return chunks


def _parse_text(content: bytes, ext: str) -> list[ParsedChunk]:
    text = content.decode("utf-8-sig", errors="replace")
    lines = text.splitlines()
    chunks: list[ParsedChunk] = []
    seq = 1
    current_lines: list[str] = []
    start_line = 1
    current_heading = ""

    for idx, line in enumerate(lines, start=1):
        is_heading = ext == ".md" and line.lstrip().startswith("#")
        if is_heading and current_lines:
            chunk_text = "\n".join(current_lines).strip()
            if chunk_text:
                loc: dict[str, Any] = {"kind": ext.lstrip("."), "line_start": start_line, "line_end": idx - 1}
                if current_heading:
                    loc["heading"] = current_heading
                clause_codes = _detect_all_clause_codes(chunk_text)
                if clause_codes:
                    loc["clause_codes"] = clause_codes
                    loc["clause_code"] = clause_codes[0]
                chunks.append(ParsedChunk(seq=seq, text=chunk_text, locator=loc))
                seq += 1
            current_lines = [line]
            start_line = idx
            current_heading = line.lstrip("#").strip()
        else:
            if is_heading:
                current_heading = line.lstrip("#").strip()
            current_lines.append(line)

    if current_lines:
        chunk_text = "\n".join(current_lines).strip()
        if chunk_text:
            loc = {"kind": ext.lstrip("."), "line_start": start_line, "line_end": len(lines)}
            if current_heading:
                loc["heading"] = current_heading
            clause_codes = _detect_all_clause_codes(chunk_text)
            if clause_codes:
                loc["clause_codes"] = clause_codes
                loc["clause_code"] = clause_codes[0]
            chunks.append(ParsedChunk(seq=seq, text=chunk_text, locator=loc))
    return chunks


def _parse_standalone_image(
    filename: str,
    content: bytes,
    raw_sha256: str,
    mime_type: str,
    *,
    ocr_provider: OcrProvider | None = None,
) -> tuple[list[ParsedChunk], list[EmbeddedMediaItem]]:
    clauses = _detect_all_clause_codes(filename)
    clause_code = clauses[0] if clauses else None
    ocr_txt = ocr_provider(content, 1).strip() if ocr_provider else ""
    text = f"[獨立影像佐證原檔] {filename}" + (f"\n[OCR 識別] {ocr_txt}" if ocr_txt else "")
    loc: dict[str, Any] = {"kind": "image", "page": 1}
    if clause_code:
        loc["clause_code"] = clause_code
        loc["clause_codes"] = clauses
    chunk = ParsedChunk(seq=1, text=text, locator=loc)
    media = EmbeddedMediaItem(
        media_path=filename,
        media_sha256=raw_sha256,
        mime_type=mime_type,
        size_bytes=len(content),
        clause_code=clause_code,
        locator=loc,
        caption_text=filename,
    )
    return [chunk], [media]


def parse_document_bytes(
    filename: str,
    content: bytes,
    *,
    ocr_provider: OcrProvider | None = None,
) -> ParsedDocument:
    """依副檔名解析認證文件，保留頁碼／圖表／內嵌圖片 SHA-256 並支援可插拔地端 OCR。"""
    ext = Path(filename).suffix.lower()
    mime_type, _ = mimetypes.guess_type(filename)
    resolved_mime = mime_type or "application/octet-stream"
    raw_sha256 = hashlib.sha256(content).hexdigest()
    comments: list[DocxComment] = []
    embedded_media: list[EmbeddedMediaItem] = []
    scanned_pages: list[int] = []

    if ext == ".pdf":
        chunks, embedded_media, scanned_pages = _parse_pdf(content, ocr_provider=ocr_provider)
    elif ext == ".docx":
        chunks, comments, embedded_media = _parse_docx(content)
    elif ext == ".pptx":
        chunks, embedded_media = _parse_pptx(content)
    elif ext == ".xlsx":
        chunks = _parse_xlsx(content)
    elif ext == ".csv":
        chunks = _parse_csv(content)
    elif ext in {".md", ".txt"}:
        chunks = _parse_text(content, ext)
    elif ext in {".png", ".jpg", ".jpeg"}:
        resolved_mime = mime_type or "image/png"
        chunks, embedded_media = _parse_standalone_image(
            filename, content, raw_sha256, resolved_mime, ocr_provider=ocr_provider
        )
    else:
        raise ValueError(f"不支援的文件格式: {ext or '(無副檔名)'}")

    fingerprint = compute_content_fingerprint([c.text for c in chunks])
    clauses_set: set[str] = set()
    for c in chunks:
        if isinstance(c.locator.get("clause_codes"), list):
            clauses_set.update(str(x) for x in c.locator["clause_codes"])
        elif isinstance(c.locator.get("clause_code"), str):
            clauses_set.add(c.locator["clause_code"])
    clauses = sorted(clauses_set)

    return ParsedDocument(
        filename=filename,
        extension=ext,
        mime_type=resolved_mime,
        raw_sha256=raw_sha256,
        content_fingerprint=fingerprint,
        size_bytes=len(content),
        chunks=chunks,
        comments=comments,
        embedded_media_count=len(embedded_media),
        embedded_media=embedded_media,
        scanned_pages=scanned_pages,
        detected_clauses=clauses,
    )
