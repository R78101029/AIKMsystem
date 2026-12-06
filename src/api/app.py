"""FastAPI application factory for AIKMsystem v2 Sprint 1."""

from __future__ import annotations

import os
from dataclasses import asdict
from uuid import UUID

from fastapi import FastAPI, File, Form, HTTPException, UploadFile

from src.adapters.local_storage import LocalStorageAdapter
from src.adapters.ocr_adapter import LocalOcrAdapter
from src.adapters.parsers import UnsupportedFileFormatError
from src.api.schemas import (
    AddMemberRequest,
    BatchUploadResponse,
    ChecklistItemResponse,
    ChunkResponse,
    CreateProjectRequest,
    CreateProjectResponse,
    CreateUploadLinkRequest,
    CreateUploadLinkResponse,
    DocProfileResponse,
    DomainPackImportResponse,
    ImportDomainPackRequest,
    IngestDocumentResultResponse,
    LoginRequest,
    LoginResponse,
    ManualScanSummaryRequest,
    MemberResponse,
    ProjectResponse,
    UpdateLifecycleRequest,
    UpdateWhitelistRequest,
    UploadLinkResponse,
    VersionCandidateResponse,
)
from src.core.domain_pack_loader import CopyrightPolicyError, DomainPackFormatError
from src.core.repository import InMemoryRepository, PostgresRepository
from src.core.service import (
    AuthenticationError,
    CertWorkspaceService,
    IngestDocumentOutcome,
    UnauthorizedUploadLinkError,
)


def _to_ingest_response(out: IngestDocumentOutcome) -> IngestDocumentResultResponse:
    return IngestDocumentResultResponse(
        profile=DocProfileResponse(**asdict(out.profile)),
        deduplicated=out.deduplicated,
        pii_categories=out.pii_categories,
        similar_version_candidates=[
            VersionCandidateResponse(**asdict(c)) for c in out.similar_version_candidates
        ],
    )


def create_app(service: CertWorkspaceService | None = None) -> FastAPI:
    """Build FastAPI app wired to CertWorkspaceService (injectable for tests)."""
    if service is None:
        repo = InMemoryRepository() if os.getenv("AIKM_USE_MEMORY") == "1" else PostgresRepository()
        storage = LocalStorageAdapter(os.getenv("AIKM_STORAGE_DIR", "./data/uploads"))
        service = CertWorkspaceService(repo=repo, storage=storage, ocr_adapter=LocalOcrAdapter())

    app = FastAPI(
        title="AIKMsystem · 單一疾病認證 Graph 稽核與自評表引擎",
        version="0.1.0",
    )
    app.state.service = service

    @app.get("/health")
    def health() -> dict[str, str]:
        return {"status": "ok", "stage": "sprint-1"}

    @app.post("/api/v1/domain-packs/import", response_model=DomainPackImportResponse)
    def import_domain_pack(req: ImportDomainPackRequest) -> DomainPackImportResponse:
        try:
            res = service.import_domain_pack(req.yaml_text)
        except (CopyrightPolicyError, DomainPackFormatError, ValueError) as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        return DomainPackImportResponse(**asdict(res))

    @app.post("/api/v1/projects", response_model=CreateProjectResponse, status_code=201)
    def create_project(req: CreateProjectRequest) -> CreateProjectResponse:
        try:
            proj, checklist = service.create_project(
                name=req.name,
                disease_code=req.disease_code,
                eval_period_start=req.eval_period_start,
                eval_period_end=req.eval_period_end,
                framework_version_id=req.framework_version_id,
                team_whitelist=req.team_whitelist,
                tenant_code=req.tenant_code,
                tenant_name=req.tenant_name,
            )
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        return CreateProjectResponse(
            project=ProjectResponse(**asdict(proj)),
            checklist=[ChecklistItemResponse(**asdict(c)) for c in checklist],
        )

    @app.get("/api/v1/projects/{project_id}", response_model=ProjectResponse)
    def get_project(project_id: UUID) -> ProjectResponse:
        proj = service.get_project(project_id)
        if not proj:
            raise HTTPException(status_code=404, detail="找不到指定專案")
        return ProjectResponse(**asdict(proj))

    @app.get("/api/v1/projects/{project_id}/checklist", response_model=list[ChecklistItemResponse])
    def get_checklist(project_id: UUID) -> list[ChecklistItemResponse]:
        try:
            items = service.get_checklist(project_id)
        except ValueError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        return [ChecklistItemResponse(**asdict(c)) for c in items]

    @app.patch("/api/v1/projects/{project_id}/whitelist", response_model=ProjectResponse)
    def update_whitelist(project_id: UUID, req: UpdateWhitelistRequest) -> ProjectResponse:
        try:
            proj = service.update_team_whitelist(project_id, req.team_whitelist)
        except ValueError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        return ProjectResponse(**asdict(proj))

    @app.post("/api/v1/projects/{project_id}/members", response_model=MemberResponse, status_code=201)
    def add_member(project_id: UUID, req: AddMemberRequest) -> MemberResponse:
        try:
            m = service.add_member(
                project_id=project_id,
                display_name=req.display_name,
                email=req.email,
                member_role=req.member_role,
                password=req.password,
            )
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        return MemberResponse(**asdict(m))

    @app.post("/api/v1/auth/login", response_model=LoginResponse)
    def login(req: LoginRequest) -> LoginResponse:
        try:
            m = service.authenticate_member(req.project_id, req.email, req.password)
        except AuthenticationError as exc:
            raise HTTPException(status_code=401, detail=str(exc)) from exc
        return LoginResponse(authenticated=True, member=MemberResponse(**asdict(m)))

    @app.post("/api/v1/projects/{project_id}/upload-links", response_model=CreateUploadLinkResponse, status_code=201)
    def create_upload_link(project_id: UUID, req: CreateUploadLinkRequest) -> CreateUploadLinkResponse:
        try:
            created = service.create_upload_link(
                project_id=project_id,
                label=req.label,
                contributor_role=req.contributor_role,
                expires_in_days=req.expires_in_days,
            )
        except ValueError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        return CreateUploadLinkResponse(
            link=UploadLinkResponse(
                id=created.link.id,
                project_id=created.link.project_id,
                label=created.link.label,
                contributor_role=created.link.contributor_role,
                expires_at=created.link.expires_at,
                is_active=created.link.is_active,
                created_at=created.link.created_at,
            ),
            raw_token=created.raw_token,
        )

    @app.get("/api/v1/projects/{project_id}/upload-links", response_model=list[UploadLinkResponse])
    def list_upload_links(project_id: UUID) -> list[UploadLinkResponse]:
        links = service.list_upload_links(project_id)
        return [
            UploadLinkResponse(
                id=l.id,
                project_id=l.project_id,
                label=l.label,
                contributor_role=l.contributor_role,
                expires_at=l.expires_at,
                is_active=l.is_active,
                created_at=l.created_at,
            )
            for l in links
        ]

    @app.post("/api/v1/upload-links/{token}/upload", response_model=IngestDocumentResultResponse, status_code=201)
    async def upload_via_link(
        token: str,
        file: UploadFile = File(...),
        title: str | None = Form(default=None),
    ) -> IngestDocumentResultResponse:
        data = await file.read()
        try:
            out = service.ingest_via_upload_link(
                raw_token=token,
                filename=file.filename or "upload.bin",
                content_bytes=data,
                title=title,
            )
        except UnauthorizedUploadLinkError as exc:
            raise HTTPException(status_code=401, detail=str(exc)) from exc
        except (UnsupportedFileFormatError, ValueError) as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        return _to_ingest_response(out)

    @app.post("/api/v1/projects/{project_id}/documents/upload", response_model=BatchUploadResponse, status_code=201)
    async def upload_documents(
        project_id: UUID,
        files: list[UploadFile] = File(...),
        contributor_role: str | None = Form(default=None),
    ) -> BatchUploadResponse:
        results: list[IngestDocumentResultResponse] = []
        for f in files:
            data = await f.read()
            try:
                out = service.ingest_document(
                    project_id=project_id,
                    filename=f.filename or "upload.bin",
                    content_bytes=data,
                    contributor_role=contributor_role,
                )
            except UnsupportedFileFormatError as exc:
                raise HTTPException(status_code=400, detail=str(exc)) from exc
            except ValueError as exc:
                status = 404 if "不存在" in str(exc) else 400
                raise HTTPException(status_code=status, detail=str(exc)) from exc
            results.append(_to_ingest_response(out))
        return BatchUploadResponse(results=results)

    @app.get("/api/v1/projects/{project_id}/documents", response_model=list[DocProfileResponse])
    def list_documents(project_id: UUID) -> list[DocProfileResponse]:
        docs = service.list_documents(project_id)
        return [DocProfileResponse(**asdict(d)) for d in docs]

    @app.get("/api/v1/projects/{project_id}/documents/{profile_id}/chunks", response_model=list[ChunkResponse])
    def list_document_chunks(project_id: UUID, profile_id: UUID) -> list[ChunkResponse]:
        try:
            chunks = service.list_chunks(project_id, profile_id)
        except ValueError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        return [ChunkResponse(**asdict(c)) for c in chunks]

    @app.patch("/api/v1/projects/{project_id}/documents/{profile_id}/lifecycle", response_model=DocProfileResponse)
    def update_document_lifecycle(
        project_id: UUID,
        profile_id: UUID,
        req: UpdateLifecycleRequest,
    ) -> DocProfileResponse:
        try:
            updated = service.update_document_lifecycle(
                project_id=project_id,
                profile_id=profile_id,
                version_lifecycle=req.version_lifecycle,
                supersedes_artifact_id=req.supersedes_artifact_id,
            )
        except ValueError as exc:
            status = 404 if "找不到" in str(exc) else 400
            raise HTTPException(status_code=status, detail=str(exc)) from exc
        return DocProfileResponse(**asdict(updated))

    @app.patch("/api/v1/projects/{project_id}/documents/{profile_id}/manual-summary", response_model=DocProfileResponse)
    def add_manual_scan_summary(
        project_id: UUID,
        profile_id: UUID,
        req: ManualScanSummaryRequest,
    ) -> DocProfileResponse:
        try:
            updated = service.add_manual_scan_summary(
                project_id=project_id,
                profile_id=profile_id,
                summary_text=req.summary_text,
            )
        except ValueError as exc:
            status = 404 if "找不到" in str(exc) else 400
            raise HTTPException(status_code=status, detail=str(exc)) from exc
        return DocProfileResponse(**asdict(updated))

    return app


app = create_app()
