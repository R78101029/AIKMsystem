"""單一真實來源（SSOT）防呆與實質內容差異比對（ING-01、ADR-0025）。"""

from __future__ import annotations

import difflib
from dataclasses import dataclass, field


@dataclass(frozen=True)
class ExistingMasterSnapshot:
    """既有版本或現行主檔之雜湊與純文字快照。"""

    artifact_id: str
    filename: str
    deliverable_role: str
    is_active_master: bool
    raw_sha256: str
    content_fingerprint: str
    plain_lines: list[str] = field(default_factory=list)


@dataclass(frozen=True)
class SsotEvaluation:
    """上傳文件之 SSOT 比對結論與差異摘要。"""

    status: str  # "new_master" | "new_version_with_changes" | "exact_binary_duplicate" | "cosmetic_rename_zero_diff"
    warning: str | None
    matched_artifact_id: str | None
    matched_filename: str | None
    diff_preview: list[str] = field(default_factory=list)


def evaluate_ssot_status(
    *,
    filename: str,
    deliverable_role: str,
    raw_sha256: str,
    content_fingerprint: str,
    new_lines: list[str],
    existing_snapshots: list[ExistingMasterSnapshot],
) -> SsotEvaluation:
    """比對新上傳文件是否為二進位重複，或「改檔名但實質內容零差異」之假新版。"""
    # 先檢查二進位完全相同之檔案
    for snap in existing_snapshots:
        if snap.raw_sha256 == raw_sha256:
            return SsotEvaluation(
                status="exact_binary_duplicate",
                warning=f"與已匯入檔案「{snap.filename}」二進位內容完全相同，已自動去重。",
                matched_artifact_id=snap.artifact_id,
                matched_filename=snap.filename,
            )

    # 優先與同交付角色之現行主檔比對純文字指紋
    role_masters = [
        s for s in existing_snapshots if s.deliverable_role == deliverable_role and s.is_active_master
    ]
    same_role_all = [s for s in existing_snapshots if s.deliverable_role == deliverable_role]
    candidates = role_masters + [s for s in same_role_all if s not in role_masters]

    for snap in candidates:
        if snap.content_fingerprint == content_fingerprint:
            return SsotEvaluation(
                status="cosmetic_rename_zero_diff",
                warning=(
                    f"SSOT 警示：「{filename}」與現行檔案「{snap.filename}」雖檔案雜湊不同，"
                    "但實質文字與表格內容完全一致（零差異），請確認是否誤傳未修改版本。"
                ),
                matched_artifact_id=snap.artifact_id,
                matched_filename=snap.filename,
            )

    # 若存在同角色現行主檔且內容有變化，產出精簡 unified diff 預覽
    if role_masters:
        active = role_masters[0]
        diff_lines = list(
            difflib.unified_diff(
                active.plain_lines,
                new_lines,
                fromfile=active.filename,
                tofile=filename,
                n=1,
                lineterm="",
            )
        )[:40]
        return SsotEvaluation(
            status="new_version_with_changes",
            warning=None,
            matched_artifact_id=active.artifact_id,
            matched_filename=active.filename,
            diff_preview=diff_lines,
        )

    return SsotEvaluation(
        status="new_master",
        warning=None,
        matched_artifact_id=None,
        matched_filename=None,
    )
