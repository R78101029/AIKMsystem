"""Loop 4 紅隊對抗與全端 REST + PostgreSQL 端對端驗證測試。"""

from __future__ import annotations

import io
import os
import zipfile
from pathlib import Path

import pytest
from docx import Document as DocxDocument
from fastapi.testclient import TestClient
from pypdf import PdfReader

from src.adapters.pg_repository import PgProjectStore
from src.api.app import create_app
from src.core.config import Settings


def _make_docx_bytes(paragraphs: list[str]) -> bytes:
    doc = DocxDocument()
    for p in paragraphs:
        doc.add_paragraph(p)
    buf = io.BytesIO()
    doc.save(buf)
    return buf.getvalue()


def test_loop4_full_rest_redteam_and_clean_exports(tmp_path: Path) -> None:
    app = create_app(settings=Settings(database_url=None, storage_dir=tmp_path / "blobs"))
    client = TestClient(app)

    # 1. 首頁必須完全離線（零外部 CDN 引用）並涵蓋 6 大功能分頁
    home = client.get("/")
    assert home.status_code == 200
    assert "text/html" in home.headers["content-type"]
    for forbidden_cdn in ("https://cdn.", "unpkg.com", "jsdelivr.net", "cdnjs.cloudflare.com"):
        assert forbidden_cdn not in home.text
    for tab_marker in ("全景矩陣", "缺件索取清單", "深度稽核", "自評修訂"):
        assert tab_marker in home.text

    # 2. 一鍵建立高擬真 CKD 示範沙盒
    boot = client.post("/api/v1/demo/bootstrap")
    assert boot.status_code == 201
    proj_id = boot.json()["project_id"]

    # 3. 檢視專案總覽、ROI 就緒度、懸空引用、LEDGER 衝突與 MVE 行動
    proj_resp = client.get(f"/api/v1/projects/{proj_id}?tier=department_pro")
    assert proj_resp.status_code == 200
    proj = proj_resp.json()
    assert len(proj["artifacts"]) == 8
    assert proj["roi"]["readiness_score"] > 0
    assert proj["roi"]["roi_metrics"]["estimated_hours_saved"] > 0

    ph_resp = client.get(f"/api/v1/projects/{proj_id}/placeholders")
    assert ph_resp.status_code == 200
    ph_keys = {p["ref_key"]: p for p in ph_resp.json()["placeholders"]}
    assert "SOP-NUR-012" in ph_keys
    assert "SOP-PHM-008" in ph_keys
    assert "115/08/28" in ph_keys
    assert ph_keys["SOP-NUR-012"]["status"] == "missing"

    audit_resp = client.get(f"/api/v1/projects/{proj_id}/audit")
    assert audit_resp.status_code == 200
    audit_data = audit_resp.json()
    assert any(f["grade"] == "critical" for f in audit_data["findings"])
    assert len(audit_data["actions"]) == 2

    # 4. 覆蓋矩陣（39 條款）、1.4.2 焦點圖與跨單位 CSV 匯出
    matrix = client.get(f"/api/v1/projects/{proj_id}/graph/matrix")
    assert matrix.status_code == 200
    assert len(matrix.json()["rows"]) == 39

    ego = client.get(f"/api/v1/projects/{proj_id}/graph/ego/1.4.2")
    assert ego.status_code == 200
    assert len(ego.json()["nodes"]) >= 1

    csv_resp = client.get(f"/api/v1/projects/{proj_id}/placeholders/export.csv")
    assert csv_resp.status_code == 200
    csv_text = csv_resp.content.decode("utf-8-sig")
    assert "SOP-NUR-012" in csv_text

    # 5. 上傳缺少的 SOP-NUR-012，驗證懸空引用自動消解
    sop_nur_bytes = _make_docx_bytes(
        [
            "SOP-NUR-012 透析護理緊急疏散標準作業規範",
            "1.4.2 本規範包含 115/08/28 演練檢討與人員安全疏散順序。",
        ]
    )
    ingest_res = client.post(
        f"/api/v1/projects/{proj_id}/ingest",
        files=[
            (
                "files",
                (
                    "SOP-NUR-012_透析護理緊急疏散規範.docx",
                    sop_nur_bytes,
                    "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                ),
            )
        ],
        data={"deliverable_role": "sop_registry", "set_as_active_master": "false"},
    )
    assert ingest_res.status_code == 200
    assert ingest_res.json()["placeholders_auto_resolved"] >= 1
    ver_id = ingest_res.json()["ingested"][0]["artifact_version_id"]

    ph_after = client.get(f"/api/v1/projects/{proj_id}/placeholders").json()["placeholders"]
    sop_nur_ph = next(p for p in ph_after if p["ref_key"] == "SOP-NUR-012")
    assert sop_nur_ph["status"] == "resolved"

    # 6. 驗證 MVE 閉環後連動 1.4.2 草稿觸發 needs_resync_from_mve，重編譯後清除旗標
    mve_142 = next(a for a in audit_data["actions"] if "1.4.2" in a["title"] or "演練" in a["mve_spec"])
    verify_res = client.post(
        f"/api/v1/projects/{proj_id}/mve/actions/{mve_142['action_id']}/verify",
        json={"artifact_version_id": ver_id},
    )
    assert verify_res.status_code == 200
    assert verify_res.json()["status"] == "verified"

    drafts_after_mve = client.get(f"/api/v1/projects/{proj_id}/drafts").json()["drafts"]
    d142 = next(d for d in drafts_after_mve if d["requirement_code"] == "1.4.2")
    assert d142["needs_resync_from_mve"] is True

    recomp = client.post(f"/api/v1/projects/{proj_id}/drafts/1.4.2/compile")
    assert recomp.status_code == 200
    assert recomp.json()["needs_resync_from_mve"] is False

    # 7. 紅隊對抗 >2 頁物理排版閘門（over_limit 攔截），再重編譯恢復 pass
    huge_text = "\n".join(
        [f"第 {i:03d} 條演練檢核紀錄：依 SOP-HD-001 辦理病人優先疏散與斷電隔離。" for i in range(1, 130)]
    )
    over_res = client.put(
        f"/api/v1/projects/{proj_id}/drafts/1.4.2",
        json={"draft_text": huge_text, "human_status": "in_review"},
    )
    assert over_res.status_code == 200
    assert over_res.json()["layout_gate_status"] == "over_limit"
    assert over_res.json()["rendered_page_count"] > 2.0

    restore_res = client.post(f"/api/v1/projects/{proj_id}/drafts/1.4.2/compile")
    assert restore_res.status_code == 200
    assert restore_res.json()["layout_gate_status"] == "pass"
    assert restore_res.json()["rendered_page_count"] <= 2.0

    # 8. ADR-0015 紅隊驗證：未確認（pending）與已駁回（rejected）佐證嚴禁進入專卷 PDF
    unconfirmed_bytes = _make_docx_bytes(["1.4.2 未審核機密測試附件_UNCONFIRMED_TOKEN"])
    unconf_ing = client.post(
        f"/api/v1/projects/{proj_id}/ingest",
        files=[
            (
                "files",
                (
                    "未審核待審佐證_PENDING_1.4.2.docx",
                    unconfirmed_bytes,
                    "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                ),
            )
        ],
        data={"deliverable_role": "evidence", "set_as_active_master": "false"},
    ).json()["ingested"][0]

    # 觸發 build（AI 產生 pending placement），再驗證另一筆手動加為 accepted 後駁回
    client.post(f"/api/v1/projects/{proj_id}/graph/build")
    rejected_bytes = _make_docx_bytes(["1.4.2 已駁回過時附件_REJECTED_TOKEN"])
    rej_ing = client.post(
        f"/api/v1/projects/{proj_id}/ingest",
        files=[
            (
                "files",
                (
                    "已駁回佐證_REJECTED_1.4.2.docx",
                    rejected_bytes,
                    "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                ),
            )
        ],
        data={"deliverable_role": "evidence", "set_as_active_master": "false"},
    ).json()["ingested"][0]
    placed = client.post(
        f"/api/v1/projects/{proj_id}/graph/placements",
        json={"artifact_id": rej_ing["artifact_id"], "requirement_code": "1.4.2"},
    ).json()
    client.post(
        f"/api/v1/projects/{proj_id}/graph/review",
        json={
            "subject_type": "artifact_requirement",
            "subject_id": placed["edge_id"],
            "verdict": "reject",
            "comment": "紅隊測試駁回此過時附件",
        },
    )

    binder_resp = client.get(f"/api/v1/projects/{proj_id}/export/binder/1.4.2.pdf")
    assert binder_resp.status_code == 200
    reader = PdfReader(io.BytesIO(binder_resp.content))
    assert len(reader.outline) >= 1
    all_outline_text = str(reader.outline)
    all_pdf_text = "\n".join((page.extract_text() or "") for page in reader.pages)
    assert "SOP-HD-001" in all_outline_text or "SOP-HD-001" in all_pdf_text
    assert unconf_ing["filename"] not in all_outline_text
    assert rej_ing["filename"] not in all_outline_text

    # 9. 乾淨 .docx 匯出：剝除 word/comments.xml 與 commentReference，並含佐證對照索引表
    docx_resp = client.get(f"/api/v1/projects/{proj_id}/export/self-assessment.docx")
    assert docx_resp.status_code == 200
    with zipfile.ZipFile(io.BytesIO(docx_resp.content), "r") as zf:
        names = zf.namelist()
        assert "word/comments.xml" not in names
        doc_xml = zf.read("word/document.xml").decode("utf-8", errors="ignore")
        assert "commentReference" not in doc_xml
    exported_doc = DocxDocument(io.BytesIO(docx_resp.content))
    assert len(exported_doc.tables) >= 2

    # 10. 完整 ZIP 打包匯出檢驗
    zip_resp = client.get(f"/api/v1/projects/{proj_id}/export/package.zip")
    assert zip_resp.status_code == 200
    with zipfile.ZipFile(io.BytesIO(zip_resp.content), "r") as pkg_zip:
        pkg_names = pkg_zip.namelist()
        assert "自評表_完稿匯出.docx" in pkg_names
        assert "CKD_評鑑查證總卷.pdf" in pkg_names
        assert "佐證對照清冊.csv" in pkg_names
        assert "專卷PDF/1.4.2_佐證.pdf" in pkg_names
        for required_name in ("自評表_完稿匯出.docx", "CKD_評鑑查證總卷.pdf", "佐證對照清冊.csv", "專卷PDF/1.4.2_佐證.pdf"):
            assert len(pkg_zip.read(required_name)) > 100


def test_loop4_live_postgres_persistence_e2e(tmp_path: Path) -> None:
    db_url = os.getenv("AIKM_TEST_DATABASE_URL")
    if not db_url:
        pytest.skip("AIKM_TEST_DATABASE_URL 未設定，跳過即時 PostgreSQL 端對端持久化測試")

    store = PgProjectStore(db_url)
    proj_id: str | None = None
    try:
        app = create_app(settings=Settings(database_url=db_url, storage_dir=tmp_path / "pg_blobs"))
        client = TestClient(app)

        boot = client.post("/api/v1/demo/bootstrap")
        assert boot.status_code == 201
        proj_id = boot.json()["project_id"]

        # 使用全新 PgProjectStore 實例重新從 PostgreSQL 讀取，驗證無遺漏持久化
        fresh_store = PgProjectStore(db_url)
        loaded = fresh_store.fetch_project_detail(proj_id)
        assert loaded is not None
        assert len(loaded["artifacts"]) == 8
        assert len(loaded["doc_profiles"]) >= 6
        assert len(loaded["placements"]) >= 5
        assert len(loaded["placeholders"]) >= 3
        assert len(loaded["metrics"]) >= 4
        assert len(loaded["findings"]) >= 3
        assert len(loaded["actions"]) == 2
        assert len(loaded["drafts"]) >= 2
        assert any(dp.get("ai_run_id") for dp in loaded["doc_profiles"])
        assert any(d.get("ai_run_id") for d in loaded["drafts"])

        docx_resp = client.get(f"/api/v1/projects/{proj_id}/export/self-assessment.docx")
        assert docx_resp.status_code == 200
        assert len(docx_resp.content) > 5000
    finally:
        if proj_id:
            store.delete_project_for_test(proj_id)
