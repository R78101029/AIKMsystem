"""Tests for dual-track PII masking with project clinical team whitelist (ING-04)."""

from src.adapters.models import ParsedChunk
from src.core.pii_masker import PiiMasker


def test_masks_patient_pii_while_preserving_whitelisted_clinical_team(ckd_team_whitelist: list[str]) -> None:
    masker = PiiMasker(ckd_team_whitelist)
    sample = (
        "主席：陳志明醫師\n"
        "出席人員：陳志明醫師、林怡君個管師、張雅婷營養師、吳建宏藥師\n"
        "個案討論：\n"
        "病人姓名：趙大華  病歷號：MRN-884512  身分證：A123456789  電話：0912-345-678\n"
        "市話聯絡：02-2712-3456  患者姓名：林阿美\n"
    )
    res = masker.mask_text(sample)

    assert "趙大華" not in res.masked_text
    assert "林阿美" not in res.masked_text
    assert "MRN-884512" not in res.masked_text
    assert "A123456789" not in res.masked_text
    assert "0912-345-678" not in res.masked_text
    assert "02-2712-3456" not in res.masked_text

    assert "[PATIENT_REDACTED]" in res.masked_text
    assert "[MRN_REDACTED]" in res.masked_text
    assert "[ID_REDACTED]" in res.masked_text
    assert "[PHONE_REDACTED]" in res.masked_text

    # Clinical team whitelist members MUST remain unmasked
    for member in ["陳志明醫師", "林怡君個管師", "張雅婷營養師", "吳建宏藥師"]:
        assert member in res.masked_text

    assert res.masked_count == 6
    assert res.categories["national_id"] == 1
    assert res.categories["phone"] == 2
    assert res.categories["mrn"] == 1
    assert res.categories["patient_name"] == 2


def test_mask_chunks_preserves_locators_and_counts(ckd_team_whitelist: list[str]) -> None:
    masker = PiiMasker(ckd_team_whitelist)
    chunks = [
        ParsedChunk(seq=1, text="個案：王伯伯 病歷號：C-10029", locator={"page": 1}),
        ParsedChunk(seq=2, text="主席：陳志明\n個案：陳志明", locator={"page": 2}),
    ]
    masked, total, cats = masker.mask_chunks(chunks)

    assert total == 2
    assert cats == {"mrn": 1, "patient_name": 1}
    assert masked[0].locator == {"page": 1}
    assert "[PATIENT_REDACTED]" in masked[0].text
    assert "[MRN_REDACTED]" in masked[0].text
    # Even if matched in a labeled pattern, whitelisted clinician name stays unmasked
    assert "陳志明" in masked[1].text
