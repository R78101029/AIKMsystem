"""AI 任務閘道與雙模推論引擎（AISV-01、AISV-02、NFRV-02）。

設計原則：
1. 僅接收去識別遮蔽後之 MaskedChunkPayload，絕不接觸原始未遮蔽檔案。
2. 支援 OpenAI 相容端點（雲端／地端 Ollama／vLLM）與純離線確定性混合引擎。
3. 每次呼叫皆回傳標準化輸出與 AiRunTelemetry 留痕紀錄。
"""

from __future__ import annotations

import hashlib
import json
import math
import re
import time
import uuid
from dataclasses import dataclass
from typing import Any

import httpx

from src.ai.tasks import (
    AuditClaimsOutput,
    AuditConsistencyOutput,
    DeterministicHashEmbeddingGateway,
    DocumentLinkSuggestion,
    DraftSelfAssessmentOutput,
    ExtractedMetricFact,
    ExtractedReference,
    ExtractReferencesAndMetricsOutput,
    FrameworkPlacement,
    LinkDocumentsOutput,
    MaskedChunkPayload,
    PlaceInFrameworkOutput,
    ProfileDocOutput,
    SimulateTracerOutput,
    SourceCitation,
    TriangulateMastersOutput,
)

PROMPT_VERSION = "v2.1-ckd-2026-12-07"

# 通用 SOP 編號（例如 SOP-HD-001、SOP-NUR-012、SOP-A123-001）
_SOP_CODE_RE = re.compile(r"\b(SOP-[A-Z0-9]{2,6}-[A-Z0-9]{2,8})\b")
# 具日期語境之會議或演練紀錄日期（如 115/08/28、115年8月28日、2026-08-28）
_MEETING_DATE_RE = re.compile(
    r"((?:1\d{2}[/年.-]\d{1,2}[/月.-]\d{1,2}日?)|(?:20\d{2}[-/]\d{1,2}[-/]\d{1,2}))"
    r"(?=[^\n]{0,18}(?:會議|演練|審議|檢討|訓練|查核|討論))|"
    r"(?:會議|演練|審議|檢討|訓練|查核|討論)[^\n]{0,12}?"
    r"((?:1\d{2}[/年.-]\d{1,2}[/月.-]\d{1,2}日?)|(?:20\d{2}[-/]\d{1,2}[-/]\d{1,2}))"
)
# 統計期間識別（如 115年1-9月、115年1-6月、115Q3、115年度）
_PERIOD_RE = re.compile(r"(1\d{2}\s*年\s*\d{1,2}\s*[-–~至]\s*\d{1,2}\s*月|1\d{2}\s*Q[1-4]|1\d{2}\s*年度?|20\d{2}\s*Q[1-4])")
# 百分比＋括號分子分母：如 58.2% (385/661) 或 95.0%（76/80）
_PCT_FRAC_RE = re.compile(r"(\d+(?:\.\d+)?)\s*%\s*[（(]\s*(\d+(?:\.\d+)?)\s*/\s*(\d+(?:\.\d+)?)\s*[)）]")
# 僅百分比＋閾值比較，如 >=80% 或 ≦1.77%
_THRESHOLD_RE = re.compile(r"([<>]=?|[≧≦≥≤])\s*(\d+(?:\.\d+)?\s*(?:%|小時|天|人|台|次)?)")
# 假修訂列字樣（排除純檢視／格式字眼）
_COSMETIC_REV_WORDS = ("已檢視", "內容仍適用", "仍適用", "格式調整", "格式更新", "病患改病人", "無實質修訂")
_DATE_TOKEN_RE = re.compile(r"(1\d{2}[./-]\d{1,2}[./-]\d{1,2}|20\d{2}[./-]\d{1,2}[./-]\d{1,2})")


@dataclass
class AiRunTelemetry:
    """單次 AI 任務呼叫留痕資訊。"""

    ai_run_id: str
    task: str
    model_provider: str
    model_name: str
    prompt_version: str
    input_sha256: str
    output: dict[str, Any]
    latency_ms: int
    tokens_in: int
    tokens_out: int
    status: str = "ok"


def _page_label(locator: dict[str, Any]) -> str:
    if "page" in locator:
        return f"p.{locator['page']}"
    if "slide" in locator:
        return f"slide.{locator['slide']}"
    if "sheet" in locator:
        return f"{locator['sheet']} r.{locator.get('row_start', 1)}"
    if "row_index" in locator:
        return f"tbl.{locator.get('table_index', 0)} r.{locator['row_index']}"
    if "paragraph_index" in locator:
        return f"para.{locator['paragraph_index']}"
    if "line_start" in locator:
        return f"L.{locator['line_start']}"
    return "p.1"


def _normalize_roc_or_iso_date(raw: str) -> str | None:
    cleaned = raw.replace("年", "/").replace("月", "/").replace("日", "").replace(".", "/").replace("-", "/")
    parts = [p.strip() for p in cleaned.split("/") if p.strip()]
    if len(parts) != 3 or not all(p.isdigit() for p in parts):
        return None
    y, m, d = int(parts[0]), int(parts[1]), int(parts[2])
    if y < 1911:
        y += 1911
    if not (1 <= m <= 12 and 1 <= d <= 31):
        return None
    return f"{y:04d}-{m:02d}-{d:02d}"


def _cosine(v1: list[float], v2: list[float]) -> float:
    dot = sum(a * b for a, b in zip(v1, v2))
    n1 = math.sqrt(sum(a * a for a in v1)) or 1.0
    n2 = math.sqrt(sum(b * b for b in v2)) or 1.0
    return dot / (n1 * n2)


def _normalize_metric_key(raw_label: str) -> str:
    txt = raw_label.lower()
    mapping = [
        (("危急值", "critical"), "critical_value_response_rate"),
        (("腹膜炎", "peritonitis"), "peritonitis_rate"),
        (("urr", "尿素清除"), "urr_achievement_rate"),
        (("衛教", "education"), "esrd_education_coverage"),
        (("sdm", "共享決策"), "sdm_completion_rate"),
        (("hba1c", "糖化血色素"), "ckd_hba1c_control_rate"),
        (("離職", "turnover"), "staff_turnover_rate"),
        (("滿意度", "就醫經驗"), "patient_satisfaction_score"),
        (("護理師", "護理人力"), "dialysis_nurse_count"),
        (("營養師",), "dietitian_count"),
        (("crrt",), "crrt_machine_count"),
        (("b/c肝", "肝炎", "hbsag"), "hepatitis_screening_months"),
        (("acls",), "acls_certification_rate"),
        (("疫苗", "肺炎鏈球菌"), "pneumococcal_vaccine_rate"),
        (("gdmt", "四大支柱", "指南導向"), "hf_gdmt_prescription_rate"),
        (("再住院", "readmission"), "hf_30d_readmission_rate"),
        (("lvef", "左心室", "心超"), "hf_lvef_assessment_rate"),
        (("心臟復健", "心肺復健"), "hf_cardiac_rehab_rate"),
        (("14日回診", "出院轉銜"), "post_discharge_followup_rate"),
    ]
    for keywords, canonical in mapping:
        if any(kw in txt for kw in keywords):
            return canonical
    # 泛用正規化鍵
    cleaned = re.sub(r"[^a-z0-9\u4e00-\u9fff]+", "_", txt).strip("_")
    return cleaned[:48] or "unnamed_metric"


class DeterministicClinicalAiEngine:
    """純離線確定性臨床知識圖譜 AI 引擎（零外部依賴、可重複評測）。"""

    def __init__(self) -> None:
        self._embedder = DeterministicHashEmbeddingGateway()

    def profile_doc(
        self,
        *,
        filename: str,
        chunks: list[MaskedChunkPayload],
    ) -> ProfileDocOutput:
        full_text = "\n".join(c.masked_text for c in chunks)
        lower_name = filename.lower()

        # 1. 判讀 PDCA 角色
        if any(k in lower_name or k in full_text[:300] for k in ("sop", "辦法", "指引", "計畫書", "規範", "路徑", "care map", "caremap")):
            pdca_role = "P"
        elif any(k in lower_name or k in full_text[:300] for k in ("改善", "qcc", "品管圈", "rca", "專案", "矯正")):
            pdca_role = "A"
        elif any(k in lower_name or k in full_text[:300] for k in ("指標", "季報", "統計", "滿意度", "成效", "分析", "簡報")):
            pdca_role = "C"
        else:
            pdca_role = "D"

        # 2. 照護場域識別
        settings: list[str] = []
        setting_rules = [
            ("outpatient", ("門診", "early ckd", "pre-esrd", "衛教室", "衛教")),
            ("hd", ("血液透析", "血透", "hd", "洗腎室", "透析機")),
            ("pd", ("腹膜透析", "腹透", "pd", "居家透析", "腹膜炎")),
            ("ward", ("病房", "住院", "出院準備")),
            ("icu", ("加護病房", "icu", "crrt", "重症")),
        ]
        low_full = full_text.lower()
        for code, kws in setting_rules:
            if any(kw in low_full or kw in lower_name for kw in kws):
                settings.append(code)
        if not settings:
            settings = ["outpatient"]

        # 3. 照護階段識別
        if any(k in full_text for k in ("緊急", "火災", "停水", "停電", "hva", "風險")):
            care_stage = "風險與緊急應變"
        elif any(k in full_text for k in ("收案", "篩檢", "轉介")):
            care_stage = "篩檢與收案"
        elif any(k in full_text for k in ("sdm", "衛教", "共享決策")):
            care_stage = "衛教與共同決策"
        elif any(k in full_text for k in ("指標", "稽核", "滿意度", "改善")):
            care_stage = "品質監測與改善"
        else:
            care_stage = "團隊運作與臨床照護"

        # 4. 期間識別
        period_match = _PERIOD_RE.search(full_text)
        period_label = re.sub(r"\s+", "", period_match.group(1)) if period_match else None

        # 5. SOP 最後實質修訂日（自動忽略「已檢視／內容仍適用」之假修訂列）
        last_rev_date: str | None = None
        if pdca_role == "P":
            substantive_dates: list[str] = []
            for line in full_text.splitlines():
                if any(cosmetic in line for cosmetic in _COSMETIC_REV_WORDS):
                    continue
                if any(hint in line for hint in ("修訂", "制定", "新訂", "新增", "修正", "改版", "版本")):
                    for d_match in _DATE_TOKEN_RE.finditer(line):
                        iso = _normalize_roc_or_iso_date(d_match.group(1))
                        if iso:
                            substantive_dates.append(iso)
            if substantive_dates:
                last_rev_date = max(substantive_dates)

        first_chunk = chunks[0] if chunks else MaskedChunkPayload(chunk_id="c-0", masked_text=filename, locator={})
        quote = first_chunk.masked_text[:120].strip() or filename
        return ProfileDocOutput(
            pdca_role=pdca_role,
            care_stage=care_stage,
            care_settings=settings,
            period_label=period_label,
            last_substantive_revision_date=last_rev_date,
            summary=f"{filename}（{pdca_role} 層級／場域：{'、'.join(settings)}）：{quote[:60]}",
            citations=[
                SourceCitation(
                    chunk_id=first_chunk.chunk_id,
                    page_or_slide=_page_label(first_chunk.locator),
                    quote=quote,
                )
            ],
        )

    def place_in_framework(
        self,
        *,
        chunks: list[MaskedChunkPayload],
        standards: list[dict[str, Any]],
        top_k: int = 3,
    ) -> PlaceInFrameworkOutput:
        if not chunks or not standards:
            return PlaceInFrameworkOutput(placements=[])

        full_text = "\n".join(c.masked_text for c in chunks)
        doc_vec = self._embedder.embed_texts([full_text])[0]

        scored: list[tuple[float, dict[str, Any], MaskedChunkPayload]] = []
        for std in standards:
            code = std["code"]
            guide_text = f"{std['title']} {std['criteria_guide']} {' '.join(std.get('typical_evidence', []))}"
            std_vec = self._embedder.embed_texts([guide_text])[0]

            # 1) 明確條號命中
            explicit_chunk: MaskedChunkPayload | None = None
            for ch in chunks:
                codes = ch.locator.get("clause_codes") or (
                    [ch.locator["clause_code"]] if ch.locator.get("clause_code") else []
                )
                if code in codes or re.search(rf"(?<![\d.]){re.escape(code)}(?![\d.])", ch.masked_text):
                    explicit_chunk = ch
                    break

            # 2) 中文二元滑動詞彙（bigram）與英文關鍵詞重疊度，解決無空白分詞漏命中問題
            cn_runs = re.findall(r"[\u4e00-\u9fff]{2,}", guide_text)
            bigrams = [
                run[i : i + 2]
                for run in cn_runs
                for i in range(len(run) - 1)
            ]
            ascii_toks = re.findall(r"[a-zA-Z0-9-]{2,}", guide_text.lower())
            stopwords = {
                "檢視", "是否", "相關", "機制", "規範", "紀錄", "團隊", "照護",
                "作業", "標準", "以及", "建立", "執行", "項目", "管理", "評估",
                "病人", "慢性", "腎臟", "情形", "流程", "方式", "追蹤", "定期",
            }
            tokens = {t for t in (bigrams + ascii_toks) if t not in stopwords}
            best_chunk = explicit_chunk or chunks[0]
            best_kw_hits = 0
            for ch in chunks:
                low_ch = ch.masked_text.lower()
                hits = sum(1 for t in tokens if t in low_ch)
                if hits > best_kw_hits:
                    best_kw_hits = hits
                    if explicit_chunk is None:
                        best_chunk = ch

            sem_score = max(0.0, _cosine(doc_vec, std_vec))
            kw_score = min(1.0, best_kw_hits / max(2, min(len(tokens), 6)))
            explicit_bonus = 0.85 if explicit_chunk is not None else 0.0
            total = explicit_bonus + 0.65 * kw_score + 0.25 * sem_score

            if total >= 0.30 or explicit_chunk is not None:
                scored.append((total, std, best_chunk))

        scored.sort(key=lambda item: item[0], reverse=True)
        placements: list[FrameworkPlacement] = []
        for score, std, cite_chunk in scored[:top_k]:
            coverage = "full" if score >= 0.75 else "partial"
            placements.append(
                FrameworkPlacement(
                    requirement_code=std["code"],
                    coverage_level=coverage,
                    rationale=f"命中條款「{std['title']}」關鍵要項（綜合信心 {score:.2f}）",
                    citations=[
                        SourceCitation(
                            chunk_id=cite_chunk.chunk_id,
                            page_or_slide=_page_label(cite_chunk.locator),
                            quote=cite_chunk.masked_text[:140].strip(),
                        )
                    ],
                )
            )
        return PlaceInFrameworkOutput(placements=placements)

    def link_documents(
        self,
        *,
        docs_info: list[dict[str, Any]],
    ) -> LinkDocumentsOutput:
        """在同一認證條款下，自動串接 P -> D -> C -> A 關係。"""
        by_clause: dict[str, list[dict[str, Any]]] = {}
        for info in docs_info:
            for code in info["clause_codes"]:
                by_clause.setdefault(code, []).append(info)

        links: list[DocumentLinkSuggestion] = []
        seen_edges: set[tuple[str, str, str]] = set()
        chain_rules = [
            ("P", "D", "implements", "執行紀錄依循該規範實施"),
            ("D", "C", "evidences", "執行紀錄支撐品質指標統計"),
            ("C", "A", "improves", "針對指標監測結果推動品質改善"),
            ("A", "P", "improves", "改善成果回饋標準化修訂規範"),
        ]

        for code, items in by_clause.items():
            for src_role, dst_role, rel, desc in chain_rules:
                srcs = [i for i in items if i["pdca_role"] == src_role]
                dsts = [i for i in items if i["pdca_role"] == dst_role]
                for s in srcs:
                    for d in dsts:
                        if s["artifact_id"] == d["artifact_id"]:
                            continue
                        key = (s["artifact_id"], d["artifact_id"], rel)
                        if key in seen_edges:
                            continue
                        seen_edges.add(key)
                        links.append(
                            DocumentLinkSuggestion(
                                from_artifact_id=s["artifact_id"],
                                to_artifact_id=d["artifact_id"],
                                relation=rel,  # type: ignore[arg-type]
                                rationale=f"條款 {code}：{s['filename']}（{src_role}）↔ {d['filename']}（{dst_role}）{desc}",
                                citations=[
                                    SourceCitation(
                                        chunk_id=d["sample_chunk_id"],
                                        page_or_slide=d["sample_page"],
                                        quote=d["sample_quote"][:120],
                                    )
                                ],
                            )
                        )
        return LinkDocumentsOutput(links=links)

    def extract_references_and_metrics(
        self,
        *,
        chunks: list[MaskedChunkPayload],
        valid_clause_codes: set[str],
    ) -> ExtractReferencesAndMetricsOutput:
        """從自評表與計畫書切段抽出懸空引用候補與結構化指標帳本項目。"""
        refs: list[ExtractedReference] = []
        metrics: list[ExtractedMetricFact] = []
        seen_refs: set[tuple[str, str, str | None]] = set()

        for ch in chunks:
            text = ch.masked_text
            clause_code = ch.locator.get("clause_code")
            if clause_code not in valid_clause_codes:
                clause_code = None
            page = _page_label(ch.locator)
            quote = text[:140].strip()
            citation = SourceCitation(chunk_id=ch.chunk_id, page_or_slide=page, quote=quote)

            # 1) 抽取 SOP 編號引用
            for m in _SOP_CODE_RE.finditer(text):
                sop_code = m.group(1)
                key = ("sop_code", sop_code, clause_code)
                if key not in seen_refs:
                    seen_refs.add(key)
                    refs.append(
                        ExtractedReference(
                            ref_kind="sop_code",
                            ref_key=sop_code,
                            requirement_code=clause_code,
                            citation=citation,
                        )
                    )

            # 2) 抽取具會議／演練語境之日期引用
            for m in _MEETING_DATE_RE.finditer(text):
                raw_dt = (m.group(1) or m.group(2) or "").strip()
                if not raw_dt:
                    continue
                norm_dt = raw_dt.replace("年", "/").replace("月", "/").replace("日", "").replace("-", "/").replace(".", "/")
                kind = "drill_date" if "演練" in m.group(0) else "meeting_date"
                key = (kind, norm_dt, clause_code)
                if key not in seen_refs:
                    seen_refs.add(key)
                    refs.append(
                        ExtractedReference(
                            ref_kind=kind,  # type: ignore[arg-type]
                            ref_key=norm_dt,
                            requirement_code=clause_code,
                            citation=citation,
                        )
                    )

            # 3) 抽取表格指標列（如：2.2.11 | 危急值1小時回覆率 | 85.0% (85/100) | >=80% | 115年1-9月）
            period_m = _PERIOD_RE.search(text)
            period_label = re.sub(r"\s+", "", period_m.group(1)) if period_m else None
            thresh_m = _THRESHOLD_RE.search(text)
            threshold_text = thresh_m.group(0) if thresh_m else None

            if " | " in text and ch.locator.get("kind") == "docx_table":
                if ch.locator.get("row_index") == 0:
                    continue
                headers = [str(h) for h in ch.locator.get("table_headers", [])]
                cells = [c.strip() for c in text.split(" | ")]
                self._extract_table_row_metrics(
                    cells=cells,
                    headers=headers,
                    clause_code=clause_code,
                    period_label=period_label,
                    threshold_text=threshold_text,
                    citation=citation,
                    out=metrics,
                )
            else:
                # 正文句子內含「百分比 (分子/分母)」
                for m in _PCT_FRAC_RE.finditer(text):
                    pct = float(m.group(1))
                    num = float(m.group(2))
                    den = float(m.group(3))
                    context_prefix = text[max(0, m.start() - 32) : m.start()]
                    metric_key = _normalize_metric_key(context_prefix + " " + text[:40])
                    metrics.append(
                        ExtractedMetricFact(
                            fact_category="indicator",
                            metric_key=metric_key,
                            numerator=num,
                            denominator=den,
                            value_numeric=pct,
                            value_text=f"{pct}%",
                            unit="%",
                            threshold_text=threshold_text,
                            period_label=period_label,
                            requirement_code=clause_code,
                            citation=citation,
                        )
                    )

                # OOXML 圖表序列數據擷取（如：[圖表數據] 危急值1小時回覆率｜達成率: 115Q2=58.2%, 115Q3=84.5%）
                for chart_line in text.splitlines():
                    if not chart_line.startswith("[圖表數據]"):
                        continue
                    head_tail = chart_line.replace("[圖表數據]", "", 1).strip()
                    chart_label, _, pairs_str = head_tail.partition(":")
                    c_metric_key = _normalize_metric_key(chart_label)
                    pts = re.findall(r"([^=,\s]+)\s*=\s*(\d+(?:\.\d+)?)\s*(%?)", pairs_str)
                    if pts:
                        pt_label, pt_val, pt_unit = pts[-1]
                        metrics.append(
                            ExtractedMetricFact(
                                fact_category="indicator",
                                metric_key=c_metric_key,
                                value_numeric=float(pt_val),
                                value_text=f"{pt_val}{pt_unit}",
                                unit=pt_unit or "%",
                                threshold_text=threshold_text,
                                period_label=pt_label,
                                requirement_code=clause_code,
                                citation=citation,
                            )
                        )

                # 正文僅聲明閾值目標（例如品質計畫書：2.2.11 危急值目標閾值 >=85%）
                if threshold_text and not _PCT_FRAC_RE.search(text) and "[圖表數據]" not in text:
                    t_key = _normalize_metric_key(text[:50])
                    if t_key != "unnamed_metric":
                        t_num_m = re.search(r"(\d+(?:\.\d+)?)", threshold_text)
                        metrics.append(
                            ExtractedMetricFact(
                                fact_category="threshold",
                                metric_key=t_key,
                                value_numeric=float(t_num_m.group(1)) if t_num_m else None,
                                value_text=threshold_text,
                                unit="%" if "%" in threshold_text else None,
                                threshold_text=threshold_text,
                                period_label=period_label,
                                requirement_code=clause_code,
                                citation=citation,
                            )
                        )

                # 正文統計截止點聲明
                if period_label and any(k in text for k in ("截至", "統計至", "統計期間", "指標")):
                    metrics.append(
                        ExtractedMetricFact(
                            fact_category="cutoff",
                            metric_key="data_cutoff_period",
                            value_text=period_label,
                            period_label=period_label,
                            requirement_code=clause_code,
                            citation=citation,
                        )
                    )

                # 正文特殊事實：B/C 肝檢測月份或職類人力
                months_m = re.search(r"(?:B/C肝|肝炎)[^\n]{0,18}?(\d{1,2}\s*月\s*[及、與]\s*\d{1,2}\s*月)", text)
                if months_m:
                    metrics.append(
                        ExtractedMetricFact(
                            fact_category="volume",
                            metric_key="hepatitis_screening_months",
                            value_text=re.sub(r"\s+", "", months_m.group(1)),
                            period_label=period_label,
                            requirement_code=clause_code,
                            citation=citation,
                        )
                    )

                nurse_m = re.search(r"(?:血液透析|透析)護理師[^\n]{0,10}?(\d+)\s*[位名人]", text)
                if nurse_m:
                    metrics.append(
                        ExtractedMetricFact(
                            fact_category="staffing",
                            metric_key="dialysis_nurse_count",
                            value_numeric=float(nurse_m.group(1)),
                            value_text=f"{nurse_m.group(1)}人",
                            unit="人",
                            period_label=period_label,
                            requirement_code=clause_code,
                            citation=citation,
                        )
                    )

        return ExtractReferencesAndMetricsOutput(references=refs, metrics=metrics)

    def _extract_table_row_metrics(
        self,
        *,
        cells: list[str],
        headers: list[str],
        clause_code: str | None,
        period_label: str | None,
        threshold_text: str | None,
        citation: SourceCitation,
        out: list[MetricFactRecord | ExtractedMetricFact],
    ) -> None:
        joined = " | ".join(cells)
        # 尋找指標名稱欄
        label_parts = [
            c for c in cells if c and not re.fullmatch(r"[\d.%()/\s<>=≦≧+-]+", c) and not re.fullmatch(r"\d+\.\d+\.\d+", c)
        ]
        metric_name = label_parts[0] if label_parts else joined[:30]
        metric_key = _normalize_metric_key(metric_name)

        # 若表頭明確有「分子」「分母」「達成率/實績」
        num: float | None = None
        den: float | None = None
        val_num: float | None = None
        row_period = period_label
        row_thresh = threshold_text

        for h, c in zip(headers, cells):
            h_clean = h.strip()
            if any(k in h_clean for k in ("期間", "季度", "統計")):
                pm = _PERIOD_RE.search(c)
                if pm:
                    row_period = re.sub(r"\s+", "", pm.group(1))
                elif c:
                    row_period = c
            elif "閾值" in h_clean or "目標" in h_clean:
                if c:
                    row_thresh = c
            elif "分子" in h_clean or "衛教人數" in h_clean:
                nm = re.search(r"\d+(?:\.\d+)?", c)
                if nm:
                    num = float(nm.group(0))
            elif "分母" in h_clean or "總人數" in h_clean or "總收案" in h_clean:
                dm = re.search(r"\d+(?:\.\d+)?", c)
                if dm:
                    den = float(dm.group(0))

        pct_frac = _PCT_FRAC_RE.search(joined)
        if pct_frac:
            val_num = float(pct_frac.group(1))
            num = float(pct_frac.group(2))
            den = float(pct_frac.group(3))
        else:
            # 找實績百分比欄
            for h, c in zip(headers, cells):
                if "閾值" in h or "目標" in h:
                    continue
                pm = re.search(r"(\d+(?:\.\d+)?)\s*%", c)
                if pm:
                    val_num = float(pm.group(1))
                    break

        if val_num is not None or (num is not None and den is not None):
            out.append(
                ExtractedMetricFact(
                    fact_category="indicator",
                    metric_key=metric_key,
                    numerator=num,
                    denominator=den,
                    value_numeric=val_num,
                    value_text=f"{val_num}%" if val_num is not None else None,
                    unit="%",
                    threshold_text=row_thresh,
                    period_label=row_period,
                    requirement_code=clause_code,
                    citation=citation,
                )
            )


class AiTaskGateway:
    """統一 AI 服務閘道：自動選擇遠端 OpenAI 相容端點或離線確定性臨床引擎並寫入 ai_run 留痕。"""

    def __init__(
        self,
        *,
        base_url: str = "",
        api_key: str = "",
        model_name: str = "deterministic-clinical-v2",
        enable_remote: bool = False,
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self.api_key = api_key
        self.model_name = model_name
        self.enable_remote = enable_remote and bool(base_url and api_key)
        self.offline_engine = DeterministicClinicalAiEngine()

    def _hash_input(self, payload: Any) -> str:
        raw = json.dumps(payload, ensure_ascii=False, sort_keys=True, default=str).encode("utf-8")
        return hashlib.sha256(raw).hexdigest()

    def _estimate_tokens(self, obj: Any) -> int:
        raw = json.dumps(obj, ensure_ascii=False, default=str)
        return max(1, len(raw) // 3)

    def _call_remote_json(self, system_prompt: str, user_payload: dict[str, Any]) -> dict[str, Any] | None:
        if not self.enable_remote:
            return None
        try:
            with httpx.Client(timeout=20.0) as client:
                resp = client.post(
                    f"{self.base_url}/chat/completions",
                    headers={"Authorization": f"Bearer {self.api_key}"},
                    json={
                        "model": self.model_name,
                        "temperature": 0,
                        "response_format": {"type": "json_object"},
                        "messages": [
                            {"role": "system", "content": system_prompt},
                            {"role": "user", "content": json.dumps(user_payload, ensure_ascii=False)},
                        ],
                    },
                )
                resp.raise_for_status()
                content = resp.json()["choices"][0]["message"]["content"]
                return json.loads(content)
        except Exception:
            # 遠端不可用時安全降級回離線確定性引擎
            return None

    def run_profile_doc(
        self, *, filename: str, chunks: list[MaskedChunkPayload]
    ) -> tuple[ProfileDocOutput, AiRunTelemetry]:
        t0 = time.perf_counter()
        inp = {"filename": filename, "chunks": [c.model_dump() for c in chunks[:8]]}
        remote = self._call_remote_json(
            "你是醫療品質認證專家。依去識別文件切段判讀 PDCA 角色(P/D/C/A)、照護場域、照護階段與實質修訂日。",
            inp,
        )
        if remote:
            try:
                out = ProfileDocOutput.model_validate(remote)
                provider = "openai_compatible"
                model = self.model_name
            except Exception:
                out = self.offline_engine.profile_doc(filename=filename, chunks=chunks)
                provider = "deterministic_fallback"
                model = "deterministic-clinical-v2"
        else:
            out = self.offline_engine.profile_doc(filename=filename, chunks=chunks)
            provider = "deterministic_local"
            model = "deterministic-clinical-v2"

        ms = int((time.perf_counter() - t0) * 1000)
        telemetry = AiRunTelemetry(
            ai_run_id=str(uuid.uuid4()),
            task="profile_doc",
            model_provider=provider,
            model_name=model,
            prompt_version=PROMPT_VERSION,
            input_sha256=self._hash_input(inp),
            output=out.model_dump(),
            latency_ms=ms,
            tokens_in=self._estimate_tokens(inp),
            tokens_out=self._estimate_tokens(out.model_dump()),
        )
        return out, telemetry

    def run_place_in_framework(
        self,
        *,
        chunks: list[MaskedChunkPayload],
        standards: list[dict[str, Any]],
        top_k: int = 3,
    ) -> tuple[PlaceInFrameworkOutput, AiRunTelemetry]:
        t0 = time.perf_counter()
        inp = {"chunks": [c.model_dump() for c in chunks], "standards_count": len(standards)}
        out = self.offline_engine.place_in_framework(chunks=chunks, standards=standards, top_k=top_k)
        ms = int((time.perf_counter() - t0) * 1000)
        telemetry = AiRunTelemetry(
            ai_run_id=str(uuid.uuid4()),
            task="place_in_framework",
            model_provider="deterministic_local",
            model_name="deterministic-clinical-v2",
            prompt_version=PROMPT_VERSION,
            input_sha256=self._hash_input(inp),
            output=out.model_dump(),
            latency_ms=ms,
            tokens_in=self._estimate_tokens(inp),
            tokens_out=self._estimate_tokens(out.model_dump()),
        )
        return out, telemetry

    def run_link_documents(
        self, *, docs_info: list[dict[str, Any]]
    ) -> tuple[LinkDocumentsOutput, AiRunTelemetry]:
        t0 = time.perf_counter()
        out = self.offline_engine.link_documents(docs_info=docs_info)
        ms = int((time.perf_counter() - t0) * 1000)
        telemetry = AiRunTelemetry(
            ai_run_id=str(uuid.uuid4()),
            task="link_documents",
            model_provider="deterministic_local",
            model_name="deterministic-clinical-v2",
            prompt_version=PROMPT_VERSION,
            input_sha256=self._hash_input(docs_info),
            output=out.model_dump(),
            latency_ms=ms,
            tokens_in=self._estimate_tokens(docs_info),
            tokens_out=self._estimate_tokens(out.model_dump()),
        )
        return out, telemetry

    def run_extract_references_and_metrics(
        self,
        *,
        chunks: list[MaskedChunkPayload],
        valid_clause_codes: set[str],
    ) -> tuple[ExtractReferencesAndMetricsOutput, AiRunTelemetry]:
        t0 = time.perf_counter()
        inp = {"chunks": [c.model_dump() for c in chunks]}
        out = self.offline_engine.extract_references_and_metrics(
            chunks=chunks, valid_clause_codes=valid_clause_codes
        )
        ms = int((time.perf_counter() - t0) * 1000)
        telemetry = AiRunTelemetry(
            ai_run_id=str(uuid.uuid4()),
            task="extract_references_and_metrics",
            model_provider="deterministic_local",
            model_name="deterministic-clinical-v2",
            prompt_version=PROMPT_VERSION,
            input_sha256=self._hash_input(inp),
            output=out.model_dump(),
            latency_ms=ms,
            tokens_in=self._estimate_tokens(inp),
            tokens_out=self._estimate_tokens(out.model_dump()),
        )
        return out, telemetry

    def record_audit_telemetry(
        self,
        *,
        task: str,
        input_summary: Any,
        output_model: (
            AuditConsistencyOutput
            | AuditClaimsOutput
            | DraftSelfAssessmentOutput
            | TriangulateMastersOutput
            | SimulateTracerOutput
        ),
    ) -> AiRunTelemetry:
        """供核心稽核或自評編譯階段統一留下 AI 執行紀錄。"""
        out_dict = output_model.model_dump()
        return AiRunTelemetry(
            ai_run_id=str(uuid.uuid4()),
            task=task,
            model_provider="deterministic_local",
            model_name="deterministic-clinical-v2",
            prompt_version=PROMPT_VERSION,
            input_sha256=self._hash_input(input_summary),
            output=out_dict,
            latency_ms=1,
            tokens_in=self._estimate_tokens(input_summary),
            tokens_out=self._estimate_tokens(out_dict),
        )
