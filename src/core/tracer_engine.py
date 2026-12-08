"""模擬評鑑委員 Tracer 實地追蹤追問壓力測試生成器（GAUD-04）。"""

from __future__ import annotations

import uuid
from typing import Any

from src.ai.gateway import AiTaskGateway
from src.ai.tasks import SimulateTracerOutput
from src.core.domain_pack import DomainPack, DomainPackRegistry
from src.core.ingestion import ProjectRepository
from src.core.models import AiRunRecord, CertProjectRecord, TracerQuestionRecord


class TracerSimulator:
    """依知識圖譜弱點、帳本矛盾與疾病照護旅程生成高擬真評鑑委員現場追問。"""

    def __init__(
        self,
        *,
        repo: ProjectRepository,
        domain_pack: DomainPack,
        ai_gateway: AiTaskGateway,
        pack_registry: DomainPackRegistry | None = None,
    ) -> None:
        self.repo = repo
        self.domain_pack = domain_pack
        self.pack_registry = pack_registry
        self.ai_gateway = ai_gateway

    def _pack_for(self, proj: CertProjectRecord) -> DomainPack:
        if self.pack_registry:
            return self.pack_registry.resolve(proj.disease_code)
        return self.domain_pack

    def generate_tracer_questions(self, project_id: str) -> list[TracerQuestionRecord]:
        proj = self.repo.get_project(project_id)
        if not proj:
            raise KeyError(f"找不到認證專案: {project_id}")

        pack = self._pack_for(proj)
        is_hf = "hf" in proj.disease_code.lower() or "HF" in pack.code
        questions: list[TracerQuestionRecord] = []

        # 1. 針對嚴重／指標帳本矛盾生成品管／主責醫師追問
        critical_findings = [
            f for f in proj.findings if f.status in {"open", "confirmed"} and f.grade == "critical"
        ]
        if critical_findings:
            top_cf = critical_findings[0]
            clauses = top_cf.affected_requirement_codes or (
                [top_cf.requirement_code] if top_cf.requirement_code else ["2.2.11"]
            )
            questions.append(
                TracerQuestionRecord(
                    tracer_id=str(uuid.uuid4()),
                    journey_stage="跨主檔與跨條文口徑一致性查核",
                    target_role="qc",
                    weakness_trigger=top_cf.find_summary,
                    clause_codes=clauses,
                    question_text=(
                        f"（抽問品管／主責團隊）系統查核發現「{top_cf.find_summary}」，"
                        "請現場說明造成數據或邊界口徑差異的具體原因，並出示統一口徑後之原始統計底稿。"
                    ),
                    expected_evidence="統一 Data Cutoff 期別之分子分母原始匯出報表與三方主檔一致簽核版",
                    remediation_tip="送件前務必先於「指標帳本與三方校對」統一口徑，並重編譯受影響條款自評表。",
                    citations=top_cf.citations[:2],
                )
            )

        # 2. 針對未解決之跨單位懸空引用生成護理長／窗口追問
        missing_phs = [ph for ph in proj.placeholders if ph.status in {"missing", "requested"}]
        if missing_phs:
            ph = missing_phs[0]
            questions.append(
                TracerQuestionRecord(
                    tracer_id=str(uuid.uuid4()),
                    journey_stage="跨單位規範與現場緊急應變",
                    target_role="nurse",
                    weakness_trigger=f"懸空引用未附檔：{ph.ref_key}（{ph.inferred_owner_unit}）",
                    clause_codes=ph.referenced_requirement_codes or ["1.4.2"],
                    question_text=(
                        f"（抽問第一線護理人員）自評表中多次提及「{ph.ref_key}」，"
                        f"若現場發生緊急狀況或停電濃煙，單位護理師如何立即調閱該規範並執行第一順位病人處置？"
                    ),
                    expected_evidence=f"來自「{ph.inferred_owner_unit}」已核定且於系統完成自動消解之 {ph.ref_key} 原檔",
                    remediation_tip=f"立即向「{ph.inferred_owner_unit}」索取 {ph.ref_key} 上傳消解，並補齊演練簽到紀錄。",
                    citations=[],
                )
            )

        # 3. 針對未綁定原檔之孤兒截圖（ING-05）生成溯源追問
        orphan_media = [m for m in proj.embedded_media if m.binding_status == "unbound_orphan"]
        if orphan_media:
            om = orphan_media[0]
            questions.append(
                TracerQuestionRecord(
                    tracer_id=str(uuid.uuid4()),
                    journey_stage="資訊系統與佐證真確性稽核",
                    target_role="qc",
                    weakness_trigger=f"孤兒內嵌截圖未綁定原檔：{om.media_path}",
                    clause_codes=[om.clause_code] if om.clause_code else ["3.3.2"],
                    question_text=(
                        f"（現場電腦抽測）貴院自評表第 {om.clause_code or '品質成效'} 條貼附了「{om.caption_text}」統計截圖，"
                        "請現場於醫院資訊系統（HIS）或原始報表目錄開啟該份原始檔，核對母數與統計區間是否完全相符。"
                    ),
                    expected_evidence="系統完成 SHA-256 或手動原檔綁定之對應報表／照片原始檔",
                    remediation_tip="請於「三方校對與截圖溯源」分頁上傳對應原檔並執行原檔綁定。",
                    citations=[],
                )
            )

        # 4. 針對長期僅「已檢視」之老舊 SOP 生成現場實務落差追問
        stale_findings = [f for f in proj.findings if "實質修訂" in f.find_summary]
        if stale_findings:
            sf = stale_findings[0]
            questions.append(
                TracerQuestionRecord(
                    tracer_id=str(uuid.uuid4()),
                    journey_stage="制度更新與高風險 SOP 執行落實",
                    target_role="nurse",
                    weakness_trigger=sf.find_summary,
                    clause_codes=sf.affected_requirement_codes or ["1.4.2"],
                    question_text=(
                        f"（單位訪談）委員檢視「{sf.find_summary}」，近三年僅列『已檢視仍適用』；"
                        "但近年臨床設備與跨班支援人力已有調整，請示範現行實際作業是否與這份多年未大改的文字步驟完全相同？"
                    ),
                    expected_evidence="包含最新臨床動線、高風險權責與定期演練回饋的實質修訂版次 SOP",
                    remediation_tip="召集單位核心成員依近一次預評意見進行實質條文檢討並留存修訂對照紀錄。",
                    citations=sf.citations[:1],
                )
            )

        # 5. 針對待閉環 MVE 生成個管師追蹤追問
        open_mves = [a for a in proj.actions if a.status not in {"verified", "cancelled"}]
        if open_mves:
            ac = open_mves[0]
            questions.append(
                TracerQuestionRecord(
                    tracer_id=str(uuid.uuid4()),
                    journey_stage="預評缺失改善閉環追蹤",
                    target_role="case_manager",
                    weakness_trigger=f"待閉環預評行動：{ac.title}",
                    clause_codes=["1.4.2"] if "1.4.2" in ac.title else ["2.2.12"],
                    question_text=(
                        f"（個別訪談 {ac.owner_name}）針對先前委員提出之「{ac.title}」，"
                        f"目前是否已完成最短可交物（{ac.mve_spec}）收斂？自評表內文是否已同步更正？"
                    ),
                    expected_evidence=f"已執行 MVE 驗證並消除自評表重整旗標之佐證：{ac.mve_spec}",
                    remediation_tip="上傳最短可交物並於 MVE 看板點擊驗證，再重編譯對應自評條款。",
                    citations=[],
                )
            )

        # 6. 依疾病別（CKD vs 心衰竭 HF）生成核心臨床照護旅程 Tracer（醫師／藥師／個管師）
        if is_hf:
            questions.append(
                TracerQuestionRecord(
                    tracer_id=str(uuid.uuid4()),
                    journey_stage="住院急性失代償 → GDMT 四大支柱 → 出院 14 日轉銜",
                    target_role="physician",
                    weakness_trigger="心衰竭核心指南藥物（GDMT）與 LVEF 收案一致性查核",
                    clause_codes=["2.1.1", "2.2.3", "2.2.6"],
                    question_text=(
                        "（抽取一位 LVEF ≤ 40% HFrEF 住院個案病歷）請主治醫師與心衰藥師沿病人急診收治到出院後 14 天門診，"
                        "逐一核對病歷中四大支柱藥物（ARNI/Beta-blocker/MRA/SGLT2i）未達標或未開立時是否均有明確禁忌症或血壓／腎功能理由記載。"
                    ),
                    expected_evidence="2.2.3 GDMT 四大支柱達成率月報 ＋ 出院準備與 72 小時電話關懷紀錄",
                    remediation_tip="確認計畫書、簡報與自評表所採 LVEF ≤ 40% 定義完全一致，並抽查近一季高風險個案病歷記載完整性。",
                    citations=[],
                )
            )
            questions.append(
                TracerQuestionRecord(
                    tracer_id=str(uuid.uuid4()),
                    journey_stage="高血鉀／NT-proBNP 危急值處置與藥物交互安全",
                    target_role="pharmacist_dietitian",
                    weakness_trigger="高警訊利尿與 MRA 藥物腎功能調整監測",
                    clause_codes=["2.2.7", "1.3.1"],
                    question_text=(
                        "（現場訪談心衰臨床藥師與營養師）當使用 ARNI 併 MRA 期間出現高血鉀或 eGFR 驟降超過 30%，"
                        "院內危急值通報如何即時觸發減量會診？限水限鈉個別化衛教又如何確認家屬已能正確換算日常飲水量？"
                    ),
                    expected_evidence="高血鉀危急值通報 1 小時回覆統計 ＋ 營養／藥事聯合衛教單張與回覆評價紀錄",
                    remediation_tip="準備 3 份真實跨團隊營養與藥事共照紀錄（須先完成去識別檢視）備詢。",
                    citations=[],
                )
            )
        else:
            questions.append(
                TracerQuestionRecord(
                    tracer_id=str(uuid.uuid4()),
                    journey_stage="Pre-ESRD 收案 → SDM 共享決策 → 透析／轉介路徑",
                    target_role="physician",
                    weakness_trigger="Pre-ESRD 收案 eGFR 門檻與腎移植外院轉介邊界查核",
                    clause_codes=["1.2.5", "2.1.1", "2.2.5"],
                    question_text=(
                        "（抽取一位 Stage 4–5 CKD 個案病歷）請主治醫師與個管師現場說明該病人收案時採用的 eGFR 門檻為何，"
                        "若個案有意詢問腎臟移植評估但本院組態未設移植中心，實際轉介合作醫院之病歷追蹤證據位於何處？"
                    ),
                    expected_evidence="一致之 eGFR 收案口徑（計畫書/自評表）、SDM 輔助表單與外院轉介追蹤清冊",
                    remediation_tip="清除自評表易誤會為本院自辦腎移植手術之字眼，改以明確「移植評估後外院轉介機制」呈現。",
                    citations=[],
                )
            )
            questions.append(
                TracerQuestionRecord(
                    tracer_id=str(uuid.uuid4()),
                    journey_stage="高危險群 B/C 肝監測與腎毒性用藥攔截",
                    target_role="pharmacist_dietitian",
                    weakness_trigger="跨條文 B/C 肝月份口徑與院級藥事 SOP 串接",
                    clause_codes=["2.1.2", "2.2.8", "2.2.12"],
                    question_text=(
                        "（訪談藥師／透析護理師）系統顯示不同章節記載的透析 B/C 肝篩檢月份並不相同，請問實際每年幾月排檢？"
                        "又當病人 eGFR < 30 且門診開立 NSAIDs 時，藥師如何依 SOP-PHM-008 進行處方即時攔截？"
                    ),
                    expected_evidence="統一 5 月/11 月篩檢月份修訂紀錄 ＋ 腎毒性用藥預警攔截季報",
                    remediation_tip="先統一自評表 2.1.2 與 2.2.8 篩檢月份，並補齊 SOP-PHM-008 原檔消解佔位缺件。",
                    citations=[],
                )
            )

        tel = self.ai_gateway.record_audit_telemetry(
            task="simulate_tracer",
            input_summary={"project_id": project_id, "disease": proj.disease_code, "findings": len(proj.findings)},
            output_model=SimulateTracerOutput(questions_count=len(questions)),
        )
        self.repo.save_ai_run(
            project_id,
            AiRunRecord(
                ai_run_id=tel.ai_run_id,
                task="simulate_tracer",
                model_provider=tel.model_provider,
                model_name=tel.model_name,
                prompt_version=tel.prompt_version,
                input_sha256=tel.input_sha256,
                output=tel.output,
                latency_ms=tel.latency_ms,
                tokens_in=tel.tokens_in,
                tokens_out=tel.tokens_out,
            ),
        )
        for q in questions:
            q.ai_run_id = tel.ai_run_id

        self.repo.replace_tracer_questions(project_id, questions)
        return questions
