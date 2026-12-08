"""商業授權方案管理、客觀準備度（ADR-0016）與 ROI 實證價值計量引擎。"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Literal

from src.core.domain_pack import DomainPack
from src.core.models import CertProjectRecord

PlanTier = Literal["trial", "department_pro", "hospital_enterprise"]


@dataclass(frozen=True)
class CommercialTierInfo:
    """商業方案能力與定價規格（僅供方案展示與授權邊界控管）。"""

    tier: PlanTier
    name: str
    annual_price_twd: int
    max_projects: int
    supports_on_prem_llm: bool
    supports_binder_pdf_export: bool
    supports_multi_disease_packs: bool
    value_proposition: str


COMMERCIAL_CATALOG: dict[PlanTier, CommercialTierInfo] = {
    "trial": CommercialTierInfo(
        tier="trial",
        name="單專案沙盒試用版（14 天）",
        annual_price_twd=0,
        max_projects=1,
        supports_on_prem_llm=False,
        supports_binder_pdf_export=True,
        supports_multi_disease_packs=False,
        value_proposition="1 小時內匯入既有自評表與佐證，立即看穿跨條矛盾與缺件清單。",
    ),
    "department_pro": CommercialTierInfo(
        tier="department_pro",
        name="專科認證專業版（單團隊年約）",
        annual_price_twd=120000,
        max_projects=3,
        supports_on_prem_llm=True,
        supports_binder_pdf_export=True,
        supports_multi_disease_packs=False,
        value_proposition="涵蓋完整雙向建圖、預評 MVE 閉環、≤2頁閘門與帶書籤專卷 PDF 一鍵匯出。",
    ),
    "hospital_enterprise": CommercialTierInfo(
        tier="hospital_enterprise",
        name="全院多病種地端旗艦版（年約）",
        annual_price_twd=480000,
        max_projects=99,
        supports_on_prem_llm=True,
        supports_binder_pdf_export=True,
        supports_multi_disease_packs=True,
        value_proposition="純離線院內地端部署（Ollama/vLLM），擴充 CKD／心衰／腦中風／糖尿病多認證模組。",
    ),
}


def compute_project_roi_and_readiness(
    *,
    proj: CertProjectRecord,
    domain_pack: DomainPack,
    active_tier: PlanTier = "department_pro",
) -> dict[str, Any]:
    """客觀計算專案評鑑準備度（0–100%）與量化商業價值指標（ADR-0016）。"""
    mandatory_codes = {s.code for s in domain_pack.standards if s.is_mandatory}
    accepted_codes = {p.requirement_code for p in proj.placements if p.review_status == "accepted"}
    covered_codes = {p.requirement_code for p in proj.placements if p.review_status != "rejected"}

    # 1. 覆蓋與人審分數（最多 60 分）
    mandatory_ratio = (
        len(mandatory_codes & accepted_codes) / max(1, len(mandatory_codes))
        if accepted_codes
        else (len(mandatory_codes & covered_codes) / max(1, len(mandatory_codes))) * 0.5
    )
    coverage_score = mandatory_ratio * 60.0

    # 2. 自評定稿與版面合規分數（最多 25 分）
    drafts_ok = sum(
        1 for d in proj.drafts if d.layout_gate_status == "pass" and not d.needs_resync_from_mve
    )
    draft_score = min(25.0, (drafts_ok / max(1, len(domain_pack.standards) // 2)) * 25.0)

    # 3. 扣分項：嚴重矛盾、未解缺件與未驗證 MVE（最多 15 分基礎分扣抵）
    open_critical = sum(1 for f in proj.findings if f.status in {"open", "confirmed"} and f.grade == "critical")
    open_major = sum(1 for f in proj.findings if f.status in {"open", "confirmed"} and f.grade == "major")
    missing_phs = sum(1 for ph in proj.placeholders if ph.status in {"missing", "requested"})
    pending_mve = sum(1 for a in proj.actions if a.status not in {"verified", "cancelled"})

    governance_score = max(0.0, 15.0 - open_critical * 2.5 - open_major * 1.0 - missing_phs * 0.8 - pending_mve * 1.5)
    readiness_score = round(min(100.0, coverage_score + draft_score + governance_score), 1)

    if readiness_score >= 85.0 and open_critical == 0:
        readiness_light = "green"
    elif readiness_score >= 55.0:
        readiness_light = "yellow"
    else:
        readiness_light = "red"

    # 量化臨床省工 ROI 估算（透明公式）：
    # - 每份上傳建圖與去識別省 0.4 hr；
    # - 每筆自動攔截跨條文/算術矛盾省 1.2 hr 人工交叉核對；
    # - 每個懸空缺件提早盤出省 0.8 hr 溝通追蹤；
    # - 每條編譯與專卷 PDF 組裝省 1.0 hr 排版裝訂。
    conflicts_intercepted = sum(
        1 for f in proj.findings if f.source_type == "ai_audit" and f.kind in {"ledger_conflict", "consistency", "symmetry_gap"}
    )
    total_pii_protected = sum(a.total_pii_masked for a in proj.artifacts)
    hours_saved = round(
        len(proj.artifacts) * 0.4
        + conflicts_intercepted * 1.2
        + len(proj.placeholders) * 0.8
        + len(proj.drafts) * 1.0,
        1,
    )

    tier_info = COMMERCIAL_CATALOG[active_tier]
    return {
        "readiness_score": readiness_score,
        "readiness_light": readiness_light,
        "mandatory_total": len(mandatory_codes),
        "mandatory_accepted": len(mandatory_codes & accepted_codes),
        "mandatory_covered": len(mandatory_codes & covered_codes),
        "open_critical_findings": open_critical,
        "open_major_findings": open_major,
        "missing_placeholders": missing_phs,
        "pending_mve_actions": pending_mve,
        "roi_metrics": {
            "conflicts_intercepted": conflicts_intercepted,
            "missing_refs_discovered": len(proj.placeholders),
            "pii_protected_count": total_pii_protected,
            "drafts_compiled": len(proj.drafts),
            "estimated_hours_saved": hours_saved,
            "ai_runs_audited": len(proj.ai_runs),
        },
        "active_tier": {
            "tier": tier_info.tier,
            "name": tier_info.name,
            "annual_price_twd": tier_info.annual_price_twd,
            "supports_on_prem_llm": tier_info.supports_on_prem_llm,
            "supports_binder_pdf_export": tier_info.supports_binder_pdf_export,
            "supports_multi_disease_packs": tier_info.supports_multi_disease_packs,
            "value_proposition": tier_info.value_proposition,
        },
        "catalog": [
            {
                "tier": t.tier,
                "name": t.name,
                "annual_price_twd": t.annual_price_twd,
                "value_proposition": t.value_proposition,
            }
            for t in COMMERCIAL_CATALOG.values()
        ],
    }
