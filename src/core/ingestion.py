"""專案管理、雙後端持久化與多格式文件攝取協調服務。"""

from __future__ import annotations

import uuid
from typing import Any, Protocol

from src.adapters.parsers import DocxComment, OcrProvider, ParsedDocument, parse_document_bytes
from src.adapters.pg_repository import PgProjectStore
from src.adapters.storage import LocalContentAddressedStorage, StoredBlob
from src.ai.tasks import DeterministicHashEmbeddingGateway, EmbeddingGateway
from src.core.config import Settings
from src.core.domain_pack import DomainPack, DomainPackRegistry, load_domain_pack, load_domain_pack_registry
from src.core.models import (
    ActionItemRecord,
    AiRunRecord,
    ArtifactLinkRecord,
    ArtifactPlacementRecord,
    AuditLogEntryRecord,
    CertProjectRecord,
    DeliverableRole,
    DocProfileRecord,
    EmbeddedMediaRecord,
    FindingRecord,
    HumanReviewRecord,
    IngestedArtifactRecord,
    MASTER_ROLES,
    MetricFactRecord,
    PlaceholderReferenceRecord,
    ProjectMemberRecord,
    SelfAssessmentDraftRecord,
    StoredChunkRecord,
    TracerQuestionRecord,
)
from src.core.pii_masker import mask_chunk_pii
from src.core.ssot_diff import ExistingMasterSnapshot, SsotEvaluation, evaluate_ssot_status

_ROLE_TO_ARTIFACT_KIND: dict[str, str] = {
    "self_assessment": "report",
    "plan": "plan",
    "presentation": "report",
    "sop_registry": "policy",
    "evidence": "record",
}


class ProjectRepository(Protocol):
    """專案與完整認證圖譜儲存庫抽象介面（支援記憶體與 PostgreSQL）。"""

    def create_project(self, project: CertProjectRecord) -> CertProjectRecord: ...
    def list_projects(self) -> list[CertProjectRecord]: ...
    def get_project(self, project_id: str) -> CertProjectRecord | None: ...
    def save_ingested_artifact(
        self, project_id: str, record: IngestedArtifactRecord, activate_master: bool
    ) -> None: ...
    def save_ai_run(self, project_id: str, run: AiRunRecord) -> None: ...
    def upsert_doc_profile(self, project_id: str, profile: DocProfileRecord) -> None: ...
    def upsert_placement(self, project_id: str, placement: ArtifactPlacementRecord) -> None: ...
    def upsert_link(self, project_id: str, link: ArtifactLinkRecord) -> None: ...
    def upsert_placeholder(self, project_id: str, placeholder: PlaceholderReferenceRecord) -> None: ...
    def replace_artifact_metrics(
        self, project_id: str, artifact_version_id: str, metrics: list[MetricFactRecord]
    ) -> None: ...
    def replace_ai_findings(self, project_id: str, findings: list[FindingRecord]) -> None: ...
    def save_finding(self, project_id: str, finding: FindingRecord) -> None: ...
    def save_action_item(self, project_id: str, action: ActionItemRecord) -> None: ...
    def upsert_draft(self, project_id: str, draft: SelfAssessmentDraftRecord) -> None: ...
    def replace_artifact_embedded_media(
        self, project_id: str, artifact_version_id: str, items: list[EmbeddedMediaRecord]
    ) -> None: ...
    def update_embedded_media_binding(
        self,
        *,
        project_id: str,
        media_id: str,
        source_artifact_id: str | None,
        binding_status: str,
    ) -> None: ...
    def replace_tracer_questions(
        self, project_id: str, questions: list[TracerQuestionRecord]
    ) -> None: ...
    def upsert_project_member(
        self, project_id: str, member: ProjectMemberRecord
    ) -> ProjectMemberRecord: ...
    def append_audit_log(
        self, project_id: str, entry: AuditLogEntryRecord
    ) -> None: ...
    def record_human_review(
        self,
        *,
        project_id: str,
        subject_type: str,
        subject_id: str,
        verdict: str,
        comment: str,
        new_review_status: str,
    ) -> None: ...


class InMemoryProjectRepository:
    """執行期輕量測試與無資料庫模式之記憶體儲存庫。"""

    def __init__(self) -> None:
        self._projects: dict[str, CertProjectRecord] = {}

    def create_project(self, project: CertProjectRecord) -> CertProjectRecord:
        self._projects[project.project_id] = project
        return project

    def list_projects(self) -> list[CertProjectRecord]:
        return list(self._projects.values())

    def get_project(self, project_id: str) -> CertProjectRecord | None:
        return self._projects.get(project_id)

    def _require(self, project_id: str) -> CertProjectRecord:
        proj = self._projects.get(project_id)
        if not proj:
            raise KeyError(f"找不到認證專案: {project_id}")
        return proj

    def save_ingested_artifact(
        self, project_id: str, record: IngestedArtifactRecord, activate_master: bool
    ) -> None:
        project = self._require(project_id)
        if activate_master:
            for art in project.artifacts:
                if art.deliverable_role == record.deliverable_role:
                    art.is_active_master = False
        project.artifacts.append(record)

    def save_ai_run(self, project_id: str, run: AiRunRecord) -> None:
        self._require(project_id).ai_runs.append(run)

    def upsert_doc_profile(self, project_id: str, profile: DocProfileRecord) -> None:
        proj = self._require(project_id)
        for idx, existing in enumerate(proj.doc_profiles):
            if existing.artifact_version_id == profile.artifact_version_id:
                proj.doc_profiles[idx] = profile
                return
        proj.doc_profiles.append(profile)

    def upsert_placement(self, project_id: str, placement: ArtifactPlacementRecord) -> None:
        proj = self._require(project_id)
        for idx, existing in enumerate(proj.placements):
            if existing.artifact_id == placement.artifact_id and existing.requirement_code == placement.requirement_code:
                proj.placements[idx] = placement
                return
        proj.placements.append(placement)

    def upsert_link(self, project_id: str, link: ArtifactLinkRecord) -> None:
        proj = self._require(project_id)
        for idx, existing in enumerate(proj.links):
            if (
                existing.from_artifact_id == link.from_artifact_id
                and existing.to_artifact_id == link.to_artifact_id
                and existing.relation == link.relation
            ):
                proj.links[idx] = link
                return
        proj.links.append(link)

    def upsert_placeholder(self, project_id: str, placeholder: PlaceholderReferenceRecord) -> None:
        proj = self._require(project_id)
        for existing in proj.placeholders:
            if existing.ref_kind == placeholder.ref_kind and existing.ref_key == placeholder.ref_key:
                merged = sorted(set(existing.referenced_requirement_codes + placeholder.referenced_requirement_codes))
                existing.referenced_requirement_codes = merged
                if placeholder.status == "resolved":
                    existing.status = "resolved"
                    existing.resolved_artifact_id = placeholder.resolved_artifact_id
                return
        proj.placeholders.append(placeholder)

    def replace_artifact_metrics(
        self, project_id: str, artifact_version_id: str, metrics: list[MetricFactRecord]
    ) -> None:
        proj = self._require(project_id)
        proj.metrics = [m for m in proj.metrics if m.artifact_version_id != artifact_version_id] + metrics

    def replace_ai_findings(self, project_id: str, findings: list[FindingRecord]) -> None:
        proj = self._require(project_id)
        proj.findings = [f for f in proj.findings if f.source_type != "ai_audit"] + findings

    def save_finding(self, project_id: str, finding: FindingRecord) -> None:
        proj = self._require(project_id)
        for idx, existing in enumerate(proj.findings):
            if existing.finding_id == finding.finding_id:
                proj.findings[idx] = finding
                return
        proj.findings.append(finding)

    def save_action_item(self, project_id: str, action: ActionItemRecord) -> None:
        proj = self._require(project_id)
        for idx, existing in enumerate(proj.actions):
            if existing.action_id == action.action_id:
                proj.actions[idx] = action
                break
        else:
            proj.actions.append(action)

        # 模擬 DB trigger：MVE 驗證完成時自動標記受影響自評草稿待更新
        if action.status in {"done", "verified"}:
            finding = next((f for f in proj.findings if f.finding_id == action.finding_id), None)
            if finding and finding.affected_requirement_codes:
                action.sync_draft_status = "pending_draft_update"
                for d in proj.drafts:
                    if d.requirement_code in finding.affected_requirement_codes:
                        d.needs_resync_from_mve = True

    def upsert_draft(self, project_id: str, draft: SelfAssessmentDraftRecord) -> None:
        proj = self._require(project_id)
        for idx, existing in enumerate(proj.drafts):
            if existing.requirement_code == draft.requirement_code:
                proj.drafts[idx] = draft
                return
        proj.drafts.append(draft)

    def replace_artifact_embedded_media(
        self, project_id: str, artifact_version_id: str, items: list[EmbeddedMediaRecord]
    ) -> None:
        proj = self._require(project_id)
        proj.embedded_media = [
            m for m in proj.embedded_media if m.artifact_version_id != artifact_version_id
        ]
        proj.embedded_media.extend(items)

    def update_embedded_media_binding(
        self,
        *,
        project_id: str,
        media_id: str,
        source_artifact_id: str | None,
        binding_status: str,
    ) -> None:
        proj = self._require(project_id)
        for m in proj.embedded_media:
            if m.media_id == media_id:
                m.source_artifact_id = source_artifact_id
                m.binding_status = binding_status  # type: ignore[assignment]
                return

    def replace_tracer_questions(
        self, project_id: str, questions: list[TracerQuestionRecord]
    ) -> None:
        proj = self._require(project_id)
        proj.tracer_questions = list(questions)

    def upsert_project_member(
        self, project_id: str, member: ProjectMemberRecord
    ) -> ProjectMemberRecord:
        proj = self._require(project_id)
        for idx, existing in enumerate(proj.members):
            if (member.email and existing.email == member.email) or existing.person_id == member.person_id:
                proj.members[idx] = ProjectMemberRecord(
                    person_id=existing.person_id,
                    display_name=member.display_name,
                    email=member.email,
                    project_role=member.project_role,
                    joined_at=existing.joined_at,
                )
                return proj.members[idx]
        proj.members.append(member)
        return member

    def append_audit_log(self, project_id: str, entry: AuditLogEntryRecord) -> None:
        proj = self._require(project_id)
        proj.audit_logs.insert(0, entry)

    def record_human_review(
        self,
        *,
        project_id: str,
        subject_type: str,
        subject_id: str,
        verdict: str,
        comment: str,
        new_review_status: str,
    ) -> None:
        proj = self._require(project_id)
        proj.human_reviews.append(
            HumanReviewRecord(
                review_id=str(uuid.uuid4()),
                subject_type=subject_type,
                subject_id=subject_id,
                verdict=verdict,  # type: ignore[arg-type]
                comment=comment,
            )
        )
        if subject_type == "artifact_requirement":
            for pl in proj.placements:
                if pl.edge_id == subject_id:
                    pl.review_status = new_review_status  # type: ignore[assignment]
        elif subject_type == "artifact_link":
            for lk in proj.links:
                if lk.edge_id == subject_id:
                    lk.review_status = new_review_status  # type: ignore[assignment]
        elif subject_type == "doc_profile":
            for dp in proj.doc_profiles:
                if dp.profile_id == subject_id:
                    dp.review_status = new_review_status  # type: ignore[assignment]


class PostgresProjectRepository:
    """PostgreSQL 16 + pgvector 持久化儲存庫實作（支援多疾病領域套件與延遲初始化連線）。"""

    def __init__(
        self,
        store: PgProjectStore,
        domain_pack: DomainPack,
        pack_registry: DomainPackRegistry | None = None,
    ) -> None:
        self.store = store
        self.domain_pack = domain_pack
        self.pack_registry = pack_registry
        self._tenant_id: str | None = None
        self._connector_id: str | None = None
        self._pack_cache: dict[str, tuple[str, dict[str, str]]] = {}
        self._project_diseases: dict[str, str] = {}

    def _resolve_pack(self, disease_code: str | None = None) -> DomainPack:
        if self.pack_registry:
            return self.pack_registry.resolve(disease_code)
        return self.domain_pack

    def _ensure_ready(self, disease_code: str | None = None) -> tuple[str, str, str, dict[str, str]]:
        pack = self._resolve_pack(disease_code)
        if self._tenant_id and self._connector_id and pack.code in self._pack_cache:
            fv_id, req_map = self._pack_cache[pack.code]
            return self._tenant_id, self._connector_id, fv_id, req_map

        standards_payload = [
            {
                "code": s.code,
                "title": s.title,
                "chapter_code": s.chapter_code,
                "chapter_title": s.chapter_title,
                "section_code": s.section_code,
                "section_title": s.section_title,
                "is_mandatory": s.is_mandatory,
                "criteria_guide": s.criteria_guide,
                "expected_pdca": s.expected_pdca,
                "care_settings": s.care_settings,
                "typical_evidence": s.typical_evidence,
                "cross_check_hints": s.cross_check_hints,
            }
            for s in pack.standards
        ]
        tenant_id, connector_id, fv_id, req_map = self.store.ensure_domain_pack_and_defaults(
            tenant_code="demo",
            tenant_name="示範醫院",
            framework_code=pack.code,
            framework_name=pack.name,
            publisher=pack.publisher,
            kind=pack.kind,
            text_policy=pack.text_policy,
            version_label=pack.version_label,
            standards=standards_payload,
        )
        self._tenant_id = tenant_id
        self._connector_id = connector_id
        self._pack_cache[pack.code] = (fv_id, req_map)
        return tenant_id, connector_id, fv_id, req_map

    def _ensure_project_ready(self, project_id: str) -> tuple[str, str, str, dict[str, str]]:
        d_code = self._project_diseases.get(project_id)
        if not d_code:
            row = self.store.fetch_project_detail(project_id)
            if row:
                d_code = row["disease_code"]
                self._project_diseases[project_id] = d_code
        return self._ensure_ready(d_code)

    def create_project(self, project: CertProjectRecord) -> CertProjectRecord:
        self._project_diseases[project.project_id] = project.disease_code
        tenant_id, _, fv_id, _ = self._ensure_ready(project.disease_code)
        self.store.insert_project(
            project_id=project.project_id,
            tenant_id=tenant_id,
            framework_version_id=fv_id,
            disease_code=project.disease_code,
            code=project.code,
            name=project.name,
            data_cutoff_label=project.data_cutoff_label,
            institutional_profile=project.institutional_profile,
            page_limit_per_clause=project.page_limit_per_clause,
        )
        return project

    def list_projects(self) -> list[CertProjectRecord]:
        tenant_id, _, _, _ = self._ensure_ready()
        rows = self.store.fetch_projects(tenant_id)
        results: list[CertProjectRecord] = []
        for r in rows:
            placeholder_arts = [
                IngestedArtifactRecord(
                    artifact_id=str(i),
                    filename="",
                    deliverable_role="evidence",
                    is_active_master=False,
                    blob=StoredBlob(sha256="", size_bytes=0, relative_path="", deduplicated=False),
                    content_fingerprint="",
                    ssot_evaluation=SsotEvaluation(status="new_master", warning=None, matched_artifact_id=None, matched_filename=None),
                    total_pii_masked=0,
                    pii_counts_by_type={},
                    detected_clauses=[],
                    docx_comments=[],
                    embedded_media_count=0,
                    chunks=[],
                )
                for i in range(r["artifacts_count"])
            ]
            results.append(
                CertProjectRecord(
                    project_id=r["project_id"],
                    code=r["code"],
                    name=r["name"],
                    disease_code=r["disease_code"],
                    data_cutoff_label=r["data_cutoff_label"],
                    institutional_profile=r["institutional_profile"] or {},
                    page_limit_per_clause=r["page_limit_per_clause"],
                    created_at=r["created_at"],
                    artifacts=placeholder_arts,
                )
            )
        return results

    def get_project(self, project_id: str) -> CertProjectRecord | None:
        try:
            uuid.UUID(project_id)
        except ValueError:
            return None

        row = self.store.fetch_project_detail(project_id)
        if not row:
            return None

        artifacts: list[IngestedArtifactRecord] = []
        for a in row["artifacts"]:
            meta = a.get("metadata") or {}
            comments = [
                DocxComment(
                    comment_id=str(c.get("id", "")),
                    author=str(c.get("author", "")),
                    date=str(c.get("date", "")),
                    text=str(c.get("text", "")),
                )
                for c in meta.get("docx_comments", [])
            ]
            chunks = [
                StoredChunkRecord(
                    seq=ch["seq"],
                    masked_text=ch["masked_text"],
                    locator=ch["locator"] or {},
                    pii_masked_count=0,
                    chunk_id=ch["chunk_id"],
                )
                for ch in a.get("chunks", [])
            ]
            artifacts.append(
                IngestedArtifactRecord(
                    artifact_id=a["artifact_id"],
                    artifact_version_id=a["artifact_version_id"],
                    filename=a["filename"],
                    deliverable_role=a["deliverable_role"],
                    is_active_master=a["is_active_master"],
                    blob=StoredBlob(
                        sha256=a["content_sha256"] or "",
                        size_bytes=a["size_bytes"] or 0,
                        relative_path=a["external_path"] or "",
                        deduplicated=bool(meta.get("deduplicated", False)),
                    ),
                    content_fingerprint=a["content_fingerprint"] or "",
                    ssot_evaluation=SsotEvaluation(
                        status=meta.get("ssot_status", "new_master"),
                        warning=meta.get("ssot_warning"),
                        matched_artifact_id=meta.get("matched_artifact_id"),
                        matched_filename=meta.get("matched_filename"),
                        diff_preview=list(meta.get("diff_preview", [])),
                    ),
                    total_pii_masked=int(meta.get("total_pii_masked", 0)),
                    pii_counts_by_type=dict(meta.get("pii_counts_by_type", {})),
                    detected_clauses=list(meta.get("detected_clauses", [])),
                    docx_comments=comments,
                    embedded_media_count=int(meta.get("embedded_media_count", 0)),
                    chunks=chunks,
                    mime_type=a.get("mime_type") or "application/octet-stream",
                    created_at=a["created_at"],
                )
            )

        doc_profiles = [
            DocProfileRecord(
                profile_id=dp["profile_id"],
                artifact_version_id=dp["artifact_version_id"],
                artifact_id=dp["artifact_id"],
                pdca_role=dp["pdca_role"],
                care_stage=dp["care_stage"],
                care_settings=list(dp["care_settings"] or []),
                period_label=dp["period_label"],
                last_substantive_revision_date=dp["last_substantive_revision_date"],
                summary=dp["summary"],
                pii_masked_count=dp["pii_masked_count"],
                review_status=dp["review_status"],
                ai_run_id=dp["ai_run_id"],
            )
            for dp in row.get("doc_profiles", [])
        ]

        placements = [
            ArtifactPlacementRecord(
                edge_id=pl["edge_id"],
                artifact_id=pl["artifact_id"],
                requirement_code=pl["requirement_code"],
                coverage_level=pl["coverage_level"],
                rationale="",
                origin=pl["origin"],
                review_status=pl["review_status"],
                citations=list(pl.get("citations", [])),
            )
            for pl in row.get("placements", [])
        ]

        links = [
            ArtifactLinkRecord(
                edge_id=lk["edge_id"],
                from_artifact_id=lk["from_artifact_id"],
                to_artifact_id=lk["to_artifact_id"],
                relation=lk["relation"],
                origin=lk["origin"],
                review_status=lk["review_status"],
                citations=list(lk.get("citations", [])),
            )
            for lk in row.get("links", [])
        ]

        placeholders = [
            PlaceholderReferenceRecord(
                placeholder_id=ph["placeholder_id"],
                ref_kind=ph["ref_kind"],
                ref_key=ph["ref_key"],
                inferred_owner_unit=ph["inferred_owner_unit"],
                referenced_requirement_codes=list(ph["referenced_requirement_codes"] or []),
                source_artifact_version_id=ph["source_artifact_version_id"],
                source_chunk_id=ph["source_chunk_id"],
                resolved_artifact_id=ph["resolved_artifact_id"],
                status=ph["status"],
            )
            for ph in row.get("placeholders", [])
        ]

        metrics = [
            MetricFactRecord(
                fact_id=m["fact_id"],
                artifact_version_id=m["artifact_version_id"],
                requirement_code=m["requirement_code"],
                chunk_id=m["chunk_id"],
                fact_category=m["fact_category"],
                metric_key=m["metric_key"],
                care_setting=m["care_setting"],
                numerator=m["numerator"],
                denominator=m["denominator"],
                value_numeric=m["value_numeric"],
                value_text=m["value_text"],
                unit=m["unit"],
                threshold_text=m["threshold_text"],
                period_label=m["period_label"],
                arithmetic_valid=m["arithmetic_valid"],
                review_status=m["review_status"],
            )
            for m in row.get("metrics", [])
        ]

        findings = [
            FindingRecord(
                finding_id=f["finding_id"],
                source_type=f["source_type"],
                kind=f["kind"],
                requirement_code=f["requirement_code"],
                affected_requirement_codes=list(f["affected_requirement_codes"] or []),
                find_summary=f["find_summary"],
                explanation=f["explanation"],
                grade=f["grade"],
                citations=list(f["citations"] or []),
                status=f["status"],
                ai_run_id=f["ai_run_id"],
            )
            for f in row.get("findings", [])
        ]

        actions = [
            ActionItemRecord(
                action_id=ac["action_id"],
                finding_id=ac["finding_id"],
                title=ac["title"],
                mve_spec=ac["mve_spec"],
                due_date=ac["due_date"],
                status=ac["status"],
                verification_artifact_version_id=ac["verification_artifact_version_id"],
                sync_draft_status=ac["sync_draft_status"],
            )
            for ac in row.get("actions", [])
        ]

        drafts = [
            SelfAssessmentDraftRecord(
                draft_id=dr["draft_id"],
                requirement_code=dr["requirement_code"],
                mode=dr["mode"],
                baseline_text=dr["baseline_text"],
                draft_text=dr["draft_text"],
                missing_evidence_markers=list(dr["missing_evidence_markers"] or []),
                citations=list(dr.get("citations", [])),
                rendered_page_count=dr["rendered_page_count"],
                layout_gate_status=dr["layout_gate_status"],
                needs_resync_from_mve=dr["needs_resync_from_mve"],
                human_status=dr["human_status"],
                export_version=dr["export_version"],
                ai_run_id=dr["ai_run_id"],
            )
            for dr in row.get("drafts", [])
        ]

        self._project_diseases[row["project_id"]] = row["disease_code"]
        embedded_media = [
            EmbeddedMediaRecord(
                media_id=em["media_id"],
                artifact_id=em["artifact_id"],
                artifact_version_id=em["artifact_version_id"],
                filename=em["filename"] or "",
                deliverable_role=(em.get("deliverable_role") or "evidence"),  # type: ignore[arg-type]
                media_path=em["media_path"],
                media_sha256=em["media_sha256"],
                mime_type=em["mime_type"],
                size_bytes=em["size_bytes"],
                clause_code=em.get("clause_code"),
                locator=dict(em.get("locator") or {}),
                caption_text=em.get("caption_text") or "",
                source_artifact_id=em.get("source_artifact_id"),
                binding_status=em["binding_status"],
            )
            for em in row.get("embedded_media", [])
        ]
        tracer_questions = [
            TracerQuestionRecord(
                tracer_id=tq["tracer_id"],
                journey_stage=tq["journey_stage"],
                target_role=tq["target_role"],
                weakness_trigger=tq["weakness_trigger"],
                clause_codes=list(tq.get("clause_codes") or []),
                question_text=tq["question_text"],
                expected_evidence=tq["expected_evidence"],
                remediation_tip=tq["remediation_tip"],
                citations=list(tq.get("citations") or []),
                ai_run_id=tq.get("ai_run_id"),
            )
            for tq in row.get("tracer_questions", [])
        ]
        members = [
            ProjectMemberRecord(
                person_id=mb["person_id"],
                display_name=mb["display_name"],
                email=mb.get("email") or "",
                project_role=mb["project_role"],
                joined_at=mb["joined_at"],
            )
            for mb in row.get("members", [])
        ]
        audit_logs = [
            AuditLogEntryRecord(
                log_id=al["log_id"],
                actor_kind=al["actor_kind"],
                actor_name=al.get("actor_name") or al["actor_kind"],
                action=al["action"],
                entity_type=al["entity_type"],
                entity_id=al.get("entity_id"),
                diff=dict(al.get("diff") or {}),
                at=al["at"],
            )
            for al in row.get("audit_logs", [])
        ]

        return CertProjectRecord(
            project_id=row["project_id"],
            code=row["code"],
            name=row["name"],
            disease_code=row["disease_code"],
            data_cutoff_label=row["data_cutoff_label"],
            institutional_profile=row["institutional_profile"] or {},
            page_limit_per_clause=row["page_limit_per_clause"],
            created_at=row["created_at"],
            artifacts=artifacts,
            doc_profiles=doc_profiles,
            placements=placements,
            links=links,
            placeholders=placeholders,
            metrics=metrics,
            findings=findings,
            actions=actions,
            drafts=drafts,
            embedded_media=embedded_media,
            tracer_questions=tracer_questions,
            members=members,
            audit_logs=audit_logs,
        )

    def save_ingested_artifact(
        self, project_id: str, record: IngestedArtifactRecord, activate_master: bool
    ) -> None:
        metadata = {
            "ssot_status": record.ssot_evaluation.status,
            "ssot_warning": record.ssot_evaluation.warning,
            "matched_artifact_id": record.ssot_evaluation.matched_artifact_id,
            "matched_filename": record.ssot_evaluation.matched_filename,
            "diff_preview": record.ssot_evaluation.diff_preview,
            "total_pii_masked": record.total_pii_masked,
            "pii_counts_by_type": record.pii_counts_by_type,
            "detected_clauses": record.detected_clauses,
            "docx_comments": [
                {"id": c.comment_id, "author": c.author, "date": c.date, "text": c.text}
                for c in record.docx_comments
            ],
            "embedded_media_count": record.embedded_media_count,
            "deduplicated": record.blob.deduplicated,
        }
        chunks_payload = [
            {
                "chunk_id": ch.chunk_id,
                "seq": ch.seq,
                "masked_text": ch.masked_text,
                "locator": ch.locator,
                "embedding": ch.embedding,
                "embedding_model": ch.embedding_model,
            }
            for ch in record.chunks
        ]
        tenant_id, connector_id, _, _ = self._ensure_ready()
        self.store.persist_ingested_artifact(
            tenant_id=tenant_id,
            connector_id=connector_id,
            project_id=project_id,
            artifact_id=record.artifact_id,
            artifact_version_id=record.artifact_version_id,
            filename=record.filename,
            artifact_kind=_ROLE_TO_ARTIFACT_KIND.get(record.deliverable_role, "other"),
            deliverable_role=record.deliverable_role,
            will_activate=activate_master,
            mime_type=record.mime_type,
            size_bytes=record.blob.size_bytes,
            raw_sha256=record.blob.sha256,
            blob_relative_path=record.blob.relative_path,
            content_fingerprint=record.content_fingerprint,
            metadata=metadata,
            chunks=chunks_payload,
        )

    def save_ai_run(self, project_id: str, run: AiRunRecord) -> None:
        tenant_id, _, _, _ = self._ensure_ready()
        self.store.save_ai_run(
            tenant_id=tenant_id,
            run={
                "ai_run_id": run.ai_run_id,
                "task": run.task,
                "model_provider": run.model_provider,
                "model_name": run.model_name,
                "prompt_version": run.prompt_version,
                "input_sha256": run.input_sha256,
                "output": run.output,
                "status": run.status,
                "latency_ms": run.latency_ms,
                "tokens_in": run.tokens_in,
                "tokens_out": run.tokens_out,
            },
        )

    def upsert_doc_profile(self, project_id: str, profile: DocProfileRecord) -> None:
        self._ensure_ready()
        self.store.upsert_doc_profile(
            project_id=project_id,
            profile={
                "profile_id": profile.profile_id,
                "artifact_version_id": profile.artifact_version_id,
                "pdca_role": profile.pdca_role,
                "care_stage": profile.care_stage,
                "care_settings": profile.care_settings,
                "period_label": profile.period_label,
                "last_substantive_revision_date": profile.last_substantive_revision_date,
                "summary": profile.summary,
                "pii_masked_count": profile.pii_masked_count,
                "review_status": profile.review_status,
                "ai_run_id": profile.ai_run_id,
            },
        )

    def upsert_placement(self, project_id: str, placement: ArtifactPlacementRecord) -> None:
        _, _, _, req_map = self._ensure_project_ready(project_id)
        req_id = req_map.get(placement.requirement_code)
        if not req_id:
            return
        self.store.upsert_placement(
            project_id=project_id,
            req_id=req_id,
            placement={
                "edge_id": placement.edge_id,
                "artifact_id": placement.artifact_id,
                "origin": placement.origin,
                "review_status": placement.review_status,
                "coverage_level": placement.coverage_level,
                "citations": placement.citations,
            },
        )

    def upsert_link(self, project_id: str, link: ArtifactLinkRecord) -> None:
        self._ensure_project_ready(project_id)
        self.store.upsert_artifact_link(
            project_id=project_id,
            link={
                "edge_id": link.edge_id,
                "from_artifact_id": link.from_artifact_id,
                "to_artifact_id": link.to_artifact_id,
                "relation": link.relation,
                "origin": link.origin,
                "review_status": link.review_status,
                "citations": link.citations,
            },
        )

    def upsert_placeholder(self, project_id: str, placeholder: PlaceholderReferenceRecord) -> None:
        _, _, _, req_map = self._ensure_project_ready(project_id)
        req_ids = [req_map[c] for c in placeholder.referenced_requirement_codes if c in req_map]
        self.store.upsert_placeholder(
            project_id=project_id,
            req_ids=req_ids,
            ph={
                "placeholder_id": placeholder.placeholder_id,
                "source_artifact_version_id": placeholder.source_artifact_version_id,
                "source_chunk_id": placeholder.source_chunk_id,
                "ref_kind": placeholder.ref_kind,
                "ref_key": placeholder.ref_key,
                "inferred_owner_unit": placeholder.inferred_owner_unit,
                "resolved_artifact_id": placeholder.resolved_artifact_id,
                "status": placeholder.status,
            },
        )

    def replace_artifact_metrics(
        self, project_id: str, artifact_version_id: str, metrics: list[MetricFactRecord]
    ) -> None:
        _, _, _, req_map = self._ensure_project_ready(project_id)
        payload = [
            {
                "fact_id": m.fact_id,
                "requirement_id": req_map.get(m.requirement_code or ""),
                "chunk_id": m.chunk_id,
                "fact_category": m.fact_category,
                "metric_key": m.metric_key,
                "care_setting": m.care_setting,
                "numerator": m.numerator,
                "denominator": m.denominator,
                "value_numeric": m.value_numeric,
                "value_text": m.value_text,
                "unit": m.unit,
                "threshold_text": m.threshold_text,
                "period_label": m.period_label,
                "arithmetic_valid": m.arithmetic_valid,
                "review_status": m.review_status,
            }
            for m in metrics
        ]
        self.store.replace_artifact_metrics(
            project_id=project_id, artifact_version_id=artifact_version_id, metrics=payload
        )

    def replace_ai_findings(self, project_id: str, findings: list[FindingRecord]) -> None:
        self._ensure_ready()
        self.store.clear_ai_findings(project_id=project_id)
        for f in findings:
            self.save_finding(project_id, f)

    def save_finding(self, project_id: str, finding: FindingRecord) -> None:
        tenant_id, _, _, req_map = self._ensure_project_ready(project_id)
        req_id = req_map.get(finding.requirement_code or "")
        aff_ids = [req_map[c] for c in finding.affected_requirement_codes if c in req_map]
        self.store.save_finding(
            tenant_id=tenant_id,
            project_id=project_id,
            finding={
                "finding_id": finding.finding_id,
                "source_type": finding.source_type,
                "kind": finding.kind,
                "requirement_id": req_id,
                "affected_requirement_ids": aff_ids,
                "find_summary": finding.find_summary,
                "explanation": finding.explanation,
                "grade": finding.grade,
                "citations": finding.citations,
                "ai_run_id": finding.ai_run_id,
                "status": finding.status,
            },
        )

    def save_action_item(self, project_id: str, action: ActionItemRecord) -> None:
        tenant_id, _, _, _ = self._ensure_ready()
        self.store.save_action_item(
            tenant_id=tenant_id,
            project_id=project_id,
            action={
                "action_id": action.action_id,
                "finding_id": action.finding_id,
                "title": action.title,
                "mve_spec": action.mve_spec,
                "due_date": action.due_date,
                "status": action.status,
                "verification_artifact_version_id": action.verification_artifact_version_id,
            },
        )

    def upsert_draft(self, project_id: str, draft: SelfAssessmentDraftRecord) -> None:
        _, _, _, req_map = self._ensure_project_ready(project_id)
        req_id = req_map.get(draft.requirement_code)
        if not req_id:
            return
        self.store.upsert_self_assessment_draft(
            project_id=project_id,
            req_id=req_id,
            draft={
                "draft_id": draft.draft_id,
                "mode": draft.mode,
                "baseline_text": draft.baseline_text,
                "draft_text": draft.draft_text,
                "missing_evidence_markers": draft.missing_evidence_markers,
                "rendered_page_count": draft.rendered_page_count,
                "layout_gate_status": draft.layout_gate_status,
                "needs_resync_from_mve": draft.needs_resync_from_mve,
                "human_status": draft.human_status,
                "export_version": draft.export_version,
                "ai_run_id": draft.ai_run_id,
                "citations": draft.citations,
            },
        )

    def replace_artifact_embedded_media(
        self, project_id: str, artifact_version_id: str, items: list[EmbeddedMediaRecord]
    ) -> None:
        self._ensure_project_ready(project_id)
        self.store.replace_artifact_embedded_media(
            project_id=project_id,
            artifact_version_id=artifact_version_id,
            items=[
                {
                    "media_id": item.media_id,
                    "media_path": item.media_path,
                    "media_sha256": item.media_sha256,
                    "mime_type": item.mime_type,
                    "size_bytes": item.size_bytes,
                    "clause_code": item.clause_code,
                    "locator": item.locator,
                    "caption_text": item.caption_text,
                    "source_artifact_id": item.source_artifact_id,
                    "binding_status": item.binding_status,
                }
                for item in items
            ],
        )

    def update_embedded_media_binding(
        self,
        *,
        project_id: str,
        media_id: str,
        source_artifact_id: str | None,
        binding_status: str,
    ) -> None:
        self._ensure_project_ready(project_id)
        self.store.update_embedded_media_binding(
            project_id=project_id,
            media_id=media_id,
            source_artifact_id=source_artifact_id,
            binding_status=binding_status,
        )

    def replace_tracer_questions(
        self, project_id: str, questions: list[TracerQuestionRecord]
    ) -> None:
        self._ensure_project_ready(project_id)
        self.store.replace_tracer_questions(
            project_id=project_id,
            questions=[
                {
                    "tracer_id": q.tracer_id,
                    "journey_stage": q.journey_stage,
                    "target_role": q.target_role,
                    "weakness_trigger": q.weakness_trigger,
                    "clause_codes": q.clause_codes,
                    "question_text": q.question_text,
                    "expected_evidence": q.expected_evidence,
                    "remediation_tip": q.remediation_tip,
                    "citations": q.citations,
                    "ai_run_id": q.ai_run_id,
                }
                for q in questions
            ],
        )

    def upsert_project_member(
        self, project_id: str, member: ProjectMemberRecord
    ) -> ProjectMemberRecord:
        tenant_id, _, _, _ = self._ensure_project_ready(project_id)
        actual_id = self.store.upsert_project_member(
            tenant_id=tenant_id,
            project_id=project_id,
            person_id=member.person_id,
            display_name=member.display_name,
            email=member.email,
            project_role=member.project_role,
        )
        return ProjectMemberRecord(
            person_id=actual_id,
            display_name=member.display_name,
            email=member.email,
            project_role=member.project_role,
            joined_at=member.joined_at,
        )

    def append_audit_log(self, project_id: str, entry: AuditLogEntryRecord) -> None:
        tenant_id, _, _, _ = self._ensure_project_ready(project_id)
        self.store.append_audit_log(
            tenant_id=tenant_id,
            project_id=project_id,
            actor_kind=entry.actor_kind,
            action=entry.action,
            entity_type=entry.entity_type,
            entity_id=entry.entity_id,
            diff=entry.diff,
        )

    def record_human_review(
        self,
        *,
        project_id: str,
        subject_type: str,
        subject_id: str,
        verdict: str,
        comment: str,
        new_review_status: str,
    ) -> None:
        tenant_id, _, _, _ = self._ensure_ready()
        self.store.record_human_review_and_audit(
            tenant_id=tenant_id,
            subject_type=subject_type,
            subject_id=subject_id,
            verdict=verdict,
            comment=comment,
            new_review_status=new_review_status,
        )


class IngestionService:
    """整合解析、條款過濾、個資遮蔽、向量嵌入、不可變儲存與 SSOT Diff 防呆之核心服務。"""

    def __init__(
        self,
        repo: ProjectRepository,
        storage: LocalContentAddressedStorage,
        domain_pack: DomainPack,
        embedding_gateway: EmbeddingGateway | None = None,
        pack_registry: DomainPackRegistry | None = None,
        ocr_provider: OcrProvider | None = None,
    ) -> None:
        self.repo = repo
        self.storage = storage
        self.domain_pack = domain_pack
        self.pack_registry = pack_registry
        self.ocr_provider = ocr_provider
        self.valid_clause_codes = {s.code for s in domain_pack.standards}
        self.embedding_gateway = embedding_gateway or DeterministicHashEmbeddingGateway()

    def _valid_codes_for_project(self, project: CertProjectRecord) -> set[str]:
        if self.pack_registry:
            pack = self.pack_registry.resolve(project.disease_code)
            return {s.code for s in pack.standards}
        return self.valid_clause_codes

    def create_project(
        self,
        *,
        code: str,
        name: str,
        disease_code: str = "CKD",
        data_cutoff_label: str = "",
        institutional_profile: dict[str, Any] | None = None,
        page_limit_per_clause: int = 2,
    ) -> CertProjectRecord:
        project = CertProjectRecord(
            project_id=str(uuid.uuid4()),
            code=code,
            name=name,
            disease_code=disease_code,
            data_cutoff_label=data_cutoff_label,
            institutional_profile=institutional_profile or {},
            page_limit_per_clause=page_limit_per_clause,
        )
        return self.repo.create_project(project)

    def ingest_bytes(
        self,
        *,
        project_id: str,
        filename: str,
        content: bytes,
        deliverable_role: DeliverableRole = "evidence",
        set_as_active_master: bool = False,
    ) -> IngestedArtifactRecord:
        project = self.repo.get_project(project_id)
        if not project:
            raise KeyError(f"找不到認證專案: {project_id}")

        parsed: ParsedDocument = parse_document_bytes(filename, content, ocr_provider=self.ocr_provider)
        proj_valid_codes = self._valid_codes_for_project(project)

        snapshots = [
            ExistingMasterSnapshot(
                artifact_id=art.artifact_id,
                filename=art.filename,
                deliverable_role=art.deliverable_role,
                is_active_master=art.is_active_master,
                raw_sha256=art.blob.sha256,
                content_fingerprint=art.content_fingerprint,
                plain_lines=[c.masked_text for c in art.chunks],
            )
            for art in project.artifacts
        ]

        stored_chunks: list[StoredChunkRecord] = []
        total_pii = 0
        counts_by_type: dict[str, int] = {}
        valid_clauses_found: set[str] = set()

        for ch in parsed.chunks:
            loc = dict(ch.locator)
            raw_codes: list[str] = []
            if isinstance(loc.get("clause_codes"), list):
                raw_codes = [str(x) for x in loc["clause_codes"]]
            elif isinstance(loc.get("clause_code"), str):
                raw_codes = [loc["clause_code"]]

            if raw_codes:
                valid_in_chunk = [c for c in raw_codes if c in proj_valid_codes]
                unmatched_in_chunk = [c for c in raw_codes if c not in proj_valid_codes]
                if valid_in_chunk:
                    loc["clause_codes"] = valid_in_chunk
                    loc["clause_code"] = valid_in_chunk[0]
                    valid_clauses_found.update(valid_in_chunk)
                else:
                    loc.pop("clause_code", None)
                    loc.pop("clause_codes", None)
                if unmatched_in_chunk:
                    loc["unmatched_codes"] = unmatched_in_chunk

            mask_res = mask_chunk_pii(ch.text, loc)
            total_pii += mask_res.masked_count
            for k, v in mask_res.counts_by_type.items():
                counts_by_type[k] = counts_by_type.get(k, 0) + v
            stored_chunks.append(
                StoredChunkRecord(
                    seq=ch.seq,
                    masked_text=mask_res.masked_text,
                    locator=loc,
                    pii_masked_count=mask_res.masked_count,
                    chunk_id=str(uuid.uuid4()),
                )
            )

        # 嚴格隔離：僅傳送去識別後之 masked_text 給向量嵌入閘道
        if stored_chunks:
            vectors = self.embedding_gateway.embed_texts([c.masked_text for c in stored_chunks])
            for chunk_rec, vec in zip(stored_chunks, vectors):
                chunk_rec.embedding = vec
                chunk_rec.embedding_model = self.embedding_gateway.model_name

        ssot_eval = evaluate_ssot_status(
            filename=filename,
            deliverable_role=deliverable_role,
            raw_sha256=parsed.raw_sha256,
            content_fingerprint=parsed.content_fingerprint,
            new_lines=[c.masked_text for c in stored_chunks],
            existing_snapshots=snapshots,
        )

        will_activate = (
            set_as_active_master
            and deliverable_role in MASTER_ROLES
            and ssot_eval.status not in {"exact_binary_duplicate", "cosmetic_rename_zero_diff"}
        )

        blob = self.storage.put_bytes(content, suffix=parsed.extension)

        media_dicts = [
            {
                "media_path": m.media_path,
                "media_sha256": m.media_sha256,
                "mime_type": m.mime_type,
                "size_bytes": m.size_bytes,
                "clause_code": m.clause_code if (m.clause_code in proj_valid_codes) else None,
                "locator": m.locator,
                "caption_text": m.caption_text,
            }
            for m in parsed.embedded_media
        ]

        record = IngestedArtifactRecord(
            artifact_id=str(uuid.uuid4()),
            artifact_version_id=str(uuid.uuid4()),
            filename=filename,
            deliverable_role=deliverable_role,
            is_active_master=will_activate,
            blob=blob,
            content_fingerprint=parsed.content_fingerprint,
            ssot_evaluation=ssot_eval,
            total_pii_masked=total_pii,
            pii_counts_by_type=counts_by_type,
            detected_clauses=sorted(valid_clauses_found),
            docx_comments=parsed.comments,
            embedded_media_count=parsed.embedded_media_count,
            chunks=stored_chunks,
            mime_type=parsed.mime_type,
            embedded_media=media_dicts,
            scanned_pages=list(parsed.scanned_pages),
        )
        self.repo.save_ingested_artifact(project_id, record, activate_master=will_activate)

        media_records = [
            EmbeddedMediaRecord(
                media_id=str(uuid.uuid4()),
                artifact_id=record.artifact_id,
                artifact_version_id=record.artifact_version_id,
                filename=record.filename,
                deliverable_role=record.deliverable_role,
                media_path=md["media_path"],
                media_sha256=md["media_sha256"],
                mime_type=md["mime_type"],
                size_bytes=md["size_bytes"],
                clause_code=md["clause_code"],
                locator=md["locator"],
                caption_text=md["caption_text"],
                source_artifact_id=(record.artifact_id if deliverable_role in {"evidence", "sop_registry"} else None),
                binding_status=("auto_bound" if deliverable_role in {"evidence", "sop_registry"} else "unbound_orphan"),
            )
            for md in media_dicts
        ]
        if media_records:
            self.repo.replace_artifact_embedded_media(project_id, record.artifact_version_id, media_records)
        self.auto_bind_embedded_media(project_id)
        return record

    def auto_bind_embedded_media(self, project_id: str) -> int:
        """以 SHA-256 雜湊與檔名/SOP 參照自動綁定自評表／計畫書／簡報內嵌截圖之原檔來源（ING-05）。"""
        proj = self.repo.get_project(project_id)
        if not proj:
            return 0
        evidence_arts = [a for a in proj.artifacts if a.deliverable_role in {"evidence", "sop_registry"}]
        if not evidence_arts:
            return 0

        by_sha: dict[str, str] = {}
        for art in evidence_arts:
            by_sha.setdefault(art.blob.sha256, art.artifact_id)
        for em in proj.embedded_media:
            if em.deliverable_role in {"evidence", "sop_registry"}:
                by_sha.setdefault(em.media_sha256, em.artifact_id)

        bound_cnt = 0
        for em in proj.embedded_media:
            if em.binding_status != "unbound_orphan":
                continue
            matched_id = by_sha.get(em.media_sha256)
            if not matched_id and em.caption_text:
                import re
                sop_m = re.search(r"(SOP-[A-Z0-9-]+)", em.caption_text, re.IGNORECASE)
                if sop_m:
                    code = sop_m.group(1).upper()
                    hit = next((a for a in evidence_arts if code in a.filename.upper()), None)
                    if hit:
                        matched_id = hit.artifact_id
            if matched_id:
                self.repo.update_embedded_media_binding(
                    project_id=project_id,
                    media_id=em.media_id,
                    source_artifact_id=matched_id,
                    binding_status="auto_bound",
                )
                bound_cnt += 1
        return bound_cnt

    def bind_embedded_media_manual(
        self,
        *,
        project_id: str,
        media_id: str,
        source_artifact_id: str | None = None,
        exempt: bool = False,
    ) -> dict[str, Any]:
        """手動將內嵌截圖綁定至佐證原檔，或標記為裝飾性豁免（ING-05）。"""
        proj = self.repo.get_project(project_id)
        if not proj:
            raise KeyError(f"找不到認證專案: {project_id}")
        target = next((m for m in proj.embedded_media if m.media_id == media_id), None)
        if not target:
            raise KeyError(f"找不到內嵌媒體物件: {media_id}")
        if not exempt:
            if not source_artifact_id or not any(a.artifact_id == source_artifact_id for a in proj.artifacts):
                raise ValueError("綁定原檔時必須指定專案內有效之 source_artifact_id")
            new_status = "manual_bound"
        else:
            source_artifact_id = None
            new_status = "exempt"

        self.repo.update_embedded_media_binding(
            project_id=project_id,
            media_id=media_id,
            source_artifact_id=source_artifact_id,
            binding_status=new_status,
        )
        self.repo.append_audit_log(
            project_id,
            AuditLogEntryRecord(
                log_id=str(uuid.uuid4()),
                actor_kind="person",
                actor_name="認證團隊成員",
                action="media.binding_updated",
                entity_type="embedded_media_object",
                entity_id=media_id,
                diff={"binding_status": new_status, "source_artifact_id": source_artifact_id},
            ),
        )
        return {"media_id": media_id, "binding_status": new_status, "source_artifact_id": source_artifact_id}

    def add_project_member(
        self,
        *,
        project_id: str,
        display_name: str,
        email: str,
        project_role: str,
    ) -> ProjectMemberRecord:
        """新增或更新專科認證團隊成員與權限角色（CERT-04）。"""
        proj = self.repo.get_project(project_id)
        if not proj:
            raise KeyError(f"找不到認證專案: {project_id}")
        saved = self.repo.upsert_project_member(
            project_id,
            ProjectMemberRecord(
                person_id=str(uuid.uuid4()),
                display_name=display_name,
                email=email,
                project_role=project_role,  # type: ignore[arg-type]
            ),
        )
        self.repo.append_audit_log(
            project_id,
            AuditLogEntryRecord(
                log_id=str(uuid.uuid4()),
                actor_kind="person",
                actor_name=display_name,
                action="member.upserted",
                entity_type="cert_project_member",
                entity_id=saved.person_id,
                diff={"display_name": display_name, "project_role": project_role},
            ),
        )
        return saved


def build_ingestion_service(
    settings: Settings,
    *,
    repo: ProjectRepository | None = None,
    embedding_gateway: EmbeddingGateway | None = None,
    pack_registry: DomainPackRegistry | None = None,
) -> tuple[IngestionService, ProjectRepository, DomainPack, LocalContentAddressedStorage]:
    """核心組裝工廠：統一隔離儲存、多疾病套件登錄與資料庫轉接器。"""
    registry = pack_registry or load_domain_pack_registry(settings.domain_pack_path)
    domain_pack = registry.default_pack
    storage = LocalContentAddressedStorage(settings.storage_dir)
    if repo is not None:
        repository: ProjectRepository = repo
    elif settings.database_url:
        store = PgProjectStore(settings.database_url)
        repository = PostgresProjectRepository(store=store, domain_pack=domain_pack, pack_registry=registry)
    else:
        repository = InMemoryProjectRepository()

    service = IngestionService(
        repo=repository,
        storage=storage,
        domain_pack=domain_pack,
        embedding_gateway=embedding_gateway,
        pack_registry=registry,
    )
    return service, repository, domain_pack, storage


def build_platform_services(
    settings: Settings,
    *,
    repo: ProjectRepository | None = None,
) -> dict[str, Any]:
    """組裝完整 v2.2 平台服務（供 API 層使用，隔離 adapters 與 ai 細節）。"""
    from src.ai.gateway import AiTaskGateway
    from src.core.audit_engine import AuditEngine
    from src.core.graph_engine import GraphEngine
    from src.core.mve_tracker import MveTracker
    from src.core.sa_compiler import SelfAssessmentCompiler
    from src.core.tracer_engine import TracerSimulator
    from src.core.triangulation_engine import MasterTriangulationEngine

    pack_registry = load_domain_pack_registry(settings.domain_pack_path)
    ingestion, repository, domain_pack, storage = build_ingestion_service(
        settings, repo=repo, pack_registry=pack_registry
    )
    ai_gateway = AiTaskGateway(
        base_url=settings.llm_base_url,
        api_key=settings.llm_api_key,
        model_name=settings.llm_model,
        enable_remote=bool(settings.llm_api_key),
    )
    graph = GraphEngine(
        repo=repository, domain_pack=domain_pack, ai_gateway=ai_gateway, pack_registry=pack_registry
    )
    triangulator = MasterTriangulationEngine(
        repo=repository, domain_pack=domain_pack, ai_gateway=ai_gateway, pack_registry=pack_registry
    )
    auditor = AuditEngine(
        repo=repository,
        domain_pack=domain_pack,
        ai_gateway=ai_gateway,
        pack_registry=pack_registry,
        triangulator=triangulator,
    )
    mve = MveTracker(repo=repository, domain_pack=domain_pack, pack_registry=pack_registry)
    compiler = SelfAssessmentCompiler(
        repo=repository, storage=storage, domain_pack=domain_pack, ai_gateway=ai_gateway, pack_registry=pack_registry
    )
    tracer = TracerSimulator(
        repo=repository, domain_pack=domain_pack, ai_gateway=ai_gateway, pack_registry=pack_registry
    )
    return {
        "repo": repository,
        "domain_pack": domain_pack,
        "pack_registry": pack_registry,
        "ingestion": ingestion,
        "graph": graph,
        "auditor": auditor,
        "mve": mve,
        "compiler": compiler,
        "triangulator": triangulator,
        "tracer": tracer,
    }
