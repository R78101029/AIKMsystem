"""驗證台灣醫療文件個資遮蔽準確度與誤報防護（ING-04）。"""

from __future__ import annotations

import io

import openpyxl

from src.adapters.parsers import parse_document_bytes
from src.core.pii_masker import is_valid_tw_national_id, mask_chunk_pii, mask_pii
from tests.fixtures.ckd_synthetic_factory import make_synthetic_tw_id


def test_masks_valid_tw_id_mrn_phone_and_patient_name() -> None:
    tw_id = make_synthetic_tw_id()
    sample = (
        "病人姓名：王測試\n"
        f"身分證字號：{tw_id}\n"
        "病歷號：DEMO-998877\n"
        "聯絡電話：0912-345-678\n"
        "市話：(06) 355-3111\n"
    )
    res = mask_pii(sample)
    assert tw_id not in res.masked_text
    assert "DEMO-998877" not in res.masked_text
    assert "王測試" not in res.masked_text
    assert "0912-345-678" not in res.masked_text
    assert "(06) 355-3111" not in res.masked_text
    assert res.masked_count == 5
    assert res.counts_by_type == {
        "national_id": 1,
        "mrn": 1,
        "phone": 2,
        "patient_name": 1,
    }


def test_does_not_mask_sop_codes_or_clinical_metrics() -> None:
    assert is_valid_tw_national_id("A100000000") is False
    clinical_text = (
        "1.4.2 依據 SOP-HD-001 與代碼 A100000000 規範，"
        "115年1-9月 eGFR 14.2、URR>=65% 達成率 95.4%、病歷書寫品質達標。"
    )
    res = mask_pii(clinical_text)
    assert res.masked_count == 0
    assert res.masked_text == clinical_text


def test_header_aware_masking_masks_unlabeled_table_rows_across_xlsx_batches() -> None:
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.append(["病歷號", "姓名", "eGFR"])
    for idx in range(1, 31):
        ws.append([f"MRN{idx:05d}", f"陳某{idx}", 15.0 + idx])
    buf = io.BytesIO()
    wb.save(buf)

    parsed = parse_document_bytes("roster.xlsx", buf.getvalue())
    # 31 列會切成 25 列與 6 列兩段，第二段不含表頭列也必須靠 locator['table_headers'] 遮蔽
    assert len(parsed.chunks) == 2

    masked_all = []
    total = 0
    for ch in parsed.chunks:
        res = mask_chunk_pii(ch.text, ch.locator)
        masked_all.append(res.masked_text)
        total += res.masked_count

    joined = "\n".join(masked_all)
    assert "陳某1" not in joined
    assert "陳某28" not in joined
    assert "MRN00001" not in joined
    assert "MRN00030" not in joined
    assert "病歷號 | 姓名 | eGFR" in joined
    assert total == 60


def test_header_aware_masking_preserves_clinical_staff_names() -> None:
    loc = {"kind": "docx_table", "table_index": 0, "row_index": 1, "table_headers": ["主治醫師姓名", "職稱", "科別"]}
    res = mask_chunk_pii("陳大明 | 科主任 | 腎臟內科", loc)
    assert res.masked_count == 0
    assert "陳大明" in res.masked_text
