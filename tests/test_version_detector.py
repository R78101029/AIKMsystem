"""Tests for old-vs-new high-similarity policy detection (ING-01)."""

from src.adapters.ocr_adapter import NullOcrAdapter
from src.adapters.parsers import parse_document
from src.core.version_detector import ExistingDocRef, detect_similar_versions
from tools.generate_ckd_demo_fixtures import (
    build_case_note_md,
    build_sop_2024_docx,
    build_sop_2026_docx,
)


def test_detects_new_sop_similar_to_old_active_sop() -> None:
    old_text = parse_document("ckd_sop_2024_v1.docx", build_sop_2024_docx()).full_text
    new_text = parse_document("ckd_sop_2026_v2.docx", build_sop_2026_docx()).full_text
    unrelated_text = parse_document("notes.md", build_case_note_md()).full_text

    existing = [
        ExistingDocRef(
            profile_id="prof-old",
            artifact_id="art-old",
            title="CKD-SOP-01 慢性腎臟病篩檢與收案標準作業程序（2024年版）",
            sample_text=old_text,
            version_lifecycle="active",
        ),
        ExistingDocRef(
            profile_id="prof-note",
            artifact_id="art-note",
            title="跨職類個案照護檢討紀錄",
            sample_text=unrelated_text,
            version_lifecycle="active",
        ),
    ]

    matches = detect_similar_versions(
        "CKD-SOP-01 慢性腎臟病篩檢與收案標準作業程序（2026現行版）",
        new_text,
        existing,
    )
    assert len(matches) == 1
    assert matches[0].profile_id == "prof-old"
    assert matches[0].similarity >= 0.60
    assert matches[0].suggested_action == "mark_existing_historical"


def test_unrelated_meeting_pdf_triggers_no_false_positive() -> None:
    old_text = parse_document("ckd_sop_2024_v1.docx", build_sop_2024_docx()).full_text
    meeting_text = parse_document(
        "meeting.pdf",
        build_case_note_md(),  # markdown-like text check via unrelated sample
        ocr_adapter=NullOcrAdapter(),
    ).full_text

    existing = [
        ExistingDocRef(
            profile_id="prof-old",
            artifact_id="art-old",
            title="CKD-SOP-01 慢性腎臟病篩檢與收案標準作業程序（2024年版）",
            sample_text=old_text,
            version_lifecycle="active",
        )
    ]
    assert detect_similar_versions("2026 Q1 會議紀錄", meeting_text, existing) == []
