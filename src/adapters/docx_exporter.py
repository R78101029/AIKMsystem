"""Word (.docx) 自評表回填、審閱註解剝除與查證包 .zip 匯出器（SA-04、SA-05）。"""

from __future__ import annotations

import csv
import io
import zipfile
import xml.etree.ElementTree as ET
from typing import Any

from docx import Document as DocxDocument

WORD_NS = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
REL_NS = "http://schemas.openxmlformats.org/package/2006/relationships"
CT_NS = "http://schemas.openxmlformats.org/package/2006/content-types"

_COMMENT_TAGS = {
    f"{{{WORD_NS}}}commentRangeStart",
    f"{{{WORD_NS}}}commentRangeEnd",
    f"{{{WORD_NS}}}commentReference",
}
_COMMENT_FILES = {
    "word/comments.xml",
    "word/commentsExtended.xml",
    "word/commentsIds.xml",
    "word/commentsExtensible.xml",
}


def strip_docx_comments(docx_bytes: bytes) -> bytes:
    """徹底清除 .docx ZIP 內之審閱註解 XML 檔與 document.xml 註解標記，確保無毀損。"""
    out = io.BytesIO()
    with zipfile.ZipFile(io.BytesIO(docx_bytes), "r") as zin, zipfile.ZipFile(
        out, "w", compression=zipfile.ZIP_DEFLATED
    ) as zout:
        for item in zin.infolist():
            if item.filename in _COMMENT_FILES:
                continue
            data = zin.read(item.filename)

            if item.filename == "word/document.xml":
                ET.register_namespace("w", WORD_NS)
                root = ET.fromstring(data)
                for parent in root.iter():
                    to_remove = [child for child in list(parent) if child.tag in _COMMENT_TAGS]
                    for child in to_remove:
                        parent.remove(child)
                data = ET.tostring(root, encoding="utf-8", xml_declaration=True)
            elif item.filename == "word/_rels/document.xml.rels":
                ET.register_namespace("", REL_NS)
                root = ET.fromstring(data)
                for rel in list(root):
                    rel_type = rel.attrib.get("Type", "")
                    if "comments" in rel_type.lower():
                        root.remove(rel)
                data = ET.tostring(root, encoding="utf-8", xml_declaration=True)
            elif item.filename == "[Content_Types].xml":
                ET.register_namespace("", CT_NS)
                root = ET.fromstring(data)
                for ov in list(root):
                    part_name = ov.attrib.get("PartName", "")
                    if "comments" in part_name.lower():
                        root.remove(ov)
                data = ET.tostring(root, encoding="utf-8", xml_declaration=True)

            zout.writestr(item, data)
    return out.getvalue()


def export_self_assessment_docx(
    *,
    project_name: str,
    data_cutoff_label: str,
    standards: list[dict[str, Any]],
    drafts_by_code: dict[str, dict[str, Any]],
    template_bytes: bytes | None = None,
) -> bytes:
    """將自評草稿回填原 .docx 範本（或生成標準三欄表），清除殘留註解並附加佐證對照索引表。"""
    if template_bytes:
        doc = DocxDocument(io.BytesIO(template_bytes))
        matched_codes: set[str] = set()
        # 嘗試回填現有表格列（第 0 欄為條號，第 1 欄寫自評，第 2 欄寫佐證索引）
        for tbl in doc.tables:
            for row in tbl.rows:
                if len(row.cells) < 2:
                    continue
                first_col = row.cells[0].text.strip()
                for code, dr in drafts_by_code.items():
                    if first_col.startswith(code):
                        row.cells[1].text = dr["draft_text"]
                        if len(row.cells) >= 3:
                            labels = [c["citation_label"] for c in dr.get("citations", [])]
                            row.cells[2].text = "、".join(labels) if labels else "待補"
                        matched_codes.add(code)
                        break

        # 針對原檔未列入表格之條款補入段落區
        remaining = [c for c in drafts_by_code if c not in matched_codes]
        if remaining:
            doc.add_heading("AIKM 更新與新增條款自評內容", level=2)
            for code in sorted(remaining):
                dr = drafts_by_code[code]
                doc.add_heading(f"{code} {dr.get('title', '')}", level=3)
                doc.add_paragraph(dr["draft_text"])
    else:
        doc = DocxDocument()
        doc.add_heading(f"{project_name}｜疾病照護品質認證自評表", level=1)
        doc.add_paragraph(f"資料統計截止點：{data_cutoff_label or '依專案設定'}（由 AIKM 零幻覺引擎匯出）")
        tbl = doc.add_table(rows=1, cols=3)
        hdr = tbl.rows[0].cells
        hdr[0].text = "條號與基準"
        hdr[1].text = "自評現況與改善成效（含佐證出處）"
        hdr[2].text = "已確認佐證索引"
        for std in standards:
            code = std["code"]
            dr = drafts_by_code.get(code)
            if not dr:
                continue
            row = tbl.add_row().cells
            row[0].text = f"{code}\n{std['title']}"
            row[1].text = dr["draft_text"]
            labels = [c["citation_label"] for c in dr.get("citations", [])]
            row[2].text = "\n".join(labels) if labels else "【待補佐證】"

    # 檔尾自動編製「條款 ↔ 佐證文件編號」對照索引表（SA-04）
    doc.add_heading("附錄：條款 ↔ 佐證文件編號對照索引表", level=2)
    idx_tbl = doc.add_table(rows=1, cols=3)
    idx_hdr = idx_tbl.rows[0].cells
    idx_hdr[0].text = "條款代碼"
    idx_hdr[1].text = "自評狀態 / 頁數閘門"
    idx_hdr[2].text = "引用佐證出處"
    for std in standards:
        code = std["code"]
        dr = drafts_by_code.get(code)
        if not dr:
            continue
        r = idx_tbl.add_row().cells
        r[0].text = code
        r[1].text = f"{dr['human_status']} / {dr.get('rendered_page_count', '-')} 頁 ({dr.get('layout_gate_status', 'pending')})"
        labels = [c["citation_label"] for c in dr.get("citations", [])]
        r[2].text = "；".join(labels) if labels else "無"

    buf = io.BytesIO()
    doc.save(buf)
    return strip_docx_comments(buf.getvalue())


def build_export_zip_bundle(
    *,
    clean_docx_bytes: bytes,
    clause_binders: list[tuple[str, str, bytes]],
    master_pdf_bytes: bytes,
    manifest_rows: list[list[str]],
) -> bytes:
    """打包乾淨 .docx、逐條專卷 PDF、查證總卷 PDF 與佐證對照清冊 CSV（SA-05）。"""
    csv_buf = io.StringIO()
    writer = csv.writer(csv_buf)
    writer.writerow(["條款代碼", "條款名稱", "佐證文件", "PDCA角色", "人審狀態", "引用出處"])
    for row in manifest_rows:
        writer.writerow(row)
    csv_bytes = ("\ufeff" + csv_buf.getvalue()).encode("utf-8")

    zip_buf = io.BytesIO()
    with zipfile.ZipFile(zip_buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("自評表_完稿匯出.docx", clean_docx_bytes)
        zf.writestr("CKD_評鑑查證總卷.pdf", master_pdf_bytes)
        zf.writestr("佐證對照清冊.csv", csv_bytes)
        for code, _, pdf_bytes in clause_binders:
            zf.writestr(f"專卷PDF/{code}_佐證.pdf", pdf_bytes)
    return zip_buf.getvalue()
