"""依外部 SOP／文件代碼前綴推論權責單位（GRP-06 基礎元件，不寫死特定院內代碼）。"""

from __future__ import annotations

import re

# 通用標準職能前綴映射（僅含標準化通用代碼；各機構可透過專案設定覆寫或擴充）
DEFAULT_PREFIX_OWNER_MAP: dict[str, str] = {
    "NUR": "護理部（院級）",
    "PHM": "藥劑部",
    "LAB": "檢驗科",
    "RAD": "影像醫學部",
    "OR": "手術室／麻醉部",
    "ICU": "加護病房",
    "MR": "病歷室",
    "QM": "品質管理中心",
    "IC": "感染管制室",
    "NUT": "營養室",
    "HD": "血液透析室",
    "PD": "腹膜透析室",
    "CKD": "腎臟病衛教／個管團隊",
}

_PREFIX_TOKEN_RE = re.compile(r"^(?:SOP[-_])?([A-Z]{2,6})(?:[-_]|$)", re.IGNORECASE)


def infer_owner_unit(
    ref_key: str,
    custom_prefix_map: dict[str, str] | None = None,
) -> str:
    """依引用編號前綴推論權責單位；無法識別時回傳待確認標籤。"""
    merged = dict(DEFAULT_PREFIX_OWNER_MAP)
    if custom_prefix_map:
        for k, v in custom_prefix_map.items():
            merged[k.upper()] = v

    match = _PREFIX_TOKEN_RE.match(ref_key.strip())
    if match:
        prefix = match.group(1).upper()
        if prefix in merged:
            return merged[prefix]
    return "待指定權責單位"
