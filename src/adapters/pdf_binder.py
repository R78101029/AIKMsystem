"""物理頁數排版渲染器與帶書籤委員查證專卷 PDF 合成器（SA-04、SA-05）。"""

from __future__ import annotations

import io
import math
import shutil
import subprocess
import tempfile
from pathlib import Path

import pymupdf
from pypdf import PdfReader, PdfWriter

# A4 直式標準尺寸與 12pt 評鑑規定字級
_A4_W = 595.0
_A4_H = 842.0
_MARGIN_X = 52.0
_MARGIN_TOP = 64.0
_MARGIN_BOTTOM = 54.0
_LINE_HEIGHT = 18.0
_FONT_SIZE = 12.0


def _wrap_cjk_text(text: str, max_units: float = 72.0) -> list[str]:
    """依中文字寬(2 units)與英數(1 unit)進行 A4 12pt 精確折行。"""
    lines: list[str] = []
    for raw_para in text.splitlines():
        if not raw_para.strip():
            lines.append("")
            continue
        buf: list[str] = []
        width = 0.0
        for ch in raw_para:
            ch_w = 2.0 if ord(ch) > 127 else 1.05
            if width + ch_w > max_units and buf:
                lines.append("".join(buf))
                buf = [ch]
                width = ch_w
            else:
                buf.append(ch)
                width += ch_w
        if buf:
            lines.append("".join(buf))
    return lines or [""]


def render_text_to_a4_pdf(
    *,
    header_title: str,
    body_text: str,
    sub_banner: str = "",
) -> tuple[bytes, float]:
    """將條款自評或純文字文件渲染為標準 A4（12pt china-t）PDF 並計算精確佔用頁數。"""
    doc = pymupdf.open()
    lines = _wrap_cjk_text(body_text, max_units=74.0)

    usable_h = _A4_H - _MARGIN_TOP - _MARGIN_BOTTOM
    lines_per_page = max(1, int(usable_h // _LINE_HEIGHT))

    total_lines = len(lines)
    page_chunks = [lines[i : i + lines_per_page] for i in range(0, total_lines, lines_per_page)]
    if not page_chunks:
        page_chunks = [[""]]

    last_page_used_ratio = 0.0
    for p_idx, chunk_lines in enumerate(page_chunks, start=1):
        page = doc.new_page(width=_A4_W, height=_A4_H)
        # 頁首標題與橫線
        page.insert_text(
            (_MARGIN_X, 34),
            f"{header_title}  （第 {p_idx}/{len(page_chunks)} 頁）",
            fontsize=10.5,
            fontname="china-t",
            color=(0.11, 0.36, 0.53),
        )
        if sub_banner and p_idx == 1:
            page.insert_text(
                (_MARGIN_X, 49),
                sub_banner[:90],
                fontsize=9.0,
                fontname="china-t",
                color=(0.35, 0.42, 0.48),
            )
        page.draw_line((_MARGIN_X, 54), (_A4_W - _MARGIN_X, 54), color=(0.75, 0.8, 0.85), width=0.8)

        y = _MARGIN_TOP + 10
        for ln in chunk_lines:
            if ln:
                page.insert_text(
                    (_MARGIN_X, y),
                    ln,
                    fontsize=_FONT_SIZE,
                    fontname="china-t",
                    color=(0.1, 0.14, 0.18),
                )
            y += _LINE_HEIGHT

        if p_idx == len(page_chunks):
            last_page_used_ratio = min(1.0, max(0.1, len(chunk_lines) / lines_per_page))

    exact_pages = round((len(page_chunks) - 1) + last_page_used_ratio, 2)
    pdf_bytes = doc.tobytes()
    doc.close()
    return pdf_bytes, exact_pages


def convert_docx_via_libreoffice(docx_bytes: bytes) -> bytes | None:
    """若主機環境安裝 LibreOffice（如正式容器），透過 Headless 模式轉出真實排版 PDF。"""
    soffice = shutil.which("soffice") or shutil.which("libreoffice")
    if not soffice:
        return None
    try:
        with tempfile.TemporaryDirectory() as tmp:
            in_path = Path(tmp) / "input.docx"
            in_path.write_bytes(docx_bytes)
            subprocess.run(
                [soffice, "--headless", "--convert-to", "pdf", "--outdir", tmp, str(in_path)],
                check=True,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                timeout=30,
            )
            out_path = Path(tmp) / "input.pdf"
            if out_path.exists():
                return out_path.read_bytes()
    except Exception:
        return None
    return None


def _stamp_pdf_corner_badge(pdf_bytes: bytes, badge_text: str) -> bytes:
    """於佐證原檔 PDF 每一頁右上角壓印委員查證導覽標記（不遮擋正文）。"""
    doc = pymupdf.open(stream=pdf_bytes, filetype="pdf")
    for idx, page in enumerate(doc, start=1):
        rect = page.rect
        label = f"[{badge_text} | 原檔 p.{idx}]"
        box = pymupdf.Rect(rect.width - 230, 8, rect.width - 12, 26)
        page.draw_rect(box, color=(0.11, 0.36, 0.53), fill=(0.93, 0.96, 0.99), width=0.6)
        page.insert_text(
            (rect.width - 224, 20),
            label[:42],
            fontsize=8.5,
            fontname="china-t",
            color=(0.11, 0.36, 0.53),
        )
    out = doc.tobytes()
    doc.close()
    return out


def compile_clause_binder_pdf(
    *,
    clause_code: str,
    clause_title: str,
    draft_text: str,
    evidences: list[tuple[str, bytes, str]],
) -> bytes:
    """組裝單一條款『自評表頁在前 ＋ 已確認佐證頁在後』之帶書籤專卷 PDF（X.X.X_佐證.pdf）。

    evidences: [(filename, pdf_or_rendered_bytes, fallback_masked_text)]
    """
    sa_pdf, _ = render_text_to_a4_pdf(
        header_title=f"{clause_code} {clause_title}｜自評表",
        body_text=draft_text,
        sub_banner="AIKM 疾病認證引擎｜自評敘述（每句已附對應佐證出處）",
    )

    writer = PdfWriter()
    sa_reader = PdfReader(io.BytesIO(sa_pdf))
    writer.append(sa_reader)
    writer.add_outline_item(title=f"{clause_code} 自評表說明", page_number=0)

    cursor_page = len(sa_reader.pages)
    for filename, raw_pdf_bytes, fallback_text in evidences:
        if raw_pdf_bytes:
            stamped = _stamp_pdf_corner_badge(raw_pdf_bytes, f"{clause_code} 佐證：{filename}")
        else:
            rendered, _ = render_text_to_a4_pdf(
                header_title=f"{clause_code} 佐證文件｜{filename}",
                body_text=fallback_text or filename,
                sub_banner="原始文件轉譯查證頁",
            )
            stamped = rendered

        ev_reader = PdfReader(io.BytesIO(stamped))
        writer.append(ev_reader)
        writer.add_outline_item(title=f"佐證：{filename}", page_number=cursor_page)
        cursor_page += len(ev_reader.pages)

    out_buf = io.BytesIO()
    writer.write(out_buf)
    return out_buf.getvalue()


def compile_master_binder_pdf(clause_binders: list[tuple[str, str, bytes]]) -> bytes:
    """依條款順序合併所有專卷成為帶頂層書籤之全卷 PDF（CKD_評鑑查證總卷.pdf）。"""
    writer = PdfWriter()
    cursor = 0
    for code, title, pdf_bytes in clause_binders:
        reader = PdfReader(io.BytesIO(pdf_bytes))
        writer.append(reader)
        writer.add_outline_item(title=f"{code} {title}", page_number=cursor)
        cursor += len(reader.pages)

    if cursor == 0:
        empty_pdf, _ = render_text_to_a4_pdf(
            header_title="疾病認證評鑑查證總卷",
            body_text="尚無已納入匯出之定稿條款。",
        )
        return empty_pdf

    out_buf = io.BytesIO()
    writer.write(out_buf)
    return out_buf.getvalue()
