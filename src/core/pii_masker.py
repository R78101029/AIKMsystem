"""Dual-track PII masking with project clinical team whitelist protection (ING-04)."""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from src.adapters.models import ParsedChunk

# Taiwan National ID (no CJK word-boundary trap)
_RE_TW_ID = re.compile(r"(?<![A-Za-z0-9])[A-Z][1289]\d{8}(?![A-Za-z0-9])")

# Taiwan mobile (09XX-XXX-XXX) and landline (0X-XXXX-XXXX)
_RE_MOBILE = re.compile(r"(?<![A-Za-z0-9])09\d{2}[-\s]?\d{3}[-\s]?\d{3}(?![0-9])")
_RE_LANDLINE = re.compile(r"(?<![A-Za-z0-9])0[2-8][-\s]?\d{3,4}[-\s]?\d{4}(?![0-9])")

# Labeled medical record / chart number
_RE_MRN = re.compile(
    r"((?:病歷號碼|病歷號|MRN|Chart\s*No\.?|個案病歷號)\s*[：:]\s*)([A-Za-z0-9\-]{4,20})",
    re.IGNORECASE,
)

# Labeled patient name (protects clinical team members if in whitelist)
_RE_PATIENT_LABEL = re.compile(
    r"((?:病人姓名|病患姓名|個案姓名|患者姓名|病人|病患|個案|患者)\s*[：:]\s*)([\u4e00-\u9fff]{2,4})"
)

_ROLE_SUFFIXES = (
    "主任醫師",
    "主治醫師",
    "個管師",
    "管理師",
    "護理師",
    "營養師",
    "藥師",
    "社工師",
    "物理治療師",
    "醫師",
    "主任",
    "組長",
    "科長",
    "委員",
    "專員",
    "督導",
)


def _normalize_whitelist(team_whitelist: list[str] | tuple[str, ...]) -> set[str]:
    names: set[str] = set()
    for raw in team_whitelist:
        cleaned = re.sub(r"\s+", "", str(raw or "")).strip()
        if not cleaned:
            continue
        names.add(cleaned)
        stripped = cleaned
        for suffix in _ROLE_SUFFIXES:
            if stripped.endswith(suffix) and len(stripped) > len(suffix) + 1:
                stripped = stripped[: -len(suffix)].strip()
                names.add(stripped)
    return names


@dataclass(slots=True)
class MaskResult:
    """Result of masking a single text segment."""

    masked_text: str
    masked_count: int
    categories: dict[str, int] = field(default_factory=dict)


class PiiMasker:
    """Redacts patient PII while preserving whitelisted clinical team names."""

    def __init__(self, team_whitelist: list[str] | None = None) -> None:
        self.raw_whitelist = list(team_whitelist or [])
        self.protected_names = _normalize_whitelist(self.raw_whitelist)

    def _is_whitelisted(self, candidate: str) -> bool:
        norm = re.sub(r"\s+", "", candidate).strip()
        if norm in self.protected_names:
            return True
        for name in self.protected_names:
            if len(name) >= 2 and (norm == name or norm.startswith(name)):
                return True
        return False

    def mask_text(self, text: str) -> MaskResult:
        if not text:
            return MaskResult(masked_text="", masked_count=0, categories={})

        counts: dict[str, int] = {}

        def bump(cat: str) -> None:
            counts[cat] = counts.get(cat, 0) + 1

        def sub_id(_: re.Match[str]) -> str:
            bump("national_id")
            return "[ID_REDACTED]"

        def sub_phone(_: re.Match[str]) -> str:
            bump("phone")
            return "[PHONE_REDACTED]"

        def sub_mrn(match: re.Match[str]) -> str:
            bump("mrn")
            return f"{match.group(1)}[MRN_REDACTED]"

        def sub_patient(match: re.Match[str]) -> str:
            candidate = match.group(2)
            if self._is_whitelisted(candidate):
                return match.group(0)
            bump("patient_name")
            return f"{match.group(1)}[PATIENT_REDACTED]"

        out = _RE_TW_ID.sub(sub_id, text)
        out = _RE_MOBILE.sub(sub_phone, out)
        out = _RE_LANDLINE.sub(sub_phone, out)
        out = _RE_MRN.sub(sub_mrn, out)
        out = _RE_PATIENT_LABEL.sub(sub_patient, out)

        total = sum(counts.values())
        return MaskResult(masked_text=out, masked_count=total, categories=counts)

    def mask_chunks(
        self, chunks: list[ParsedChunk]
    ) -> tuple[list[ParsedChunk], int, dict[str, int]]:
        masked_chunks: list[ParsedChunk] = []
        total_masked = 0
        agg_cats: dict[str, int] = {}

        for ch in chunks:
            res = self.mask_text(ch.text)
            total_masked += res.masked_count
            for k, v in res.categories.items():
                agg_cats[k] = agg_cats.get(k, 0) + v
            masked_chunks.append(
                ParsedChunk(
                    seq=ch.seq,
                    text=res.masked_text,
                    locator=dict(ch.locator),
                    is_image_only=ch.is_image_only,
                )
            )
        return masked_chunks, total_masked, agg_cats
