"""跨條文指標帳本與知識圖譜深度稽核引擎（GAUD-01～03、GAUD-05）。"""

from __future__ import annotations

import re
import uuid
from datetime import date, datetime
from typing import Any

from src.ai.gateway import AiTaskGateway
from src.ai.tasks import AuditClaimsOutput, AuditConsistencyOutput
from src.core.domain_pack import DomainPack, DomainPackRegistry
from src.core.ingestion import ProjectRepository
from src.core.models import AiRunRecord, CertProjectRecord, FindingRecord, MetricFactRecord
from src.core.triangulation_engine import MasterTriangulationEngine


def _parse_iso_date(val: str | None) -> date | None:
    if not val:
        return None
    try:
        return datetime.strptime(val[:10], "%Y-%m-%d").date()
    except ValueError:
        return None


def _normalize_cutoff(label: str | None) -> str:
    if not label:
        return ""
    cleaned = re.sub(r"\s+", "", label)
    # 若寫「115年1-9月（115Q3）」，抽出主要區間
    if "（" in cleaned:
        cleaned = cleaned.split("（", 1)[0]
    return cleaned


def _extract_threshold_bound(threshold_text: str | None) -> tuple[str, float] | None:
    if not threshold_text:
        return None
    m = re.search(r"([<>]=?|[≧≦≥≤])\s*(\d+(?:\.\d+)?)", threshold_text)
    if not m:
        return None
    op = m.group(1).replace("≧", ">=").replace("≥", ">=").replace("≦", "<=").replace("≤", "<=")
    return op, float(m.group(2))


def _is_metric_violating_threshold(m: MetricFactRecord) -> bool:
    if m.value_numeric is None:
        return False
    parsed = _extract_threshold_bound(m.threshold_text)
    if not parsed:
        return False
    op, bound = parsed
    v = m.value_numeric
    if op == ">=":
        return v < bound
    if op == ">":
        return v <= bound
    if op == "<=":
        return v > bound
    if op == "<":
        return v >= bound
    return False


class AuditEngine:
    """執行五大深度稽核並產出附雙邊原文出處之 Find → Explain → Grade 發現。"""

    def __init__(
        self,
        *,
        repo: ProjectRepository,
        domain_pack: DomainPack,
        ai_gateway: AiTaskGateway,
        pack_registry: DomainPackRegistry | None = None,
        triangulator: MasterTriangulationEngine | None = None,
    ) -> None:
        self.repo = repo
        self.domain_pack = domain_pack
        self.pack_registry = pack_registry
        self.ai_gateway = ai_gateway
        self.triangulator = triangulator

    def _pack_for(self, proj: CertProjectRecord) -> DomainPack:
        if self.pack_registry:
            return self.pack_registry.resolve(proj.disease_code)
        return self.domain_pack

    def run_project_audit(self, project_id: str) -> dict[str, Any]:
        proj = self.repo.get_project(project_id)
        if not proj:
            raise KeyError(f"找不到認證專案: {project_id}")

        findings: list[FindingRecord] = []
        findings.extend(self._audit_metric_ledger(proj))
        findings.extend(self._audit_institutional_and_symmetry(proj))
        findings.extend(self._audit_pdca_gaps_and_records(proj))
        findings.extend(self._audit_embedded_media_provenance(proj))
        findings.extend(self._audit_master_triangulation(project_id))

        tel = self.ai_gateway.record_audit_telemetry(
            task="audit_self_assessment_claims",
            input_summary={"project_id": project_id, "metrics_count": len(proj.metrics)},
            output_model=AuditClaimsOutput(conflicts=[]),
        )
        self.repo.save_ai_run(
            project_id,
            AiRunRecord(
                ai_run_id=tel.ai_run_id,
                task="audit_self_assessment_claims",
                model_provider=tel.model_provider,
                model_name=tel.model_name,
                prompt_version=tel.prompt_version,
                input_sha256=tel.input_sha256,
                output={"findings_count": len(findings)},
                latency_ms=tel.latency_ms,
                tokens_in=tel.tokens_in,
                tokens_out=tel.tokens_out,
            ),
        )
        for f in findings:
            f.ai_run_id = tel.ai_run_id

        self.repo.replace_ai_findings(project_id, findings)
        return {
            "project_id": project_id,
            "total_findings": len(findings),
            "by_grade": {
                g: sum(1 for f in findings if f.grade == g)
                for g in ("critical", "major", "minor", "observation")
            },
            "by_kind": {
                k: sum(1 for f in findings if f.kind == k)
                for k in sorted({f.kind for f in findings})
            },
        }

    def _audit_metric_ledger(self, proj: CertProjectRecord) -> list[FindingRecord]:
        findings: list[FindingRecord] = []

        # 1. 算術與邏輯不變量檢驗（分子 > 分母、計算值與百分比不符）
        for m in proj.metrics:
            if m.arithmetic_valid is False:
                findings.append(
                    FindingRecord(
                        finding_id=str(uuid.uuid4()),
                        source_type="ai_audit",
                        kind="ledger_conflict",
                        requirement_code=m.requirement_code,
                        affected_requirement_codes=[m.requirement_code] if m.requirement_code else [],
                        find_summary=f"條款 {m.requirement_code or '未指定'}「{m.metric_key}」分子分母算術或比例邏輯錯誤",
                        explanation=(
                            f"抽取數值為 {m.value_text or ''}（分子={m.numerator}, 分母={m.denominator}），"
                            "出現分子大於分母或計算百分比與所載數值誤差超過 0.3 個百分點。"
                        ),
                        grade="critical",
                        citations=[
                            {
                                "chunk_id": m.chunk_id or "",
                                "page_or_slide": m.page_or_slide,
                                "quote": m.source_quote[:140],
                            }
                        ],
                    )
                )

        # 2. 跨條文相同指標數值／閾值矛盾
        by_key: dict[str, list[MetricFactRecord]] = {}
        for m in proj.metrics:
            if m.metric_key == "data_cutoff_period":
                continue
            by_key.setdefault(m.metric_key, []).append(m)

        for key, items in by_key.items():
            # 只在有多筆紀錄且涵蓋多個條款或同 key 多值時檢查
            if len(items) < 2:
                continue
            vals = {
                round(i.value_numeric, 2) if i.value_numeric is not None else (i.value_text or "")
                for i in items
            }
            thresholds = {
                re.sub(r"\s+", "", i.threshold_text or "").replace("≧", ">=").replace("≦", "<=")
                for i in items
                if i.threshold_text
            }
            clauses = sorted({i.requirement_code or "全文" for i in items})
            if len(vals) > 1 or len(thresholds) > 1:
                cites = [
                    {
                        "chunk_id": i.chunk_id or "",
                        "page_or_slide": i.page_or_slide,
                        "quote": f"[{i.requirement_code or '全文'}] {i.source_quote[:100]}",
                    }
                    for i in items[:4]
                ]
                findings.append(
                    FindingRecord(
                        finding_id=str(uuid.uuid4()),
                        source_type="ai_audit",
                        kind="ledger_conflict",
                        requirement_code=items[0].requirement_code,
                        affected_requirement_codes=[c for c in clauses if c != "全文"],
                        find_summary=f"跨條文指標「{key}」於條款 {', '.join(clauses)} 出現數值或閾值不一致",
                        explanation=(
                            f"偵測到不同數值（{', '.join(str(v) for v in sorted(vals, key=str))}）"
                            + (f" 或不同閾值（{', '.join(sorted(thresholds))}）" if len(thresholds) > 1 else "")
                            + "，送件前必須統一統計口徑與時間點。"
                        ),
                        grade="critical",
                        citations=cites,
                    )
                )

        # 3. 誇大「100% / 皆達標」但帳本存在未達閾值項目
        failing_metrics = [m for m in proj.metrics if _is_metric_violating_threshold(m)]
        if failing_metrics:
            for art in proj.artifacts:
                if art.deliverable_role not in {"self_assessment", "presentation"}:
                    continue
                for ch in art.chunks:
                    if any(claim in ch.masked_text for claim in ("皆符合", "均符合", "100%達標", "全部達標", "均達標")):
                        findings.append(
                            FindingRecord(
                                finding_id=str(uuid.uuid4()),
                                source_type="ai_audit",
                                kind="consistency",
                                requirement_code=ch.locator.get("clause_code"),
                                affected_requirement_codes=[
                                    c for c in [ch.locator.get("clause_code")] if isinstance(c, str)
                                ],
                                find_summary=f"「{art.filename}」宣稱指標全數達標，但帳本存在未達閾值紀錄",
                                explanation=(
                                    f"內文寫「{ch.masked_text[:80]}」，但指標帳本中「{failing_metrics[0].metric_key}」"
                                    f"（{failing_metrics[0].value_text} vs 閾值 {failing_metrics[0].threshold_text}）未達標，"
                                    "建議改為強調異常檢討與 PDCA 改善成效。"
                                ),
                                grade="critical",
                                citations=[
                                    {"chunk_id": ch.chunk_id, "page_or_slide": "p.1", "quote": ch.masked_text[:120]},
                                    {
                                        "chunk_id": failing_metrics[0].chunk_id or "",
                                        "page_or_slide": failing_metrics[0].page_or_slide,
                                        "quote": failing_metrics[0].source_quote[:120],
                                    },
                                ],
                            )
                        )
                        break

        # 4. Data Cutoff 統計截止點漂移
        expected_cutoff = _normalize_cutoff(proj.data_cutoff_label)
        if expected_cutoff:
            seen_cutoff_clauses: set[str] = set()
            for m in proj.metrics:
                m_period = _normalize_cutoff(m.period_label)
                if not m_period:
                    continue
                # 擷取主截止點年份月份比對；若出現較早季別或不同月區間且未同時標示為歷史年度對照
                if m_period != expected_cutoff and ("1-6月" in m_period or "Q1" in m_period or "Q2" in m_period):
                    c_key = f"{m.requirement_code}:{m_period}"
                    if c_key in seen_cutoff_clauses:
                        continue
                    seen_cutoff_clauses.add(c_key)
                    findings.append(
                        FindingRecord(
                            finding_id=str(uuid.uuid4()),
                            source_type="ai_audit",
                            kind="ledger_conflict",
                            requirement_code=m.requirement_code,
                            affected_requirement_codes=[m.requirement_code] if m.requirement_code else [],
                            find_summary=f"條款 {m.requirement_code or '全文'} 資料截止點「{m.period_label}」與專案基準不一致",
                            explanation=f"專案設定統一截止點為「{proj.data_cutoff_label}」，該處仍為「{m.period_label}」，請確認是否補更新。",
                            grade="major",
                            citations=[
                                {
                                    "chunk_id": m.chunk_id or "",
                                    "page_or_slide": m.page_or_slide,
                                    "quote": m.source_quote[:120],
                                }
                            ],
                        )
                    )
        return findings

    def _audit_institutional_and_symmetry(self, proj: CertProjectRecord) -> list[FindingRecord]:
        findings: list[FindingRecord] = []
        inst = proj.institutional_profile or {}

        # 1. 機構服務邊界衝突（例如不提供腎移植服務，內文卻宣稱執行或列為本院提供）
        if inst.get("provides_kidney_transplant") is False:
            for art in proj.artifacts:
                if art.deliverable_role not in {"self_assessment", "plan", "evidence"}:
                    continue
                for ch in art.chunks:
                    txt = ch.masked_text
                    if "腎臟移植" in txt and not any(
                        safe in txt for safe in ("不提供", "未提供", "轉介", "評估後轉介", "合作醫院")
                    ):
                        findings.append(
                            FindingRecord(
                                finding_id=str(uuid.uuid4()),
                                source_type="ai_audit",
                                kind="consistency",
                                requirement_code=ch.locator.get("clause_code"),
                                affected_requirement_codes=[
                                    c for c in [ch.locator.get("clause_code")] if isinstance(c, str)
                                ],
                                find_summary=f"「{art.filename}」疑似宣稱本院未提供之腎臟移植服務",
                                explanation="專案機構邊界設定為不提供腎臟移植手術，建議改寫為「建立移植評估與外院轉介機制」。",
                                grade="critical",
                                citations=[{"chunk_id": ch.chunk_id, "page_or_slide": "p.1", "quote": txt[:120]}],
                            )
                        )

        # 2. 多場域對稱性缺口（針對 1.4.1 HVA 與 1.4.2 演練檢查是否涵蓋所有設定照護場域）
        expected_settings = set(inst.get("care_settings") or ["outpatient", "hd", "pd", "ward"])
        profile_by_art = {dp.artifact_id: dp for dp in proj.doc_profiles}
        for target_code in ("1.4.1", "1.4.2"):
            pls = [p for p in proj.placements if p.requirement_code == target_code and p.review_status != "rejected"]
            if not pls:
                continue
            covered_settings: set[str] = set()
            for pl in pls:
                dp = profile_by_art.get(pl.artifact_id)
                if dp:
                    covered_settings.update(dp.care_settings)
            missing_settings = sorted(expected_settings - covered_settings)
            if missing_settings and covered_settings:
                findings.append(
                    FindingRecord(
                        finding_id=str(uuid.uuid4()),
                        source_type="ai_audit",
                        kind="symmetry_gap",
                        requirement_code=target_code,
                        affected_requirement_codes=[target_code],
                        find_summary=f"條款 {target_code} 多照護場域佐證不對稱：缺 {', '.join(missing_settings)}",
                        explanation=(
                            f"目前佐證僅涵蓋場域 {', '.join(sorted(covered_settings))}，"
                            f"未見 {', '.join(missing_settings)} 之獨立風險評估或演練文件。"
                        ),
                        grade="major",
                        citations=[],
                    )
                )

        # 3. 高風險 SOP 長期無實質修訂（假修訂偵測）
        today_ref = date(2026, 12, 7)
        for dp in proj.doc_profiles:
            if dp.pdca_role != "P" or not dp.last_substantive_revision_date:
                continue
            rev_dt = _parse_iso_date(dp.last_substantive_revision_date)
            if rev_dt and (today_ref - rev_dt).days > 365 * 3:
                art = next((a for a in proj.artifacts if a.artifact_id == dp.artifact_id), None)
                findings.append(
                    FindingRecord(
                        finding_id=str(uuid.uuid4()),
                        source_type="ai_audit",
                        kind="consistency",
                        requirement_code=None,
                        affected_requirement_codes=[],
                        find_summary=f"SOP「{art.filename if art else dp.artifact_id}」超過 3 年無實質修訂",
                        explanation=(
                            f"扣除「已檢視／內容仍適用」等例行紀錄後，最後實質修訂日為 {dp.last_substantive_revision_date}，"
                            "建議依最新預評重點與實務流程檢視更新。"
                        ),
                        grade="minor",
                        citations=[],
                    )
                )
        return findings

    def _audit_pdca_gaps_and_records(self, proj: CertProjectRecord) -> list[FindingRecord]:
        findings: list[FindingRecord] = []
        profile_by_art = {dp.artifact_id: dp for dp in proj.doc_profiles}

        # 檢查已上傳之自評草稿或已有定位之條款是否有 PDCA 斷鏈
        active_sa = next(
            (a for a in proj.artifacts if a.deliverable_role == "self_assessment" and a.is_active_master),
            None,
        )
        clauses_in_scope = set(active_sa.detected_clauses) if active_sa else set()
        clauses_in_scope.update(p.requirement_code for p in proj.placements if p.review_status != "rejected")

        pack = self._pack_for(proj)
        for code in sorted(clauses_in_scope):
            std = pack.get_standard(code)
            if not std:
                continue
            pls = [p for p in proj.placements if p.requirement_code == code and p.review_status != "rejected"]
            roles = {
                profile_by_art[p.artifact_id].pdca_role
                for p in pls
                if p.artifact_id in profile_by_art
            }
            if not pls:
                findings.append(
                    FindingRecord(
                        finding_id=str(uuid.uuid4()),
                        source_type="ai_audit",
                        kind="gap",
                        requirement_code=code,
                        affected_requirement_codes=[code],
                        find_summary=f"條款 {code}（{std.title}）尚無任何佐證文件連線",
                        explanation="自評表已涵蓋此條款，但圖譜中尚無對應佐證檔。",
                        grade="major",
                    )
                )
            elif "P" in roles and "D" in std.expected_pdca and "D" not in roles:
                findings.append(
                    FindingRecord(
                        finding_id=str(uuid.uuid4()),
                        source_type="ai_audit",
                        kind="completeness",
                        requirement_code=code,
                        affected_requirement_codes=[code],
                        find_summary=f"條款 {code} PDCA 斷鏈：已有辦法（P）但缺執行紀錄（D）",
                        explanation="已歸類規範類文件，建議補上傳對應之會議、訓練、演練或個案紀錄。",
                        grade="major",
                    )
                )

        # 檢查 D 類會議／演練紀錄要素完整性（GAUD-03）
        for dp in proj.doc_profiles:
            if dp.pdca_role != "D":
                continue
            art = next((a for a in proj.artifacts if a.artifact_id == dp.artifact_id), None)
            if not art:
                continue
            if not any(k in art.filename for k in ("會議", "演練", "訓練")):
                continue
            full = "\n".join(c.masked_text for c in art.chunks)
            missing_elems = []
            if not any(k in full for k in ("出席", "簽到", "參與")):
                missing_elems.append("跨職類出席紀錄")
            if not any(k in full for k in ("決議", "檢討", "改善", "結論")):
                missing_elems.append("決議或檢討追蹤")
            if missing_elems:
                findings.append(
                    FindingRecord(
                        finding_id=str(uuid.uuid4()),
                        source_type="ai_audit",
                        kind="completeness",
                        requirement_code=art.detected_clauses[0] if art.detected_clauses else None,
                        affected_requirement_codes=art.detected_clauses,
                        find_summary=f"紀錄「{art.filename}」缺少必備查證要素：{'、'.join(missing_elems)}",
                        explanation="評鑑現場查核會議與演練紀錄時，需包含日期、跨職類出席與前次決議／檢討追蹤。",
                        grade="minor",
                        citations=[
                            {
                                "chunk_id": art.chunks[0].chunk_id if art.chunks else "",
                                "page_or_slide": "p.1",
                                "quote": full[:100],
                            }
                        ],
                    )
                )

        # 檢查殘留 Word 內部審閱註解（SA-04 前置警示）
        if active_sa and active_sa.docx_comments:
            findings.append(
                FindingRecord(
                    finding_id=str(uuid.uuid4()),
                    source_type="ai_audit",
                    kind="completeness",
                    requirement_code=None,
                    affected_requirement_codes=[],
                    find_summary=f"現行自評表尚有 {len(active_sa.docx_comments)} 則殘留 Word 審閱註解未清理",
                    explanation="正式送件前必須移除所有內部討論註解，本系統匯出完稿 `.docx` 時會自動執行乾淨剝除。",
                    grade="minor",
                )
            )
        return findings

    def _audit_embedded_media_provenance(self, proj: CertProjectRecord) -> list[FindingRecord]:
        """ING-05：檢查主檔內嵌截圖是否皆已密碼學或手動綁定原始佐證檔。"""
        findings: list[FindingRecord] = []
        for em in proj.embedded_media:
            if em.deliverable_role in {"self_assessment", "plan", "presentation"} and em.binding_status == "unbound_orphan":
                findings.append(
                    FindingRecord(
                        finding_id=str(uuid.uuid4()),
                        source_type="ai_audit",
                        kind="completeness",
                        requirement_code=em.clause_code,
                        affected_requirement_codes=[em.clause_code] if em.clause_code else [],
                        find_summary=f"《{em.filename}》內嵌截圖「{em.caption_text or em.media_path}」尚未綁定原始佐證檔",
                        explanation="評鑑實地查證常要求比對自評表截圖背後的原始清冊或系統報表，請上傳原檔並完成 SHA-256 綁定或標記豁免。",
                        grade="major",
                    )
                )
        return findings

    def _audit_master_triangulation(self, project_id: str) -> list[FindingRecord]:
        """GAUD-06：跨自評表 × 計畫書 × 成果簡報三方交叉校對納入稽核發現。"""
        if not self.triangulator:
            return []
        res = self.triangulator.run_triangulation(project_id, record_telemetry=False)
        findings: list[FindingRecord] = []
        for disc in res.get("discrepancies", []):
            aff = list(disc.get("affected_clauses") or [])
            findings.append(
                FindingRecord(
                    finding_id=str(uuid.uuid4()),
                    source_type="ai_audit",
                    kind="ledger_conflict",
                    requirement_code=aff[0] if aff else None,
                    affected_requirement_codes=aff,
                    find_summary=disc["summary"],
                    explanation="自評表、年度品質計畫書與成果簡報之間同一指標數值或閾值存在落差，送件前必須三方統一。",
                    grade=disc.get("grade", "major"),
                    citations=list(disc.get("citations") or []),
                )
            )
        for drift in res.get("criteria_drifts", []):
            findings.append(
                FindingRecord(
                    finding_id=str(uuid.uuid4()),
                    source_type="ai_audit",
                    kind="consistency",
                    requirement_code="2.1.1",
                    affected_requirement_codes=["2.1.1"],
                    find_summary=drift["summary"],
                    explanation="三份交付主檔對同一收案／分期閾值定義不同，委員交叉翻閱計畫書與自評表時易判為團隊定義未統一。",
                    grade="major",
                    citations=list(drift.get("citations") or []),
                )
            )
        return findings
