"""Loop 5：M2 企業強化全功能測試（多病種 HF、三方主檔校對、OOXML 圖表、截圖溯源、OCR、Tracer 與 PG 持久化）。"""

from __future__ import annotations

import hashlib
import io
import os
import re
import struct
import zlib
from pathlib import Path

import pymupdf
import pytest
from docx import Document as DocxDocument
from docx.shared import Inches
from fastapi.testclient import TestClient
from pptx import Presentation
from pptx.chart.data import CategoryChartData
from pptx.enum.chart import XL_CHART_TYPE
from pptx.util import Inches as PptxInches
from pypdf import PdfReader

from src.adapters.parsers import parse_document_bytes
from src.adapters.pg_repository import PgProjectStore
from src.api.app import create_app
from src.core.config import Settings
from src.core.domain_pack import load_domain_pack, load_domain_pack_registry


def _make_png(r: int, g: int, b: int) -> bytes:
    width, height = 4, 4

    def _chunk(tag: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)

    ihdr = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    row = b"\x00" + bytes([r, g, b]) * width
    idat = zlib.compress(row * height)
    return b"\x89PNG\r\n\x1a\n" + _chunk(b"IHDR", ihdr) + _chunk(b"IDAT", idat) + _chunk(b"IEND", b"")


def test_domain_pack_registry_loads_ckd_and_hf_and_sql_parity(tmp_path: Path) -> None:
    registry = load_domain_pack_registry("domain_packs/healthcare/ckd-cert/framework.example.yaml")
    packs = registry.list_packs()
    assert len(packs) >= 2
    ckd = registry.resolve("ckd")
    hf = registry.resolve("hf")
    assert len(ckd.standards) == 39
    assert len(hf.standards) == 24
    assert hf.text_policy == "summary"

    # 比對 SQL seed 與 hf-cert YAML 基準代碼完全一致
    seed_sql = Path("db/seed/0003_hf_cert_demo.sql").read_text(encoding="utf-8")
    sql_codes = set(re.findall(r"'(\d+\.\d+\.\d+)',\s*'standard'", seed_sql))
    yaml_codes = {s.code for s in hf.standards}
    assert sql_codes == yaml_codes

    # 測試 ADR-0003：非 full 框架包含 body_text 必遭阻擋
    bad_yaml = tmp_path / "bad_hf.yaml"
    bad_yaml.write_text(
        """
framework:
  code: BAD-HF
  name: 違規測試
  text_policy: summary
  version_label: "1.0"
chapters:
  - code: "1"
    title: "章"
    sections:
      - code: "1.1"
        title: "節"
        standards:
          - code: "1.1.1"
            title: "標"
            body_text: "未授權官方條文"
""",
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match="body_text"):
        load_domain_pack(bad_yaml)


def test_ing03_ooxml_chart_extraction_and_scanned_pdf_ocr_hook() -> None:
    # 1. PPTX 內嵌 OOXML 圖表數值自動抽出
    prs = Presentation()
    s1 = prs.slides.add_slide(prs.slide_layouts[5])
    s1.shapes.title.text = "2.2.3 GDMT 處方達成率趨勢"
    cd = CategoryChartData()
    cd.categories = ["115Q2", "115Q3"]
    cd.add_series("GDMT 四大支柱處方率(%)", (78.5, 81.2))
    cf = s1.shapes.add_chart(
        XL_CHART_TYPE.LINE, PptxInches(1), PptxInches(1.5), PptxInches(6), PptxInches(3.5), cd
    )
    cf.chart.has_title = True
    cf.chart.chart_title.text_frame.text = "GDMT 四大支柱處方率(%)"
    ppt_buf = io.BytesIO()
    prs.save(ppt_buf)

    parsed_ppt = parse_document_bytes("HF成果圖表.pptx", ppt_buf.getvalue())
    assert any("[圖表數據]" in ch.text and "81.2%" in ch.text for ch in parsed_ppt.chunks)
    assert any(ch.locator.get("has_chart") is True for ch in parsed_ppt.chunks)

    # 2. 掃描影像 PDF 偵測與可插拔地端 OCR 掛勾
    pdf = pymupdf.open()
    page = pdf.new_page()
    page.insert_image((50, 50, 200, 200), stream=_make_png(12, 80, 140))
    scanned_bytes = pdf.tobytes()
    pdf.close()

    parsed_no_ocr = parse_document_bytes("掃描件.pdf", scanned_bytes)
    assert parsed_no_ocr.scanned_pages == [1]
    assert parsed_no_ocr.embedded_media_count == 1
    assert parsed_no_ocr.chunks[0].locator.get("ocr_needed") is True

    parsed_with_ocr = parse_document_bytes(
        "掃描件.pdf",
        scanned_bytes,
        ocr_provider=lambda _img, p: f"1.4.2 掃描演練簽到紀錄（p.{p}）",
    )
    assert parsed_with_ocr.chunks[0].locator.get("ocr") is True
    assert "1.4.2" in parsed_with_ocr.detected_clauses


def test_ing05_embedded_media_sha256_autobind_orphan_audit_and_manual_bind(tmp_path: Path) -> None:
    app = create_app(settings=Settings(database_url=None, storage_dir=tmp_path / "blobs"))
    client = TestClient(app)

    proj = client.post(
        "/api/v1/projects",
        json={"code": "MEDIA-01", "name": "截圖溯源測試", "disease_code": "CKD"},
    ).json()
    pid = proj["project_id"]

    img_matched = _make_png(10, 150, 220)
    img_orphan = _make_png(220, 40, 40)

    # 先上傳一張原檔圖片佐證
    client.post(
        f"/api/v1/projects/{pid}/ingest",
        files=[("files", ("1.4.2_演練照片原檔.png", img_matched, "image/png"))],
        data={"deliverable_role": "evidence", "set_as_active_master": "false"},
    )

    # 再上傳同時內嵌兩張圖片的 .docx
    doc = DocxDocument()
    doc.add_paragraph("1.4.2 現場演練佐證截圖")
    doc.add_picture(io.BytesIO(img_matched), width=Inches(1.0))
    doc.add_paragraph("3.3.2 品質成效統計截圖")
    doc.add_picture(io.BytesIO(img_orphan), width=Inches(1.0))
    buf = io.BytesIO()
    doc.save(buf)

    client.post(
        f"/api/v1/projects/{pid}/ingest",
        files=[
            (
                "files",
                (
                    "自評表含雙截圖.docx",
                    buf.getvalue(),
                    "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                ),
            )
        ],
        data={"deliverable_role": "self_assessment", "set_as_active_master": "true"},
    )

    media_list = client.get(f"/api/v1/projects/{pid}/media").json()["media"]
    sa_media = [m for m in media_list if m["deliverable_role"] == "self_assessment"]
    assert len(sa_media) == 2
    sha_matched = hashlib.sha256(img_matched).hexdigest()
    sha_orphan = hashlib.sha256(img_orphan).hexdigest()
    rec_auto = next(m for m in sa_media if m["media_sha256"] == sha_matched)
    rec_orphan = next(m for m in sa_media if m["media_sha256"] == sha_orphan)
    assert rec_auto["binding_status"] == "auto_bound"
    assert rec_orphan["binding_status"] == "unbound_orphan"

    # 執行稽核應產生孤兒截圖預警，手動綁定後重跑應消除
    client.post(f"/api/v1/projects/{pid}/audit")
    findings1 = client.get(f"/api/v1/projects/{pid}/audit").json()["findings"]
    assert any("尚未綁定原始佐證檔" in f["find_summary"] for f in findings1)

    ev_id = rec_auto["source_artifact_id"]
    bind_res = client.post(
        f"/api/v1/projects/{pid}/media/{rec_orphan['media_id']}/bind",
        json={"source_artifact_id": ev_id, "exempt": False},
    )
    assert bind_res.status_code == 200
    assert bind_res.json()["binding_status"] == "manual_bound"

    client.post(f"/api/v1/projects/{pid}/audit")
    findings2 = client.get(f"/api/v1/projects/{pid}/audit").json()["findings"]
    assert not any("尚未綁定原始佐證檔" in f["find_summary"] for f in findings2)
    logs = client.get(f"/api/v1/projects/{pid}/audit-logs").json()["logs"]
    assert any(lg["action"] == "media.binding_updated" for lg in logs)


def test_gaud04_gaud06_cert03_cert04_full_ckd_and_hf_rest_workflow(tmp_path: Path) -> None:
    app = create_app(settings=Settings(database_url=None, storage_dir=tmp_path / "blobs"))
    client = TestClient(app)

    packs = client.get("/api/v1/domain-packs").json()["packs"]
    pack_codes = {p["code"] for p in packs}
    assert {"DEMO-CKD-CERT", "DEMO-HF-CERT"}.issubset(pack_codes)

    # 1. CKD 三方主檔校對＋Tracer＋團隊＋八分頁 UI 驗證
    home = client.get("/")
    assert home.status_code == 200
    assert "跨主檔三方校對" in home.text
    assert "Tracer 追問" in home.text

    ckd_boot = client.post("/api/v1/demo/bootstrap?disease=ckd")
    assert ckd_boot.status_code == 201
    ckd_id = ckd_boot.json()["project_id"]

    tri_ckd = client.get(f"/api/v1/projects/{ckd_id}/triangulation").json()
    assert len(tri_ckd["discrepancies"]) >= 1
    assert any("eGFR" in d["summary"] for d in tri_ckd["criteria_drifts"])

    tracer_ckd = client.get(f"/api/v1/projects/{ckd_id}/tracer").json()["questions"]
    assert len(tracer_ckd) >= 4

    # 2. Heart Failure (HF) 多病種端到端完整流程（CERT-03）
    hf_boot = client.post("/api/v1/demo/bootstrap?disease=hf")
    assert hf_boot.status_code == 201
    hf_id = hf_boot.json()["project_id"]

    hf_matrix = client.get(f"/api/v1/projects/{hf_id}/graph/matrix").json()
    assert hf_matrix["standards_count"] == 24

    tri_hf = client.get(f"/api/v1/projects/{hf_id}/triangulation").json()
    assert any("GDMT" in d["summary"] or "hf_gdmt" in d["metric_key"] for d in tri_hf["discrepancies"])
    assert any("LVEF" in c["summary"] for c in tri_hf["criteria_drifts"])

    tracer_hf = client.post(f"/api/v1/projects/{hf_id}/tracer/generate").json()["questions"]
    assert any("GDMT" in q["question_text"] for q in tracer_hf)

    mems = client.get(f"/api/v1/projects/{hf_id}/members").json()["members"]
    assert len(mems) >= 2
    client.post(
        f"/api/v1/projects/{hf_id}/members",
        json={"display_name": "蔡心復（復健師）", "email": "hf-rehab@demo.local", "project_role": "qc"},
    )
    assert len(client.get(f"/api/v1/projects/{hf_id}/members").json()["members"]) >= 3
    assert len(client.get(f"/api/v1/projects/{hf_id}/audit-logs").json()["logs"]) >= 1

    hf_binder = client.get(f"/api/v1/projects/{hf_id}/export/binder/1.4.2.pdf")
    assert hf_binder.status_code == 200
    assert len(PdfReader(io.BytesIO(hf_binder.content)).pages) >= 1


def test_loop5_live_postgres_multidisease_and_m2_persistence(tmp_path: Path) -> None:
    db_url = os.getenv("AIKM_TEST_DATABASE_URL")
    if not db_url:
        pytest.skip("AIKM_TEST_DATABASE_URL 未設定，跳過即時 PostgreSQL M2 多病種持久化測試")

    store = PgProjectStore(db_url)
    created_ids: list[str] = []
    try:
        app = create_app(settings=Settings(database_url=db_url, storage_dir=tmp_path / "pg_blobs"))
        client = TestClient(app)

        ckd_id = client.post("/api/v1/demo/bootstrap?disease=ckd").json()["project_id"]
        created_ids.append(ckd_id)
        hf_id = client.post("/api/v1/demo/bootstrap?disease=hf").json()["project_id"]
        created_ids.append(hf_id)

        fresh = PgProjectStore(db_url)
        ckd_row = fresh.fetch_project_detail(ckd_id)
        hf_row = fresh.fetch_project_detail(hf_id)
        assert ckd_row is not None and hf_row is not None
        assert len(ckd_row["embedded_media"]) >= 2
        assert any(m["binding_status"] == "auto_bound" for m in ckd_row["embedded_media"])
        assert len(ckd_row["tracer_questions"]) >= 4
        assert len(ckd_row["members"]) >= 3
        assert len(ckd_row["audit_logs"]) >= 1
        assert hf_row["disease_code"] == "HF"
        assert len(hf_row["tracer_questions"]) >= 3
        assert len(hf_row["drafts"]) >= 1
    finally:
        for pid in created_ids:
            store.delete_project_for_test(pid)
