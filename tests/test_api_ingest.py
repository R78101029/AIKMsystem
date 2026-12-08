"""驗證 FastAPI 建案、查詢 39 條領域套件與多格式上傳端點。"""

from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from src.api.app import create_app
from src.core.config import Settings
from tests.fixtures.ckd_synthetic_factory import (
    build_case_discussion_pdf_with_pii,
    build_filled_self_assessment_docx,
    build_indicator_xlsx,
    build_sop_docx,
)


def test_api_end_to_end_sprint1_ingest(tmp_path: Path) -> None:
    settings = Settings(database_url=None, storage_dir=tmp_path / "blobs")
    client = TestClient(create_app(settings=settings))

    # 1. Health & Web UI & 39 standards
    assert client.get("/health").json()["standards_count"] == 39
    home_resp = client.get("/")
    assert home_resp.status_code == 200
    assert "3.3.5" in home_resp.text

    pack_resp = client.get("/api/v1/domain-packs/ckd-cert")
    assert pack_resp.status_code == 200
    assert pack_resp.json()["standards_count"] == 39

    # 2. Create project
    proj_resp = client.post(
        "/api/v1/projects",
        json={
            "code": "CKD-API-DEMO",
            "name": "示範腎臟病認證專案",
            "data_cutoff_label": "115年1-9月",
            "institutional_profile": {"provides_kidney_transplant": False},
        },
    )
    assert proj_resp.status_code == 201
    project_id = proj_resp.json()["project_id"]

    # 3. Upload SA docx (with comment), SOP docx, XLSX, and PII-containing PDF
    sa_bytes = build_filled_self_assessment_docx(with_comment=True)
    sa_resp = client.post(
        f"/api/v1/projects/{project_id}/ingest",
        data={"deliverable_role": "self_assessment", "set_as_active_master": "true"},
        files=[("files", ("sa_v1.docx", sa_bytes, "application/vnd.openxmlformats-officedocument.wordprocessingml.document"))],
    )
    assert sa_resp.status_code == 200
    sa_item = sa_resp.json()["ingested"][0]
    assert sa_item["is_active_master"] is True
    assert len(sa_item["docx_comments"]) == 1

    pdf_bytes, tw_id = build_case_discussion_pdf_with_pii()
    multi_resp = client.post(
        f"/api/v1/projects/{project_id}/ingest",
        data={"deliverable_role": "evidence", "set_as_active_master": "false"},
        files=[
            ("files", ("sop_hd.docx", build_sop_docx(), "application/vnd.openxmlformats-officedocument.wordprocessingml.document")),
            ("files", ("kpi_q3.xlsx", build_indicator_xlsx(), "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")),
            ("files", ("case_pdf.pdf", pdf_bytes, "application/pdf")),
        ],
    )
    assert multi_resp.status_code == 200
    ingested = multi_resp.json()["ingested"]
    assert len(ingested) == 3
    pdf_item = ingested[2]
    assert pdf_item["total_pii_masked"] == 4
    assert tw_id not in pdf_item["chunks_preview"][0]["text_preview"]
    assert pdf_item["chunks_preview"][0]["locator"]["page"] == 1

    # 4. Project summary check
    detail_resp = client.get(f"/api/v1/projects/{project_id}")
    assert detail_resp.status_code == 200
    assert len(detail_resp.json()["artifacts"]) == 4


def test_unmatched_version_numbers_are_excluded_from_detected_clauses(tmp_path: Path) -> None:
    settings = Settings(database_url=None, storage_dir=tmp_path / "blobs")
    client = TestClient(create_app(settings=settings))
    proj_id = client.post("/api/v1/projects", json={"code": "CKD-FLT", "name": "條號過濾"}).json()["project_id"]

    md = "# 系統版本 2.1.0 與 ISO 7.5.3\n\n正式條款 1.4.2 緊急災害應變。\n".encode("utf-8")
    resp = client.post(
        f"/api/v1/projects/{proj_id}/ingest",
        files=[("files", ("notes.md", md, "text/markdown"))],
    )
    assert resp.status_code == 200
    item = resp.json()["ingested"][0]
    assert item["detected_clauses"] == ["1.4.2"]


def test_layering_rule_api_and_web_do_not_import_adapters() -> None:
    root = Path(__file__).resolve().parent.parent / "src"
    for layer in ("api", "web"):
        for py_file in (root / layer).rglob("*.py"):
            content = py_file.read_text(encoding="utf-8")
            assert "src.adapters" not in content, f"分層違規：{py_file} 直接引用 src.adapters"
            assert "src.ai" not in content, f"分層違規：{py_file} 直接引用 src.ai"
