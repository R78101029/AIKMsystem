"""前次認證建議與預評委員缺失 MVE 閉環追蹤器（GAUD-07）。"""

from __future__ import annotations

import uuid
from typing import Literal

from src.core.domain_pack import DomainPack, DomainPackRegistry
from src.core.ingestion import ProjectRepository
from src.core.models import ActionItemRecord, CertProjectRecord, FindingRecord


class MveTracker:
    """管理外部預評缺失、最短可交物（MVE）定義與補件驗證連動自評草稿更新。"""

    def __init__(
        self,
        *,
        repo: ProjectRepository,
        domain_pack: DomainPack,
        pack_registry: DomainPackRegistry | None = None,
    ) -> None:
        self.repo = repo
        self.domain_pack = domain_pack
        self.pack_registry = pack_registry
        self.valid_codes = {s.code for s in domain_pack.standards}

    def _valid_codes_for(self, proj: CertProjectRecord) -> set[str]:
        if self.pack_registry:
            return {s.code for s in self.pack_registry.resolve(proj.disease_code).standards}
        return self.valid_codes

    def add_external_finding(
        self,
        *,
        project_id: str,
        source_type: Literal["previous_cert", "presurvey"],
        summary: str,
        explanation: str,
        grade: Literal["critical", "major", "minor", "observation"],
        affected_requirement_codes: list[str],
        mve_spec: str,
        action_title: str = "",
        owner_name: str = "認證主責窗口",
        due_date: str | None = None,
    ) -> tuple[FindingRecord, ActionItemRecord]:
        proj = self.repo.get_project(project_id)
        if not proj:
            raise KeyError(f"找不到認證專案: {project_id}")

        valid_affected = [c for c in affected_requirement_codes if c in self._valid_codes_for(proj)]
        if not valid_affected:
            raise ValueError("請至少指定一項合法的受影響認證條款代碼")

        finding = FindingRecord(
            finding_id=str(uuid.uuid4()),
            source_type=source_type,
            kind="external_review",
            requirement_code=valid_affected[0],
            affected_requirement_codes=valid_affected,
            find_summary=summary,
            explanation=explanation,
            grade=grade,
            status="confirmed",
        )
        self.repo.save_finding(project_id, finding)

        action = ActionItemRecord(
            action_id=str(uuid.uuid4()),
            finding_id=finding.finding_id,
            title=action_title or f"補齊 MVE：{summary[:36]}",
            mve_spec=mve_spec,
            owner_name=owner_name,
            due_date=due_date,
            status="in_progress",
        )
        self.repo.save_action_item(project_id, action)
        return finding, action

    def verify_mve_action(
        self,
        *,
        project_id: str,
        action_id: str,
        artifact_version_id: str,
    ) -> ActionItemRecord:
        """綁定已上傳佐證版本完成 MVE 驗證，並觸發受影響自評草稿待更新標記。"""
        proj = self.repo.get_project(project_id)
        if not proj:
            raise KeyError(f"找不到認證專案: {project_id}")

        action = next((a for a in proj.actions if a.action_id == action_id), None)
        if not action:
            raise KeyError(f"找不到改善行動: {action_id}")

        art = next((a for a in proj.artifacts if a.artifact_version_id == artifact_version_id), None)
        if not art:
            raise ValueError("驗證證據必須指向專案內已上傳之有效文件版本")

        action.verification_artifact_version_id = artifact_version_id
        action.status = "verified"
        action.sync_draft_status = "pending_draft_update"
        self.repo.save_action_item(project_id, action)

        # 同步確保對應 finding 轉為 resolved
        finding = next((f for f in proj.findings if f.finding_id == action.finding_id), None)
        if finding:
            finding.status = "resolved"
            self.repo.save_finding(project_id, finding)

        return action
