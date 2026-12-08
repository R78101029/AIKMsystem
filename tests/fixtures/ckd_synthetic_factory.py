"""100% 模擬之 CKD 認證文件測試工廠（嚴禁使用真實院內資料）。"""

from __future__ import annotations

import io
import zipfile
from xml.sax.saxutils import escape

import pymupdf
import openpyxl
from docx import Document as DocxDocument
from pptx import Presentation

from src.core.pii_masker import is_valid_tw_national_id


def make_synthetic_tw_id(prefix: str = "A1", body7: str = "2345678") -> str:
    """動態計算檢查碼，產出格式正確但純屬虛構的測試身分證號。"""
    for last_digit in range(10):
        cand = f"{prefix}{body7}{last_digit}"
        if is_valid_tw_national_id(cand):
            return cand
    raise RuntimeError("無法產生測試身分證號")


def build_blank_self_assessment_docx() -> bytes:
    """產出空白三欄式 CKD 自評表範本 .docx。"""
    doc = DocxDocument()
    doc.add_heading("示範醫院 CKD 照護品質認證自評表（空白範本）", level=1)
    table = doc.add_table(rows=4, cols=3)
    headers = ["條號", "自評現況說明", "佐證資料索引"]
    for idx, h in enumerate(headers):
        table.rows[0].cells[idx].text = h
    for r_idx, code in enumerate(["1.1.1", "1.4.2", "3.3.2"], start=1):
        table.rows[r_idx].cells[0].text = code
        table.rows[r_idx].cells[1].text = ""
        table.rows[r_idx].cells[2].text = ""
    buf = io.BytesIO()
    doc.save(buf)
    return buf.getvalue()


def _attach_docx_comment(docx_bytes: bytes, comment_text: str) -> bytes:
    """於 .docx ZIP 包內補寫 word/comments.xml 供測試殘留註解檢核。"""
    comments_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<w:comments xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
        '<w:comment w:id="0" w:author="示範品管員" w:date="2026-10-15T09:00:00Z">'
        f"<w:p><w:r><w:t>{escape(comment_text)}</w:t></w:r></w:p>"
        "</w:comment>"
        "</w:comments>"
    ).encode("utf-8")

    out = io.BytesIO()
    with zipfile.ZipFile(io.BytesIO(docx_bytes), "r") as zin, zipfile.ZipFile(
        out, "w", compression=zipfile.ZIP_DEFLATED
    ) as zout:
        for item in zin.infolist():
            if item.filename != "word/comments.xml":
                zout.writestr(item, zin.read(item.filename))
        zout.writestr("word/comments.xml", comments_xml)
    return out.getvalue()


def build_filled_self_assessment_docx(
    *,
    extra_note: str = "",
    with_comment: bool = False,
) -> bytes:
    """產出已填寫部分條文與內嵌統計表之模擬既有自評表 .docx。"""
    doc = DocxDocument()
    doc.add_heading("示範醫院慢性腎臟病照護品質認證自評表（模擬草稿）", level=1)
    doc.add_paragraph("1.1.1 跨專業團隊組織架構：成立腎臟照護團隊，納入醫師、個管師、營養師與藥師。")
    doc.add_paragraph("1.4.2 緊急災害應變機制：依據 SOP-HD-001 及院級 SOP-NUR-012 執行停水停電演練。")
    if extra_note:
        doc.add_paragraph(extra_note)

    table = doc.add_table(rows=3, cols=4)
    rows_data = [
        ["條號", "指標名稱", "115年1-9月實績", "閾值"],
        ["2.2.11", "危急值 1 小時回覆率", "85.0% (85/100)", ">=80%"],
        ["3.3.2", "腹膜炎發生率", "0.81% (115Q3)", "<=1.77%"],
    ]
    for r_i, row_vals in enumerate(rows_data):
        for c_i, val in enumerate(row_vals):
            table.rows[r_i].cells[c_i].text = val

    buf = io.BytesIO()
    doc.save(buf)
    raw = buf.getvalue()
    if with_comment:
        raw = _attach_docx_comment(raw, "待補：送件前請確認 2.2.11 與 3.3.4 截止點一致")
    return raw


def build_sop_docx() -> bytes:
    """產出模擬血液透析室緊急應變 SOP .docx。"""
    doc = DocxDocument()
    doc.add_heading("SOP-HD-001 血液透析室災害應變標準作業程序", level=1)
    doc.add_paragraph("1.4.2 適用條款：發生火災濃煙時優先疏散病人，並依現場指揮官指令切斷電源。")
    buf = io.BytesIO()
    doc.save(buf)
    return buf.getvalue()


def build_indicator_xlsx() -> bytes:
    """產出模擬 CKD 品質指標季報 .xlsx。"""
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "115Q3指標"
    ws.append(["指標代碼", "指標名稱", "分子", "分母", "達成率", "閾值"])
    ws.append(["IND-01", "Pre-ESRD 追蹤完整率", 180, 200, "90.0%", ">=85%"])
    ws.append(["IND-02", "SDM 決策完成率", 76, 80, "95.0%", ">=80%"])
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def build_presentation_pptx() -> bytes:
    """產出模擬認證簡報 .pptx。"""
    prs = Presentation()
    slide1 = prs.slides.add_slide(prs.slide_layouts[1])
    slide1.shapes.title.text = "1.1.1 示範醫院腎臟病照護團隊介紹"
    slide1.placeholders[1].text = "整合門診 CKD、血液透析與腹膜透析四場域照護。"
    slide2 = prs.slides.add_slide(prs.slide_layouts[1])
    slide2.shapes.title.text = "3.3.2 跨年度指標追蹤摘要"
    slide2.placeholders[1].text = "115 年 1-9 月危急值回覆率達 85.0%。"
    buf = io.BytesIO()
    prs.save(buf)
    return buf.getvalue()


def build_case_discussion_pdf_with_pii() -> tuple[bytes, str]:
    """產出含模擬個資之兩頁個案討論紀錄 .pdf，供測試頁碼 locator 與去識別遮蔽。"""
    test_tw_id = make_synthetic_tw_id()
    doc = pymupdf.open()
    page1 = doc.new_page()
    page1.insert_text(
        (50, 72),
        (
            "2.2.2 跨專業個案討論會議紀錄（115Q3）\n"
            "病人姓名：王測試\n"
            f"身分證字號：{test_tw_id}\n"
            "病歷號：DEMO-998877\n"
            "聯絡電話：0912-345-678\n"
            "參考規範：SOP-HD-001 與 SOP-NUR-012"
        ),
        fontname="china-t",
    )
    page2 = doc.new_page()
    page2.insert_text(
        (50, 72),
        "討論結論：eGFR 14.2 mL/min，於門診安排 SDM 治療模式衛教。",
        fontname="china-t",
    )
    pdf_bytes = doc.tobytes()
    doc.close()
    return pdf_bytes, test_tw_id
