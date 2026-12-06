"""Repository abstraction with PostgresRepository and InMemoryRepository implementations."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from datetime import date, datetime, timezone
from typing import Any, Protocol
from uuid import UUID, uuid4

from src.adapters.db import get_connection
from src.adapters.models import ParsedChunk
from src.core.domain_pack_loader import (
    CopyrightPolicyError,
    DomainPackData,
    generate_initial_checklist,
)


@dataclass(slots=True)
class DomainPackImportResult:
    framework_id: UUID
    framework_version_id: UUID
    code: str
    name: str
    version_label: str
    chapter_count: int
    standard_count: int


@dataclass(slots=True)
class CertProjectRecord:
    id: UUID
    tenant_id: UUID
    framework_version_id: UUID
    framework_name: str
    disease_code: str
    name: str
    eval_period_start: date
    eval_period_end: date
    team_whitelist: list[str]
    default_template_id: UUID | None
    default_template_storage_key: str | None
    status: str
    created_at: datetime


@dataclass(slots=True)
class ProjectMemberRecord:
    project_id: UUID
    person_id: UUID
    display_name: str
    email: str
    member_role: str


@dataclass(slots=True)
class UploadLinkRecord:
    id: UUID
    project_id: UUID
    token_hash: str
    label: str
    contributor_role: str
    expires_at: datetime | None
    is_active: bool
    created_at: datetime


@dataclass(slots=True)
class DocProfileRecord:
    id: UUID
    cert_project_id: UUID
    artifact_id: UUID
    artifact_version_id: UUID
    title: str
    original_filename: str
    sha256: str
    size_bytes: int
    storage_key: str
    mime_type: str
    pdca_role: str
    version_lifecycle: str
    supersedes_artifact_id: UUID | None
    has_image_only_pages: bool
    image_page_numbers: list[int]
    ocr_status: str
    contributor_role: str | None
    upload_link_id: UUID | None
    primary_evidence_code: str
    summary: str | None
    pii_masked_count: int
    review_status: str
    chunk_count: int
    created_at: datetime


@dataclass(slots=True)
class ChunkRecord:
    id: UUID
    seq: int
    text: str
    locator: dict[str, Any]


@dataclass(slots=True)
class ChecklistItemRecord:
    standard_code: str
    standard_title: str
    is_mandatory: bool
    expected_pdca: list[str]
    item_label: str


@dataclass(slots=True)
class AuditLogRecord:
    id: int
    tenant_id: UUID | None
    actor_person_id: UUID | None
    actor_kind: str
    action: str
    entity_type: str
    entity_id: UUID | None
    diff: dict[str, Any]
    at: datetime


class WorkspaceRepository(Protocol):
    """Persistence contract for Sprint 1 certification workspaces."""

    def import_domain_pack(self, pack: DomainPackData) -> DomainPackImportResult: ...

    def get_framework_version_info(self, framework_version_id: UUID) -> tuple[str, list[dict[str, Any]]] | None: ...

    def get_default_framework_version_id(self, disease_code: str | None = None) -> UUID | None: ...

    def create_project(
        self,
        *,
        tenant_code: str,
        tenant_name: str,
        framework_version_id: UUID,
        disease_code: str,
        name: str,
        eval_period_start: date,
        eval_period_end: date,
        team_whitelist: list[str],
        default_template_storage_key: str | None,
    ) -> CertProjectRecord: ...

    def get_project(self, project_id: UUID) -> CertProjectRecord | None: ...

    def get_checklist(self, project_id: UUID) -> list[ChecklistItemRecord]: ...

    def update_team_whitelist(self, project_id: UUID, whitelist: list[str]) -> CertProjectRecord: ...

    def add_project_member(
        self,
        *,
        project_id: UUID,
        display_name: str,
        email: str,
        member_role: str,
        password_hash: str,
    ) -> ProjectMemberRecord: ...

    def get_member_with_password(self, project_id: UUID, email: str) -> tuple[ProjectMemberRecord, str | None] | None: ...

    def create_upload_link(
        self,
        *,
        project_id: UUID,
        token_hash: str,
        label: str,
        contributor_role: str,
        created_by: UUID | None,
        expires_at: datetime | None,
    ) -> UploadLinkRecord: ...

    def list_upload_links(self, project_id: UUID) -> list[UploadLinkRecord]: ...

    def get_upload_link_by_token_hash(self, token_hash: str) -> UploadLinkRecord | None: ...

    def find_version_by_sha256(self, project_id: UUID, sha256: str) -> DocProfileRecord | None: ...

    def list_doc_profiles(self, project_id: UUID) -> list[DocProfileRecord]: ...

    def get_doc_profile(self, project_id: UUID, profile_id: UUID) -> DocProfileRecord | None: ...

    def list_chunks_for_profile(self, project_id: UUID, profile_id: UUID) -> list[ChunkRecord]: ...

    def next_primary_evidence_code(self, project_id: UUID) -> str: ...

    def create_ingested_document(
        self,
        *,
        project_id: UUID,
        title: str,
        original_filename: str,
        storage_key: str,
        sha256: str,
        size_bytes: int,
        mime_type: str,
        chunks: list[ParsedChunk],
        has_image_only_pages: bool,
        image_page_numbers: list[int],
        ocr_status: str,
        contributor_role: str | None,
        upload_link_id: UUID | None,
        primary_evidence_code: str,
        pii_masked_count: int,
    ) -> DocProfileRecord: ...

    def update_doc_lifecycle(
        self,
        project_id: UUID,
        profile_id: UUID,
        version_lifecycle: str,
        supersedes_artifact_id: UUID | None = None,
    ) -> DocProfileRecord: ...

    def add_manual_scan_summary(
        self,
        project_id: UUID,
        profile_id: UUID,
        summary_text: str,
    ) -> DocProfileRecord: ...

    def append_audit_log(
        self,
        *,
        tenant_id: UUID | None,
        actor_person_id: UUID | None,
        actor_kind: str,
        action: str,
        entity_type: str,
        entity_id: UUID | None,
        diff: dict[str, Any],
    ) -> AuditLogRecord: ...

    def list_audit_logs(self, entity_id: UUID | None = None) -> list[AuditLogRecord]: ...


class InMemoryRepository:
    """Fast in-memory repository with identical validation semantics for unit/API tests."""

    def __init__(self) -> None:
        self._tenants: dict[str, UUID] = {}
        self._frameworks: dict[str, tuple[UUID, DomainPackData]] = {}
        self._fv_to_pack: dict[UUID, DomainPackData] = {}
        self._fv_id_map: dict[UUID, UUID] = {}
        self._projects: dict[UUID, CertProjectRecord] = {}
        self._members: dict[tuple[UUID, str], tuple[ProjectMemberRecord, str | None]] = {}
        self._upload_links: dict[UUID, UploadLinkRecord] = {}
        self._profiles: dict[UUID, DocProfileRecord] = {}
        self._chunks: dict[UUID, list[ChunkRecord]] = {}  # keyed by artifact_version_id
        self._audit_logs: list[AuditLogRecord] = []

    def import_domain_pack(self, pack: DomainPackData) -> DomainPackImportResult:
        if pack.text_policy in ("summary", "structure_only"):
            for ch in pack.chapters:
                for std in ch.standards:
                    if std.body_text is not None:
                        raise CopyrightPolicyError("Forbidden body_text in non-full pack")

        fw_id = self._frameworks[pack.code][0] if pack.code in self._frameworks else uuid4()
        fv_id = uuid4()
        self._frameworks[pack.code] = (fw_id, pack)
        self._fv_to_pack[fv_id] = pack
        self._fv_id_map[fv_id] = fw_id
        std_count = sum(len(ch.standards) for ch in pack.chapters)
        return DomainPackImportResult(
            framework_id=fw_id,
            framework_version_id=fv_id,
            code=pack.code,
            name=pack.name,
            version_label=pack.version_label,
            chapter_count=len(pack.chapters),
            standard_count=std_count,
        )

    def get_framework_version_info(self, framework_version_id: UUID) -> tuple[str, list[dict[str, Any]]] | None:
        pack = self._fv_to_pack.get(framework_version_id)
        if not pack:
            return None
        standards = [
            {"code": s.code, "title": s.title, "criteria_guide": s.criteria_guide}
            for ch in pack.chapters
            for s in ch.standards
        ]
        return pack.name, standards

    def get_default_framework_version_id(self, disease_code: str | None = None) -> UUID | None:
        for fv_id, pack in reversed(list(self._fv_to_pack.items())):
            if not disease_code or disease_code.lower() in pack.code.lower():
                return fv_id
        return next(reversed(self._fv_to_pack), None)

    def create_project(
        self,
        *,
        tenant_code: str,
        tenant_name: str,  # noqa: ARG002
        framework_version_id: UUID,
        disease_code: str,
        name: str,
        eval_period_start: date,
        eval_period_end: date,
        team_whitelist: list[str],
        default_template_storage_key: str | None,
    ) -> CertProjectRecord:
        if eval_period_end < eval_period_start:
            raise ValueError("eval_period_end 不可早於 eval_period_start")
        info = self.get_framework_version_info(framework_version_id)
        if not info:
            raise ValueError(f"找不到認證框架版本：{framework_version_id}")

        tenant_id = self._tenants.setdefault(tenant_code, uuid4())
        proj_id = uuid4()
        tpl_id = uuid4()
        rec = CertProjectRecord(
            id=proj_id,
            tenant_id=tenant_id,
            framework_version_id=framework_version_id,
            framework_name=info[0],
            disease_code=disease_code,
            name=name,
            eval_period_start=eval_period_start,
            eval_period_end=eval_period_end,
            team_whitelist=list(team_whitelist),
            default_template_id=tpl_id,
            default_template_storage_key=default_template_storage_key,
            status="active",
            created_at=datetime.now(timezone.utc),
        )
        self._projects[proj_id] = rec
        return rec

    def get_project(self, project_id: UUID) -> CertProjectRecord | None:
        return self._projects.get(project_id)

    def get_checklist(self, project_id: UUID) -> list[ChecklistItemRecord]:
        proj = self._projects.get(project_id)
        if not proj:
            raise ValueError("專案不存在")
        pack = self._fv_to_pack[proj.framework_version_id]
        return [
            ChecklistItemRecord(
                standard_code=e.standard_code,
                standard_title=e.standard_title,
                is_mandatory=e.is_mandatory,
                expected_pdca=e.expected_pdca,
                item_label=e.item_label,
            )
            for e in generate_initial_checklist(pack)
        ]

    def update_team_whitelist(self, project_id: UUID, whitelist: list[str]) -> CertProjectRecord:
        proj = self._projects[project_id]
        proj.team_whitelist = list(whitelist)
        return proj

    def add_project_member(
        self,
        *,
        project_id: UUID,
        display_name: str,
        email: str,
        member_role: str,
        password_hash: str,
    ) -> ProjectMemberRecord:
        rec = ProjectMemberRecord(
            project_id=project_id,
            person_id=uuid4(),
            display_name=display_name,
            email=email.lower(),
            member_role=member_role,
        )
        self._members[(project_id, email.lower())] = (rec, password_hash)
        return rec

    def get_member_with_password(self, project_id: UUID, email: str) -> tuple[ProjectMemberRecord, str | None] | None:
        return self._members.get((project_id, email.lower()))

    def create_upload_link(
        self,
        *,
        project_id: UUID,
        token_hash: str,
        label: str,
        contributor_role: str,
        created_by: UUID | None,  # noqa: ARG002
        expires_at: datetime | None,
    ) -> UploadLinkRecord:
        rec = UploadLinkRecord(
            id=uuid4(),
            project_id=project_id,
            token_hash=token_hash,
            label=label,
            contributor_role=contributor_role,
            expires_at=expires_at,
            is_active=True,
            created_at=datetime.now(timezone.utc),
        )
        self._upload_links[rec.id] = rec
        return rec

    def list_upload_links(self, project_id: UUID) -> list[UploadLinkRecord]:
        return [l for l in self._upload_links.values() if l.project_id == project_id]

    def get_upload_link_by_token_hash(self, token_hash: str) -> UploadLinkRecord | None:
        for link in self._upload_links.values():
            if link.token_hash == token_hash:
                return link
        return None

    def find_version_by_sha256(self, project_id: UUID, sha256: str) -> DocProfileRecord | None:
        for p in self._profiles.values():
            if p.cert_project_id == project_id and p.sha256 == sha256:
                return p
        return None

    def list_doc_profiles(self, project_id: UUID) -> list[DocProfileRecord]:
        return [p for p in self._profiles.values() if p.cert_project_id == project_id]

    def get_doc_profile(self, project_id: UUID, profile_id: UUID) -> DocProfileRecord | None:
        p = self._profiles.get(profile_id)
        if p and p.cert_project_id == project_id:
            return p
        return None

    def list_chunks_for_profile(self, project_id: UUID, profile_id: UUID) -> list[ChunkRecord]:
        p = self.get_doc_profile(project_id, profile_id)
        if not p:
            raise ValueError("找不到指定文件")
        return list(self._chunks.get(p.artifact_version_id, []))

    def next_primary_evidence_code(self, project_id: UUID) -> str:
        max_num = 0
        for p in self.list_doc_profiles(project_id):
            m = re.match(r"^EV-(\d+)$", p.primary_evidence_code or "")
            if m:
                max_num = max(max_num, int(m.group(1)))
        return f"EV-{max_num + 1:03d}"

    def create_ingested_document(
        self,
        *,
        project_id: UUID,
        title: str,
        original_filename: str,
        storage_key: str,
        sha256: str,
        size_bytes: int,
        mime_type: str,
        chunks: list[ParsedChunk],
        has_image_only_pages: bool,
        image_page_numbers: list[int],
        ocr_status: str,
        contributor_role: str | None,
        upload_link_id: UUID | None,
        primary_evidence_code: str,
        pii_masked_count: int,
    ) -> DocProfileRecord:
        for existing in self.list_doc_profiles(project_id):
            if existing.primary_evidence_code == primary_evidence_code:
                raise ValueError(f"primary_evidence_code 撞號：{primary_evidence_code}")

        art_id = uuid4()
        ver_id = uuid4()
        prof_id = uuid4()
        self._chunks[ver_id] = [
            ChunkRecord(id=uuid4(), seq=c.seq, text=c.text, locator=dict(c.locator))
            for c in chunks
        ]
        rec = DocProfileRecord(
            id=prof_id,
            cert_project_id=project_id,
            artifact_id=art_id,
            artifact_version_id=ver_id,
            title=title,
            original_filename=original_filename,
            sha256=sha256,
            size_bytes=size_bytes,
            storage_key=storage_key,
            mime_type=mime_type,
            pdca_role="unclassified",
            version_lifecycle="active",
            supersedes_artifact_id=None,
            has_image_only_pages=has_image_only_pages,
            image_page_numbers=list(image_page_numbers),
            ocr_status=ocr_status,
            contributor_role=contributor_role,
            upload_link_id=upload_link_id,
            primary_evidence_code=primary_evidence_code,
            summary=None,
            pii_masked_count=pii_masked_count,
            review_status="pending",
            chunk_count=len(chunks),
            created_at=datetime.now(timezone.utc),
        )
        self._profiles[prof_id] = rec
        return rec

    def update_doc_lifecycle(
        self,
        project_id: UUID,
        profile_id: UUID,
        version_lifecycle: str,
        supersedes_artifact_id: UUID | None = None,
    ) -> DocProfileRecord:
        p = self.get_doc_profile(project_id, profile_id)
        if not p:
            raise ValueError("找不到指定文件")
        p.version_lifecycle = version_lifecycle
        p.supersedes_artifact_id = supersedes_artifact_id
        return p

    def add_manual_scan_summary(
        self,
        project_id: UUID,
        profile_id: UUID,
        summary_text: str,
    ) -> DocProfileRecord:
        p = self.get_doc_profile(project_id, profile_id)
        if not p:
            raise ValueError("找不到指定文件")
        ch_list = self._chunks.setdefault(p.artifact_version_id, [])
        next_seq = max((c.seq for c in ch_list), default=0) + 1
        ch_list.append(
            ChunkRecord(
                id=uuid4(),
                seq=next_seq,
                text=summary_text,
                locator={"kind": "manual_scan_summary", "pages": p.image_page_numbers},
            )
        )
        p.summary = summary_text
        p.ocr_status = "manual_summarized"
        p.chunk_count = len(ch_list)
        return p

    def append_audit_log(
        self,
        *,
        tenant_id: UUID | None,
        actor_person_id: UUID | None,
        actor_kind: str,
        action: str,
        entity_type: str,
        entity_id: UUID | None,
        diff: dict[str, Any],
    ) -> AuditLogRecord:
        rec = AuditLogRecord(
            id=len(self._audit_logs) + 1,
            tenant_id=tenant_id,
            actor_person_id=actor_person_id,
            actor_kind=actor_kind,
            action=action,
            entity_type=entity_type,
            entity_id=entity_id,
            diff=dict(diff),
            at=datetime.now(timezone.utc),
        )
        self._audit_logs.append(rec)
        return rec

    def list_audit_logs(self, entity_id: UUID | None = None) -> list[AuditLogRecord]:
        if entity_id is None:
            return list(self._audit_logs)
        return [a for a in self._audit_logs if a.entity_id == entity_id]


class PostgresRepository:
    """PostgreSQL 16 + pgvector implementation bound to km schema."""

    def __init__(self, dsn: str | None = None) -> None:
        self.dsn = dsn

    def import_domain_pack(self, pack: DomainPackData) -> DomainPackImportResult:
        with get_connection(self.dsn) as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT id FROM framework WHERE tenant_id IS NULL AND code = %s",
                    (pack.code,),
                )
                row = cur.fetchone()
                if row:
                    fw_id = row["id"]
                    cur.execute(
                        "UPDATE framework SET name = %s, publisher = %s, kind = %s, text_policy = %s WHERE id = %s",
                        (pack.name, pack.publisher, pack.kind, pack.text_policy, fw_id),
                    )
                else:
                    cur.execute(
                        """
                        INSERT INTO framework (tenant_id, code, name, publisher, kind, text_policy)
                        VALUES (NULL, %s, %s, %s, %s, %s) RETURNING id
                        """,
                        (pack.code, pack.name, pack.publisher, pack.kind, pack.text_policy),
                    )
                    fw_id = cur.fetchone()["id"]

                cur.execute(
                    "SELECT id FROM framework_version WHERE framework_id = %s AND version_label = %s",
                    (fw_id, pack.version_label),
                )
                fv_row = cur.fetchone()
                if fv_row:
                    fv_id = fv_row["id"]
                    cur.execute(
                        "UPDATE framework_version SET status = 'active', source_note = %s WHERE id = %s",
                        (pack.source_note, fv_id),
                    )
                else:
                    cur.execute(
                        """
                        INSERT INTO framework_version (framework_id, version_label, status, source_note)
                        VALUES (%s, %s, 'active', %s) RETURNING id
                        """,
                        (fw_id, pack.version_label, pack.source_note),
                    )
                    fv_id = cur.fetchone()["id"]

                std_count = 0
                for ch in pack.chapters:
                    cur.execute(
                        """
                        INSERT INTO requirement
                          (framework_version_id, parent_id, code, kind, seq, title, body_text, summary, is_mandatory)
                        VALUES (%s, NULL, %s, 'chapter', %s, %s, NULL, NULL, false)
                        ON CONFLICT (framework_version_id, code) DO UPDATE
                           SET seq = EXCLUDED.seq, title = EXCLUDED.title
                        RETURNING id
                        """,
                        (fv_id, ch.code, ch.seq, ch.title),
                    )
                    ch_id = cur.fetchone()["id"]

                    for std in ch.standards:
                        std_count += 1
                        cur.execute(
                            """
                            INSERT INTO requirement
                              (framework_version_id, parent_id, code, kind, seq, title, body_text, summary, is_mandatory)
                            VALUES (%s, %s, %s, 'standard', %s, %s, %s, %s, %s)
                            ON CONFLICT (framework_version_id, code) DO UPDATE
                               SET parent_id = EXCLUDED.parent_id,
                                   seq = EXCLUDED.seq,
                                   title = EXCLUDED.title,
                                   body_text = EXCLUDED.body_text,
                                   summary = EXCLUDED.summary,
                                   is_mandatory = EXCLUDED.is_mandatory
                            RETURNING id
                            """,
                            (
                                fv_id,
                                ch_id,
                                std.code,
                                std.seq,
                                std.title,
                                std.body_text,
                                std.summary,
                                std.is_mandatory,
                            ),
                        )
                        req_id = cur.fetchone()["id"]
                        cur.execute(
                            """
                            INSERT INTO requirement_guide
                              (requirement_id, criteria_guide, typical_evidence, pdca_expectations)
                            VALUES (%s, %s, %s::jsonb, %s::jsonb)
                            ON CONFLICT (requirement_id) DO UPDATE
                               SET criteria_guide = EXCLUDED.criteria_guide,
                                   typical_evidence = EXCLUDED.typical_evidence,
                                   pdca_expectations = EXCLUDED.pdca_expectations
                            """,
                            (
                                req_id,
                                std.criteria_guide or std.title,
                                json.dumps(std.typical_evidence, ensure_ascii=False),
                                json.dumps(std.expected_pdca, ensure_ascii=False),
                            ),
                        )
            conn.commit()
        return DomainPackImportResult(
            framework_id=fw_id,
            framework_version_id=fv_id,
            code=pack.code,
            name=pack.name,
            version_label=pack.version_label,
            chapter_count=len(pack.chapters),
            standard_count=std_count,
        )

    def get_framework_version_info(self, framework_version_id: UUID) -> tuple[str, list[dict[str, Any]]] | None:
        with get_connection(self.dsn) as conn, conn.cursor() as cur:
            cur.execute(
                """
                SELECT f.name
                  FROM framework_version fv
                  JOIN framework f ON f.id = fv.framework_id
                 WHERE fv.id = %s
                """,
                (framework_version_id,),
            )
            fw_row = cur.fetchone()
            if not fw_row:
                return None
            cur.execute(
                """
                SELECT r.code, r.title, COALESCE(rg.criteria_guide, '') AS criteria_guide
                  FROM requirement r
                  LEFT JOIN requirement_guide rg ON rg.requirement_id = r.id
                 WHERE r.framework_version_id = %s AND r.kind = 'standard'
                 ORDER BY r.code
                """,
                (framework_version_id,),
            )
            return fw_row["name"], list(cur.fetchall())

    def get_default_framework_version_id(self, disease_code: str | None = None) -> UUID | None:
        with get_connection(self.dsn) as conn, conn.cursor() as cur:
            if disease_code:
                cur.execute(
                    """
                    SELECT fv.id
                      FROM framework_version fv
                      JOIN framework f ON f.id = fv.framework_id
                     WHERE f.kind = 'disease_certification' AND f.code ILIKE %s
                     ORDER BY fv.created_at DESC LIMIT 1
                    """,
                    (f"%{disease_code}%",),
                )
                row = cur.fetchone()
                if row:
                    return row["id"]
            cur.execute(
                """
                SELECT fv.id
                  FROM framework_version fv
                  JOIN framework f ON f.id = fv.framework_id
                 WHERE f.kind = 'disease_certification'
                 ORDER BY fv.created_at DESC LIMIT 1
                """
            )
            row = cur.fetchone()
            return row["id"] if row else None

    def create_project(
        self,
        *,
        tenant_code: str,
        tenant_name: str,
        framework_version_id: UUID,
        disease_code: str,
        name: str,
        eval_period_start: date,
        eval_period_end: date,
        team_whitelist: list[str],
        default_template_storage_key: str | None,
    ) -> CertProjectRecord:
        if eval_period_end < eval_period_start:
            raise ValueError("eval_period_end 不可早於 eval_period_start")

        with get_connection(self.dsn) as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    INSERT INTO tenant (code, name) VALUES (%s, %s)
                    ON CONFLICT (code) DO UPDATE SET name = EXCLUDED.name
                    RETURNING id
                    """,
                    (tenant_code, tenant_name),
                )
                tenant_id = cur.fetchone()["id"]

                cur.execute(
                    """
                    INSERT INTO cert_project
                      (tenant_id, framework_version_id, disease_code, name,
                       eval_period_start, eval_period_end, team_whitelist, status)
                    VALUES (%s, %s, %s, %s, %s, %s, %s::jsonb, 'active')
                    RETURNING id
                    """,
                    (
                        tenant_id,
                        framework_version_id,
                        disease_code,
                        name,
                        eval_period_start,
                        eval_period_end,
                        json.dumps(team_whitelist, ensure_ascii=False),
                    ),
                )
                proj_id = cur.fetchone()["id"]

                cur.execute(
                    """
                    INSERT INTO self_assessment_template
                      (cert_project_id, name, is_builtin_default, storage_path, column_mapping)
                    VALUES (%s, '系統內建標準三欄式 .docx 自評表範本', true, %s,
                            '{"code_col":0,"criteria_col":1,"response_col":2}'::jsonb)
                    RETURNING id
                    """,
                    (proj_id, default_template_storage_key),
                )
                tpl_id = cur.fetchone()["id"]

                cur.execute(
                    "UPDATE cert_project SET default_template_id = %s WHERE id = %s",
                    (tpl_id, proj_id),
                )
            conn.commit()
        proj = self.get_project(proj_id)
        assert proj is not None
        return proj

    def get_project(self, project_id: UUID) -> CertProjectRecord | None:
        with get_connection(self.dsn) as conn, conn.cursor() as cur:
            cur.execute(
                """
                SELECT p.id, p.tenant_id, p.framework_version_id, f.name AS framework_name,
                       p.disease_code, p.name, p.eval_period_start, p.eval_period_end,
                       p.team_whitelist, p.default_template_id, sat.storage_path,
                       p.status, p.created_at
                  FROM cert_project p
                  JOIN framework_version fv ON fv.id = p.framework_version_id
                  JOIN framework f ON f.id = fv.framework_id
                  LEFT JOIN self_assessment_template sat ON sat.id = p.default_template_id
                 WHERE p.id = %s
                """,
                (project_id,),
            )
            r = cur.fetchone()
            if not r:
                return None
            return CertProjectRecord(
                id=r["id"],
                tenant_id=r["tenant_id"],
                framework_version_id=r["framework_version_id"],
                framework_name=r["framework_name"],
                disease_code=r["disease_code"],
                name=r["name"],
                eval_period_start=r["eval_period_start"],
                eval_period_end=r["eval_period_end"],
                team_whitelist=list(r["team_whitelist"] or []),
                default_template_id=r["default_template_id"],
                default_template_storage_key=r["storage_path"],
                status=r["status"],
                created_at=r["created_at"],
            )

    def get_checklist(self, project_id: UUID) -> list[ChecklistItemRecord]:
        with get_connection(self.dsn) as conn, conn.cursor() as cur:
            cur.execute(
                """
                SELECT s.code, s.title, s.is_mandatory, rg.pdca_expectations, rg.typical_evidence
                  FROM cert_project p
                  JOIN requirement s ON s.framework_version_id = p.framework_version_id AND s.kind = 'standard'
                  LEFT JOIN requirement ch ON ch.id = s.parent_id
                  LEFT JOIN requirement_guide rg ON rg.requirement_id = s.id
                 WHERE p.id = %s
                 ORDER BY COALESCE(ch.seq, 0), s.seq, s.code
                """,
                (project_id,),
            )
            rows = cur.fetchall()
            if not rows:
                if not self.get_project(project_id):
                    raise ValueError("專案不存在")
                return []
            items: list[ChecklistItemRecord] = []
            for r in rows:
                pdca = list(r["pdca_expectations"] or [])
                for label in r["typical_evidence"] or []:
                    items.append(
                        ChecklistItemRecord(
                            standard_code=r["code"],
                            standard_title=r["title"] or "",
                            is_mandatory=bool(r["is_mandatory"]),
                            expected_pdca=pdca,
                            item_label=str(label),
                        )
                    )
            return items

    def update_team_whitelist(self, project_id: UUID, whitelist: list[str]) -> CertProjectRecord:
        with get_connection(self.dsn) as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "UPDATE cert_project SET team_whitelist = %s::jsonb WHERE id = %s",
                    (json.dumps(whitelist, ensure_ascii=False), project_id),
                )
            conn.commit()
        proj = self.get_project(project_id)
        if not proj:
            raise ValueError("專案不存在")
        return proj

    def add_project_member(
        self,
        *,
        project_id: UUID,
        display_name: str,
        email: str,
        member_role: str,
        password_hash: str,
    ) -> ProjectMemberRecord:
        proj = self.get_project(project_id)
        if not proj:
            raise ValueError("專案不存在")
        norm_email = email.lower()
        with get_connection(self.dsn) as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    INSERT INTO person (tenant_id, display_name, email)
                    VALUES (%s, %s, %s)
                    ON CONFLICT (tenant_id, email) DO UPDATE SET display_name = EXCLUDED.display_name
                    RETURNING id
                    """,
                    (proj.tenant_id, display_name, norm_email),
                )
                person_id = cur.fetchone()["id"]
                cur.execute(
                    """
                    INSERT INTO cert_project_member (project_id, person_id, member_role, password_hash)
                    VALUES (%s, %s, %s, %s)
                    ON CONFLICT (project_id, person_id) DO UPDATE
                       SET member_role = EXCLUDED.member_role,
                           password_hash = EXCLUDED.password_hash
                    """,
                    (project_id, person_id, member_role, password_hash),
                )
            conn.commit()
        return ProjectMemberRecord(
            project_id=project_id,
            person_id=person_id,
            display_name=display_name,
            email=norm_email,
            member_role=member_role,
        )

    def get_member_with_password(self, project_id: UUID, email: str) -> tuple[ProjectMemberRecord, str | None] | None:
        with get_connection(self.dsn) as conn, conn.cursor() as cur:
            cur.execute(
                """
                SELECT m.project_id, m.person_id, p.display_name, p.email, m.member_role, m.password_hash
                  FROM cert_project_member m
                  JOIN person p ON p.id = m.person_id
                 WHERE m.project_id = %s AND LOWER(p.email) = LOWER(%s)
                """,
                (project_id, email),
            )
            r = cur.fetchone()
            if not r:
                return None
            return (
                ProjectMemberRecord(
                    project_id=r["project_id"],
                    person_id=r["person_id"],
                    display_name=r["display_name"],
                    email=r["email"],
                    member_role=r["member_role"],
                ),
                r["password_hash"],
            )

    def create_upload_link(
        self,
        *,
        project_id: UUID,
        token_hash: str,
        label: str,
        contributor_role: str,
        created_by: UUID | None,
        expires_at: datetime | None,
    ) -> UploadLinkRecord:
        with get_connection(self.dsn) as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    INSERT INTO project_upload_link
                      (project_id, token_hash, label, contributor_role, created_by, expires_at, is_active)
                    VALUES (%s, %s, %s, %s, %s, %s, true)
                    RETURNING id, project_id, token_hash, label, contributor_role, expires_at, is_active, created_at
                    """,
                    (project_id, token_hash, label, contributor_role, created_by, expires_at),
                )
                r = cur.fetchone()
            conn.commit()
        return UploadLinkRecord(**r)

    def list_upload_links(self, project_id: UUID) -> list[UploadLinkRecord]:
        with get_connection(self.dsn) as conn, conn.cursor() as cur:
            cur.execute(
                """
                SELECT id, project_id, token_hash, label, contributor_role, expires_at, is_active, created_at
                  FROM project_upload_link WHERE project_id = %s ORDER BY created_at DESC
                """,
                (project_id,),
            )
            return [UploadLinkRecord(**r) for r in cur.fetchall()]

    def get_upload_link_by_token_hash(self, token_hash: str) -> UploadLinkRecord | None:
        with get_connection(self.dsn) as conn, conn.cursor() as cur:
            cur.execute(
                """
                SELECT id, project_id, token_hash, label, contributor_role, expires_at, is_active, created_at
                  FROM project_upload_link WHERE token_hash = %s
                """,
                (token_hash,),
            )
            r = cur.fetchone()
            return UploadLinkRecord(**r) if r else None

    def _row_to_doc_profile(self, r: dict[str, Any]) -> DocProfileRecord:
        meta = r.get("metadata") or {}
        return DocProfileRecord(
            id=r["id"],
            cert_project_id=r["cert_project_id"],
            artifact_id=r["artifact_id"],
            artifact_version_id=r["artifact_version_id"],
            title=r["title"],
            original_filename=str(meta.get("original_filename", r["title"])),
            sha256=r["content_sha256"] or "",
            size_bytes=int(r["size_bytes"] or 0),
            storage_key=r["external_id"],
            mime_type=r["mime_type"] or "application/octet-stream",
            pdca_role=r["pdca_role"],
            version_lifecycle=r["version_lifecycle"],
            supersedes_artifact_id=r["supersedes_artifact_id"],
            has_image_only_pages=bool(r["has_image_only_pages"]),
            image_page_numbers=list(r["image_page_numbers"] or []),
            ocr_status=r["ocr_status"],
            contributor_role=r["contributor_role"],
            upload_link_id=r["upload_link_id"],
            primary_evidence_code=r["primary_evidence_code"] or "",
            summary=r["summary"],
            pii_masked_count=int(r["pii_masked_count"]),
            review_status=r["review_status"],
            chunk_count=int(r["chunk_count"]),
            created_at=r["created_at"],
        )

    _PROFILE_SELECT = """
        SELECT dp.id, dp.cert_project_id, av.artifact_id, dp.artifact_version_id,
               a.title, a.metadata, av.content_sha256, av.size_bytes, av.external_id, av.mime_type,
               dp.pdca_role, dp.version_lifecycle, dp.supersedes_artifact_id,
               dp.has_image_only_pages, dp.image_page_numbers, dp.ocr_status,
               dp.contributor_role, dp.upload_link_id, dp.primary_evidence_code,
               dp.summary, dp.pii_masked_count, dp.review_status, dp.created_at,
               (SELECT COUNT(*) FROM chunk c WHERE c.artifact_version_id = dp.artifact_version_id) AS chunk_count
          FROM doc_profile dp
          JOIN artifact_version av ON av.id = dp.artifact_version_id
          JOIN artifact a ON a.id = av.artifact_id
    """

    def find_version_by_sha256(self, project_id: UUID, sha256: str) -> DocProfileRecord | None:
        with get_connection(self.dsn) as conn, conn.cursor() as cur:
            cur.execute(
                self._PROFILE_SELECT + " WHERE dp.cert_project_id = %s AND av.content_sha256 = %s LIMIT 1",
                (project_id, sha256),
            )
            r = cur.fetchone()
            return self._row_to_doc_profile(r) if r else None

    def list_doc_profiles(self, project_id: UUID) -> list[DocProfileRecord]:
        with get_connection(self.dsn) as conn, conn.cursor() as cur:
            cur.execute(
                self._PROFILE_SELECT + " WHERE dp.cert_project_id = %s ORDER BY dp.created_at ASC",
                (project_id,),
            )
            return [self._row_to_doc_profile(r) for r in cur.fetchall()]

    def get_doc_profile(self, project_id: UUID, profile_id: UUID) -> DocProfileRecord | None:
        with get_connection(self.dsn) as conn, conn.cursor() as cur:
            cur.execute(
                self._PROFILE_SELECT + " WHERE dp.cert_project_id = %s AND dp.id = %s",
                (project_id, profile_id),
            )
            r = cur.fetchone()
            return self._row_to_doc_profile(r) if r else None

    def list_chunks_for_profile(self, project_id: UUID, profile_id: UUID) -> list[ChunkRecord]:
        with get_connection(self.dsn) as conn, conn.cursor() as cur:
            cur.execute(
                """
                SELECT c.id, c.seq, c.text, c.locator
                  FROM doc_profile dp
                  JOIN chunk c ON c.artifact_version_id = dp.artifact_version_id
                 WHERE dp.cert_project_id = %s AND dp.id = %s
                 ORDER BY c.seq ASC
                """,
                (project_id, profile_id),
            )
            rows = cur.fetchall()
            if not rows and not self.get_doc_profile(project_id, profile_id):
                raise ValueError("找不到指定文件")
            return [ChunkRecord(id=r["id"], seq=r["seq"], text=r["text"], locator=dict(r["locator"] or {})) for r in rows]

    def next_primary_evidence_code(self, project_id: UUID) -> str:
        with get_connection(self.dsn) as conn, conn.cursor() as cur:
            cur.execute(
                """
                SELECT COALESCE(MAX((regexp_match(primary_evidence_code, '^EV-(\\d+)$'))[1]::int), 0) + 1 AS next_num
                  FROM doc_profile
                 WHERE cert_project_id = %s
                """,
                (project_id,),
            )
            next_num = int(cur.fetchone()["next_num"])
        return f"EV-{next_num:03d}"

    def create_ingested_document(
        self,
        *,
        project_id: UUID,
        title: str,
        original_filename: str,
        storage_key: str,
        sha256: str,
        size_bytes: int,
        mime_type: str,
        chunks: list[ParsedChunk],
        has_image_only_pages: bool,
        image_page_numbers: list[int],
        ocr_status: str,
        contributor_role: str | None,
        upload_link_id: UUID | None,
        primary_evidence_code: str,
        pii_masked_count: int,
    ) -> DocProfileRecord:
        proj = self.get_project(project_id)
        if not proj:
            raise ValueError("專案不存在")

        with get_connection(self.dsn) as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    INSERT INTO storage_connector (tenant_id, kind, name)
                    VALUES (%s, 'builtin', '內建上傳')
                    ON CONFLICT (tenant_id, name) DO UPDATE SET status = 'active'
                    RETURNING id
                    """,
                    (proj.tenant_id,),
                )
                connector_id = cur.fetchone()["id"]

                cur.execute(
                    """
                    INSERT INTO artifact (tenant_id, kind, title, metadata)
                    VALUES (%s, 'other', %s, %s::jsonb)
                    RETURNING id
                    """,
                    (
                        proj.tenant_id,
                        title,
                        json.dumps({"original_filename": original_filename, "cert_project_id": str(project_id)}, ensure_ascii=False),
                    ),
                )
                art_id = cur.fetchone()["id"]

                cur.execute(
                    """
                    INSERT INTO artifact_version
                      (artifact_id, version_no, connector_id, external_id, content_sha256,
                       mime_type, size_bytes, source, extract_status)
                    VALUES (%s, 1, %s, %s, %s, %s, %s, 'upload', 'done')
                    RETURNING id
                    """,
                    (art_id, connector_id, storage_key, sha256, mime_type, size_bytes),
                )
                ver_id = cur.fetchone()["id"]

                for ch in chunks:
                    cur.execute(
                        """
                        INSERT INTO chunk (tenant_id, artifact_version_id, seq, text, locator)
                        VALUES (%s, %s, %s, %s, %s::jsonb)
                        """,
                        (proj.tenant_id, ver_id, ch.seq, ch.text, json.dumps(ch.locator, ensure_ascii=False)),
                    )

                cur.execute(
                    """
                    INSERT INTO doc_profile
                      (cert_project_id, artifact_version_id, pdca_role, version_lifecycle,
                       has_image_only_pages, image_page_numbers, ocr_status,
                       contributor_role, upload_link_id, primary_evidence_code,
                       pii_masked_count, review_status)
                    VALUES (%s, %s, 'unclassified', 'active', %s, %s::jsonb, %s, %s, %s, %s, %s, 'pending')
                    RETURNING id
                    """,
                    (
                        project_id,
                        ver_id,
                        has_image_only_pages,
                        json.dumps(image_page_numbers),
                        ocr_status,
                        contributor_role,
                        upload_link_id,
                        primary_evidence_code,
                        pii_masked_count,
                    ),
                )
                prof_id = cur.fetchone()["id"]
            conn.commit()

        rec = self.get_doc_profile(project_id, prof_id)
        assert rec is not None
        return rec

    def update_doc_lifecycle(
        self,
        project_id: UUID,
        profile_id: UUID,
        version_lifecycle: str,
        supersedes_artifact_id: UUID | None = None,
    ) -> DocProfileRecord:
        with get_connection(self.dsn) as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    UPDATE doc_profile
                       SET version_lifecycle = %s,
                           supersedes_artifact_id = %s
                     WHERE cert_project_id = %s AND id = %s
                    RETURNING id
                    """,
                    (version_lifecycle, supersedes_artifact_id, project_id, profile_id),
                )
                if not cur.fetchone():
                    raise ValueError("找不到指定文件")
            conn.commit()
        rec = self.get_doc_profile(project_id, profile_id)
        assert rec is not None
        return rec

    def add_manual_scan_summary(
        self,
        project_id: UUID,
        profile_id: UUID,
        summary_text: str,
    ) -> DocProfileRecord:
        proj = self.get_project(project_id)
        prof = self.get_doc_profile(project_id, profile_id)
        if not proj or not prof:
            raise ValueError("找不到指定專案或文件")
        with get_connection(self.dsn) as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT COALESCE(MAX(seq), 0) + 1 AS next_seq FROM chunk WHERE artifact_version_id = %s",
                    (prof.artifact_version_id,),
                )
                next_seq = int(cur.fetchone()["next_seq"])
                cur.execute(
                    """
                    INSERT INTO chunk (tenant_id, artifact_version_id, seq, text, locator)
                    VALUES (%s, %s, %s, %s, %s::jsonb)
                    """,
                    (
                        proj.tenant_id,
                        prof.artifact_version_id,
                        next_seq,
                        summary_text,
                        json.dumps({"kind": "manual_scan_summary", "pages": prof.image_page_numbers}),
                    ),
                )
                cur.execute(
                    """
                    UPDATE doc_profile
                       SET summary = %s,
                           ocr_status = 'manual_summarized'
                     WHERE cert_project_id = %s AND id = %s
                    """,
                    (summary_text, project_id, profile_id),
                )
            conn.commit()
        rec = self.get_doc_profile(project_id, profile_id)
        assert rec is not None
        return rec

    def append_audit_log(
        self,
        *,
        tenant_id: UUID | None,
        actor_person_id: UUID | None,
        actor_kind: str,
        action: str,
        entity_type: str,
        entity_id: UUID | None,
        diff: dict[str, Any],
    ) -> AuditLogRecord:
        with get_connection(self.dsn) as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    INSERT INTO audit_log (tenant_id, actor_person_id, actor_kind, action, entity_type, entity_id, diff)
                    VALUES (%s, %s, %s, %s, %s, %s, %s::jsonb)
                    RETURNING id, tenant_id, actor_person_id, actor_kind, action, entity_type, entity_id, diff, at
                    """,
                    (
                        tenant_id,
                        actor_person_id,
                        actor_kind,
                        action,
                        entity_type,
                        entity_id,
                        json.dumps(diff, ensure_ascii=False, default=str),
                    ),
                )
                r = cur.fetchone()
            conn.commit()
        return AuditLogRecord(**r)

    def list_audit_logs(self, entity_id: UUID | None = None) -> list[AuditLogRecord]:
        with get_connection(self.dsn) as conn, conn.cursor() as cur:
            if entity_id is not None:
                cur.execute(
                    """
                    SELECT id, tenant_id, actor_person_id, actor_kind, action, entity_type, entity_id, diff, at
                      FROM audit_log WHERE entity_id = %s ORDER BY id ASC
                    """,
                    (entity_id,),
                )
            else:
                cur.execute(
                    """
                    SELECT id, tenant_id, actor_person_id, actor_kind, action, entity_type, entity_id, diff, at
                      FROM audit_log ORDER BY id ASC
                    """
                )
            return [AuditLogRecord(**r) for r in cur.fetchall()]
