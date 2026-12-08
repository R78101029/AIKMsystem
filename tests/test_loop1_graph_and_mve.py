"""Loop 1 測試：AI 雙模閘道、雙向建圖、幽靈節點自動消解與 MVE 閉環（含實機 PostgreSQL）。"""

from __future__ import annotations

import io
import os
import uuid
from pathlib import Path

from docx import Document as DocxDocument

from src.adapters.pg_repository import PgProjectStore
from src.adapters.storage import LocalContentAddressedStorage
from src.ai.gateway import AiTaskGateway
from src.core.domain_pack import load_domain_pack
from src.core.graph_engine import GraphEngine
from src.core.ingestion import InMemoryProjectRepository, IngestionService, PostgresProjectRepository
from src.core.models import SelfAssessmentDraftRecord
from src.core.mve_tracker import MveTracker
from tests.fixtures.ckd_synthetic_factory import build_filled_self_assessment_docx, build_sop_docx

YAML_PATH = (
    Path(__file__).resolve().parent.parent
    / "domain_packs"
    / "healthcare"
    / "ckd-cert"
    / "framework.example.yaml"
)


def _build_sop_with_cosmetic_review_table() -> bytes:
    """模擬 6 年無實質修訂、近期僅寫「已檢視，內容仍適用」之 SOP。"""
    doc = DocxDocument()
    doc.add_heading("SOP-HD-001 透析室緊急應變標準作業程序", level=1)
    doc.add_paragraph("1.4.2 火災發生時依 RACE 原則處理，需優先協助病人安全疏散。")
    doc.add_paragraph("修訂紀錄：2020-03-15 制定第一版流程。")
    doc.add_paragraph("修訂紀錄：2025-04-01 已檢視，內容仍適用。")
    doc.add_paragraph("修訂紀錄：2026-03-20 已檢視，病患改病人、格式調整。")
    buf = io.BytesIO()
    doc.save(buf)
    return buf.getvalue()


def test_loop1_bidirectional_graph_auto_resolve_and_mve_resync(tmp_path: Path) -> None:
    pack = load_domain_pack(YAML_PATH)
    repo = InMemoryProjectRepository()
    storage = LocalContentAddressedStorage(tmp_path / "blobs")
    ingestion = IngestionService(repo=repo, storage=storage, domain_pack=pack)
    ai_gw = AiTaskGateway()
    graph = GraphEngine(repo=repo, domain_pack=pack, ai_gateway=ai_gw)
    mve = MveTracker(repo=repo, domain_pack=pack)

    proj = ingestion.create_project(code="CKD-L1", name="Loop 1 雙向建圖測試")
    sa_bytes = build_filled_self_assessment_docx()
    sop_bytes = _build_sop_with_cosmetic_review_table()

    ingestion.ingest_bytes(
        project_id=proj.project_id,
        filename="sa_draft.docx",
        content=sa_bytes,
        deliverable_role="self_assessment",
        set_as_active_master=True,
    )
    drill_rec = ingestion.ingest_bytes(
        project_id=proj.project_id,
        filename="115年火災停水演練紀錄.md",
        content="# 1.4.2 透析室火災與停水演練紀錄\n\n出席：醫師、護理師、工務。執行病人優先疏散演練。\n".encode("utf-8"),
        deliverable_role="evidence",
    )
    ingestion.ingest_bytes(
        project_id=proj.project_id,
        filename="SOP-HD-001.docx",
        content=sop_bytes,
        deliverable_role="evidence",
    )

    summary = graph.build_project_graph(proj.project_id)
    assert summary["profiles_count"] == 3
    assert summary["placements_count"] >= 2
    assert summary["links_count"] >= 1  # SOP(P) -> 演練紀錄(D)

    updated = repo.get_project(proj.project_id)
    assert updated is not None

    # 1. 驗證 SOP 假修訂偵測：應忽略 2025/2026「已檢視」，取 2020-03-15
    sop_prof = next(dp for dp in updated.doc_profiles if dp.pdca_role == "P")
    assert sop_prof.last_substantive_revision_date == "2020-03-15"
    assert "hd" in sop_prof.care_settings

    # 2. 驗證懸空引用抽取：SOP-NUR-012 缺件應被推論為護理部且為 missing
    nur_ph = next(ph for ph in updated.placeholders if ph.ref_key == "SOP-NUR-012")
    assert nur_ph.status == "missing"
    assert nur_ph.inferred_owner_unit == "護理部（院級）"
    assert "1.4.2" in nur_ph.referenced_requirement_codes

    # 3. 補上傳 SOP-NUR-012 後，幽靈節點自動消解為 resolved
    ingestion.ingest_bytes(
        project_id=proj.project_id,
        filename="SOP-NUR-012_院級安全應變.docx",
        content=build_sop_docx(),
        deliverable_role="evidence",
    )
    resolved_cnt = graph.auto_resolve_placeholders(proj.project_id)
    assert resolved_cnt == 1
    nur_after = next(ph for ph in updated.placeholders if ph.ref_key == "SOP-NUR-012")
    assert nur_after.status == "resolved"
    assert nur_after.resolved_artifact_id is not None

    # 4. 驗證人審連線與覆蓋矩陣
    edge_142 = next(pl for pl in updated.placements if pl.requirement_code == "1.4.2")
    graph.review_edge(
        project_id=proj.project_id,
        subject_type="artifact_requirement",
        subject_id=edge_142.edge_id,
        verdict="accept",
    )
    matrix = graph.get_coverage_matrix(proj.project_id)
    row_142 = next(r for r in matrix["rows"] if r["code"] == "1.4.2")
    assert row_142["pdca"]["P"]["light"] == "green" or row_142["pdca"]["D"]["light"] == "green"

    # 5. 驗證預評 MVE 驗證連動自評草稿 needs_resync_from_mve
    repo.upsert_draft(
        proj.project_id,
        SelfAssessmentDraftRecord(
            draft_id="draft-142",
            requirement_code="1.4.2",
            mode="incremental_revise",
            baseline_text="舊自評內容",
            draft_text="舊自評內容",
        ),
    )
    _, action = mve.add_external_finding(
        project_id=proj.project_id,
        source_type="presurvey",
        summary="1.4.2 須補充停水火災演練原始紀錄",
        explanation="補齊簽到與檢討",
        grade="major",
        affected_requirement_codes=["1.4.2"],
        mve_spec="演練檢討紀錄 1 份",
    )
    verified_action = mve.verify_mve_action(
        project_id=proj.project_id,
        action_id=action.action_id,
        artifact_version_id=drill_rec.artifact_version_id,
    )
    assert verified_action.status == "verified"
    draft_142 = next(d for d in updated.drafts if d.requirement_code == "1.4.2")
    assert draft_142.needs_resync_from_mve is True


def test_loop1_postgres_graph_and_mve_persistence(tmp_path: Path) -> None:
    db_url = os.environ.get("AIKM_TEST_DATABASE_URL") or os.environ.get("AIKM_DATABASE_URL")
    if not db_url:
        return

    pack = load_domain_pack(YAML_PATH)
    store = PgProjectStore(db_url)
    repo = PostgresProjectRepository(store=store, domain_pack=pack)
    storage = LocalContentAddressedStorage(tmp_path / "blobs")
    ingestion = IngestionService(repo=repo, storage=storage, domain_pack=pack)
    graph = GraphEngine(repo=repo, domain_pack=pack, ai_gateway=AiTaskGateway())
    mve = MveTracker(repo=repo, domain_pack=pack)

    proj = ingestion.create_project(code=f"CKD-L1PG-{uuid.uuid4().hex[:8]}", name="Postgres Loop1 測試")
    ingestion.ingest_bytes(
        project_id=proj.project_id,
        filename="sa_pg.docx",
        content=build_filled_self_assessment_docx(),
        deliverable_role="self_assessment",
        set_as_active_master=True,
    )
    sop_art = ingestion.ingest_bytes(
        project_id=proj.project_id,
        filename="SOP-HD-001.docx",
        content=_build_sop_with_cosmetic_review_table(),
        deliverable_role="evidence",
    )
    graph.build_project_graph(proj.project_id)

    repo.upsert_draft(
        proj.project_id,
        SelfAssessmentDraftRecord(
            draft_id=str(sop_art.artifact_id),
            requirement_code="1.4.2",
            mode="from_blank",
            baseline_text="",
            draft_text="初稿",
        ),
    )
    _, action = mve.add_external_finding(
        project_id=proj.project_id,
        source_type="presurvey",
        summary="1.4.2 預評補強",
        explanation="補齊演練",
        grade="major",
        affected_requirement_codes=["1.4.2"],
        mve_spec="演練檢討",
    )
    mve.verify_mve_action(
        project_id=proj.project_id,
        action_id=action.action_id,
        artifact_version_id=sop_art.artifact_version_id,
    )

    loaded = repo.get_project(proj.project_id)
    assert loaded is not None
    assert len(loaded.doc_profiles) == 2
    assert any(ph.ref_key == "SOP-NUR-012" for ph in loaded.placeholders)
    assert any(d.requirement_code == "1.4.2" and d.needs_resync_from_mve for d in loaded.drafts)

    store.delete_project_for_test(proj.project_id)
