#!/usr/bin/env python3
"""Generate 100% synthetic CKD certification multi-format demo/test fixtures.

嚴禁包含任何真實院內資料或官方受著作權保護之評鑑條文原文。
"""

from __future__ import annotations

import argparse
import io
from pathlib import Path

import pymupdf
from docx import Document
from openpyxl import Workbook
from PIL import Image, ImageDraw
from pptx import Presentation


def build_sop_2024_docx() -> bytes:
    doc = Document()
    doc.add_heading("CKD-SOP-01 慢性腎臟病篩檢與收案標準作業程序（2024年版）", level=1)
    doc.add_paragraph("文件編號：CKD-SOP-01  版次：2024 v1.0  制定單位：腎臟科 CKD 照護中心")
    doc.add_heading("一、篩檢與轉介條件", level=2)
    doc.add_paragraph(
        "針對門診高風險病人進行 eGFR 與 UACR 篩檢，若 eGFR 低於 60 連續三個月，"
        "應依收案路徑由腎臟科醫師評估後轉介個案管理師進行收案登記。"
    )
    tbl = doc.add_table(rows=2, cols=3)
    tbl.rows[0].cells[0].text = "分期"
    tbl.rows[0].cells[1].text = "追蹤頻率"
    tbl.rows[0].cells[2].text = "主責人員"
    tbl.rows[1].cells[0].text = "Stage 3b-5"
    tbl.rows[1].cells[1].text = "每季回診一次"
    tbl.rows[1].cells[2].text = "陳志明醫師、林怡君個管師"
    buf = io.BytesIO()
    doc.save(buf)
    return buf.getvalue()


def build_sop_2026_docx() -> bytes:
    doc = Document()
    doc.add_heading("CKD-SOP-01 慢性腎臟病篩檢與收案標準作業程序（2026現行版）", level=1)
    doc.add_paragraph("文件編號：CKD-SOP-01  版次：2026 v2.0  生效日：2026-01-01")
    doc.add_heading("一、篩檢與轉介條件（更新跨科電子轉介）", level=2)
    doc.add_paragraph(
        "針對門診與住院高風險病人進行 eGFR 與 UACR 篩檢，若 eGFR 低於 60 連續三個月，"
        "由系統自動彈窗提醒並轉介腎臟科醫師與林怡君個管師完成 7 日內收案。"
    )
    tbl = doc.add_table(rows=2, cols=3)
    tbl.rows[0].cells[0].text = "分期"
    tbl.rows[0].cells[1].text = "追蹤頻率"
    tbl.rows[0].cells[2].text = "主責人員"
    tbl.rows[1].cells[0].text = "Stage 3b-5"
    tbl.rows[1].cells[1].text = "每季回診一次並完成營養整合評估"
    tbl.rows[1].cells[2].text = "陳志明醫師、林怡君個管師、張雅婷營養師"
    buf = io.BytesIO()
    doc.save(buf)
    return buf.getvalue()


def build_meeting_with_scan_pdf() -> bytes:
    """2-page PDF: Page 1 has structured CJK text + PII + team names; Page 2 is pure raster scan."""
    pdf = pymupdf.open()
    page1 = pdf.new_page(width=595, height=842)
    text_block = (
        "2026 Q1 CKD Cross-Disciplinary Team Meeting Minutes\n"
        "Meeting Date: 2026-03-18\n"
        "主席：陳志明醫師\n"
        "出席人員：陳志明醫師、林怡君個管師、張雅婷營養師、吳建宏藥師\n"
        "個案討論摘要（含測試個資）：\n"
        "病人姓名：趙大華  病歷號：MRN-884512  身分證：A123456789  聯絡電話：0912-345-678\n"
        "討論結論：高磷血症病人強化限磷衛教並於下季追蹤達標率。\n"
    )
    page1.insert_htmlbox(
        pymupdf.Rect(40, 40, 555, 420),
        "<pre style='font-family: sans-serif; font-size: 12pt; line-height: 1.6;'>"
        + text_block
        + "</pre>",
    )

    # Page 2: pure raster image simulating scanned paper sign-in sheet with 0 selectable text
    page2 = pdf.new_page(width=595, height=842)
    img = Image.new("RGB", (600, 800), color="white")
    draw = ImageDraw.Draw(img)
    draw.rectangle([40, 40, 560, 760], outline="black", width=3)
    for y in range(140, 640, 80):
        draw.line([60, y, 540, y], fill="gray", width=2)
    img_buf = io.BytesIO()
    img.save(img_buf, format="PNG")
    page2.insert_image(pymupdf.Rect(40, 40, 555, 780), stream=img_buf.getvalue())

    out = pdf.tobytes()
    pdf.close()
    return out


def build_kpi_xlsx() -> bytes:
    wb = Workbook()
    ws1 = wb.active
    ws1.title = "CKD_KPI_2025_2026"
    ws1.append(["季度", "收案總數", "血壓達標率(%)", "完整衛教率(%)", "備註"])
    ws1.append(["2025Q3", 412, 72.5, 88.0, "低於目標值 75%"])
    ws1.append(["2025Q4", 435, 78.2, 91.5, "已改善達標"])
    ws1.append(["2026Q1", 450, 81.4, 93.0, "持續維持"])

    ws2 = wb.create_sheet("SDM_Summary")
    ws2.append(["指標項目", "分子", "分母", "比率(%)"])
    ws2.append(["Stage 4-5 SDM 完成率", 54, 60, 90.0])

    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def build_qip_pptx() -> bytes:
    prs = Presentation()
    s1 = prs.slides.add_slide(prs.slide_layouts[1])
    s1.shapes.title.text = "2026 CKD 降低緊急透析比率品質改善專案（QIP）"
    s1.placeholders[1].text = "專案負責人：林怡君個管師／指導醫師：陳志明醫師"

    s2 = prs.slides.add_slide(prs.slide_layouts[5])
    s2.shapes.title.text = "改善對策與跨職類介入成效"
    tbl_shape = s2.shapes.add_table(2, 3, 500000, 1500000, 8000000, 1500000)
    tbl = tbl_shape.table
    tbl.cell(0, 0).text = "期別"
    tbl.cell(0, 1).text = "改善前緊急透析率"
    tbl.cell(0, 2).text = "改善後緊急透析率"
    tbl.cell(1, 0).text = "CKD Stage 5"
    tbl.cell(1, 1).text = "24.5%"
    tbl.cell(1, 2).text = "11.2%"

    buf = io.BytesIO()
    prs.save(buf)
    return buf.getvalue()


def build_case_note_md() -> bytes:
    content = """# 跨職類個案照護檢討紀錄（模擬資料）

- 日期：2026-02-20
- 參與團隊：陳志明醫師、林怡君個管師、張雅婷營養師、吳建宏藥師

## 個案討論 01
- 個案：陳阿公  病歷號：C-992104  電話：02-2712-3456
- 藥師吳建宏建議停用腎毒性 NSAIDs 並改用替代止痛方案。
- 營養師張雅婷完成低蛋白與限鉀飲食指導。
"""
    return content.encode("utf-8")


def generate_all_fixtures(out_dir: Path) -> dict[str, Path]:
    """Write all synthetic CKD demo fixtures into out_dir and return filename->path mapping."""
    out_dir.mkdir(parents=True, exist_ok=True)
    builders = {
        "ckd_sop_2024_v1.docx": build_sop_2024_docx,
        "ckd_sop_2026_v2.docx": build_sop_2026_docx,
        "ckd_meeting_2026q1_with_scan.pdf": build_meeting_with_scan_pdf,
        "ckd_kpi_2025_2026.xlsx": build_kpi_xlsx,
        "ckd_qip_2026.pptx": build_qip_pptx,
        "ckd_case_discussion.md": build_case_note_md,
    }
    written: dict[str, Path] = {}
    for fname, fn in builders.items():
        p = out_dir / fname
        p.write_bytes(fn())
        written[fname] = p
    return written


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Generate synthetic CKD test fixtures")
    parser.add_argument("--out", default="data/demo_ckd_fixtures", help="Output directory")
    args = parser.parse_args()
    paths = generate_all_fixtures(Path(args.out))
    for k, v in paths.items():
        print(f"generated {k} -> {v} ({v.stat().st_size} bytes)")
