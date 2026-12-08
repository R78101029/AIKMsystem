"""核心層公開介面。"""

from src.core.config import Settings, get_settings
from src.core.domain_pack import (
    DomainPack,
    DomainPackRegistry,
    StandardItem,
    load_domain_pack,
    load_domain_pack_registry,
)
from src.core.ingestion import (
    InMemoryProjectRepository,
    IngestionService,
    PostgresProjectRepository,
    build_ingestion_service,
    build_platform_services,
)
from src.core.owner_inference import infer_owner_unit
from src.core.pii_masker import PiiMaskResult, mask_chunk_pii, mask_pii
from src.core.ssot_diff import SsotEvaluation, evaluate_ssot_status

__all__ = [
    "DomainPack",
    "DomainPackRegistry",
    "InMemoryProjectRepository",
    "IngestionService",
    "PostgresProjectRepository",
    "PiiMaskResult",
    "Settings",
    "SsotEvaluation",
    "StandardItem",
    "build_ingestion_service",
    "build_platform_services",
    "evaluate_ssot_status",
    "get_settings",
    "infer_owner_unit",
    "load_domain_pack",
    "load_domain_pack_registry",
    "mask_chunk_pii",
    "mask_pii",
]
