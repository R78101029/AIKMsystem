"""End-to-end API tests for Sprint 1 using FastAPI TestClient and InMemoryRepository."""

from datetime import datetime, timedelta, timezone
from pathlib import Path
from uuid import UUID

from fastapi.testclient import TestClient

from src.adapters.local_storage import LocalStorageAdapter
from src.adapters.ocr_adapter import NullOcrAdapter
from src.api.app import create_app
from src.core.auth import hash_upload_token
from src.core.repository import InMemoryRepository
from src.core.service import CertWorkspaceService
from tools.generate_ckd_demo_fixtures import (
    build_case_note_md,
    build_meeting_with_scan_pdf,
    build_sop_2024_docx,
    build_sop_2026_docx,
)


def _make_client(tmp_path: Path) -> tuple[TestClient, InMemoryRepository, CertWorkspaceService]:
    repo = InMemoryRepository()
    storage = LocalStorageAdapter(tmp_path / "uploads")
    svc = CertWorkspaceService(repo=repo, storage=storage, ocr_adapter=NullOcrAdapter())
    app = create_app(service=svc)
    return TestClient(app), repo, svc


def test_full_sprint1_api_workflow(tmp_path: Path, ckd_domain_pack_yaml: str, ckd_team_whitelist: list[str]) -> None:
    client, repo, _ = _make_client(tmp_path)

    assert client.get("/health").json()["status"] == "ok"

    # 1. Import CKD domain pack & enforce copyright guard
    imp = client.post("/api/v1/domain-packs/import", json={"yaml_text": ckd_domain_pack_yaml})
    assert imp.status_code == 200
    fv_id = imp.json()["framework_version_id"]
    assert imp.json()["standard_count"] == 12

    bad_pack = client.post(
        "/api/v1/domain-packs/import",
        json={"yaml_text": ckd_domain_pack_yaml + "\n        body_text: illegal"},
    )
    assert bad_pack.status_code == 400

    # 2. Invalid date range rejected; valid project creation yields turnkey checklist & .docx template
    bad_proj = client.post(
        "/api/v1/projects",
        json={
            "name": "Bad Date Project",
            "disease_code": "CKD",
            "eval_period_start": "2026-12-31",
            "eval_period_end": "2024-01-01",
            "framework_version_id": fv_id,
        },
    )
    assert bad_proj.status_code == 400

    proj_resp = client.post(
        "/api/v1/projects",
        json={
            "name": "CKD 認證示範專案",
            "disease_code": "CKD",
            "eval_period_start": "2024-01-01",
            "eval_period_end": "2026-12-31",
            "framework_version_id": fv_id,
            "team_whitelist": ckd_team_whitelist,
        },
    )
    assert proj_resp.status_code == 201
    proj_id = proj_resp.json()["project"]["id"]
    assert len(proj_resp.json()["checklist"]) == 24
    assert proj_resp.json()["project"]["default_template_storage_key"].endswith(".docx")

    # 3. Project member registration + login
    mem = client.post(
        f"/api/v1/projects/{proj_id}/members",
        json={
            "display_name": "林怡君",
            "email": "cm@example.org",
            "member_role": "case_manager",
            "password": "secret-pass-123",
        },
    )
    assert mem.status_code == 201

    login_ok = client.post(
        "/api/v1/auth/login",
        json={"project_id": proj_id, "email": "cm@example.org", "password": "secret-pass-123"},
    )
    assert login_ok.status_code == 200
    assert login_ok.json()["member"]["member_role"] == "case_manager"

    login_bad = client.post(
        "/api/v1/auth/login",
        json={"project_id": proj_id, "email": "cm@example.org", "password": "wrong"},
    )
    assert login_bad.status_code == 401

    # 4. Batch upload: 2024 SOP + 2-page PDF (with PII + scan page) + duplicate SHA-256
    pdf_bytes = build_meeting_with_scan_pdf()
    sop24_bytes = build_sop_2024_docx()
    up_batch = client.post(
        f"/api/v1/projects/{proj_id}/documents/upload",
        files=[
            ("files", ("ckd_sop_2024_v1.docx", sop24_bytes, "application/vnd.openxmlformats-officedocument.wordprocessingml.document")),
            ("files", ("meeting_2026q1.pdf", pdf_bytes, "application/pdf")),
            ("files", ("meeting_2026q1_dup.pdf", pdf_bytes, "application/pdf")),
        ],
    )
    assert up_batch.status_code == 201
    results = up_batch.json()["results"]
    assert len(results) == 3

    sop24_res, pdf_res, dup_res = results
    assert sop24_res["profile"]["primary_evidence_code"] == "EV-001"
    assert pdf_res["profile"]["primary_evidence_code"] == "EV-002"
    assert pdf_res["profile"]["has_image_only_pages"] is True
    assert pdf_res["profile"]["image_page_numbers"] == [2]
    assert pdf_res["profile"]["ocr_status"] == "needs_manual_summary"
    assert pdf_res["profile"]["pii_masked_count"] >= 4
    assert dup_res["deduplicated"] is True
    assert dup_res["profile"]["primary_evidence_code"] == "EV-002"

    # Check chunks on PDF: PII masked, team preserved, Page 2 flagged
    pdf_prof_id = pdf_res["profile"]["id"]
    chunks_resp = client.get(f"/api/v1/projects/{proj_id}/documents/{pdf_prof_id}/chunks")
    assert chunks_resp.status_code == 200
    chunks_data = chunks_resp.json()
    assert "趙大華" not in chunks_data[0]["text"]
    assert "陳志明醫師" in chunks_data[0]["text"]
    assert chunks_data[1]["locator"]["kind"] == "image_only_page"

    # 5. Add manual summary for pure-image scan page
    manual_resp = client.patch(
        f"/api/v1/projects/{proj_id}/documents/{pdf_prof_id}/manual-summary",
        json={"summary_text": "第 2 頁為 2026 Q1 跨團隊會議紙本簽到表，計 8 人親筆簽名。"},
    )
    assert manual_resp.status_code == 200
    assert manual_resp.json()["ocr_status"] == "manual_summarized"

    # 6. Upload 2026 SOP -> triggers similar version detection against EV-001 -> mark EV-001 historical
    up_2026 = client.post(
        f"/api/v1/projects/{proj_id}/documents/upload",
        files=[("files", ("ckd_sop_2026_v2.docx", build_sop_2026_docx(), "application/octet-stream"))],
    )
    assert up_2026.status_code == 201
    up_2026_json = up_2026.json()["results"][0]
    assert up_2026_json["profile"]["primary_evidence_code"] == "EV-003"
    assert len(up_2026_json["similar_version_candidates"]) == 1
    assert up_2026_json["similar_version_candidates"][0]["suggested_action"] == "mark_existing_historical"

    old_prof_id = sop24_res["profile"]["id"]
    new_art_id = up_2026_json["profile"]["artifact_id"]
    lc_resp = client.patch(
        f"/api/v1/projects/{proj_id}/documents/{old_prof_id}/lifecycle",
        json={"version_lifecycle": "historical", "supersedes_artifact_id": new_art_id},
    )
    assert lc_resp.status_code == 200
    assert lc_resp.json()["version_lifecycle"] == "historical"

    # 7. ING-05 contributor upload link: valid drop & expired link rejection
    link_resp = client.post(
        f"/api/v1/projects/{proj_id}/upload-links",
        json={"label": "營養師供檔區", "contributor_role": "營養師", "expires_in_days": 14},
    )
    assert link_resp.status_code == 201
    raw_token = link_resp.json()["raw_token"]

    contrib_up = client.post(
        f"/api/v1/upload-links/{raw_token}/upload",
        files={"file": ("nutrition_case.md", build_case_note_md(), "text/markdown")},
    )
    assert contrib_up.status_code == 201
    assert contrib_up.json()["profile"]["contributor_role"] == "營養師"
    assert contrib_up.json()["profile"]["primary_evidence_code"] == "EV-004"

    # Expired link returns 401
    expired_link = repo.create_upload_link(
        project_id=UUID(proj_id),
        token_hash=hash_upload_token("expired-token"),
        label="已過期連結",
        contributor_role="藥師",
        created_by=None,
        expires_at=datetime.now(timezone.utc) - timedelta(days=1),
    )
    assert expired_link.is_active is True
    exp_resp = client.post(
        "/api/v1/upload-links/expired-token/upload",
        files={"file": ("med.md", build_case_note_md(), "text/markdown")},
    )
    assert exp_resp.status_code == 401
