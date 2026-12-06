"""Provider-agnostic interfaces for the 6 v2 disease-cert AI tasks (ADR-0005)."""

from __future__ import annotations

import os
from dataclasses import dataclass
from typing import Any, Protocol


@dataclass(slots=True, frozen=True)
class OpenAICompatibleConfig:
    """Configuration for cloud or on-prem OpenAI-compatible LLM inference."""

    base_url: str
    model: str
    api_key: str = ""
    timeout_seconds: float = 60.0

    @classmethod
    def from_env(cls) -> "OpenAICompatibleConfig":
        return cls(
            base_url=os.getenv("AI_BASE_URL", "http://localhost:11434/v1"),
            model=os.getenv("AI_MODEL", "qwen2.5:14b"),
            api_key=os.getenv("AI_API_KEY", ""),
            timeout_seconds=float(os.getenv("AI_TIMEOUT_SECONDS", "60")),
        )


class DiseaseCertAITasks(Protocol):
    """Contract for the 6 AI tasks in AIKM-ARC-002 v0.2."""

    def profile_doc(self, chunks: list[dict[str, Any]], candidates: list[dict[str, Any]]) -> dict[str, Any]:
        """GRP-01 / ING-01: classify PDCA role, period, care stage, and version suggestion."""

    def place_in_framework(self, doc_profile: dict[str, Any], standards: list[dict[str, Any]]) -> list[dict[str, Any]]:
        """GRP-02 / GRP-04: map document chunks to criteria standards with confidence & quotes."""

    def link_documents(self, doc_profiles: list[dict[str, Any]]) -> list[dict[str, Any]]:
        """GRP-03 / GRP-04: infer P <-> D <-> C <-> A edges across documents."""

    def audit_consistency(self, linked_pairs: list[dict[str, Any]], guides: list[dict[str, Any]]) -> list[dict[str, Any]]:
        """GAUD-02 / GAUD-03: detect active policy vs record/KPI discrepancies & missing elements."""

    def mock_surveyor_qa(self, requirement: dict[str, Any], coverage_summary: dict[str, Any]) -> list[dict[str, Any]]:
        """GAUD-04: generate 3 probable surveyor questions and suggested response hints."""

    def draft_self_assessment(
        self,
        requirement: dict[str, Any],
        confirmed_citations: list[dict[str, Any]],
        word_limit: int = 500,
        existing_locked_draft: str | None = None,
    ) -> dict[str, Any]:
        """SA-02 / SA-03: generate citation-grounded draft or localized 【待補證據】 diff patch."""
