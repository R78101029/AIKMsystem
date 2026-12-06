"""Pydantic v2 request and response schemas for Sprint 1 API routes."""

from __future__ import annotations

from datetime import date, datetime
from typing import Any
from uuid import UUID

from pydantic import BaseModel, Field


class ImportDomainPackRequest(BaseModel):
    yaml_text: str


class DomainPackImportResponse(BaseModel):
    framework_id: UUID
    framework_version_id: UUID
    code: str
    name: str
    version_label: str
    chapter_count: int
    standard_count: int


class CreateProjectRequest(BaseModel):
    name: str
    disease_code: str = "CKD"
    eval_period_start: date
    eval_period_end: date
    framework_version_id: UUID | None = None
    team_whitelist: list[str] = Field(default_factory=list)
    tenant_code: str = "demo"
    tenant_name: str = "示範醫院"


class ChecklistItemResponse(BaseModel):
    standard_code: str
    standard_title: str
    is_mandatory: bool
    expected_pdca: list[str]
    item_label: str


class ProjectResponse(BaseModel):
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


class CreateProjectResponse(BaseModel):
    project: ProjectResponse
    checklist: list[ChecklistItemResponse]


class UpdateWhitelistRequest(BaseModel):
    team_whitelist: list[str]


class AddMemberRequest(BaseModel):
    display_name: str
    email: str
    member_role: str
    password: str


class MemberResponse(BaseModel):
    project_id: UUID
    person_id: UUID
    display_name: str
    email: str
    member_role: str


class LoginRequest(BaseModel):
    project_id: UUID
    email: str
    password: str


class LoginResponse(BaseModel):
    authenticated: bool
    member: MemberResponse


class CreateUploadLinkRequest(BaseModel):
    label: str
    contributor_role: str
    expires_in_days: int | None = 30


class UploadLinkResponse(BaseModel):
    id: UUID
    project_id: UUID
    label: str
    contributor_role: str
    expires_at: datetime | None
    is_active: bool
    created_at: datetime


class CreateUploadLinkResponse(BaseModel):
    link: UploadLinkResponse
    raw_token: str


class VersionCandidateResponse(BaseModel):
    profile_id: str
    artifact_id: str
    title: str
    similarity: float
    version_lifecycle: str
    suggested_action: str


class DocProfileResponse(BaseModel):
    id: UUID
    cert_project_id: UUID
    artifact_id: UUID
    artifact_version_id: UUID
    title: str
    original_filename: str
    sha256: str
    size_bytes: int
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


class IngestDocumentResultResponse(BaseModel):
    profile: DocProfileResponse
    deduplicated: bool
    pii_categories: dict[str, int]
    similar_version_candidates: list[VersionCandidateResponse]


class BatchUploadResponse(BaseModel):
    results: list[IngestDocumentResultResponse]


class ChunkResponse(BaseModel):
    id: UUID
    seq: int
    text: str
    locator: dict[str, Any]


class UpdateLifecycleRequest(BaseModel):
    version_lifecycle: str
    supersedes_artifact_id: UUID | None = None


class ManualScanSummaryRequest(BaseModel):
    summary_text: str
