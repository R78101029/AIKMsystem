"""FastAPI 應用程式與完整 v2.1 REST API（嚴守介面層僅依賴核心層）。"""

from __future__ import annotations

from typing import Any, Literal
from urllib.parse import quote

from fastapi import FastAPI, File, Form, HTTPException, Query, UploadFile
from fastapi.responses import Response
from pydantic import BaseModel, Field

from src.core.config import Settings, get_settings
from src.core.demo_seeder import seed_realistic_demo_project
from src.core.entitlement import PlanTier, compute_project_roi_and_readiness
from src.core.ingestion import DeliverableRole, ProjectRepository, build_platform_services
from src.web.routes import create_web_router


class CreateProjectRequest(BaseModel):
    code: str = Field(min_length=2, max_length=64)
    name: str = Field(min_length=2, max_length=120)
    disease_code: str = Field(default="CKD", min_length=2, max_length=32)
    data_cutoff_label: str = ""
    institutional_profile: dict[str, Any] = Field(default_factory=dict)
    page_limit_per_clause: int = Field(default=2, ge=1, le=20)


class ReviewEdgeRequest(BaseModel):
    subject_type: Literal["artifact_requirement", "artifact_link", "doc_profile"]
    subject_id: str
    verdict: Literal["accept", "reject"]
    comment: str = ""


class ManualPlacementRequest(BaseModel):
    artifact_id: str
    requirement_code: str
    coverage_level: Literal["full", "partial"] = "full"
    rationale: str = "人員手動關聯佐證"


class CreateExternalFindingRequest(BaseModel):
    source_type: Literal["previous_cert", "presurvey"] = "presurvey"
    summary: str = Field(min_length=3)
    explanation: str = ""
    grade: Literal["critical", "major", "minor", "observation"] = "major"
    affected_requirement_codes: list[str] = Field(min_length=1)
    mve_spec: str = Field(min_length=2)
    action_title: str = ""
    owner_name: str = "認證主責窗口"
    due_date: str | None = None


class VerifyMveRequest(BaseModel):
    artifact_version_id: str


class CompileDraftRequest(BaseModel):
    mode: Literal["auto", "from_blank", "incremental_revise"] = "auto"


class UpdateDraftRequest(BaseModel):
    draft_text: str
    human_status: Literal["draft", "in_review", "approved"] = "in_review"


class BindMediaRequest(BaseModel):
    source_artifact_id: str | None = None
    exempt: bool = False


class AddMemberRequest(BaseModel):
    display_name: str = Field(min_length=1, max_length=64)
    email: str = ""
    project_role: Literal["physician", "case_manager", "qc", "admin"] = "qc"


def _attachment_headers(filename: str) -> dict[str, str]:
    encoded = quote(filename)
    return {"Content-Disposition": f"attachment; filename*=UTF-8''{encoded}"}


def create_app(
    *,
    settings: Settings | None = None,
    repo: ProjectRepository | None = None,
) -> FastAPI:
    """建立可注入測試依賴之 FastAPI 實例。"""
    cfg = settings or get_settings()
    services = build_platform_services(cfg, repo=repo)
    repository = services["repo"]
    domain_pack = services["domain_pack"]
    pack_registry = services["pack_registry"]
    ingestion_service = services["ingestion"]
    graph_engine = services["graph"]
    audit_engine = services["auditor"]
    mve_tracker = services["mve"]
    sa_compiler = services["compiler"]
    triangulation_engine = services["triangulator"]
    tracer_simulator = services["tracer"]

    fastapi_app = FastAPI(
        title="AIKMsystem 疾病認證雙向 Graph 稽核與自評表引擎",
        version="0.2.0",
    )
    fastapi_app.state.services = services

    @fastapi_app.get("/health")
    def health() -> dict[str, Any]:
        return {
            "status": "ok",
            "version": "0.2.0",
            "domain_pack": domain_pack.code,
            "standards_count": len(domain_pack.standards),
        }

    @fastapi_app.get("/api/v1/domain-packs")
    def list_domain_packs() -> dict[str, Any]:
        return {
            "packs": [
                {
                    "code": p.code,
                    "name": p.name,
                    "text_policy": p.text_policy,
                    "version_label": p.version_label,
                    "standards_count": len(p.standards),
                }
                for p in pack_registry.list_packs()
            ]
        }

    @fastapi_app.get("/api/v1/domain-packs/{pack_code}")
    def get_domain_pack_by_code(pack_code: str) -> dict[str, Any]:
        pack = pack_registry.resolve(pack_code)
        return {
            "code": pack.code,
            "name": pack.name,
            "text_policy": pack.text_policy,
            "version_label": pack.version_label,
            "standards_count": len(pack.standards),
            "standards": [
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
            ],
        }

    @fastapi_app.post("/api/v1/demo/bootstrap", status_code=201)
    def bootstrap_demo_project(disease: str = Query("ckd")) -> dict[str, Any]:
        return seed_realistic_demo_project(
            ingestion=ingestion_service,
            graph=graph_engine,
            auditor=audit_engine,
            mve=mve_tracker,
            compiler=sa_compiler,
            tracer=tracer_simulator,
            disease=disease,
        )

    @fastapi_app.post("/api/v1/projects", status_code=201)
    def create_project(payload: CreateProjectRequest) -> dict[str, Any]:
        proj = ingestion_service.create_project(
            code=payload.code,
            name=payload.name,
            disease_code=payload.disease_code,
            data_cutoff_label=payload.data_cutoff_label,
            institutional_profile=payload.institutional_profile,
            page_limit_per_clause=payload.page_limit_per_clause,
        )
        return {
            "project_id": proj.project_id,
            "code": proj.code,
            "name": proj.name,
            "disease_code": proj.disease_code,
            "data_cutoff_label": proj.data_cutoff_label,
            "institutional_profile": proj.institutional_profile,
            "page_limit_per_clause": proj.page_limit_per_clause,
        }

    @fastapi_app.get("/api/v1/projects")
    def list_projects() -> list[dict[str, Any]]:
        return [
            {
                "project_id": p.project_id,
                "code": p.code,
                "name": p.name,
                "disease_code": p.disease_code,
                "data_cutoff_label": p.data_cutoff_label,
                "artifacts_count": len(p.artifacts),
            }
            for p in repository.list_projects()
        ]

    @fastapi_app.get("/api/v1/projects/{project_id}")
    def get_project(project_id: str, tier: PlanTier = Query("department_pro")) -> dict[str, Any]:
        proj = repository.get_project(project_id)
        if not proj:
            raise HTTPException(status_code=404, detail="找不到指定的認證專案")
        proj_pack = pack_registry.resolve(proj.disease_code)
        roi = compute_project_roi_and_readiness(proj=proj, domain_pack=proj_pack, active_tier=tier)
        profile_by_art = {dp.artifact_id: dp for dp in proj.doc_profiles}

        return {
            "project_id": proj.project_id,
            "code": proj.code,
            "name": proj.name,
            "disease_code": proj.disease_code,
            "data_cutoff_label": proj.data_cutoff_label,
            "institutional_profile": proj.institutional_profile,
            "page_limit_per_clause": proj.page_limit_per_clause,
            "roi": roi,
            "artifacts": [
                {
                    "artifact_id": a.artifact_id,
                    "artifact_version_id": a.artifact_version_id,
                    "filename": a.filename,
                    "deliverable_role": a.deliverable_role,
                    "is_active_master": a.is_active_master,
                    "raw_sha256": a.blob.sha256,
                    "content_fingerprint": a.content_fingerprint,
                    "ssot_status": a.ssot_evaluation.status,
                    "ssot_warning": a.ssot_evaluation.warning,
                    "total_pii_masked": a.total_pii_masked,
                    "detected_clauses": a.detected_clauses,
                    "docx_comments_count": len(a.docx_comments),
                    "chunks_count": len(a.chunks),
                    "pdca_role": profile_by_art[a.artifact_id].pdca_role if a.artifact_id in profile_by_art else None,
                    "care_settings": profile_by_art[a.artifact_id].care_settings if a.artifact_id in profile_by_art else [],
                    "last_substantive_revision_date": (
                        profile_by_art[a.artifact_id].last_substantive_revision_date
                        if a.artifact_id in profile_by_art
                        else None
                    ),
                }
                for a in proj.artifacts
            ],
            "chunks_index": {
                ch.chunk_id: {
                    "artifact_id": a.artifact_id,
                    "filename": a.filename,
                    "seq": ch.seq,
                    "locator": ch.locator,
                    "masked_text": ch.masked_text,
                }
                for a in proj.artifacts
                for ch in a.chunks
                if ch.chunk_id
            },
        }

    @fastapi_app.post("/api/v1/projects/{project_id}/ingest")
    async def ingest_files(
        project_id: str,
        files: list[UploadFile] = File(...),
        deliverable_role: DeliverableRole = Form("evidence"),
        set_as_active_master: bool = Form(False),
    ) -> dict[str, Any]:
        if not repository.get_project(project_id):
            raise HTTPException(status_code=404, detail="找不到指定的認證專案")

        results = []
        for upload in files:
            raw_bytes = await upload.read()
            filename = upload.filename or "untitled"
            try:
                rec = ingestion_service.ingest_bytes(
                    project_id=project_id,
                    filename=filename,
                    content=raw_bytes,
                    deliverable_role=deliverable_role,
                    set_as_active_master=set_as_active_master,
                )
            except ValueError as exc:
                raise HTTPException(status_code=400, detail=str(exc)) from exc

            results.append(
                {
                    "artifact_id": rec.artifact_id,
                    "artifact_version_id": rec.artifact_version_id,
                    "filename": rec.filename,
                    "deliverable_role": rec.deliverable_role,
                    "is_active_master": rec.is_active_master,
                    "raw_sha256": rec.blob.sha256,
                    "deduplicated": rec.blob.deduplicated,
                    "content_fingerprint": rec.content_fingerprint,
                    "ssot_status": rec.ssot_evaluation.status,
                    "ssot_warning": rec.ssot_evaluation.warning,
                    "diff_preview": rec.ssot_evaluation.diff_preview,
                    "total_pii_masked": rec.total_pii_masked,
                    "pii_counts_by_type": rec.pii_counts_by_type,
                    "detected_clauses": rec.detected_clauses,
                    "docx_comments": [
                        {"id": c.comment_id, "author": c.author, "text": c.text}
                        for c in rec.docx_comments
                    ],
                    "embedded_media_count": rec.embedded_media_count,
                    "chunks_preview": [
                        {
                            "chunk_id": ch.chunk_id,
                            "seq": ch.seq,
                            "locator": ch.locator,
                            "pii_masked_count": ch.pii_masked_count,
                            "text_preview": ch.masked_text[:200],
                        }
                        for ch in rec.chunks[:10]
                    ],
                    "chunks_count": len(rec.chunks),
                }
            )

        auto_resolved = graph_engine.auto_resolve_placeholders(project_id)
        return {"project_id": project_id, "ingested": results, "placeholders_auto_resolved": auto_resolved}

    @fastapi_app.post("/api/v1/projects/{project_id}/graph/build")
    def build_graph(project_id: str) -> dict[str, Any]:
        try:
            return graph_engine.build_project_graph(project_id)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc

    @fastapi_app.get("/api/v1/projects/{project_id}/graph/matrix")
    def get_matrix(project_id: str) -> dict[str, Any]:
        try:
            return graph_engine.get_coverage_matrix(project_id)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc

    @fastapi_app.get("/api/v1/projects/{project_id}/graph/ego/{clause_code}")
    def get_ego_graph(project_id: str, clause_code: str) -> dict[str, Any]:
        try:
            return graph_engine.get_clause_ego_graph(project_id, clause_code)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @fastapi_app.post("/api/v1/projects/{project_id}/graph/review")
    def review_graph_edge(project_id: str, payload: ReviewEdgeRequest) -> dict[str, Any]:
        try:
            status = graph_engine.review_edge(
                project_id=project_id,
                subject_type=payload.subject_type,
                subject_id=payload.subject_id,
                verdict=payload.verdict,
                comment=payload.comment,
            )
            return {"subject_id": payload.subject_id, "review_status": status}
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc

    @fastapi_app.post("/api/v1/projects/{project_id}/graph/placements")
    def add_manual_placement(project_id: str, payload: ManualPlacementRequest) -> dict[str, Any]:
        try:
            rec = graph_engine.add_manual_placement(
                project_id=project_id,
                artifact_id=payload.artifact_id,
                requirement_code=payload.requirement_code,
                coverage_level=payload.coverage_level,
                rationale=payload.rationale,
            )
            return {"edge_id": rec.edge_id, "review_status": rec.review_status}
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @fastapi_app.get("/api/v1/projects/{project_id}/placeholders")
    def list_placeholders(project_id: str) -> dict[str, Any]:
        proj = repository.get_project(project_id)
        if not proj:
            raise HTTPException(status_code=404, detail="找不到指定的認證專案")
        return {
            "project_id": project_id,
            "placeholders": [
                {
                    "placeholder_id": ph.placeholder_id,
                    "ref_kind": ph.ref_kind,
                    "ref_key": ph.ref_key,
                    "inferred_owner_unit": ph.inferred_owner_unit,
                    "referenced_requirement_codes": ph.referenced_requirement_codes,
                    "resolved_artifact_id": ph.resolved_artifact_id,
                    "status": ph.status,
                }
                for ph in proj.placeholders
            ],
        }

    @fastapi_app.get("/api/v1/projects/{project_id}/placeholders/export.csv")
    def download_placeholders_csv(project_id: str) -> Response:
        try:
            csv_bytes = graph_engine.export_missing_requests_csv(project_id)
            return Response(
                content=csv_bytes,
                media_type="text/csv; charset=utf-8",
                headers=_attachment_headers("跨單位佐證索取清單.csv"),
            )
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc

    @fastapi_app.post("/api/v1/projects/{project_id}/audit")
    def run_audit(project_id: str) -> dict[str, Any]:
        try:
            return audit_engine.run_project_audit(project_id)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc

    @fastapi_app.get("/api/v1/projects/{project_id}/audit")
    def get_audit_and_ledger(project_id: str) -> dict[str, Any]:
        proj = repository.get_project(project_id)
        if not proj:
            raise HTTPException(status_code=404, detail="找不到指定的認證專案")
        return {
            "project_id": project_id,
            "findings": [
                {
                    "finding_id": f.finding_id,
                    "source_type": f.source_type,
                    "kind": f.kind,
                    "requirement_code": f.requirement_code,
                    "affected_requirement_codes": f.affected_requirement_codes,
                    "find_summary": f.find_summary,
                    "explanation": f.explanation,
                    "grade": f.grade,
                    "citations": f.citations,
                    "status": f.status,
                }
                for f in proj.findings
            ],
            "metrics": [
                {
                    "fact_id": m.fact_id,
                    "requirement_code": m.requirement_code,
                    "fact_category": m.fact_category,
                    "metric_key": m.metric_key,
                    "numerator": m.numerator,
                    "denominator": m.denominator,
                    "value_numeric": m.value_numeric,
                    "value_text": m.value_text,
                    "unit": m.unit,
                    "threshold_text": m.threshold_text,
                    "period_label": m.period_label,
                    "arithmetic_valid": m.arithmetic_valid,
                    "page_or_slide": m.page_or_slide,
                }
                for m in proj.metrics
            ],
            "actions": [
                {
                    "action_id": a.action_id,
                    "finding_id": a.finding_id,
                    "title": a.title,
                    "mve_spec": a.mve_spec,
                    "owner_name": a.owner_name,
                    "due_date": a.due_date,
                    "status": a.status,
                    "verification_artifact_version_id": a.verification_artifact_version_id,
                    "sync_draft_status": a.sync_draft_status,
                }
                for a in proj.actions
            ],
        }

    @fastapi_app.post("/api/v1/projects/{project_id}/mve/findings", status_code=201)
    def create_external_finding(project_id: str, payload: CreateExternalFindingRequest) -> dict[str, Any]:
        try:
            finding, action = mve_tracker.add_external_finding(
                project_id=project_id,
                source_type=payload.source_type,
                summary=payload.summary,
                explanation=payload.explanation,
                grade=payload.grade,
                affected_requirement_codes=payload.affected_requirement_codes,
                mve_spec=payload.mve_spec,
                action_title=payload.action_title,
                owner_name=payload.owner_name,
                due_date=payload.due_date,
            )
            return {"finding_id": finding.finding_id, "action_id": action.action_id}
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @fastapi_app.post("/api/v1/projects/{project_id}/mve/actions/{action_id}/verify")
    def verify_mve(project_id: str, action_id: str, payload: VerifyMveRequest) -> dict[str, Any]:
        try:
            action = mve_tracker.verify_mve_action(
                project_id=project_id,
                action_id=action_id,
                artifact_version_id=payload.artifact_version_id,
            )
            return {
                "action_id": action.action_id,
                "status": action.status,
                "sync_draft_status": action.sync_draft_status,
            }
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @fastapi_app.get("/api/v1/projects/{project_id}/drafts")
    def list_drafts(project_id: str) -> dict[str, Any]:
        proj = repository.get_project(project_id)
        if not proj:
            raise HTTPException(status_code=404, detail="找不到指定的認證專案")
        return {
            "project_id": project_id,
            "drafts": [
                {
                    "draft_id": d.draft_id,
                    "requirement_code": d.requirement_code,
                    "mode": d.mode,
                    "baseline_text": d.baseline_text,
                    "draft_text": d.draft_text,
                    "missing_evidence_markers": d.missing_evidence_markers,
                    "citations": d.citations,
                    "rendered_page_count": d.rendered_page_count,
                    "layout_gate_status": d.layout_gate_status,
                    "needs_resync_from_mve": d.needs_resync_from_mve,
                    "human_status": d.human_status,
                    "diff_summary": d.diff_summary,
                }
                for d in proj.drafts
            ],
        }

    @fastapi_app.post("/api/v1/projects/{project_id}/drafts/compile-all")
    def compile_all_drafts(project_id: str) -> dict[str, Any]:
        try:
            drafts = sa_compiler.compile_all_active_clauses(project_id)
            return {"project_id": project_id, "compiled_count": len(drafts)}
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc

    @fastapi_app.post("/api/v1/projects/{project_id}/drafts/{clause_code}/compile")
    def compile_draft(
        project_id: str,
        clause_code: str,
        payload: CompileDraftRequest | None = None,
    ) -> dict[str, Any]:
        try:
            mode = payload.mode if payload else "auto"
            d = sa_compiler.compile_clause_draft(project_id=project_id, clause_code=clause_code, mode=mode)
            return {
                "draft_id": d.draft_id,
                "requirement_code": d.requirement_code,
                "mode": d.mode,
                "draft_text": d.draft_text,
                "citations": d.citations,
                "rendered_page_count": d.rendered_page_count,
                "layout_gate_status": d.layout_gate_status,
                "needs_resync_from_mve": d.needs_resync_from_mve,
                "human_status": d.human_status,
                "diff_summary": d.diff_summary,
            }
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @fastapi_app.put("/api/v1/projects/{project_id}/drafts/{clause_code}")
    def update_draft(project_id: str, clause_code: str, payload: UpdateDraftRequest) -> dict[str, Any]:
        try:
            d = sa_compiler.update_draft_manual(
                project_id=project_id,
                clause_code=clause_code,
                draft_text=payload.draft_text,
                human_status=payload.human_status,
            )
            return {
                "draft_id": d.draft_id,
                "requirement_code": d.requirement_code,
                "rendered_page_count": d.rendered_page_count,
                "layout_gate_status": d.layout_gate_status,
                "human_status": d.human_status,
                "missing_evidence_markers": d.missing_evidence_markers,
            }
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @fastapi_app.get("/api/v1/projects/{project_id}/export/self-assessment.docx")
    def download_clean_docx(project_id: str) -> Response:
        try:
            docx_bytes = sa_compiler.export_clean_docx(project_id)
            return Response(
                content=docx_bytes,
                media_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                headers=_attachment_headers("自評表_完稿匯出.docx"),
            )
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc

    @fastapi_app.get("/api/v1/projects/{project_id}/export/binder/{clause_code}.pdf")
    def download_clause_binder(project_id: str, clause_code: str) -> Response:
        try:
            pdf_bytes = sa_compiler.export_clause_binder_pdf(project_id, clause_code)
            return Response(
                content=pdf_bytes,
                media_type="application/pdf",
                headers=_attachment_headers(f"{clause_code}_佐證.pdf"),
            )
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @fastapi_app.get("/api/v1/projects/{project_id}/export/package.zip")
    def download_export_zip(project_id: str) -> Response:
        try:
            zip_bytes = sa_compiler.export_project_zip(project_id)
            return Response(
                content=zip_bytes,
                media_type="application/zip",
                headers=_attachment_headers("AIKM_評鑑查證完整佐證包.zip"),
            )
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc

    @fastapi_app.get("/api/v1/projects/{project_id}/triangulation")
    def get_triangulation(project_id: str) -> dict[str, Any]:
        try:
            return triangulation_engine.run_triangulation(project_id)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc

    @fastapi_app.get("/api/v1/projects/{project_id}/media")
    def list_embedded_media(project_id: str) -> dict[str, Any]:
        proj = repository.get_project(project_id)
        if not proj:
            raise HTTPException(status_code=404, detail="找不到指定的認證專案")
        art_names = {a.artifact_id: a.filename for a in proj.artifacts}
        return {
            "project_id": project_id,
            "media": [
                {
                    "media_id": m.media_id,
                    "artifact_id": m.artifact_id,
                    "filename": m.filename,
                    "deliverable_role": m.deliverable_role,
                    "media_path": m.media_path,
                    "media_sha256": m.media_sha256,
                    "mime_type": m.mime_type,
                    "size_bytes": m.size_bytes,
                    "clause_code": m.clause_code,
                    "caption_text": m.caption_text,
                    "source_artifact_id": m.source_artifact_id,
                    "source_filename": art_names.get(m.source_artifact_id or "", None),
                    "binding_status": m.binding_status,
                }
                for m in proj.embedded_media
            ],
        }

    @fastapi_app.post("/api/v1/projects/{project_id}/media/{media_id}/bind")
    def bind_embedded_media(project_id: str, media_id: str, payload: BindMediaRequest) -> dict[str, Any]:
        try:
            return ingestion_service.bind_embedded_media_manual(
                project_id=project_id,
                media_id=media_id,
                source_artifact_id=payload.source_artifact_id,
                exempt=payload.exempt,
            )
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @fastapi_app.get("/api/v1/projects/{project_id}/tracer")
    def list_tracer_questions(project_id: str) -> dict[str, Any]:
        proj = repository.get_project(project_id)
        if not proj:
            raise HTTPException(status_code=404, detail="找不到指定的認證專案")
        return {
            "project_id": project_id,
            "questions": [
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
                }
                for q in proj.tracer_questions
            ],
        }

    @fastapi_app.post("/api/v1/projects/{project_id}/tracer/generate")
    def generate_tracer_questions(project_id: str) -> dict[str, Any]:
        try:
            qs = tracer_simulator.generate_tracer_questions(project_id)
            return {
                "project_id": project_id,
                "questions_count": len(qs),
                "questions": [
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
                    }
                    for q in qs
                ],
            }
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc

    @fastapi_app.get("/api/v1/projects/{project_id}/members")
    def list_project_members(project_id: str) -> dict[str, Any]:
        proj = repository.get_project(project_id)
        if not proj:
            raise HTTPException(status_code=404, detail="找不到指定的認證專案")
        return {
            "project_id": project_id,
            "members": [
                {
                    "person_id": m.person_id,
                    "display_name": m.display_name,
                    "email": m.email,
                    "project_role": m.project_role,
                    "joined_at": m.joined_at.isoformat(),
                }
                for m in proj.members
            ],
        }

    @fastapi_app.post("/api/v1/projects/{project_id}/members", status_code=201)
    def add_project_member(project_id: str, payload: AddMemberRequest) -> dict[str, Any]:
        try:
            m = ingestion_service.add_project_member(
                project_id=project_id,
                display_name=payload.display_name,
                email=payload.email,
                project_role=payload.project_role,
            )
            return {
                "person_id": m.person_id,
                "display_name": m.display_name,
                "email": m.email,
                "project_role": m.project_role,
            }
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc

    @fastapi_app.get("/api/v1/projects/{project_id}/audit-logs")
    def list_audit_logs(project_id: str) -> dict[str, Any]:
        proj = repository.get_project(project_id)
        if not proj:
            raise HTTPException(status_code=404, detail="找不到指定的認證專案")
        return {
            "project_id": project_id,
            "logs": [
                {
                    "log_id": al.log_id,
                    "actor_kind": al.actor_kind,
                    "actor_name": al.actor_name,
                    "action": al.action,
                    "entity_type": al.entity_type,
                    "entity_id": al.entity_id,
                    "diff": al.diff,
                    "at": al.at.isoformat(),
                }
                for al in proj.audit_logs
            ],
        }

    fastapi_app.include_router(create_web_router(domain_pack, repository, pack_registry))
    return fastapi_app


app = create_app()
