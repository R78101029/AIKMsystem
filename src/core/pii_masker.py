"""台灣醫療文件去識別化（個資遮蔽）模組（ING-04、NFRV-02）。"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

# 台灣身分證與居留證首字母對照表（內政部檢查碼演算法）
_TW_ID_LETTER_MAP: dict[str, int] = {
    "A": 10, "B": 11, "C": 12, "D": 13, "E": 14, "F": 15, "G": 16, "H": 17,
    "I": 34, "J": 18, "K": 19, "L": 20, "M": 21, "N": 22, "O": 35, "P": 23,
    "Q": 24, "R": 25, "S": 26, "T": 27, "U": 28, "V": 29, "W": 32, "X": 30,
    "Y": 31, "Z": 33,
}

# 身分證／新式外來人口統一證號（10碼）與舊式居留證
_TW_ID_CANDIDATE_RE = re.compile(r"\b([A-Z](?:[1289]|[A-D])\d{8})\b")
# 具明確前綴標籤之病歷號（避免誤傷日期、指標數值或 SOP 代碼）
_MRN_RE = re.compile(
    r"((?:病歷號(?:碼)?|MRN|Chart\s*No\.?)\s*(?:[:：#]|\|)\s*)([A-Z0-9-]{5,14})",
    re.IGNORECASE,
)
# 台灣手機與市話號碼
_MOBILE_RE = re.compile(r"(?<!\d)(09\d{2}[-\s]?\d{3}[-\s]?\d{3})(?!\d)")
_LANDLINE_RE = re.compile(r"(?<!\d)(\(0[2-8]\)\s?\d{3,4}[-\s]?\d{4}|0[2-8]-\d{3,4}[-\s]?\d{4})(?!\d)")
# 具明確病人語境之姓名（僅遮蔽「病人姓名：XXX」或表格「姓名 | XXX」）
_PATIENT_NAME_RE = re.compile(
    r"((?:病人|病患|個案|家屬|聯絡人)(?:姓名)?\s*(?:[:：]|\|)\s*)([\u4e00-\u9fff]{2,4})(?=$|[\s,，。；;|\n\)）])"
)

# 團隊職類關鍵字：避免在醫療人力名冊中誤遮醫師或護理師姓名
_STAFF_HEADER_EXCLUSIONS = (
    "醫師", "主治", "護理師", "營養師", "藥師", "社工", "個管師",
    "衛教師", "負責人", "窗口", "職稱", "科別", "主席", "紀錄者",
)

_SENSITIVE_LABELS: dict[str, str] = {
    "patient_name": "[姓名已遮蔽]",
    "mrn": "[病歷號已遮蔽]",
    "national_id": "[身分證已遮蔽]",
    "phone": "[電話已遮蔽]",
    "birth_date": "[生日已遮蔽]",
}


@dataclass
class PiiMaskResult:
    """個資遮蔽結果與分類統計。"""

    masked_text: str
    masked_count: int
    counts_by_type: dict[str, int] = field(default_factory=dict)


def is_valid_tw_national_id(candidate: str) -> bool:
    """驗證台灣身分證字號或居留證號檢查碼，防止誤遮 SOP 編號。"""
    code = candidate.strip().upper()
    if len(code) != 10 or code[0] not in _TW_ID_LETTER_MAP:
        return False

    first_num = _TW_ID_LETTER_MAP[code[0]]
    d1 = first_num // 10
    d2 = first_num % 10

    if code[1].isdigit():
        second = int(code[1])
    elif code[1] in _TW_ID_LETTER_MAP:
        second = _TW_ID_LETTER_MAP[code[1]] % 10
    else:
        return False

    if not code[2:].isdigit():
        return False

    digits = [d1, d2, second] + [int(ch) for ch in code[2:]]
    weights = [1, 9, 8, 7, 6, 5, 4, 3, 2, 1, 1]
    checksum = sum(d * w for d, w in zip(digits, weights))
    return checksum % 10 == 0


def _classify_header_column(header: str) -> str | None:
    """依表頭欄名判斷是否屬於病人個資欄位，並排除團隊職類欄位。"""
    clean = re.sub(r"\s+", "", header).lower()
    if not clean:
        return None
    if any(excl in clean for excl in _STAFF_HEADER_EXCLUSIONS):
        return None
    if "病歷號" in clean or "病歷碼" in clean or clean in {"mrn", "chartno", "chart_no"}:
        return "mrn"
    if "身分證" in clean or "身份證" in clean or "統一證號" in clean or "居留證" in clean:
        return "national_id"
    if "電話" in clean or "手機" in clean or clean in {"tel", "phone", "mobile"}:
        return "phone"
    if "生日" in clean or "出生日" in clean or "出生年月" in clean or clean in {"dob", "birthday"}:
        return "birth_date"
    if clean in {"姓名", "病人姓名", "病患姓名", "個案姓名", "家屬姓名", "name", "patientname"} or (
        "姓名" in clean and any(k in clean for k in ("病人", "病患", "個案", "家屬", "聯絡人"))
    ):
        return "patient_name"
    return None


def _mask_table_rows_by_headers(
    text: str,
    headers: list[str],
    is_first_header_row: bool,
) -> tuple[str, dict[str, int]]:
    """依表頭敏感欄位索引遮蔽無前綴標籤之純表格資料列。"""
    col_kinds: dict[int, str] = {}
    for idx, h in enumerate(headers):
        kind = _classify_header_column(h)
        if kind:
            col_kinds[idx] = kind

    if not col_kinds:
        return text, {}

    counts: dict[str, int] = {}
    normalized_headers = [h.strip() for h in headers]
    out_lines: list[str] = []

    for line_idx, line in enumerate(text.splitlines()):
        if " | " not in line:
            out_lines.append(line)
            continue

        cells = [c.strip() for c in line.split(" | ")]
        # 若為表頭列本身，不遮蔽欄名
        if (is_first_header_row and line_idx == 0) or cells == normalized_headers:
            out_lines.append(" | ".join(cells))
            continue

        for col_idx, pii_kind in col_kinds.items():
            if col_idx >= len(cells):
                continue
            val = cells[col_idx]
            if not val or val in {"-", "—", "N/A", "無"} or val.startswith("[") and val.endswith("已遮蔽]"):
                continue
            cells[col_idx] = _SENSITIVE_LABELS[pii_kind]
            counts[pii_kind] = counts.get(pii_kind, 0) + 1

        out_lines.append(" | ".join(cells))

    return "\n".join(out_lines), counts


def mask_pii(text: str) -> PiiMaskResult:
    """對輸入文字執行去識別遮蔽，保留臨床數值與前後欄位標籤。"""
    counts: dict[str, int] = {}

    def _inc(kind: str) -> None:
        counts[kind] = counts.get(kind, 0) + 1

    # 1. 身分證／居留證（僅遮蔽通過檢查碼者）
    def _replace_id(match: re.Match[str]) -> str:
        token = match.group(1)
        if is_valid_tw_national_id(token):
            _inc("national_id")
            return "[身分證已遮蔽]"
        return token

    result = _TW_ID_CANDIDATE_RE.sub(_replace_id, text)

    # 2. 病歷號
    def _replace_mrn(match: re.Match[str]) -> str:
        _inc("mrn")
        return f"{match.group(1)}[病歷號已遮蔽]"

    result = _MRN_RE.sub(_replace_mrn, result)

    # 3. 電話號碼（先手機後市話）
    def _replace_mobile(match: re.Match[str]) -> str:
        _inc("phone")
        return "[電話已遮蔽]"

    result = _MOBILE_RE.sub(_replace_mobile, result)
    result = _LANDLINE_RE.sub(_replace_mobile, result)

    # 4. 具明確語境之病人／家屬姓名
    def _replace_name(match: re.Match[str]) -> str:
        _inc("patient_name")
        return f"{match.group(1)}[姓名已遮蔽]"

    result = _PATIENT_NAME_RE.sub(_replace_name, result)

    total = sum(counts.values())
    return PiiMaskResult(masked_text=result, masked_count=total, counts_by_type=counts)


def mask_chunk_pii(text: str, locator: dict[str, Any] | None = None) -> PiiMaskResult:
    """結合「表頭欄位感知」與「全文語境正則」遮蔽切段個資，防止第 2 列以後無標籤漏遮。"""
    merged_counts: dict[str, int] = {}
    working_text = text

    if locator and isinstance(locator.get("table_headers"), list):
        headers = [str(h) for h in locator["table_headers"]]
        kind = locator.get("kind")
        # docx_table 第 0 列為表頭；xlsx/csv 若從第 1 列起算亦含表頭
        is_header_row = (kind == "docx_table" and locator.get("row_index") == 0) or (
            kind in {"xlsx", "csv"} and locator.get("row_start") == 1
        ) or (kind == "pdf_table")
        if kind == "docx_table" and locator.get("row_index") == 0:
            # docx 單列切段且就是表頭本身，不套用欄位資料遮蔽
            pass
        else:
            working_text, tbl_counts = _mask_table_rows_by_headers(
                working_text,
                headers,
                is_first_header_row=is_header_row,
            )
            for k, v in tbl_counts.items():
                merged_counts[k] = merged_counts.get(k, 0) + v

    regex_res = mask_pii(working_text)
    for k, v in regex_res.counts_by_type.items():
        merged_counts[k] = merged_counts.get(k, 0) + v

    return PiiMaskResult(
        masked_text=regex_res.masked_text,
        masked_count=sum(merged_counts.values()),
        counts_by_type=merged_counts,
    )
