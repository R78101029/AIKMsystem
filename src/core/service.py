"""Core application service orchestrating Sprint 1 workflows (CERT-01/02/04, ING-01/02/04/05)."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any
from uuid import UUID

from src.adapters.local_storage import StorageAdapter
from src.adapters.ocr_adapter import OcrAdapter
from src.adapters.parsers import build_default_self_assessment_docx, parse_document
from src.core.auth import generate_upload_token, hash_password, hash_upload_token, verify_password
from src.core.domain_pack_loader import load_domain_pack_from_yaml
from src.core.pii_masker import PiiMasker
from src.core.repository import (
    AuditLogRecord,
    CertProjectRecord,
    ChecklistItemRecord,
    ChunkRecord,
    DocProfileRecord,
    DomainPackImportResult,
    ProjectMemberRecord,
    UploadLinkRecord,
    WorkspaceRepository,
)
from src.core.version_detector import (
    ExistingDocRef,
    VersionCandidate,
    detect_similar_versions,
)


@dataclass(slots=True)
class IngestDocumentOutcome:
    """Result returned after ingesting a single file through the Sprint 1 pipeline."""

    profile: DocProfileRecord
    deduplicated: bool
    pii_categories: dict[str, int]
    similar_version_candidates: list[VersionCandidate]


@dataclass(slots=True)
class CreatedUploadLink:
    """Upload link metadata plus raw token returned strictly upon creation."""

    link: UploadLinkRecord
    raw_token: str


class UnauthorizedUploadLinkError(PermissionError):
    """Raised when a contributor upload token is missing, inactive, or expired."""


class AuthenticationError(PermissionError):
    """Raised on invalid member credentials."""


class CertWorkspaceService:
    """Industry-neutral orchestration service for single-disease cert workspaces."""

    def __init__(
        self,
        repo: WorkspaceRepository,
        storage: StorageAdapter,
        ocr_adapter: OcrAdapter | None = None,
    ) -> None:
        self.repo = repo
        self.storage = storage
        self.ocr_adapter = ocr_adapter

    def import_domain_pack(self, yaml_text: str) -> DomainPackImportResult:
        pack = load_domain_pack_from_yaml(yaml_text)
        res = self.repo.import_domain_pack(pack)
        self.repo.append_audit_log(
            tenant_id=None,
            actor_person_id=None,
            actor_kind="system",
            action="import_domain_pack",
            entity_type="framework_version",
            entity_id=res.framework_version_id,
            diff={"code": res.code, "version_label": res.version_label, "standards": res.standard_count},
        )
        return res

    def create_project(
        self,
        *,
        name: str,
        disease_code: str,
        eval_period_start: date,
        eval_period_end: date,
        framework_version_id: UUID | None = None,
        team_whitelist: list[str] | None = None,
        tenant_code: str = "demo",
        tenant_name: str = "示範醫院",
    ) -> tuple[CertProjectRecord, list[ChecklistItemRecord]]:
        if eval_period_end < eval_period_start:
            raise ValueError("評核結束日期不可早於起始日期")

        fv_id = framework_version_id or self.repo.get_default_framework_version_id(disease_code)
        if not fv_id:
            raise ValueError("尚未匯入對應疾病認證框架領域套件")

        info = self.repo.get_framework_version_info(fv_id)
        if not info:
            raise ValueError(f"找不到框架版本：{fv_id}")
        fw_name, standards = info

        tpl_bytes = build_default_self_assessment_docx(fw_name, standards)
        tpl_blob = self.storage.save_bytes("default_self_assessment_template.docx", tpl_bytes)

        project = self.repo.create_project(
            tenant_code=tenant_code,
            tenant_name=tenant_name,
            framework_version_id=fv_id,
            disease_code=disease_code,
            name=name,
            eval_period_start=eval_period_start,
            eval_period_end=eval_period_end,
            team_whitelist=list(team_whitelist or []),
            default_template_storage_key=tpl_blob.storage_key,
        )
        self.repo.append_audit_log(
            tenant_id=project.tenant_id,
            actor_person_id=None,
            actor_kind="person",
            action="create_project",
            entity_type="cert_project",
            entity_id=project.id,
            diff={
                "disease_code": disease_code,
                "eval_period_start": str(eval_period_start),
                "eval_period_end": str(eval_period_end),
                "whitelist_count": len(project.team_whitelist),
            },
        )
        checklist = self.repo.get_checklist(project.id)
        return project, checklist

    def get_project(self, project_id: UUID) -> CertProjectRecord | None:
        return self.repo.get_project(project_id)

    def get_checklist(self, project_id: UUID) -> list[ChecklistItemRecord]:
        return self.repo.get_checklist(project_id)

    def update_team_whitelist(self, project_id: UUID, whitelist: list[str]) -> CertProjectRecord:
        proj = self.repo.get_project(project_id)
        if not proj:
            raise ValueError("專案不存在")
        updated = self.repo.update_team_whitelist(project_id, whitelist)
        self.repo.append_audit_log(
            tenant_id=updated.tenant_id,
            actor_person_id=None,
            actor_kind="person",
            action="update_team_whitelist",
            entity_type="cert_project",
            entity_id=updated.id,
            diff={"team_whitelist": updated.team_whitelist},
        )
        return updated

    def add_member(
        self,
        *,
        project_id: UUID,
        display_name: str,
        email: str,
        member_role: str,
        password: str,
    ) -> ProjectMemberRecord:
        proj = self.repo.get_project(project_id)
        if not proj:
            raise ValueError("專案不存在")
        pw_hash = hash_password(password)
        member = self.repo.add_project_member(
            project_id=project_id,
            display_name=display_name,
            email=email,
            member_role=member_role,
            password_hash=pw_hash,
        )
        self.repo.append_audit_log(
            tenant_id=proj.tenant_id,
            actor_person_id=member.person_id,
            actor_kind="person",
            action="add_project_member",
            entity_type="cert_project",
            entity_id=project_id,
            diff={"email": member.email, "member_role": member_role},
        )
        return member

    def authenticate_member(self, project_id: UUID, email: str, password: str) -> ProjectMemberRecord:
        found = self.repo.get_member_with_password(project_id, email)
        if not found:
            raise AuthenticationError("帳號或密碼錯誤")
        member, stored_hash = found
        if not stored_hash or not verify_password(password, stored_hash):
            raise AuthenticationError("帳號或密碼錯誤")
        return member

    def create_upload_link(
        self,
        *,
        project_id: UUID,
        label: str,
        contributor_role: str,
        expires_in_days: int | None = 30,
        created_by: UUID | None = None,
    ) -> CreatedUploadLink:
        proj = self.repo.get_project(project_id)
        if not proj:
            raise ValueError("專案不存在")
        raw_token, token_hash = generate_upload_token()
        expires_at = (
            datetime.now(timezone.utc) + timedelta(days=expires_in_days)
            if expires_in_days is not None
            else None
        )
        link = self.repo.create_upload_link(
            project_id=project_id,
            token_hash=token_hash,
            label=label,
            contributor_role=contributor_role,
            created_by=created_by,
            expires_at=expires_at,
        )
        self.repo.append_audit_log(
            tenant_id=proj.tenant_id,
            actor_person_id=created_by,
            actor_kind="person",
            action="create_upload_link",
            entity_type="project_upload_link",
            entity_id=link.id,
            diff={"contributor_role": contributor_role, "label": label},
        )
        return CreatedUploadLink(link=link, raw_token=raw_token)

    def list_upload_links(self, project_id: UUID) -> list[UploadLinkRecord]:
        return self.repo.list_upload_links(project_id)

    def ingest_via_upload_link(
        self,
        *,
        raw_token: str,
        filename: str,
        content_bytes: bytes,
        title: str | None = None,
    ) -> IngestDocumentOutcome:
        link = self.repo.get_upload_link_by_token_hash(hash_upload_token(raw_token))
        if not link or not link.is_active:
            raise UnauthorizedUploadLinkError("收件連結無效或已停用")
        if link.expires_at is not None and datetime.now(timezone.utc) > link.expires_at:
            raise UnauthorizedUploadLinkError("收件連結已逾期")
        return self.ingest_document(
            project_id=link.project_id,
            filename=filename,
            content_bytes=content_bytes,
            title=title,
            contributor_role=link.contributor_role,
            upload_link_id=link.id,
        )

    def ingest_document(
        self,
        *,
        project_id: UUID,
        filename: str,
        content_bytes: bytes,
        title: str | None = None,
        contributor_role: str | None = None,
        upload_link_id: UUID | None = None,
        actor_person_id: UUID | None = None,
    ) -> IngestDocumentOutcome:
        proj = self.repo.get_project(project_id)
        if not proj:
            raise ValueError("專案不存在")

        blob = self.storage.save_bytes(filename, content_bytes)
        existing_same = self.repo.find_version_by_sha256(project_id, blob.sha256)
        if existing_same is not None:
            return IngestDocumentOutcome(
                profile=existing_same,
                deduplicated=True,
                pii_categories={},
                similar_version_candidates=[],
            )

        parse_result = parse_document(filename, content_bytes, ocr_adapter=self.ocr_adapter)
        masker = PiiMasker(proj.team_whitelist)
        masked_chunks, masked_count, pii_cats = masker.mask_chunks(parse_result.chunks)

        resolved_title = (title or Path(filename).stem).strip() or filename
        new_body_text = "\n".join(c.text for c in masked_chunks if not c.is_image_only)

        existing_profiles = self.repo.list_doc_profiles(project_id)
        existing_refs: list[ExistingDocRef] = []
        for ep in existing_profiles:
            chunks = self.repo.list_chunks_for_profile(project_id, ep.id)
            sample = "\n".join(c.text for c in chunks[:5])
            existing_refs.append(
                ExistingDocRef(
                    profile_id=str(ep.id),
                    artifact_id=str(ep.artifact_id),
                    title=ep.title,
                    sample_text=sample,
                    version_lifecycle=ep.version_lifecycle,
                )
            )
        similar_candidates = detect_similar_versions(resolved_title, new_body_text, existing_refs)

        ev_code = self.repo.next_primary_evidence_code(project_id)
        profile = self.repo.create_ingested_document(
            project_id=project_id,
            title=resolved_title,
            original_filename=filename,
            storage_key=blob.storage_key,
            sha256=blob.sha256,
            size_bytes=blob.size_bytes,
            mime_type=parse_result.detected_mime,
            chunks=masked_chunks,
            has_image_only_pages=parse_result.has_image_only_pages,
            image_page_numbers=parse_result.image_page_numbers,
            ocr_status=parse_result.ocr_status,
            contributor_role=contributor_role,
            upload_link_id=upload_link_id,
            primary_evidence_code=ev_code,
            pii_masked_count=masked_count,
        )
        self.repo.append_audit_log(
            tenant_id=proj.tenant_id,
            actor_person_id=actor_person_id,
            actor_kind="person",
            action="ingest_document",
            entity_type="doc_profile",
            entity_id=profile.id,
            diff={
                "primary_evidence_code": ev_code,
                "sha256": blob.sha256,
                "ocr_status": parse_result.ocr_status,
                "pii_masked_count": masked_count,
                "contributor_role": contributor_role,
                "similar_candidates_count": len(similar_candidates),
            },
        )
        return IngestDocumentOutcome(
            profile=profile,
            deduplicated=False,
            pii_categories=pii_cats,
            similar_version_candidates=similar_candidates,
        )

    def list_documents(self, project_id: UUID) -> list[DocProfileRecord]:
        return self.repo.list_doc_profiles(project_id)

    def list_chunks(self, project_id: UUID, profile_id: UUID) -> list[ChunkRecord]:
        return self.repo.list_chunks_for_profile(project_id, profile_id)

    def update_document_lifecycle(
        self,
        *,
        project_id: UUID,
        profile_id: UUID,
        version_lifecycle: str,
        supersedes_artifact_id: UUID | None = None,
    ) -> DocProfileRecord:
        if version_lifecycle not in ("active", "historical", "draft"):
            raise ValueError("version_lifecycle 僅允許 active / historical / draft")
        proj = self.repo.get_project(project_id)
        if not proj:
            raise ValueError("專案不存在")
        updated = self.repo.update_doc_lifecycle(
            project_id, profile_id, version_lifecycle, supersedes_artifact_id
        )
        self.repo.append_audit_log(
            tenant_id=proj.tenant_id,
            actor_person_id=None,
            actor_kind="person",
            action="update_doc_lifecycle",
            entity_type="doc_profile",
            entity_id=updated.id,
            diff={
                "version_lifecycle": version_lifecycle,
                "supersedes_artifact_id": str(supersedes_artifact_id) if supersedes_artifact_id else None,
            },
        )
        return updated

    def add_manual_scan_summary(
        self,
        *,
        project_id: UUID,
        profile_id: UUID,
        summary_text: str,
    ) -> DocProfileRecord:
        cleaned = summary_text.strip()
        if not cleaned:
            raise ValueError("影像佐證頁手動摘要不可為空白")
        proj = self.repo.get_project(project_id)
        if not proj:
            raise ValueError("專案不存在")
        updated = self.repo.add_manual_scan_summary(project_id, profile_id, cleaned)
        self.repo.append_audit_log(
            tenant_id=proj.tenant_id,
            actor_person_id=None,
            actor_kind="person",
            action="add_manual_scan_summary",
            entity_type="doc_profile",
            entity_id=updated.id,
            diff={"ocr_status": updated.ocr_status, "summary_length": len(cleaned)},
        )
        return updated

    def list_audit_logs(self, entity_id: UUID | None = None) -> list[AuditLogRecord]:
        return self.repo.list_audit_logs(entity_id)
