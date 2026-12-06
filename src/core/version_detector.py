"""Detect highly similar old-vs-new policy/SOP versions upon upload (ING-01)."""

from __future__ import annotations

import re
from dataclasses import dataclass

_RE_ASCII_TOKENS = re.compile(r"[a-z0-9]+")
_RE_CJK_RUNS = re.compile(r"[\u4e00-\u9fff]+")
_RE_VERSION_YEAR = re.compile(r"(?:20\d{2}|1[01]\d(?=\s*年)|(?<=v)\d+(?:\.\d+)?)", re.IGNORECASE)


@dataclass(slots=True, frozen=True)
class ExistingDocRef:
    """Minimal summary of an already ingested document for similarity comparison."""

    profile_id: str
    artifact_id: str
    title: str
    sample_text: str
    version_lifecycle: str


@dataclass(slots=True, frozen=True)
class VersionCandidate:
    """Candidate older/related policy detected during upload."""

    profile_id: str
    artifact_id: str
    title: str
    similarity: float
    version_lifecycle: str
    suggested_action: str


def _feature_set(text: str) -> set[str]:
    lowered = text.lower()
    feats: set[str] = set()
    for tok in _RE_ASCII_TOKENS.findall(lowered):
        # Exclude pure years/version numbers so 2024 vs 2026 doesn't penalize matching SOPs
        if re.fullmatch(r"20\d{2}|v?\d+", tok):
            continue
        feats.add(tok)
    for run in _RE_CJK_RUNS.findall(lowered):
        if len(run) == 1:
            feats.add(run)
        else:
            for i in range(len(run) - 1):
                feats.add(run[i : i + 2])
    return feats


def _dice_similarity(a: set[str], b: set[str]) -> float:
    if not a or not b:
        return 0.0
    overlap = len(a & b)
    return (2.0 * overlap) / (len(a) + len(b))


def _extract_max_version_hint(text: str) -> float:
    hints: list[float] = []
    for raw in _RE_VERSION_YEAR.findall(text):
        try:
            val = float(raw)
            if 100 <= val < 200:  # ROC year -> CE
                val += 1911.0
            hints.append(val)
        except ValueError:
            continue
    return max(hints) if hints else 0.0


def detect_similar_versions(
    new_title: str,
    new_text: str,
    existing_docs: list[ExistingDocRef],
    threshold: float = 0.60,
) -> list[VersionCandidate]:
    """Identify highly similar existing active documents to prevent old/new SOP conflicts."""
    new_title_feats = _feature_set(new_title)
    new_body_feats = _feature_set(new_text[:3000])
    new_ver = _extract_max_version_hint(f"{new_title} {new_text[:500]}")

    matches: list[VersionCandidate] = []
    for existing in existing_docs:
        title_sim = _dice_similarity(new_title_feats, _feature_set(existing.title))
        body_sim = _dice_similarity(new_body_feats, _feature_set(existing.sample_text[:3000]))
        if not new_body_feats or not existing.sample_text.strip():
            blended = title_sim
        else:
            blended = 0.45 * title_sim + 0.55 * body_sim

        score = max(blended, 0.85 * title_sim if title_sim >= 0.72 else 0.0)
        if score >= threshold:
            existing_ver = _extract_max_version_hint(f"{existing.title} {existing.sample_text[:500]}")
            if existing.version_lifecycle == "active" and new_ver >= existing_ver:
                action = "mark_existing_historical"
            else:
                action = "review_version_relationship"
            matches.append(
                VersionCandidate(
                    profile_id=existing.profile_id,
                    artifact_id=existing.artifact_id,
                    title=existing.title,
                    similarity=round(score, 3),
                    version_lifecycle=existing.version_lifecycle,
                    suggested_action=action,
                )
            )

    matches.sort(key=lambda c: c.similarity, reverse=True)
    return matches
