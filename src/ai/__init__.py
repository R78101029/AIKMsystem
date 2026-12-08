"""AI 服務層公開介面。"""

from src.ai.gateway import AiRunTelemetry, AiTaskGateway, DeterministicClinicalAiEngine
from src.ai.tasks import (
    EMBEDDING_DIMENSION,
    TASK_NAMES,
    AuditClaimsOutput,
    AuditConsistencyOutput,
    DeterministicHashEmbeddingGateway,
    DraftSelfAssessmentOutput,
    EmbeddingGateway,
    ExtractReferencesAndMetricsOutput,
    LinkDocumentsOutput,
    MaskedChunkPayload,
    PlaceInFrameworkOutput,
    ProfileDocOutput,
    SourceCitation,
)

__all__ = [
    "AiRunTelemetry",
    "AiTaskGateway",
    "AuditClaimsOutput",
    "AuditConsistencyOutput",
    "DeterministicClinicalAiEngine",
    "DeterministicHashEmbeddingGateway",
    "DraftSelfAssessmentOutput",
    "EMBEDDING_DIMENSION",
    "EmbeddingGateway",
    "ExtractReferencesAndMetricsOutput",
    "LinkDocumentsOutput",
    "MaskedChunkPayload",
    "PlaceInFrameworkOutput",
    "ProfileDocOutput",
    "SourceCitation",
    "TASK_NAMES",
]
