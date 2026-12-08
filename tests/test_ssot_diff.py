"""驗證 SSOT 去重、改檔名零差異警示與唯一現行主檔鎖定（ING-01）。"""

from __future__ import annotations

from pathlib import Path

from src.adapters.storage import LocalContentAddressedStorage
from src.core.domain_pack import load_domain_pack
from src.core.ingestion import InMemoryProjectRepository, IngestionService
from src.core.owner_inference import infer_owner_unit
from tests.fixtures.ckd_synthetic_factory import build_filled_self_assessment_docx

YAML_PATH = (
    Path(__file__).resolve().parent.parent
    / "domain_packs"
    / "healthcare"
    / "ckd-cert"
    / "framework.example.yaml"
)


def test_ssot_detects_cosmetic_rename_zero_diff_and_preserves_active_master(tmp_path: Path) -> None:
    service = IngestionService(
        repo=InMemoryProjectRepository(),
        storage=LocalContentAddressedStorage(tmp_path / "blobs"),
        domain_pack=load_domain_pack(YAML_PATH),
    )
    proj = service.create_project(code="CKD-TEST", name="示範 CKD 專案")

    v1_bytes = build_filled_self_assessment_docx()
    rec1 = service.ingest_bytes(
        project_id=proj.project_id,
        filename="自評表_0827.docx",
        content=v1_bytes,
        deliverable_role="self_assessment",
        set_as_active_master=True,
    )
    assert rec1.is_active_master is True
    assert rec1.ssot_evaluation.status == "new_master"

    # 1) 相同 binary 重傳 -> exact_binary_duplicate
    rec_exact = service.ingest_bytes(
        project_id=proj.project_id,
        filename="自評表_0827_副本.docx",
        content=v1_bytes,
        deliverable_role="self_assessment",
        set_as_active_master=True,
    )
    assert rec_exact.ssot_evaluation.status == "exact_binary_duplicate"
    assert rec_exact.is_active_master is False

    # 2) 加入空白段落重新存檔（binary 不同，但實質文字零差異）-> cosmetic_rename_zero_diff
    v1_resaved_bytes = build_filled_self_assessment_docx(extra_note="   ")
    rec2 = service.ingest_bytes(
        project_id=proj.project_id,
        filename="自評表_1004_假新版.docx",
        content=v1_resaved_bytes,
        deliverable_role="self_assessment",
        set_as_active_master=True,
    )
    assert rec2.ssot_evaluation.status == "cosmetic_rename_zero_diff"
    assert rec2.ssot_evaluation.warning is not None
    # 零差異檔不應奪走原本現行主檔位置
    assert rec2.is_active_master is False
    assert rec1.is_active_master is True

    # 上傳實質修改後之真正新版，應產生 diff 且唯一切換 active_master
    v2_bytes = build_filled_self_assessment_docx(extra_note="2.2.1 新增 Care Map 跨場域路徑說明。")
    rec3 = service.ingest_bytes(
        project_id=proj.project_id,
        filename="自評表_1108_新版.docx",
        content=v2_bytes,
        deliverable_role="self_assessment",
        set_as_active_master=True,
    )
    assert rec3.ssot_evaluation.status == "new_version_with_changes"
    assert len(rec3.ssot_evaluation.diff_preview) > 0
    assert rec3.is_active_master is True
    assert rec1.is_active_master is False


def test_owner_inference_generic_prefixes() -> None:
    assert infer_owner_unit("SOP-NUR-012") == "護理部（院級）"
    assert infer_owner_unit("SOP-PHM-003") == "藥劑部"
    assert infer_owner_unit("SOP-CUSTOM-01", {"CUSTOM": "腎臟科檢查室"}) == "腎臟科檢查室"
