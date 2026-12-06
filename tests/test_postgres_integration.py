"""Live PostgreSQL 16 + pgvector integration test for Sprint 1 (skipped if DATABASE_URL unset)."""

from __future__ import annotations

import os
from pathlib import Path
from uuid import uuid4

import pytest

from src.adapters.db import get_connection
from src.adapters.local_storage import LocalStorageAdapter
from src.adapters.ocr_adapter import NullOcrAdapter
from src.core.repository import PostgresRepository
from src.core.service import CertWorkspaceService
from tools.generate_ckd_demo_fixtures import (
    build_case_note_md,
    build_meeting_with_scan_pdf,
    build_sop_2024_docx,
    build_sop_2026_docx,
)

pytestmark = pytest.mark.skipif(
    not os.getenv("DATABASE_URL"),
    reason="DATABASE_URL not set; skipping live PostgreSQL 16 integration tests",
)


def test_postgres_sprint1_end_to_end(
    tmp_path: Path,
    ckd_domain_pack_yaml: str,
    ckd_team_whitelist: list[str],
) -> None:
    repo = PostgresRepository(dsn=os.environ["DATABASE_URL"])
    storage = LocalStorageAdapter(tmp_path / "pg_uploads")
    svc = CertWorkspaceService(repo=repo, storage=storage, ocr_adapter=NullOcrAdapter())

    # 1. Import CKD domain pack into PostgreSQL
    pack_res = svc.import_domain_pack(ckd_domain_pack_yaml)
    assert pack_res.standard_count == 12

    # Verify DB copyright trigger blocks body_text directly at SQL level
    with get_connection(os.environ["DATABASE_URL"]) as conn:
        with conn.cursor() as cur:
            try:
                cur.execute(
                    "UPDATE requirement SET body_text = '違規原文' WHERE framework_version_id = %s AND kind = 'standard'",
                    (pack_res.framework_version_id,),
                )
                pytest.fail("Expected PostgreSQL trigger check_violation")
            except Exception as exc:
                assert "text_policy=summary" in str(exc)
                conn.rollback()

    # 2. Create project workspace in PostgreSQL
    tenant_code = f"it_{uuid4().hex[:8]}"
    project, checklist = svc.create_project(
        name="PostgreSQL Integration CKD Workspace",
        disease_code="CKD",
        eval_period_start=__import__("datetime").date(2024, 1, 1),
        eval_period_end=__import__("datetime").date(2026, 12, 31),
        framework_version_id=pack_res.framework_version_id,
        team_whitelist=ckd_team_whitelist,
        tenant_code=tenant_code,
        tenant_name="整合測試示範醫院",
    )
    assert len(checklist) == 24
    assert project.default_template_id is not None

    # 3. Upload 2-page PDF (scan detection + whitelist PII) and SOP pair
    pdf_out = svc.ingest_document(
        project_id=project.id,
        filename="pg_meeting.pdf",
        content_bytes=build_meeting_with_scan_pdf(),
    )
    assert pdf_out.profile.primary_evidence_code == "EV-001"
    assert pdf_out.profile.has_image_only_pages is True
    assert pdf_out.profile.image_page_numbers == [2]
    assert pdf_out.profile.pii_masked_count >= 4

    chunks = svc.list_chunks(project.id, pdf_out.profile.id)
    assert "趙大華" not in chunks[0].text
    assert "陳志明醫師" in chunks[0].text

    svc.add_manual_scan_summary(
        project_id=project.id,
        profile_id=pdf_out.profile.id,
        summary_text="Page 2 簽到表補摘要：共 6 位成員出席並親簽。",
    )
    updated_pdf = svc.repo.get_doc_profile(project.id, pdf_out.profile.id)
    assert updated_pdf is not None and updated_pdf.ocr_status == "manual_summarized"

    sop24_out = svc.ingest_document(
        project_id=project.id,
        filename="sop_2024.docx",
        content_bytes=build_sop_2024_docx(),
    )
    assert sop24_out.profile.primary_evidence_code == "EV-002"

    sop26_out = svc.ingest_document(
        project_id=project.id,
        filename="sop_2026.docx",
        content_bytes=build_sop_2026_docx(),
    )
    assert sop26_out.profile.primary_evidence_code == "EV-003"
    assert any(c.profile_id == str(sop24_out.profile.id) for c in sop26_out.similar_version_candidates)

    svc.update_document_lifecycle(
        project_id=project.id,
        profile_id=sop24_out.profile.id,
        version_lifecycle="historical",
        supersedes_artifact_id=sop26_out.profile.artifact_id,
    )

    # 4. ING-05 upload link persisted in Postgres
    created_link = svc.create_upload_link(
        project_id=project.id,
        label="藥師供檔",
        contributor_role="藥師",
    )
    pharm_out = svc.ingest_via_upload_link(
        raw_token=created_link.raw_token,
        filename="pharm_case.md",
        content_bytes=build_case_note_md(),
    )
    assert pharm_out.profile.primary_evidence_code == "EV-004"
    assert pharm_out.profile.contributor_role == "藥師"

    # 5. Append-only audit_log recorded actions
    logs = svc.list_audit_logs(entity_id=project.id)
    assert any(l.action == "create_project" for l in logs)
