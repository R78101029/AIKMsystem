"""一鍵高擬真 CKD / 心衰竭（HF）實戰示範專案生成器（100% 虛構模擬資料，零真實院內資料）。"""

from __future__ import annotations

import io
import struct
import uuid
import zipfile
import zlib
from typing import Any
from xml.sax.saxutils import escape

import openpyxl
import pymupdf
from docx import Document as DocxDocument
from docx.shared import Inches
from pptx import Presentation
from pptx.chart.data import CategoryChartData
from pptx.enum.chart import XL_CHART_TYPE
from pptx.util import Inches as PptxInches

from src.core.audit_engine import AuditEngine
from src.core.graph_engine import GraphEngine
from src.core.ingestion import IngestionService
from src.core.mve_tracker import MveTracker
from src.core.pii_masker import is_valid_tw_national_id
from src.core.sa_compiler import SelfAssessmentCompiler
from src.core.tracer_engine import TracerSimulator


def _demo_tw_id() -> str:
    for d in range(10):
        cand = f"A12345678{d}"
        if is_valid_tw_national_id(cand):
            return cand
    return "A123456789"


def _make_demo_png(r: int, g: int, b: int) -> bytes:
    """用純標準庫生成確定性 4x4 PNG 圖片供內嵌截圖原檔 SHA-256 綁定示範（ING-05）。"""
    width, height = 4, 4

    def _chunk(tag: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)

    ihdr = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    row = b"\x00" + bytes([r, g, b]) * width
    idat = zlib.compress(row * height)
    return b"\x89PNG\r\n\x1a\n" + _chunk(b"IHDR", ihdr) + _chunk(b"IDAT", idat) + _chunk(b"IEND", b"")


def _attach_demo_comment(docx_bytes: bytes, comment_text: str) -> bytes:
    comments_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<w:comments xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
        '<w:comment w:id="0" w:author="示範品管專員" w:date="2026-10-18T10:00:00Z">'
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


def _build_demo_sa_docx(drill_img: bytes, orphan_img: bytes) -> bytes:
    doc = DocxDocument()
    doc.add_heading("示範醫院慢性腎臟病照護品質認證自評表（Brownfield 體檢草稿）", level=1)
    doc.add_paragraph("1.1.1 跨專業團隊組織架構：成立 CKD 照護團隊，涵蓋腎臟科醫師、個管師、營養師與藥師。")
    doc.add_paragraph("1.2.5 醫師進階職權：主治醫師授權項目包含透析植管、腎臟切片及腎臟移植手術照護。")
    doc.add_paragraph("1.4.2 緊急災害應變機制：本團隊依 SOP-HD-001 與院級 SOP-NUR-012 辦理演練，最近演練日期為 115/08/28 演練。")
    doc.add_picture(io.BytesIO(drill_img), width=Inches(1.0))
    doc.add_paragraph("2.1.1 收案規範：Pre-ESRD 個案收案門檻設定為 eGFR < 45，涵蓋 Early CKD 與透析族群。")
    doc.add_paragraph("2.1.2 高危險群辨識：透析病人定期於 5月及11月 執行 B/C肝 感染指標篩檢。")
    doc.add_paragraph("2.2.8 高危險群照護規範：血液透析室於 4月及10月 執行 B/C肝 指標定期追蹤。")
    doc.add_paragraph("2.2.11 檢查檢驗危急值通報：115年1-6月 危急值 1小時內回覆率 58.2% (385/661)，閾值 >=80%。")
    doc.add_paragraph("2.2.12 用藥安全管理：遵循院級藥事作業規範 SOP-PHM-008 進行腎毒性藥物預警。")
    doc.add_paragraph("3.3.2 跨年度臨床照護成效：本院各項指標均達標，100%達標且維持穩定（附系統統計圖截圖）。")
    doc.add_picture(io.BytesIO(orphan_img), width=Inches(1.0))
    doc.add_paragraph("3.3.4 臨床資訊化成效：115年1-9月 危急值 1小時內回覆率達 91.1% (410/450)，閾值 >=80%。")

    tbl = doc.add_table(rows=3, cols=5)
    headers = ["條號", "指標名稱", "衛教人數", "總人數", "達成率"]
    for i, h in enumerate(headers):
        tbl.rows[0].cells[i].text = h
    tbl.rows[1].cells[0].text = "3.3.2"
    tbl.rows[1].cells[1].text = "末期腎病治療模式衛教"
    tbl.rows[1].cells[2].text = "68"
    tbl.rows[1].cells[3].text = "49"
    tbl.rows[1].cells[4].text = "72.1%"
    tbl.rows[2].cells[0].text = "2.2.5"
    tbl.rows[2].cells[1].text = "SDM 共享決策完成率"
    tbl.rows[2].cells[2].text = "76"
    tbl.rows[2].cells[3].text = "80"
    tbl.rows[2].cells[4].text = "95.0%"

    buf = io.BytesIO()
    doc.save(buf)
    return _attach_demo_comment(buf.getvalue(), "內部註解：請於定稿前統一 2.2.11 與 3.3.4 危急值口徑並確認移植敘述")


def _build_demo_plan_docx() -> bytes:
    doc = DocxDocument()
    doc.add_heading("115年度 慢性腎臟病（CKD）照護品質計畫書", level=1)
    doc.add_paragraph("2.1.1 收案標準規劃：Pre-ESRD 收案條件訂為 eGFR < 60，強化跨期追蹤與轉銜。")
    doc.add_paragraph("2.2.11 危急值通報目標閾值 >=85%，由檢驗科與腎臟科共同複核 115年1-9月 達成率。")
    doc.add_paragraph("3.1.4 病人就醫經驗：預計每半年追蹤血液透析與門診病人滿意度結果。")
    buf = io.BytesIO()
    doc.save(buf)
    return buf.getvalue()


def _build_demo_hd_sop() -> bytes:
    doc = DocxDocument()
    doc.add_heading("SOP-HD-001 血液透析室緊急災害與火災停水應變程序", level=1)
    doc.add_paragraph("1.4.2 適用範圍：血液透析室發生火災濃煙時，第一順位優先協助病人安全疏散，並由現場指揮官依權責切斷電源。")
    doc.add_paragraph("1.4.1 血液透析室危害脆弱度分析（HVA）：評估停水、火災與設備故障前三大風險。")
    doc.add_paragraph("修訂紀錄：2021-02-10 制定緊急應變及電源切斷權責標準。")
    doc.add_paragraph("修訂紀錄：2025-03-18 已檢視，內容仍適用。")
    doc.add_paragraph("修訂紀錄：2026-04-02 已檢視，病患改病人、格式調整。")
    buf = io.BytesIO()
    doc.save(buf)
    return buf.getvalue()


def _build_demo_pd_sop() -> bytes:
    doc = DocxDocument()
    doc.add_heading("SOP-PD-002 腹膜透析室風險評估與居家異常處置規範", level=1)
    doc.add_paragraph("1.4.1 腹膜透析室年度危害脆弱度分析（HVA）與風險改善計畫。")
    doc.add_paragraph("2.2.5 腹膜透析治療模式衛教與安寧緩和照護轉介流程。")
    doc.add_paragraph("修訂紀錄：2026-06-15 新增居家異常聯絡及風險因應作業。")
    buf = io.BytesIO()
    doc.save(buf)
    return buf.getvalue()


def _build_demo_meeting_pdf() -> bytes:
    doc = pymupdf.open()
    p1 = doc.new_page()
    p1.insert_text(
        (50, 72),
        (
            "1.1.2 ＆ 2.2.2 跨專業腎臟病照護團隊季度會議暨個案討論紀錄（115Q3）\n"
            "出席人員：腎臟科醫師、CKD 個管師、營養師、藥師簽到共 12 人\n"
            "討論決議：追蹤前次決議達成率 92%，強化 Pre-ESRD 轉介。\n"
            f"個案摘要：病人姓名：林示範  身分證字號：{_demo_tw_id()}  病歷號：DEMO-102030  電話：0912-000-111"
        ),
        fontname="china-t",
    )
    p2 = doc.new_page()
    p2.insert_text(
        (50, 72),
        "會議結論與改善追蹤：持續監測 115年1-9月 品質指標並於下季複核。",
        fontname="china-t",
    )
    out = doc.tobytes()
    doc.close()
    return out


def _build_demo_kpi_xlsx() -> bytes:
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "115Q3品質指標"
    ws.append(["條款", "指標項目", "分子", "分母", "達成率", "閾值", "期間"])
    ws.append(["2.2.5", "SDM 完成率", 76, 80, "95.0%", ">=80%", "115年1-9月"])
    ws.append(["3.3.2", "URR >= 65% 達成率", 215, 226, "95.1%", ">=90%", "115年1-9月"])
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def _build_demo_deck_pptx() -> bytes:
    prs = Presentation()
    s1 = prs.slides.add_slide(prs.slide_layouts[1])
    s1.shapes.title.text = "1.1.1 跨專業 CKD 照護團隊與品質成果"
    s1.placeholders[1].text = "整合門診、血液透析與腹膜透析照護成效報告（115年1-9月）。"

    s2 = prs.slides.add_slide(prs.slide_layouts[5])
    s2.shapes.title.text = "2.2.11 ＆ 3.3.4 危急值通報成效趨勢簡報"
    chart_data = CategoryChartData()
    chart_data.categories = ["115Q2", "115Q3"]
    chart_data.add_series("危急值1小時回覆率(%)", (58.2, 84.5))
    chart_frame = s2.shapes.add_chart(
        XL_CHART_TYPE.LINE,
        PptxInches(0.8),
        PptxInches(1.5),
        PptxInches(7.0),
        PptxInches(4.0),
        chart_data,
    )
    chart_frame.chart.has_title = True
    chart_frame.chart.chart_title.text_frame.text = "危急值1小時回覆率趨勢(%)"

    buf = io.BytesIO()
    prs.save(buf)
    return buf.getvalue()


def _seed_ckd_demo(
    *,
    ingestion: IngestionService,
    graph: GraphEngine,
    auditor: AuditEngine,
    mve: MveTracker,
    compiler: SelfAssessmentCompiler,
    tracer: TracerSimulator | None,
) -> dict[str, Any]:
    drill_png = _make_demo_png(24, 118, 175)
    orphan_png = _make_demo_png(195, 70, 40)

    proj = ingestion.create_project(
        code=f"CKD-DEMO-{uuid.uuid4().hex[:6].upper()}",
        name="示範醫院 2026 CKD 疾病認證實戰工作區（模擬資料）",
        disease_code="CKD",
        data_cutoff_label="115年1-9月",
        institutional_profile={
            "provides_kidney_transplant": False,
            "care_settings": ["outpatient", "hd", "pd", "ward"],
        },
        page_limit_per_clause=2,
    )

    ingestion.add_project_member(
        project_id=proj.project_id, display_name="林腎臟（示範主責醫師）", email="ckd-md@demo.local", project_role="physician"
    )
    ingestion.add_project_member(
        project_id=proj.project_id, display_name="陳個管（示範個管師）", email="ckd-cm@demo.local", project_role="case_manager"
    )
    ingestion.add_project_member(
        project_id=proj.project_id, display_name="吳品管（示範品管專員）", email="ckd-qc@demo.local", project_role="qc"
    )

    ingestion.ingest_bytes(
        project_id=proj.project_id,
        filename="1150828_透析演練現場紀錄圖.png",
        content=drill_png,
        deliverable_role="evidence",
    )
    ingestion.ingest_bytes(
        project_id=proj.project_id,
        filename="示範CKD認證自評表_草稿.docx",
        content=_build_demo_sa_docx(drill_png, orphan_png),
        deliverable_role="self_assessment",
        set_as_active_master=True,
    )
    ingestion.ingest_bytes(
        project_id=proj.project_id,
        filename="115年度CKD照護品質計畫書.docx",
        content=_build_demo_plan_docx(),
        deliverable_role="plan",
        set_as_active_master=True,
    )
    sop_hd = ingestion.ingest_bytes(
        project_id=proj.project_id,
        filename="SOP-HD-001_血液透析災害應變.docx",
        content=_build_demo_hd_sop(),
        deliverable_role="evidence",
    )
    ingestion.ingest_bytes(
        project_id=proj.project_id,
        filename="SOP-PD-002_腹膜透析風險評估.docx",
        content=_build_demo_pd_sop(),
        deliverable_role="evidence",
    )
    ingestion.ingest_bytes(
        project_id=proj.project_id,
        filename="115Q3_跨團隊會議紀錄.pdf",
        content=_build_demo_meeting_pdf(),
        deliverable_role="evidence",
    )
    ingestion.ingest_bytes(
        project_id=proj.project_id,
        filename="115Q3_品質指標季報.xlsx",
        content=_build_demo_kpi_xlsx(),
        deliverable_role="evidence",
    )
    ingestion.ingest_bytes(
        project_id=proj.project_id,
        filename="CKD認證成果簡報_115Q3.pptx",
        content=_build_demo_deck_pptx(),
        deliverable_role="presentation",
        set_as_active_master=True,
    )

    graph_res = graph.build_project_graph(proj.project_id)

    loaded = ingestion.repo.get_project(proj.project_id)
    if loaded:
        for pl in loaded.placements:
            if pl.artifact_id == sop_hd.artifact_id and pl.requirement_code == "1.4.2":
                graph.review_edge(
                    project_id=proj.project_id,
                    subject_type="artifact_requirement",
                    subject_id=pl.edge_id,
                    verdict="accept",
                    comment="示範確認：SOP-HD-001 符合 1.4.2 應變規範",
                )

    audit_res = auditor.run_project_audit(proj.project_id)

    mve.add_external_finding(
        project_id=proj.project_id,
        source_type="presurvey",
        summary="預評意見 #1：1.4.2 停水火災演練需補齊最新演練檢討報告並標註優先疏散病人",
        explanation="需補齊 115/08/28 演練簽到與檢討報告並同步修訂自評表 1.4.2。",
        grade="major",
        affected_requirement_codes=["1.4.2"],
        mve_spec="演練簽到表＋現場照片＋檢討紀錄 PDF 1 份",
        owner_name="血液透析室組長",
        due_date="2026-12-20",
    )
    mve.add_external_finding(
        project_id=proj.project_id,
        source_type="presurvey",
        summary="預評意見 #2：2.2.12 跨單位藥劑給藥規範缺件，需向藥劑部索取 SOP-PHM-008",
        explanation="請藥劑部窗口提供有效版次 SOP-PHM-008。",
        grade="minor",
        affected_requirement_codes=["2.2.12"],
        mve_spec="SOP-PHM-008 核定版 PDF",
        owner_name="藥劑部窗口",
        due_date="2026-12-25",
    )

    if tracer:
        tracer.generate_tracer_questions(proj.project_id)

    compiler.compile_clause_draft(project_id=proj.project_id, clause_code="1.4.2")
    compiler.compile_clause_draft(project_id=proj.project_id, clause_code="2.2.11")

    return {
        "project_id": proj.project_id,
        "code": proj.code,
        "name": proj.name,
        "disease_code": "CKD",
        "graph_summary": graph_res,
        "audit_summary": audit_res,
    }


def _seed_hf_demo(
    *,
    ingestion: IngestionService,
    graph: GraphEngine,
    auditor: AuditEngine,
    mve: MveTracker,
    compiler: SelfAssessmentCompiler,
    tracer: TracerSimulator | None,
) -> dict[str, Any]:
    proj = ingestion.create_project(
        code=f"HF-DEMO-{uuid.uuid4().hex[:6].upper()}",
        name="示範醫院 2026 心衰竭（HF）認證實戰工作區（模擬資料）",
        disease_code="HF",
        data_cutoff_label="115年1-9月",
        institutional_profile={
            "provides_kidney_transplant": False,
            "care_settings": ["outpatient", "ward", "icu"],
        },
        page_limit_per_clause=2,
    )

    ingestion.add_project_member(
        project_id=proj.project_id, display_name="張心臟（示範主責醫師）", email="hf-md@demo.local", project_role="physician"
    )
    ingestion.add_project_member(
        project_id=proj.project_id, display_name="黃心衰（示範個管師）", email="hf-cm@demo.local", project_role="case_manager"
    )

    sa_doc = DocxDocument()
    sa_doc.add_heading("示範心衰竭認證自評表草稿", level=1)
    sa_doc.add_paragraph("1.1.1 跨專業心衰團隊：心臟內科、心衰個管師、藥師與心臟復健師組成團隊。")
    sa_doc.add_paragraph("2.1.1 心衰竭收案標準：HFrEF 定義採 LVEF <= 40%。")
    sa_doc.add_paragraph("2.2.3 GDMT 四大支柱藥物處方率：115年1-9月 GDMT 四大支柱達成率 88.0% (88/100)，閾值 >=80%。")
    sa_doc.add_paragraph("2.2.6 出院準備與 14日回診率：92.0% (92/100)。依院級 SOP-PHM-201 執行抗凝與高血鉀監測。")
    sa_buf = io.BytesIO()
    sa_doc.save(sa_buf)

    plan_doc = DocxDocument()
    plan_doc.add_heading("115年度心衰竭照護品質計畫書", level=1)
    plan_doc.add_paragraph("2.1.1 收案標準規劃：納入 LVEF <= 35% 高風險 HFrEF 個案優先加強衛教。")
    plan_doc.add_paragraph("3.1.2 品質監測：30日非計畫性再住院率設定目標閾值 <=12%。")
    plan_buf = io.BytesIO()
    plan_doc.save(plan_buf)

    prs = Presentation()
    s1 = prs.slides.add_slide(prs.slide_layouts[5])
    s1.shapes.title.text = "2.2.3 GDMT 四大支柱用藥達成率成果"
    cd = CategoryChartData()
    cd.categories = ["115Q2", "115Q3"]
    cd.add_series("GDMT 四大支柱處方率(%)", (78.5, 81.2))
    cf = s1.shapes.add_chart(
        XL_CHART_TYPE.COLUMN_CLUSTERED, PptxInches(0.8), PptxInches(1.5), PptxInches(7.0), PptxInches(4.0), cd
    )
    cf.chart.has_title = True
    cf.chart.chart_title.text_frame.text = "GDMT 四大支柱處方率(%)"
    ppt_buf = io.BytesIO()
    prs.save(ppt_buf)

    sop_doc = DocxDocument()
    sop_doc.add_heading("SOP-HF-001 心衰竭急性失代償與休克後送規範", level=1)
    sop_doc.add_paragraph("1.4.2 門診與心肺復健室發生急性休克或肺水腫之緊急處置與後送權責，最近修訂日期 2026-03-10 修訂。")
    sop_buf = io.BytesIO()
    sop_doc.save(sop_buf)

    ingestion.ingest_bytes(
        project_id=proj.project_id,
        filename="示範HF認證自評表_草稿.docx",
        content=sa_buf.getvalue(),
        deliverable_role="self_assessment",
        set_as_active_master=True,
    )
    ingestion.ingest_bytes(
        project_id=proj.project_id,
        filename="115年度HF照護品質計畫書.docx",
        content=plan_buf.getvalue(),
        deliverable_role="plan",
        set_as_active_master=True,
    )
    ingestion.ingest_bytes(
        project_id=proj.project_id,
        filename="HF認證成果簡報_115Q3.pptx",
        content=ppt_buf.getvalue(),
        deliverable_role="presentation",
        set_as_active_master=True,
    )
    sop_hf = ingestion.ingest_bytes(
        project_id=proj.project_id,
        filename="SOP-HF-001_心衰休克應變規範.docx",
        content=sop_buf.getvalue(),
        deliverable_role="evidence",
    )

    graph_res = graph.build_project_graph(proj.project_id)
    loaded = ingestion.repo.get_project(proj.project_id)
    if loaded:
        for pl in loaded.placements:
            if pl.artifact_id == sop_hf.artifact_id:
                graph.review_edge(
                    project_id=proj.project_id,
                    subject_type="artifact_requirement",
                    subject_id=pl.edge_id,
                    verdict="accept",
                    comment="示範確認：HF 急救應變 SOP",
                )

    audit_res = auditor.run_project_audit(proj.project_id)
    mve.add_external_finding(
        project_id=proj.project_id,
        source_type="presurvey",
        summary="預評意見：2.2.3 需統一簡報與自評表 GDMT 達成率統計分母口徑",
        explanation="簡報圖表顯示 81.2%，自評表載 88.0%，需對齊 115年1-9月 母數。",
        grade="major",
        affected_requirement_codes=["2.2.3"],
        mve_spec="藥事資訊室 GDMT 統計對帳表 PDF",
        owner_name="心衰專責藥師",
        due_date="2026-12-22",
    )
    if tracer:
        tracer.generate_tracer_questions(proj.project_id)
    compiler.compile_clause_draft(project_id=proj.project_id, clause_code="2.2.3")

    return {
        "project_id": proj.project_id,
        "code": proj.code,
        "name": proj.name,
        "disease_code": "HF",
        "graph_summary": graph_res,
        "audit_summary": audit_res,
    }


def seed_realistic_demo_project(
    *,
    ingestion: IngestionService,
    graph: GraphEngine,
    auditor: AuditEngine,
    mve: MveTracker,
    compiler: SelfAssessmentCompiler,
    tracer: TracerSimulator | None = None,
    disease: str = "ckd",
) -> dict[str, Any]:
    """一鍵建立高擬真 CKD 或 HF 實戰示範專案並執行建圖、三方校對、稽核、Tracer 與草稿編譯。"""
    if disease.strip().lower() == "hf":
        return _seed_hf_demo(
            ingestion=ingestion,
            graph=graph,
            auditor=auditor,
            mve=mve,
            compiler=compiler,
            tracer=tracer,
        )
    return _seed_ckd_demo(
        ingestion=ingestion,
        graph=graph,
        auditor=auditor,
        mve=mve,
        compiler=compiler,
        tracer=tracer,
    )
