"""AI 服務層：七大任務型別介面與 1024 維嵌入向量閘道（ADR-0005、ADR-0006、ADR-0018）。"""

from __future__ import annotations

import hashlib
import math
from typing import Literal, Protocol

from pydantic import BaseModel, Field

EMBEDDING_DIMENSION = 1024

TASK_NAMES: tuple[str, ...] = (
    "profile_doc",
    "place_in_framework",
    "link_documents",
    "extract_references_and_metrics",
    "audit_consistency",
    "audit_self_assessment_claims",
    "draft_self_assessment",
    "triangulate_masters",
    "simulate_tracer",
)


class MaskedChunkPayload(BaseModel):
    """AI 任務輸入專用切段負載：強制僅能傳入去識別遮蔽後之文本，隔離原始檔案（NFRV-02）。"""

    chunk_id: str
    masked_text: str = Field(min_length=1)
    locator: dict[str, object] = Field(default_factory=dict)


class SourceCitation(BaseModel):
    """強制每一筆 AI 判斷皆附帶之原文切段出處（ADR-0006）。"""

    chunk_id: str
    page_or_slide: str
    quote: str = Field(min_length=1)


class ProfileDocOutput(BaseModel):
    """GRP-01：文件角色定性輸出。"""

    pdca_role: Literal["P", "D", "C", "A"]
    care_stage: str
    care_settings: list[str] = Field(default_factory=list)
    period_label: str | None = None
    last_substantive_revision_date: str | None = None
    summary: str
    citations: list[SourceCitation] = Field(min_length=1)
    review_status: Literal["pending"] = "pending"


class FrameworkPlacement(BaseModel):
    requirement_code: str
    coverage_level: Literal["full", "partial"]
    rationale: str
    citations: list[SourceCitation] = Field(min_length=1)


class PlaceInFrameworkOutput(BaseModel):
    """GRP-02：認證條款反推定位輸出。"""

    placements: list[FrameworkPlacement] = Field(default_factory=list)
    review_status: Literal["pending"] = "pending"


class DocumentLinkSuggestion(BaseModel):
    from_artifact_id: str
    to_artifact_id: str
    relation: Literal["implements", "evidences", "improves", "cites", "uses_form"]
    rationale: str
    citations: list[SourceCitation] = Field(min_length=1)


class LinkDocumentsOutput(BaseModel):
    """GRP-03：跨文件 PDCA 連線建議。"""

    links: list[DocumentLinkSuggestion] = Field(default_factory=list)
    review_status: Literal["pending"] = "pending"


class ExtractedReference(BaseModel):
    ref_kind: Literal["sop_code", "policy", "meeting_date", "drill_date", "figure"]
    ref_key: str
    requirement_code: str | None = None
    citation: SourceCitation


class ExtractedMetricFact(BaseModel):
    fact_category: Literal["staffing", "capacity", "volume", "indicator", "threshold", "cutoff"]
    metric_key: str
    care_setting: str | None = None
    numerator: float | None = None
    denominator: float | None = None
    value_numeric: float | None = None
    value_text: str | None = None
    unit: str | None = None
    threshold_text: str | None = None
    period_label: str | None = None
    requirement_code: str | None = None
    citation: SourceCitation


class ExtractReferencesAndMetricsOutput(BaseModel):
    """GRP-06／GAUD-05：雙向引用與指標事實抽取輸出。"""

    references: list[ExtractedReference] = Field(default_factory=list)
    metrics: list[ExtractedMetricFact] = Field(default_factory=list)
    review_status: Literal["pending"] = "pending"


class ConsistencyFindingSuggestion(BaseModel):
    kind: Literal["consistency", "completeness", "gap", "symmetry_gap"]
    requirement_code: str | None = None
    find_summary: str
    explanation: str
    grade: Literal["critical", "major", "minor", "observation"]
    citations: list[SourceCitation] = Field(min_length=1)


class AuditConsistencyOutput(BaseModel):
    """GAUD-01～03：圖譜一致性與完整性稽核發現。"""

    findings: list[ConsistencyFindingSuggestion] = Field(default_factory=list)
    review_status: Literal["pending"] = "pending"


class ClaimConflictSuggestion(BaseModel):
    metric_key: str
    find_summary: str
    explanation: str
    grade: Literal["critical", "major", "minor", "observation"]
    citations: list[SourceCitation] = Field(min_length=2)


class AuditClaimsOutput(BaseModel):
    """GAUD-05（M2 擴充 GAUD-06）：自評表內部跨條文指標帳本矛盾發現。"""

    conflicts: list[ClaimConflictSuggestion] = Field(default_factory=list)
    review_status: Literal["pending"] = "pending"


class DraftSelfAssessmentOutput(BaseModel):
    """SA-02：零幻覺自評草稿或增量 Diff 建議。"""

    requirement_code: str
    mode: Literal["from_blank", "incremental_revise"]
    draft_text: str
    missing_evidence_markers: list[str] = Field(default_factory=list)
    citations: list[SourceCitation] = Field(default_factory=list)
    review_status: Literal["pending"] = "pending"


class TriangulateMastersOutput(BaseModel):
    """GAUD-06：三大主檔（自評表 × 計畫書 × 成果簡報）交叉校對輸出。"""

    discrepancies_count: int = 0
    criteria_drifts_count: int = 0
    coverage_gaps_count: int = 0


class SimulateTracerOutput(BaseModel):
    """GAUD-04：模擬評鑑委員 Tracer 壓力測試追問生成輸出。"""

    questions_count: int = 0


class EmbeddingGateway(Protocol):
    """嵌入向量閘道抽象介面（對齊 1024 維 pgvector）；僅接收去識別遮蔽後文字。"""

    model_name: str

    def embed_texts(self, texts: list[str]) -> list[list[float]]: ...


class DeterministicHashEmbeddingGateway:
    """純離線測試用確定性 1024 維向量產生器（不呼叫外部網路）。"""

    def __init__(self, model_name: str = "offline-hash-1024") -> None:
        self.model_name = model_name

    def embed_texts(self, texts: list[str]) -> list[list[float]]:
        vectors: list[list[float]] = []
        for text in texts:
            vec = [0.0] * EMBEDDING_DIMENSION
            for token in text.split():
                digest = hashlib.sha256(token.encode("utf-8")).digest()
                idx = int.from_bytes(digest[:2], "big") % EMBEDDING_DIMENSION
                sign = 1.0 if digest[2] % 2 == 0 else -1.0
                vec[idx] += sign
            norm = math.sqrt(sum(v * v for v in vec)) or 1.0
            vectors.append([v / norm for v in vec])
        return vectors
