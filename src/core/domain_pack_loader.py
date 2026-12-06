"""Domain pack YAML loader, ADR-0003 copyright guard, and initial checklist builder."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

import yaml


class CopyrightPolicyError(ValueError):
    """Raised when a non-full domain pack attempts to store protected body_text (ADR-0003)."""


class DomainPackFormatError(ValueError):
    """Raised when domain pack YAML is malformed or missing mandatory fields."""


@dataclass(slots=True)
class StandardDef:
    code: str
    title: str
    seq: int
    is_mandatory: bool
    criteria_guide: str
    expected_pdca: list[str]
    typical_evidence: list[str]
    summary: str | None = None
    body_text: str | None = None


@dataclass(slots=True)
class ChapterDef:
    code: str
    title: str
    seq: int
    standards: list[StandardDef] = field(default_factory=list)


@dataclass(slots=True)
class DomainPackData:
    code: str
    name: str
    publisher: str | None
    kind: str
    text_policy: str
    version_label: str
    source_note: str | None
    chapters: list[ChapterDef]


@dataclass(slots=True)
class InitialChecklistEntry:
    standard_code: str
    standard_title: str
    is_mandatory: bool
    expected_pdca: list[str]
    item_label: str


def _assert_no_forbidden_body_text(text_policy: str, node: dict[str, Any], code: str) -> None:
    if text_policy in ("summary", "structure_only"):
        body_text = node.get("body_text")
        if body_text is not None:
            raise CopyrightPolicyError(
                f"framework text_policy={text_policy} 禁止儲存官方條文原文 body_text（條款 {code}，ADR-0003）"
            )


def load_domain_pack_from_yaml(yaml_text: str) -> DomainPackData:
    """Parse and validate a healthcare certification YAML pack under ADR-0003 & ADR-0013."""
    raw = yaml.safe_load(yaml_text)
    if not isinstance(raw, dict) or "framework" not in raw or "chapters" not in raw:
        raise DomainPackFormatError("Domain pack YAML 必須包含 framework 與 chapters 欄位")

    fw = raw["framework"]
    if not isinstance(fw, dict):
        raise DomainPackFormatError("framework 必須為對應表")

    text_policy = str(fw.get("text_policy", "structure_only"))
    if text_policy not in ("full", "summary", "structure_only"):
        raise DomainPackFormatError(f"不支援的 text_policy: {text_policy}")

    chapters: list[ChapterDef] = []
    for c_seq, ch_raw in enumerate(raw["chapters"], start=1):
        ch_code = str(ch_raw.get("code", "")).strip()
        ch_title = str(ch_raw.get("title", "")).strip()
        if not ch_code or not ch_title:
            raise DomainPackFormatError("chapter 必須包含 code 與 title")
        _assert_no_forbidden_body_text(text_policy, ch_raw, ch_code)

        standards: list[StandardDef] = []
        for s_seq, std_raw in enumerate(ch_raw.get("standards", []), start=1):
            s_code = str(std_raw.get("code", "")).strip()
            s_title = str(std_raw.get("title", "")).strip()
            if not s_code or not s_title:
                raise DomainPackFormatError(f"條款缺少 code 或 title (chapter {ch_code})")
            _assert_no_forbidden_body_text(text_policy, std_raw, s_code)

            guide = str(std_raw.get("criteria_guide", "")).strip()
            summary = std_raw.get("summary") or (guide[:120] if guide else None)
            standards.append(
                StandardDef(
                    code=s_code,
                    title=s_title,
                    seq=s_seq,
                    is_mandatory=bool(std_raw.get("is_mandatory", False)),
                    criteria_guide=guide,
                    expected_pdca=[str(p) for p in std_raw.get("expected_pdca", [])],
                    typical_evidence=[str(e) for e in std_raw.get("typical_evidence", [])],
                    summary=str(summary) if summary is not None else None,
                    body_text=std_raw.get("body_text"),
                )
            )
        chapters.append(ChapterDef(code=ch_code, title=ch_title, seq=c_seq, standards=standards))

    return DomainPackData(
        code=str(fw["code"]).strip(),
        name=str(fw["name"]).strip(),
        publisher=fw.get("publisher"),
        kind=str(fw.get("kind", "disease_certification")),
        text_policy=text_policy,
        version_label=str(fw.get("version_label", "1.0")),
        source_note=fw.get("source_note"),
        chapters=chapters,
    )


def generate_initial_checklist(pack: DomainPackData) -> list[InitialChecklistEntry]:
    """Generate turnkey initial required-document checklist from typical_evidence (CERT-01)."""
    entries: list[InitialChecklistEntry] = []
    for ch in pack.chapters:
        for std in ch.standards:
            for item_label in std.typical_evidence:
                entries.append(
                    InitialChecklistEntry(
                        standard_code=std.code,
                        standard_title=std.title,
                        is_mandatory=std.is_mandatory,
                        expected_pdca=list(std.expected_pdca),
                        item_label=item_label,
                    )
                )
    return entries
