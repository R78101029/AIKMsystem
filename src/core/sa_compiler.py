"""零幻覺雙模式自評編譯器與專卷匯出服務（SA-01～SA-05）。"""

from __future__ import annotations

import difflib
import re
import uuid
from typing import Any, Literal

from src.adapters.docx_exporter import build_export_zip_bundle, export_self_assessment_docx
from src.adapters.pdf_binder import (
    compile_clause_binder_pdf,
    compile_master_binder_pdf,
    convert_docx_via_libreoffice,
    render_text_to_a4_pdf,
)
from src.adapters.storage import LocalContentAddressedStorage
from src.ai.gateway import AiTaskGateway
from src.ai.tasks import DraftSelfAssessmentOutput, SourceCitation
from src.core.domain_pack import DomainPack, DomainPackRegistry
from src.core.ingestion import ProjectRepository
from src.core.models import (
    AiRunRecord,
    CertProjectRecord,
    IngestedArtifactRecord,
    SelfAssessmentDraftRecord,
)

_MISSING_MARKERS_RE = re.compile(r"(【待補證據[^】]*】|〔待補[^〕]*〕)")


def _short_doc_ref(art: IngestedArtifactRecord) -> str:
    m = re.search(r"(SOP-[A-Z0-9-]+)", art.filename, re.IGNORECASE)
    if m:
        return m.group(1).upper()
    stem = art.filename.rsplit(".", 1)[0]
    return stem[:24]


class SelfAssessmentCompiler:
    """編排空白起草／既有段落增量修訂、頁數物理閘門與乾淨專卷匯出。"""

    def __init__(
        self,
        *,
        repo: ProjectRepository,
        storage: LocalContentAddressedStorage,
        domain_pack: DomainPack,
        ai_gateway: AiTaskGateway,
        pack_registry: DomainPackRegistry | None = None,
    ) -> None:
        self.repo = repo
        self.storage = storage
        self.domain_pack = domain_pack
        self.pack_registry = pack_registry
        self.ai_gateway = ai_gateway

    def _pack_for(self, proj: CertProjectRecord) -> DomainPack:
        if self.pack_registry:
            return self.pack_registry.resolve(proj.disease_code)
        return self.domain_pack

    def _extract_baseline_for_clause(self, proj: CertProjectRecord, clause_code: str) -> str:
        active_sa = next(
            (a for a in proj.artifacts if a.deliverable_role == "self_assessment" and a.is_active_master),
            None,
        )
        if not active_sa:
            return ""
        parts = []
        for ch in active_sa.chunks:
            codes = ch.locator.get("clause_codes") or (
                [ch.locator["clause_code"]] if ch.locator.get("clause_code") else []
            )
            if clause_code in codes:
                parts.append(ch.masked_text)
        return "\n".join(parts).strip()

    def _evaluate_layout_gate(
        self,
        *,
        clause_code: str,
        clause_title: str,
        draft_text: str,
        page_limit: int,
        has_docx_comments: bool = False,
    ) -> tuple[float, Literal["pass", "over_limit", "has_comments"], list[str]]:
        _, exact_pages = render_text_to_a4_pdf(
            header_title=f"{clause_code} {clause_title}｜自評表",
            body_text=draft_text,
        )
        markers = _MISSING_MARKERS_RE.findall(draft_text)
        if has_docx_comments:
            status: Literal["pass", "over_limit", "has_comments"] = "has_comments"
        elif exact_pages > float(page_limit):
            status = "over_limit"
        else:
            status = "pass"
        return exact_pages, status, markers

    def _check_numeric_faithfulness(self, draft_text: str, allowed_source_texts: list[str]) -> list[str]:
        """零幻覺數值守門員：確認草稿內出現的統計百分比皆可回溯至引用切段。"""
        combined_src = "\n".join(allowed_source_texts)
        ungrounded: list[str] = []
        for pct in re.findall(r"(\d+(?:\.\d+)?%)", draft_text):
            if pct not in combined_src:
                ungrounded.append(pct)
        return ungrounded

    def compile_clause_draft(
        self,
        *,
        project_id: str,
        clause_code: str,
        mode: Literal["auto", "from_blank", "incremental_revise"] = "auto",
    ) -> SelfAssessmentDraftRecord:
        proj = self.repo.get_project(project_id)
        if not proj:
            raise KeyError(f"找不到認證專案: {project_id}")
        std = self._pack_for(proj).get_standard(clause_code)
        if not std:
            raise ValueError(f"找不到認證條款: {clause_code}")

        baseline_text = self._extract_baseline_for_clause(proj, clause_code)
        actual_mode: Literal["from_blank", "incremental_revise"] = (
            ("incremental_revise" if baseline_text else "from_blank")
            if mode == "auto"
            else mode
        )

        art_map = {a.artifact_id: a for a in proj.artifacts}
        profile_map = {dp.artifact_id: dp for dp in proj.doc_profiles}

        # 優先撈取已確認（accepted）佐證；若尚未全部確認，退回待審佐證但標示提醒
        all_pls = [
            p for p in proj.placements if p.requirement_code == clause_code and p.review_status != "rejected"
        ]
        accepted_pls = [p for p in all_pls if p.review_status == "accepted"]
        use_pls = accepted_pls or all_pls

        citations_list: list[dict[str, Any]] = []
        pdca_buckets: dict[str, list[str]] = {"P": [], "D": [], "C": [], "A": []}
        allowed_texts: list[str] = [baseline_text] if baseline_text else []

        for pl in use_pls:
            art = art_map.get(pl.artifact_id)
            if not art or not art.chunks:
                continue
            dp = profile_map.get(pl.artifact_id)
            role = dp.pdca_role if dp else "D"
            doc_ref = _short_doc_ref(art)
            cite_chunk = art.chunks[0]
            page_str = f"p.{cite_chunk.locator.get('page', 1)}"
            cite_label = f"[{doc_ref} {page_str}]"

            snippet = cite_chunk.masked_text.replace("\n", " ").strip()[:110]
            allowed_texts.append(cite_chunk.masked_text)
            for ch in art.chunks:
                allowed_texts.append(ch.masked_text)

            review_note = "" if pl.review_status == "accepted" else "（待人審確認）"
            pdca_buckets[role].append(f"依據《{art.filename}》{review_note}：{snippet} {cite_label}")
            citations_list.append(
                {
                    "chunk_id": cite_chunk.chunk_id,
                    "citation_label": f"{doc_ref} {page_str}",
                    "page_or_slide": page_str,
                    "quote_excerpt": snippet,
                }
            )

        # 納入帳本指標數據（僅取來自已上傳檔案且算術有效之紀錄）
        clause_metrics = [
            m
            for m in proj.metrics
            if m.requirement_code == clause_code and m.arithmetic_valid is not False
        ]
        if clause_metrics:
            metric_lines = []
            for m in clause_metrics[:4]:
                allowed_texts.append(m.source_quote)
                val = m.value_text or (f"{m.value_numeric}{m.unit or ''}" if m.value_numeric is not None else "")
                thresh = f"（閾值 {m.threshold_text}）" if m.threshold_text else ""
                period = f"[{m.period_label}]" if m.period_label else ""
                metric_lines.append(f"{m.metric_key} {period} 實績為 {val}{thresh} [{m.page_or_slide}]")
            pdca_buckets["C"].extend(metric_lines)

        # 納入已驗證之 MVE 改善成果
        verified_mve_lines: list[str] = []
        for f in proj.findings:
            if clause_code in f.affected_requirement_codes or f.requirement_code == clause_code:
                for ac in proj.actions:
                    if ac.finding_id == f.finding_id and ac.status == "verified" and ac.verification_artifact_version_id:
                        ver_art = next(
                            (a for a in proj.artifacts if a.artifact_version_id == ac.verification_artifact_version_id),
                            None,
                        )
                        if ver_art:
                            ver_ref = _short_doc_ref(ver_art)
                            verified_mve_lines.append(
                                f"已針對預評意見完成改善驗證（{ac.mve_spec}），檢附《{ver_art.filename}》[{ver_ref} p.1]。"
                            )
                            if ver_art.chunks:
                                allowed_texts.append(ver_art.chunks[0].masked_text)
                                citations_list.append(
                                    {
                                        "chunk_id": ver_art.chunks[0].chunk_id,
                                        "citation_label": f"{ver_ref} p.1",
                                        "page_or_slide": "p.1",
                                        "quote_excerpt": ver_art.chunks[0].masked_text[:110],
                                    }
                                )
        if verified_mve_lines:
            pdca_buckets["A"].extend(verified_mve_lines)

        # 組裝標準三段式（P/D -> C -> A）零幻覺敘述
        sections: list[str] = []
        if actual_mode == "incremental_revise" and baseline_text:
            sections.append(f"【現行自評基準修訂版｜條款 {clause_code} {std.title}】")
        else:
            sections.append(f"【條款 {clause_code} {std.title}】")

        # 1. 現況與執行（P/D）
        pd_lines = pdca_buckets["P"] + pdca_buckets["D"]
        if pd_lines:
            sections.append("一、規範與臨床執行現況：\n" + "\n".join(f"- {ln}" for ln in pd_lines))
        else:
            sections.append(f"一、規範與臨床執行現況：\n【待補證據：條款 {clause_code} 尚未連結已確認之規範(P)或執行紀錄(D)】")

        # 2. 指標成效（C）
        if pdca_buckets["C"]:
            sections.append("二、品質監測與指標成效：\n" + "\n".join(f"- {ln}" for ln in pdca_buckets["C"]))
        elif "C" in std.expected_pdca:
            sections.append(f"二、品質監測與指標成效：\n【待補證據：條款 {clause_code} 需補充監測指標統計(C)】")

        # 3. 持續改善與待補清單（A）
        if pdca_buckets["A"]:
            sections.append("三、檢討與持續改善（PDCA 閉環）：\n" + "\n".join(f"- {ln}" for ln in pdca_buckets["A"]))
        elif "A" in std.expected_pdca:
            sections.append(f"三、檢討與持續改善（PDCA 閉環）：\n【待補證據：條款 {clause_code} 需補充檢討改善行動(A)】")

        # 檢查是否仍有未解之懸空引用卡住本條
        blocking_phs = [
            ph
            for ph in proj.placeholders
            if ph.status in {"missing", "requested"} and clause_code in ph.referenced_requirement_codes
        ]
        if blocking_phs:
            missing_list = "、".join(f"{ph.ref_key}（{ph.inferred_owner_unit}）" for ph in blocking_phs)
            sections.append(f"【待補證據：尚待向權責單位索取 {missing_list}】")

        draft_text = "\n\n".join(sections)

        # 零幻覺守門：確保沒有未經證據支撐的新增數值
        ungrounded = self._check_numeric_faithfulness(draft_text, allowed_texts)
        if ungrounded:
            raise ValueError(f"零幻覺檢查攔截到無出處數值: {ungrounded}")

        exact_pages, gate_status, missing_markers = self._evaluate_layout_gate(
            clause_code=clause_code,
            clause_title=std.title,
            draft_text=draft_text,
            page_limit=proj.page_limit_per_clause,
        )

        diff_summary = (
            list(
                difflib.unified_diff(
                    baseline_text.splitlines(),
                    draft_text.splitlines(),
                    fromfile="既有自評",
                    tofile="AIKM建議修訂",
                    n=1,
                    lineterm="",
                )
            )[:30]
            if baseline_text
            else []
        )

        # 記錄 AI 留痕
        tel = self.ai_gateway.record_audit_telemetry(
            task="draft_self_assessment",
            input_summary={"project_id": project_id, "clause_code": clause_code, "mode": actual_mode},
            output_model=DraftSelfAssessmentOutput(
                requirement_code=clause_code,
                mode=actual_mode,
                draft_text=draft_text,
                missing_evidence_markers=missing_markers,
                citations=[
                    SourceCitation(
                        chunk_id=c["chunk_id"],
                        page_or_slide=c["page_or_slide"],
                        quote=c["quote_excerpt"] or "出處",
                    )
                    for c in citations_list
                    if c.get("chunk_id")
                ],
            ),
        )
        self.repo.save_ai_run(
            project_id,
            AiRunRecord(
                ai_run_id=tel.ai_run_id,
                task="draft_self_assessment",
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

        draft_rec = SelfAssessmentDraftRecord(
            draft_id=str(uuid.uuid4()),
            requirement_code=clause_code,
            mode=actual_mode,
            baseline_text=baseline_text,
            draft_text=draft_text,
            missing_evidence_markers=missing_markers,
            citations=citations_list,
            rendered_page_count=exact_pages,
            layout_gate_status=gate_status,
            needs_resync_from_mve=False,
            human_status="in_review",
            ai_run_id=tel.ai_run_id,
            diff_summary=diff_summary,
        )
        self.repo.upsert_draft(project_id, draft_rec)
        return draft_rec

    def update_draft_manual(
        self,
        *,
        project_id: str,
        clause_code: str,
        draft_text: str,
        human_status: Literal["draft", "in_review", "approved"] = "in_review",
    ) -> SelfAssessmentDraftRecord:
        """人員於並排編輯器手動修訂段落並即時重算 ≤ 2 頁物理版面閘門。"""
        proj = self.repo.get_project(project_id)
        if not proj:
            raise KeyError(f"找不到認證專案: {project_id}")
        std = self._pack_for(proj).get_standard(clause_code)
        if not std:
            raise ValueError(f"找不到認證條款: {clause_code}")

        existing = next((d for d in proj.drafts if d.requirement_code == clause_code), None)
        exact_pages, gate_status, missing_markers = self._evaluate_layout_gate(
            clause_code=clause_code,
            clause_title=std.title,
            draft_text=draft_text,
            page_limit=proj.page_limit_per_clause,
        )

        rec = SelfAssessmentDraftRecord(
            draft_id=existing.draft_id if existing else str(uuid.uuid4()),
            requirement_code=clause_code,
            mode=existing.mode if existing else "from_blank",
            baseline_text=existing.baseline_text if existing else "",
            draft_text=draft_text,
            missing_evidence_markers=missing_markers,
            citations=existing.citations if existing else [],
            rendered_page_count=exact_pages,
            layout_gate_status=gate_status,
            needs_resync_from_mve=False,
            human_status=human_status,
            export_version=existing.export_version if existing else 0,
            ai_run_id=existing.ai_run_id if existing else None,
        )
        self.repo.upsert_draft(project_id, rec)
        return rec

    def compile_all_active_clauses(self, project_id: str) -> list[SelfAssessmentDraftRecord]:
        proj = self.repo.get_project(project_id)
        if not proj:
            raise KeyError(f"找不到認證專案: {project_id}")
        codes: set[str] = {p.requirement_code for p in proj.placements if p.review_status != "rejected"}
        active_sa = next(
            (a for a in proj.artifacts if a.deliverable_role == "self_assessment" and a.is_active_master),
            None,
        )
        if active_sa:
            codes.update(active_sa.detected_clauses)
        pack = self._pack_for(proj)
        if not codes:
            codes = {s.code for s in pack.standards[:6]}
        return [self.compile_clause_draft(project_id=project_id, clause_code=c) for c in sorted(codes)]

    def export_clean_docx(self, project_id: str) -> bytes:
        proj = self.repo.get_project(project_id)
        if not proj:
            raise KeyError(f"找不到認證專案: {project_id}")

        active_sa = next(
            (a for a in proj.artifacts if a.deliverable_role == "self_assessment" and a.is_active_master),
            None,
        )
        template_bytes = None
        if active_sa and active_sa.filename.lower().endswith(".docx"):
            try:
                template_bytes = self.storage.read_bytes(active_sa.blob.relative_path)
            except Exception:
                template_bytes = None

        pack = self._pack_for(proj)
        standards_list = [{"code": s.code, "title": s.title} for s in pack.standards]
        std_titles = {s.code: s.title for s in pack.standards}
        drafts_by_code = {
            d.requirement_code: {
                "title": std_titles.get(d.requirement_code, ""),
                "draft_text": d.draft_text,
                "citations": d.citations,
                "human_status": d.human_status,
                "rendered_page_count": d.rendered_page_count,
                "layout_gate_status": d.layout_gate_status,
            }
            for d in proj.drafts
        }

        return export_self_assessment_docx(
            project_name=proj.name,
            data_cutoff_label=proj.data_cutoff_label,
            standards=standards_list,
            drafts_by_code=drafts_by_code,
            template_bytes=template_bytes,
        )

    def _collect_confirmed_evidences_for_clause(
        self, proj: CertProjectRecord, clause_code: str
    ) -> list[tuple[str, bytes, str]]:
        """嚴格遵守 ADR-0015：僅納入人審已確認（accepted）之佐證文件！"""
        art_map = {a.artifact_id: a for a in proj.artifacts}
        evidences: list[tuple[str, bytes, str]] = []
        seen_art_ids: set[str] = set()

        for pl in proj.placements:
            if pl.requirement_code != clause_code or pl.review_status != "accepted":
                continue
            if pl.artifact_id in seen_art_ids:
                continue
            seen_art_ids.add(pl.artifact_id)
            art = art_map.get(pl.artifact_id)
            if not art:
                continue

            raw_pdf = b""
            try:
                raw_bytes = self.storage.read_bytes(art.blob.relative_path)
                if art.filename.lower().endswith(".pdf"):
                    raw_pdf = raw_bytes
                elif art.filename.lower().endswith(".docx"):
                    lo_pdf = convert_docx_via_libreoffice(raw_bytes)
                    if lo_pdf:
                        raw_pdf = lo_pdf
            except Exception:
                raw_pdf = b""

            fallback_text = "\n\n".join(c.masked_text for c in art.chunks) or art.filename
            evidences.append((art.filename, raw_pdf, fallback_text))
        return evidences

    def export_clause_binder_pdf(self, project_id: str, clause_code: str) -> bytes:
        proj = self.repo.get_project(project_id)
        if not proj:
            raise KeyError(f"找不到認證專案: {project_id}")
        std = self._pack_for(proj).get_standard(clause_code)
        if not std:
            raise ValueError(f"找不到認證條款: {clause_code}")

        draft = next((d for d in proj.drafts if d.requirement_code == clause_code), None)
        draft_text = draft.draft_text if draft else f"條款 {clause_code} 尚未產生自評草稿。"
        evidences = self._collect_confirmed_evidences_for_clause(proj, clause_code)

        return compile_clause_binder_pdf(
            clause_code=clause_code,
            clause_title=std.title,
            draft_text=draft_text,
            evidences=evidences,
        )

    def export_project_zip(self, project_id: str) -> bytes:
        proj = self.repo.get_project(project_id)
        if not proj:
            raise KeyError(f"找不到認證專案: {project_id}")

        clean_docx = self.export_clean_docx(project_id)
        art_map = {a.artifact_id: a for a in proj.artifacts}
        profile_map = {dp.artifact_id: dp for dp in proj.doc_profiles}

        clause_binders: list[tuple[str, str, bytes]] = []
        manifest_rows: list[list[str]] = []

        draft_codes = {d.requirement_code for d in proj.drafts}
        accepted_codes = {p.requirement_code for p in proj.placements if p.review_status == "accepted"}
        target_codes = sorted(draft_codes | accepted_codes)

        for code in target_codes:
            std = self.domain_pack.get_standard(code)
            if not std:
                continue
            pdf_bytes = self.export_clause_binder_pdf(project_id, code)
            clause_binders.append((code, std.title, pdf_bytes))

            for pl in proj.placements:
                if pl.requirement_code != code or pl.review_status != "accepted":
                    continue
                art = art_map.get(pl.artifact_id)
                dp = profile_map.get(pl.artifact_id)
                if art:
                    manifest_rows.append(
                        [
                            code,
                            std.title,
                            art.filename,
                            dp.pdca_role if dp else "D",
                            pl.review_status,
                            f"{_short_doc_ref(art)} p.1",
                        ]
                    )

        master_pdf = compile_master_binder_pdf(clause_binders)
        return build_export_zip_bundle(
            clean_docx_bytes=clean_docx,
            clause_binders=clause_binders,
            master_pdf_bytes=master_pdf,
            manifest_rows=manifest_rows,
        )
