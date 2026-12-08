"""Loop 2 測試：跨條文指標帳本稽核、零幻覺自評編譯、≤2頁閘門與乾淨 .docx / 專卷 PDF 匯出。"""

from __future__ import annotations

import io
import zipfile
from pathlib import Path

from docx import Document as DocxDocument
from pypdf import PdfReader

from src.adapters.storage import LocalContentAddressedStorage
from src.ai.gateway import AiTaskGateway
from src.core.audit_engine import AuditEngine
from src.core.domain_pack import load_domain_pack
from src.core.graph_engine import GraphEngine
from src.core.ingestion import InMemoryProjectRepository, IngestionService
from src.core.sa_compiler import SelfAssessmentCompiler
from tests.fixtures.ckd_synthetic_factory import _attach_docx_comment, build_case_discussion_pdf_with_pii, build_sop_docx

YAML_PATH = (
    Path(__file__).resolve().parent.parent
    / "domain_packs"
    / "healthcare"
    / "ckd-cert"
    / "framework.example.yaml"
)


def _build_conflict_self_assessment_docx() -> bytes:
    """產出含跨條文矛盾、分子>分母、截止點漂移、移植邊界矛盾與殘留註解之模擬自評表。"""
    doc = DocxDocument()
    doc.add_heading("示範醫院 CKD 自評表（含實戰常見矛盾測試）", level=1)
    doc.add_paragraph("1.2.5 醫師進階職權包含腎臟移植手術執行授權。")
    doc.add_paragraph("1.4.2 緊急災害應變機制：依據 SOP-HD-001 辦理透析室演練。")
    doc.add_paragraph("2.2.11 危急值通報：115年1-6月 1小時內回覆率 58.2% (385/661)，閾值 >=80%。")
    doc.add_paragraph("3.3.2 品質成效：本團隊各項照護品質指標皆符合標準，100%達標。")
    doc.add_paragraph("3.3.4 資訊化成效：115年1-9月 危急值 1小時內回覆率達 91.1% (410/450)，閾值 >=80%。")

    tbl = doc.add_table(rows=2, cols=5)
    tbl.rows[0].cells[0].text = "條號"
    tbl.rows[0].cells[1].text = "指標名稱"
    tbl.rows[0].cells[2].text = "衛教人數"
    tbl.rows[0].cells[3].text = "總人數"
    tbl.rows[0].cells[4].text = "達成率"
    tbl.rows[1].cells[0].text = "3.3.2"
    tbl.rows[1].cells[1].text = "末期治療模式衛教"
    tbl.rows[1].cells[2].text = "68"
    tbl.rows[1].cells[3].text = "49"
    tbl.rows[1].cells[4].text = "72.1%"

    buf = io.BytesIO()
    doc.save(buf)
    return _attach_docx_comment(buf.getvalue(), "內部備忘：送件前這段數字要對齊")


def test_loop2_audit_compiler_layout_gate_and_clean_exports(tmp_path: Path) -> None:
    pack = load_domain_pack(YAML_PATH)
    repo = InMemoryProjectRepository()
    storage = LocalContentAddressedStorage(tmp_path / "blobs")
    ingestion = IngestionService(repo=repo, storage=storage, domain_pack=pack)
    ai_gw = AiTaskGateway()
    graph = GraphEngine(repo=repo, domain_pack=pack, ai_gateway=ai_gw)
    auditor = AuditEngine(repo=repo, domain_pack=pack, ai_gateway=ai_gw)
    compiler = SelfAssessmentCompiler(repo=repo, storage=storage, domain_pack=pack, ai_gateway=ai_gw)

    proj = ingestion.create_project(
        code="CKD-L2",
        name="Loop 2 稽核與匯出測試",
        data_cutoff_label="115年1-9月",
        institutional_profile={"provides_kidney_transplant": False, "care_settings": ["outpatient", "hd", "pd", "ward"]},
        page_limit_per_clause=2,
    )

    ingestion.ingest_bytes(
        project_id=proj.project_id,
        filename="sa_conflict.docx",
        content=_build_conflict_self_assessment_docx(),
        deliverable_role="self_assessment",
        set_as_active_master=True,
    )
    ingestion.ingest_bytes(
        project_id=proj.project_id,
        filename="SOP-HD-001.docx",
        content=build_sop_docx(),
        deliverable_role="evidence",
    )
    pdf_bytes, _ = build_case_discussion_pdf_with_pii()
    ingestion.ingest_bytes(
        project_id=proj.project_id,
        filename="1.4.2_演練病例討論.pdf",
        content=pdf_bytes,
        deliverable_role="evidence",
    )

    graph.build_project_graph(proj.project_id)
    audit_summary = auditor.run_project_audit(proj.project_id)
    assert audit_summary["total_findings"] >= 5

    loaded = repo.get_project(proj.project_id)
    assert loaded is not None
    summaries = "\n".join(f.find_summary for f in loaded.findings)
    assert "critical_value_response_rate" in summaries  # 跨條文 58.2% vs 91.1%
    assert "分子分母算術或比例邏輯錯誤" in summaries  # 衛教 68 > 總人數 49
    assert "資料截止點" in summaries  # 115年1-6月 vs 115年1-9月
    assert "腎臟移植" in summaries  # 機構邊界衝突
    assert "多照護場域佐證不對稱" in summaries  # 1.4.2 僅涵蓋 hd/outpatient 缺 pd/ward
    assert "審閱註解未清理" in summaries

    # 測試人審過濾閘門：先不確認 pdf 連線，僅確認 SOP-HD-001 -> 1.4.2
    sop_edge = next(
        p for p in loaded.placements if p.requirement_code == "1.4.2"
        and any(a.artifact_id == p.artifact_id and "SOP-HD-001" in a.filename for a in loaded.artifacts)
    )
    graph.review_edge(
        project_id=proj.project_id,
        subject_type="artifact_requirement",
        subject_id=sop_edge.edge_id,
        verdict="accept",
    )

    # 編譯 1.4.2 自評草稿（增量模式）
    draft_142 = compiler.compile_clause_draft(project_id=proj.project_id, clause_code="1.4.2")
    assert draft_142.mode == "incremental_revise"
    assert "[SOP-HD-001" in draft_142.draft_text
    assert draft_142.layout_gate_status == "pass"
    assert draft_142.rendered_page_count is not None and draft_142.rendered_page_count <= 2.0

    # 匯出單條專卷 PDF：應包含 1.4.2 書籤與已確認之 SOP-HD-001，但不應包含未確認的 演練病例討論.pdf
    binder_pdf = compiler.export_clause_binder_pdf(proj.project_id, "1.4.2")
    reader = PdfReader(io.BytesIO(binder_pdf))
    assert len(reader.pages) >= 2
    assert len(reader.outline) >= 2  # 書籤存在
    outline_titles = " ".join(getattr(item, "title", str(item)) for item in reader.outline)
    assert "SOP-HD-001" in outline_titles
    assert "演練病例討論" not in outline_titles

    # 匯出乾淨 .docx：確認殘留註解 100% 被剝除且附錄索引存在
    clean_docx = compiler.export_clean_docx(proj.project_id)
    with zipfile.ZipFile(io.BytesIO(clean_docx), "r") as zf:
        names = set(zf.namelist())
        assert "word/comments.xml" not in names
        doc_xml = zf.read("word/document.xml").decode("utf-8")
        assert "commentReference" not in doc_xml
        assert "附錄：條款" in doc_xml

    # 測試超頁排版閘門：注入超過 2 頁之長文
    overlong_text = "\n".join([f"第 {i} 行：詳細說明腎臟病照護作業流程與檢討紀錄。" for i in range(1, 95)])
    over_rec = compiler.update_draft_manual(
        project_id=proj.project_id,
        clause_code="1.4.2",
        draft_text=overlong_text,
    )
    assert over_rec.layout_gate_status == "over_limit"
    assert over_rec.rendered_page_count is not None and over_rec.rendered_page_count > 2.0

    # 測試一鍵 ZIP 包裝
    zip_bytes = compiler.export_project_zip(proj.project_id)
    with zipfile.ZipFile(io.BytesIO(zip_bytes), "r") as zf:
        znames = set(zf.namelist())
        assert "自評表_完稿匯出.docx" in znames
        assert "CKD_評鑑查證總卷.pdf" in znames
        assert "佐證對照清冊.csv" in znames
        assert "專卷PDF/1.4.2_佐證.pdf" in znames
