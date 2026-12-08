"""PostgreSQL 16 + pgvector 端對端持久化整合測試（含重啟取回、向量寫入與 audit_log）。"""

from __future__ import annotations

import os
from pathlib import Path

import psycopg
import pytest

from fastapi.testclient import TestClient

from src.api.app import create_app
from src.core.config import Settings
from tests.fixtures.ckd_synthetic_factory import (
    build_case_discussion_pdf_with_pii,
    build_filled_self_assessment_docx,
)


def _get_test_db_url() -> str | None:
    return os.environ.get("AIKM_TEST_DATABASE_URL") or os.environ.get("AIKM_DATABASE_URL")


@pytest.mark.skipif(
    not _get_test_db_url(),
    reason="未設定 AIKM_TEST_DATABASE_URL / AIKM_DATABASE_URL，略過實機 PostgreSQL 整合測試",
)
def test_postgres_persistence_across_app_restart(tmp_path: Path) -> None:
    db_url = _get_test_db_url()
    assert db_url is not None

    settings = Settings(database_url=db_url, storage_dir=tmp_path / "blobs")

    # 第一次建立 App 並寫入專案與多份文件
    app1 = create_app(settings=settings)
    client1 = TestClient(app1)

    proj_code = f"CKD-PG-{tmp_path.name[-8:]}"
    proj_resp = client1.post(
        "/api/v1/projects",
        json={
            "code": proj_code,
            "name": "PostgreSQL 持久化驗證專案",
            "data_cutoff_label": "115年1-9月",
            "institutional_profile": {"provides_kidney_transplant": False},
        },
    )
    assert proj_resp.status_code == 201
    project_id = proj_resp.json()["project_id"]

    sa_bytes = build_filled_self_assessment_docx(with_comment=True)
    pdf_bytes, tw_id = build_case_discussion_pdf_with_pii()

    sa_resp = client1.post(
        f"/api/v1/projects/{project_id}/ingest",
        data={"deliverable_role": "self_assessment", "set_as_active_master": "true"},
        files=[("files", ("sa_pg.docx", sa_bytes, "application/vnd.openxmlformats-officedocument.wordprocessingml.document"))],
    )
    assert sa_resp.status_code == 200

    pdf_resp = client1.post(
        f"/api/v1/projects/{project_id}/ingest",
        data={"deliverable_role": "evidence", "set_as_active_master": "false"},
        files=[("files", ("case_pg.pdf", pdf_bytes, "application/pdf"))],
    )
    assert pdf_resp.status_code == 200

    # 模擬服務重啟：重新建立全新 create_app() 實例（無共用記憶體狀態）
    app2 = create_app(settings=settings)
    client2 = TestClient(app2)

    detail_resp = client2.get(f"/api/v1/projects/{project_id}")
    assert detail_resp.status_code == 200
    detail = detail_resp.json()
    assert detail["code"] == proj_code
    assert len(detail["artifacts"]) == 2
    assert detail["artifacts"][0]["is_active_master"] is True
    assert detail["artifacts"][0]["docx_comments_count"] == 1

    # 直接查庫驗證：1) chunk 含 1024 維向量且無真實測試身分證外洩；2) audit_log 已留痕
    with psycopg.connect(db_url) as conn:
        with conn.cursor() as cur:
            cur.execute("SET search_path = km, public")
            cur.execute(
                """
                SELECT c.text, c.embedding IS NOT NULL AS has_vec, vector_dims(c.embedding)
                  FROM chunk c
                  JOIN artifact_version av ON av.id = c.artifact_version_id
                  JOIN project_artifact_role par ON par.artifact_id = av.artifact_id
                 WHERE par.cert_project_id = %s
                """,
                (project_id,),
            )
            chunk_rows = cur.fetchall()
            assert len(chunk_rows) > 0
            for txt, has_vec, dims in chunk_rows:
                assert has_vec is True
                assert dims == 1024
                assert tw_id not in txt
                assert "DEMO-998877" not in txt
                assert "王測試" not in txt

            cur.execute(
                """
                SELECT count(*) FROM audit_log
                 WHERE (entity_id = %s AND action = 'project.created')
                    OR (action = 'artifact.ingested' AND diff->>'cert_project_id' = %s)
                """,
                (project_id, project_id),
            )
            audit_count = cur.fetchone()[0]
            assert audit_count == 3

            # 測試後清理本測試專案資料（維持 audit_log 不可刪）
            cur.execute("DELETE FROM cert_project WHERE id = %s", (project_id,))
        conn.commit()
