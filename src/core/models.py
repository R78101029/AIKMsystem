"""疾病認證核心領域資料模型（DTO）。"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Literal

from src.adapters.parsers import DocxComment
from src.adapters.storage import StoredBlob
from src.core.ssot_diff import SsotEvaluation

DeliverableRole = Literal["self_assessment", "plan", "presentation", "sop_registry", "evidence"]
MASTER_ROLES = {"self_assessment", "plan", "presentation", "sop_registry"}


@dataclass
class StoredChunkRecord:
    """經去識別遮蔽後保留 locator 之切段紀錄。"""

    seq: int
    masked_text: str
    locator: dict[str, Any]
    pii_masked_count: int
    chunk_id: str = ""
    embedding: list[float] | None = None
    embedding_model: str | None = None


@dataclass
class IngestedArtifactRecord:
    """已攝取並受 SSOT 管理之文件紀錄。"""

    artifact_id: str
    filename: str
    deliverable_role: DeliverableRole
    is_active_master: bool
    blob: StoredBlob
    content_fingerprint: str
    ssot_evaluation: SsotEvaluation
    total_pii_masked: int
    pii_counts_by_type: dict[str, int]
    detected_clauses: list[str]
    docx_comments: list[DocxComment]
    embedded_media_count: int
    chunks: list[StoredChunkRecord]
    artifact_version_id: str = ""
    mime_type: str = "application/octet-stream"
    embedded_media: list[dict[str, Any]] = field(default_factory=list)
    scanned_pages: list[int] = field(default_factory=list)
    created_at: datetime = field(default_factory=lambda: datetime.now(timezone.utc))


@dataclass
class DocProfileRecord:
    """文件定性結果（GRP-01）。"""

    profile_id: str
    artifact_version_id: str
    artifact_id: str
    pdca_role: Literal["P", "D", "C", "A"]
    care_stage: str
    care_settings: list[str]
    period_label: str | None
    last_substantive_revision_date: str | None
    summary: str
    pii_masked_count: int
    review_status: Literal["pending", "accepted", "rejected"] = "pending"
    ai_run_id: str | None = None


@dataclass
class ArtifactPlacementRecord:
    """文件對應認證條款之圖譜連線（GRP-02）。"""

    edge_id: str
    artifact_id: str
    requirement_code: str
    coverage_level: Literal["full", "partial"]
    rationale: str
    origin: Literal["ai", "manual"] = "ai"
    review_status: Literal["pending", "accepted", "rejected"] = "pending"
    citations: list[dict[str, Any]] = field(default_factory=list)


@dataclass
class ArtifactLinkRecord:
    """跨文件 PDCA 關聯邊（GRP-03）。"""

    edge_id: str
    from_artifact_id: str
    to_artifact_id: str
    relation: Literal["cites", "implements", "supersedes", "uses_form", "evidences", "improves"]
    origin: Literal["ai", "manual"] = "ai"
    review_status: Literal["pending", "accepted", "rejected"] = "pending"
    citations: list[dict[str, Any]] = field(default_factory=list)


@dataclass
class PlaceholderReferenceRecord:
    """雙向建圖之懸空引用待索取佔位節點（GRP-06）。"""

    placeholder_id: str
    ref_kind: Literal["sop_code", "policy", "meeting_date", "drill_date", "figure"]
    ref_key: str
    inferred_owner_unit: str
    referenced_requirement_codes: list[str] = field(default_factory=list)
    source_artifact_version_id: str | None = None
    source_chunk_id: str | None = None
    resolved_artifact_id: str | None = None
    status: Literal["missing", "requested", "resolved", "dismissed"] = "missing"


@dataclass
class MetricFactRecord:
    """標準事實與指標帳本項目（GAUD-05）。"""

    fact_id: str
    artifact_version_id: str
    requirement_code: str | None
    chunk_id: str | None
    fact_category: Literal["staffing", "capacity", "volume", "indicator", "threshold", "cutoff"]
    metric_key: str
    care_setting: str | None
    numerator: float | None
    denominator: float | None
    value_numeric: float | None
    value_text: str | None
    unit: str | None
    threshold_text: str | None
    period_label: str | None
    arithmetic_valid: bool | None
    review_status: Literal["pending", "accepted", "rejected"] = "pending"
    source_quote: str = ""
    page_or_slide: str = "1"


@dataclass
class FindingRecord:
    """稽核發現或外部預評意見（GAUD-01～07）。"""

    finding_id: str
    source_type: Literal["ai_audit", "previous_cert", "presurvey"]
    kind: Literal[
        "consistency",
        "completeness",
        "gap",
        "change_impact",
        "ledger_conflict",
        "symmetry_gap",
        "external_review",
    ]
    requirement_code: str | None
    affected_requirement_codes: list[str]
    find_summary: str
    explanation: str
    grade: Literal["critical", "major", "minor", "observation"]
    citations: list[dict[str, Any]] = field(default_factory=list)
    status: Literal["open", "confirmed", "dismissed", "resolved"] = "open"
    ai_run_id: str | None = None


@dataclass
class ActionItemRecord:
    """改善行動與 MVE 最短可交物追蹤（GAUD-07）。"""

    action_id: str
    finding_id: str
    title: str
    mve_spec: str
    owner_name: str = "認證主責窗口"
    due_date: str | None = None
    status: Literal["open", "in_progress", "done", "verified", "cancelled"] = "open"
    verification_artifact_version_id: str | None = None
    sync_draft_status: Literal["none", "pending_draft_update", "synced"] = "none"


@dataclass
class SelfAssessmentDraftRecord:
    """雙模式自評條款草稿（SA-01～05）。"""

    draft_id: str
    requirement_code: str
    mode: Literal["from_blank", "incremental_revise"]
    baseline_text: str
    draft_text: str
    missing_evidence_markers: list[str] = field(default_factory=list)
    citations: list[dict[str, Any]] = field(default_factory=list)
    rendered_page_count: float | None = None
    layout_gate_status: Literal["pending", "pass", "over_limit", "has_comments"] = "pending"
    needs_resync_from_mve: bool = False
    human_status: Literal["draft", "in_review", "approved", "exported"] = "draft"
    export_version: int = 0
    ai_run_id: str | None = None
    diff_summary: list[str] = field(default_factory=list)


@dataclass
class AiRunRecord:
    """每次 AI 任務呼叫之可稽核留痕（AISV-02）。"""

    ai_run_id: str
    task: str
    model_provider: str
    model_name: str
    prompt_version: str
    input_sha256: str
    output: dict[str, Any]
    status: Literal["ok", "error", "timeout"] = "ok"
    latency_ms: int = 0
    tokens_in: int = 0
    tokens_out: int = 0
    created_at: datetime = field(default_factory=lambda: datetime.now(timezone.utc))


@dataclass
class HumanReviewRecord:
    """人審確認與回饋紀錄（ADR-0006）。"""

    review_id: str
    subject_type: str
    subject_id: str
    verdict: Literal["accept", "edit", "reject"]
    comment: str = ""
    reviewer_name: str = "專案團隊成員"
    created_at: datetime = field(default_factory=lambda: datetime.now(timezone.utc))


@dataclass
class EmbeddedMediaRecord:
    """內嵌截圖與影像佐證原檔密碼學溯源紀錄（ING-05）。"""

    media_id: str
    artifact_id: str
    artifact_version_id: str
    filename: str
    deliverable_role: DeliverableRole
    media_path: str
    media_sha256: str
    mime_type: str
    size_bytes: int
    clause_code: str | None = None
    locator: dict[str, Any] = field(default_factory=dict)
    caption_text: str = ""
    source_artifact_id: str | None = None
    binding_status: Literal["unbound_orphan", "auto_bound", "manual_bound", "exempt"] = "unbound_orphan"


@dataclass
class TracerQuestionRecord:
    """模擬評鑑委員 Tracer 現場追問壓力測試項目（GAUD-04）。"""

    tracer_id: str
    journey_stage: str
    target_role: Literal["physician", "case_manager", "nurse", "pharmacist_dietitian", "qc"]
    weakness_trigger: str
    clause_codes: list[str]
    question_text: str
    expected_evidence: str
    remediation_tip: str
    citations: list[dict[str, Any]] = field(default_factory=list)
    ai_run_id: str | None = None


@dataclass
class ProjectMemberRecord:
    """專科認證團隊成員與角色權限紀錄（CERT-04）。"""

    person_id: str
    display_name: str
    email: str
    project_role: Literal["physician", "case_manager", "qc", "admin"]
    joined_at: datetime = field(default_factory=lambda: datetime.now(timezone.utc))


@dataclass
class AuditLogEntryRecord:
    """不可竄改之認證操作稽核軌跡項目（NFRV-02）。"""

    log_id: str
    actor_kind: Literal["person", "system", "ai"]
    actor_name: str
    action: str
    entity_type: str
    entity_id: str | None = None
    diff: dict[str, Any] = field(default_factory=dict)
    at: datetime = field(default_factory=lambda: datetime.now(timezone.utc))


@dataclass
class CertProjectRecord:
    """疾病認證專案工作區（CERT-01）。"""

    project_id: str
    code: str
    name: str
    disease_code: str
    data_cutoff_label: str
    institutional_profile: dict[str, Any] = field(default_factory=dict)
    page_limit_per_clause: int = 2
    created_at: datetime = field(default_factory=lambda: datetime.now(timezone.utc))
    artifacts: list[IngestedArtifactRecord] = field(default_factory=list)
    doc_profiles: list[DocProfileRecord] = field(default_factory=list)
    placements: list[ArtifactPlacementRecord] = field(default_factory=list)
    links: list[ArtifactLinkRecord] = field(default_factory=list)
    placeholders: list[PlaceholderReferenceRecord] = field(default_factory=list)
    metrics: list[MetricFactRecord] = field(default_factory=list)
    findings: list[FindingRecord] = field(default_factory=list)
    actions: list[ActionItemRecord] = field(default_factory=list)
    drafts: list[SelfAssessmentDraftRecord] = field(default_factory=list)
    embedded_media: list[EmbeddedMediaRecord] = field(default_factory=list)
    tracer_questions: list[TracerQuestionRecord] = field(default_factory=list)
    members: list[ProjectMemberRecord] = field(default_factory=list)
    audit_logs: list[AuditLogEntryRecord] = field(default_factory=list)
    ai_runs: list[AiRunRecord] = field(default_factory=list)
    human_reviews: list[HumanReviewRecord] = field(default_factory=list)
