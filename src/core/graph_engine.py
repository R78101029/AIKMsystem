"""雙向知識圖譜引擎：Bottom-Up 定位建鏈 ＋ Top-Down 懸空引用自動消解（GRP-01～06）。"""

from __future__ import annotations

import csv
import io
import re
import uuid
from typing import Any, Literal

from src.ai.gateway import AiRunTelemetry, AiTaskGateway
from src.ai.tasks import MaskedChunkPayload
from src.core.domain_pack import DomainPack, DomainPackRegistry
from src.core.ingestion import ProjectRepository
from src.core.models import (
    AiRunRecord,
    ArtifactLinkRecord,
    ArtifactPlacementRecord,
    CertProjectRecord,
    DocProfileRecord,
    IngestedArtifactRecord,
    MetricFactRecord,
    PlaceholderReferenceRecord,
)
from src.core.owner_inference import infer_owner_unit


def _to_ai_run(t: AiRunTelemetry) -> AiRunRecord:
    return AiRunRecord(
        ai_run_id=t.ai_run_id,
        task=t.task,
        model_provider=t.model_provider,
        model_name=t.model_name,
        prompt_version=t.prompt_version,
        input_sha256=t.input_sha256,
        output=t.output,
        status=t.status,  # type: ignore[arg-type]
        latency_ms=t.latency_ms,
        tokens_in=t.tokens_in,
        tokens_out=t.tokens_out,
    )


def _artifact_matches_reference(art: IngestedArtifactRecord, ref_kind: str, ref_key: str) -> bool:
    """檢查專案內已上傳佐證文件是否滿足該懸空引用之編號或日期。"""
    if art.deliverable_role == "self_assessment":
        return False
    haystack = art.filename + "\n" + "\n".join(c.masked_text for c in art.chunks[:3])
    if ref_kind == "sop_code":
        return ref_key.upper() in haystack.upper()
    if ref_kind in {"meeting_date", "drill_date"}:
        # 支援 115/08/28、115.08.28、1150828 與 115年8月28日 等變體比對
        compact_key = re.sub(r"\D", "", ref_key)
        compact_hay = re.sub(r"\D", "", haystack)
        return ref_key in haystack or (len(compact_key) >= 6 and compact_key in compact_hay)
    return ref_key.lower() in haystack.lower()


class GraphEngine:
    """編排雙向知識圖譜建立、人審編修、覆蓋矩陣與焦點圖查詢。"""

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
        self.valid_clause_codes = {s.code for s in domain_pack.standards}
        self._standards_payload = [
            {
                "code": s.code,
                "title": s.title,
                "criteria_guide": s.criteria_guide,
                "typical_evidence": s.typical_evidence,
            }
            for s in domain_pack.standards
        ]

    def _pack_for(self, proj: CertProjectRecord) -> tuple[DomainPack, set[str], list[dict[str, Any]]]:
        pack = self.pack_registry.resolve(proj.disease_code) if self.pack_registry else self.domain_pack
        codes = {s.code for s in pack.standards}
        payload = [
            {
                "code": s.code,
                "title": s.title,
                "criteria_guide": s.criteria_guide,
                "typical_evidence": s.typical_evidence,
            }
            for s in pack.standards
        ]
        return pack, codes, payload

    def _masked_payloads(self, art: IngestedArtifactRecord) -> list[MaskedChunkPayload]:
        return [
            MaskedChunkPayload(
                chunk_id=ch.chunk_id or f"{art.artifact_id}-c{ch.seq}",
                masked_text=ch.masked_text or art.filename,
                locator=ch.locator,
            )
            for ch in art.chunks
            if (ch.masked_text or "").strip()
        ]

    def build_project_graph(self, project_id: str) -> dict[str, Any]:
        """針對專案內所有文件執行雙向建圖：定性、條款定位、引用抽取、帳本入帳與 PDCA 串鏈。"""
        proj = self.repo.get_project(project_id)
        if not proj:
            raise KeyError(f"找不到認證專案: {project_id}")

        _, proj_valid_codes, proj_standards_payload = self._pack_for(proj)
        existing_profiles = {dp.artifact_version_id: dp for dp in proj.doc_profiles}
        existing_placements = {(p.artifact_id, p.requirement_code): p for p in proj.placements}
        existing_links = {(lk.from_artifact_id, lk.to_artifact_id, lk.relation): lk for lk in proj.links}

        docs_for_linking: list[dict[str, Any]] = []
        profiles_count = 0
        placements_count = 0
        placeholders_count = 0
        metrics_count = 0

        for art in proj.artifacts:
            if art.ssot_evaluation.status == "exact_binary_duplicate":
                continue
            payloads = self._masked_payloads(art)
            if not payloads:
                continue

            # 1. GRP-01：文件定性（P/D/C/A、場域、實質修訂日）；保留既有人審確認狀態
            prof_out, prof_tel = self.ai_gateway.run_profile_doc(filename=art.filename, chunks=payloads)
            self.repo.save_ai_run(project_id, _to_ai_run(prof_tel))
            prev_prof = existing_profiles.get(art.artifact_version_id)
            preserve_prof = prev_prof and prev_prof.review_status in {"accepted", "rejected"}
            prof_rec = DocProfileRecord(
                profile_id=prev_prof.profile_id if preserve_prof and prev_prof else str(uuid.uuid4()),
                artifact_version_id=art.artifact_version_id,
                artifact_id=art.artifact_id,
                pdca_role=prof_out.pdca_role,
                care_stage=prof_out.care_stage,
                care_settings=prof_out.care_settings,
                period_label=prof_out.period_label,
                last_substantive_revision_date=prof_out.last_substantive_revision_date,
                summary=prof_out.summary,
                pii_masked_count=art.total_pii_masked,
                review_status=prev_prof.review_status if preserve_prof and prev_prof else "pending",
                ai_run_id=prof_tel.ai_run_id,
            )
            self.repo.upsert_doc_profile(project_id, prof_rec)
            profiles_count += 1

            # 2. GRP-02：條款反推定位（佐證與一般文件優先參與條款覆蓋定位）
            clause_codes_for_art: list[str] = []
            if art.deliverable_role in {"evidence", "plan", "presentation", "sop_registry"}:
                place_out, place_tel = self.ai_gateway.run_place_in_framework(
                    chunks=payloads,
                    standards=proj_standards_payload,
                    top_k=3,
                )
                self.repo.save_ai_run(project_id, _to_ai_run(place_tel))
                for pl in place_out.placements:
                    clause_codes_for_art.append(pl.requirement_code)
                    prev_pl = existing_placements.get((art.artifact_id, pl.requirement_code))
                    preserve_pl = prev_pl and (
                        prev_pl.origin == "manual" or prev_pl.review_status in {"accepted", "rejected"}
                    )
                    pl_rec = ArtifactPlacementRecord(
                        edge_id=prev_pl.edge_id if preserve_pl and prev_pl else str(uuid.uuid4()),
                        artifact_id=art.artifact_id,
                        requirement_code=pl.requirement_code,
                        coverage_level=pl.coverage_level,
                        rationale=pl.rationale,
                        origin=prev_pl.origin if preserve_pl and prev_pl else "ai",
                        review_status=prev_pl.review_status if preserve_pl and prev_pl else "pending",
                        citations=[c.model_dump() for c in pl.citations],
                    )
                    self.repo.upsert_placement(project_id, pl_rec)
                    placements_count += 1

                if clause_codes_for_art:
                    docs_for_linking.append(
                        {
                            "artifact_id": art.artifact_id,
                            "filename": art.filename,
                            "pdca_role": prof_out.pdca_role,
                            "clause_codes": clause_codes_for_art,
                            "sample_chunk_id": payloads[0].chunk_id,
                            "sample_page": prof_out.citations[0].page_or_slide,
                            "sample_quote": payloads[0].masked_text[:100],
                        }
                    )

            # 3. GRP-06 & GAUD-05：雙向引用抽取 ＋ 指標事實入帳
            ext_out, ext_tel = self.ai_gateway.run_extract_references_and_metrics(
                chunks=payloads,
                valid_clause_codes=proj_valid_codes,
            )
            self.repo.save_ai_run(project_id, _to_ai_run(ext_tel))

            # 指標事實入帳（含即時算術驗算）
            metric_records: list[MetricFactRecord] = []
            for mf in ext_out.metrics:
                arith_valid: bool | None = True
                if mf.numerator is not None and mf.denominator is not None:
                    if mf.denominator <= 0 or (mf.unit == "%" and mf.numerator > mf.denominator):
                        arith_valid = False
                    elif mf.value_numeric is not None and mf.unit == "%":
                        expected_pct = (mf.numerator / mf.denominator) * 100.0
                        if abs(expected_pct - mf.value_numeric) > 0.3:
                            arith_valid = False

                metric_records.append(
                    MetricFactRecord(
                        fact_id=str(uuid.uuid4()),
                        artifact_version_id=art.artifact_version_id,
                        requirement_code=mf.requirement_code,
                        chunk_id=mf.citation.chunk_id,
                        fact_category=mf.fact_category,
                        metric_key=mf.metric_key,
                        care_setting=mf.care_setting,
                        numerator=mf.numerator,
                        denominator=mf.denominator,
                        value_numeric=mf.value_numeric,
                        value_text=mf.value_text,
                        unit=mf.unit,
                        threshold_text=mf.threshold_text,
                        period_label=mf.period_label,
                        arithmetic_valid=arith_valid,
                        review_status="pending",
                        source_quote=mf.citation.quote,
                        page_or_slide=mf.citation.page_or_slide,
                    )
                )
            self.repo.replace_artifact_metrics(project_id, art.artifact_version_id, metric_records)
            metrics_count += len(metric_records)

            # 懸空引用比對專案佐證池
            for ref in ext_out.references:
                matched_art = next(
                    (
                        cand
                        for cand in proj.artifacts
                        if _artifact_matches_reference(cand, ref.ref_kind, ref.ref_key)
                    ),
                    None,
                )
                req_codes = [ref.requirement_code] if ref.requirement_code else []
                ph = PlaceholderReferenceRecord(
                    placeholder_id=str(uuid.uuid4()),
                    ref_kind=ref.ref_kind,
                    ref_key=ref.ref_key,
                    inferred_owner_unit=infer_owner_unit(ref.ref_key),
                    referenced_requirement_codes=req_codes,
                    source_artifact_version_id=art.artifact_version_id,
                    source_chunk_id=ref.citation.chunk_id,
                    resolved_artifact_id=matched_art.artifact_id if matched_art else None,
                    status="resolved" if matched_art else "missing",
                )
                self.repo.upsert_placeholder(project_id, ph)
                placeholders_count += 1

        # 4. GRP-03：跨文件 P ↔ D ↔ C ↔ A 連線
        links_count = 0
        if len(docs_for_linking) >= 2:
            link_out, link_tel = self.ai_gateway.run_link_documents(docs_info=docs_for_linking)
            self.repo.save_ai_run(project_id, _to_ai_run(link_tel))
            for lk in link_out.links:
                prev_lk = existing_links.get((lk.from_artifact_id, lk.to_artifact_id, lk.relation))
                preserve_lk = prev_lk and (
                    prev_lk.origin == "manual" or prev_lk.review_status in {"accepted", "rejected"}
                )
                self.repo.upsert_link(
                    project_id,
                    ArtifactLinkRecord(
                        edge_id=prev_lk.edge_id if preserve_lk and prev_lk else str(uuid.uuid4()),
                        from_artifact_id=lk.from_artifact_id,
                        to_artifact_id=lk.to_artifact_id,
                        relation=lk.relation,
                        origin=prev_lk.origin if preserve_lk and prev_lk else "ai",
                        review_status=prev_lk.review_status if preserve_lk and prev_lk else "pending",
                        citations=[c.model_dump() for c in lk.citations],
                    ),
                )
                links_count += 1

        # 5. 自動消解因新補件而補齊的既有佔位節點
        resolved_count = self.auto_resolve_placeholders(project_id)

        return {
            "project_id": project_id,
            "profiles_count": profiles_count,
            "placements_count": placements_count,
            "links_count": links_count,
            "metrics_count": metrics_count,
            "placeholders_processed": placeholders_count,
            "placeholders_auto_resolved": resolved_count,
        }

    def auto_resolve_placeholders(self, project_id: str) -> int:
        """上傳補件後自動檢查既有 missing 佔位節點，命中即轉為 resolved。"""
        proj = self.repo.get_project(project_id)
        if not proj:
            return 0
        resolved = 0
        for ph in proj.placeholders:
            if ph.status not in {"missing", "requested"}:
                continue
            matched = next(
                (
                    art
                    for art in proj.artifacts
                    if _artifact_matches_reference(art, ph.ref_kind, ph.ref_key)
                ),
                None,
            )
            if matched:
                ph.status = "resolved"
                ph.resolved_artifact_id = matched.artifact_id
                self.repo.upsert_placeholder(project_id, ph)
                resolved += 1
        return resolved

    def review_edge(
        self,
        *,
        project_id: str,
        subject_type: Literal["artifact_requirement", "artifact_link", "doc_profile"],
        subject_id: str,
        verdict: Literal["accept", "reject"],
        comment: str = "",
    ) -> str:
        new_status = "accepted" if verdict == "accept" else "rejected"
        self.repo.record_human_review(
            project_id=project_id,
            subject_type=subject_type,
            subject_id=subject_id,
            verdict=verdict,
            comment=comment,
            new_review_status=new_status,
        )
        return new_status

    def add_manual_placement(
        self,
        *,
        project_id: str,
        artifact_id: str,
        requirement_code: str,
        coverage_level: Literal["full", "partial"] = "full",
        rationale: str = "人員手動關聯佐證",
    ) -> ArtifactPlacementRecord:
        proj = self.repo.get_project(project_id)
        if not proj:
            raise KeyError(f"找不到認證專案: {project_id}")
        _, proj_valid_codes, _ = self._pack_for(proj)
        if requirement_code not in proj_valid_codes:
            raise ValueError(f"無效的認證條款代碼: {requirement_code}")
        art = next((a for a in proj.artifacts if a.artifact_id == artifact_id), None)
        if not art:
            raise KeyError(f"找不到文件: {artifact_id}")

        cites = []
        if art.chunks:
            cites.append(
                {
                    "chunk_id": art.chunks[0].chunk_id,
                    "page_or_slide": "p.1",
                    "quote": art.chunks[0].masked_text[:120],
                }
            )
        rec = ArtifactPlacementRecord(
            edge_id=str(uuid.uuid4()),
            artifact_id=artifact_id,
            requirement_code=requirement_code,
            coverage_level=coverage_level,
            rationale=rationale,
            origin="manual",
            review_status="accepted",
            citations=cites,
        )
        self.repo.upsert_placement(project_id, rec)
        return rec

    def get_coverage_matrix(self, project_id: str) -> dict[str, Any]:
        """產出 39 條 × P/D/C/A 全景覆蓋矩陣與孤島文件清單（GRP-05）。"""
        proj = self.repo.get_project(project_id)
        if not proj:
            raise KeyError(f"找不到認證專案: {project_id}")

        profile_by_art = {dp.artifact_id: dp for dp in proj.doc_profiles}
        placements_by_code: dict[str, list[ArtifactPlacementRecord]] = {}
        linked_artifact_ids: set[str] = set()
        for pl in proj.placements:
            if pl.review_status == "rejected":
                continue
            placements_by_code.setdefault(pl.requirement_code, []).append(pl)
            linked_artifact_ids.add(pl.artifact_id)

        proj_pack, _, _ = self._pack_for(proj)
        rows: list[dict[str, Any]] = []
        for std in proj_pack.standards:
            pls = placements_by_code.get(std.code, [])
            pdca_cells: dict[str, dict[str, Any]] = {}
            for phase in ("P", "D", "C", "A"):
                expected = phase in std.expected_pdca
                matched = [
                    p
                    for p in pls
                    if profile_by_art.get(p.artifact_id) and profile_by_art[p.artifact_id].pdca_role == phase
                ]
                accepted_cnt = sum(1 for m in matched if m.review_status == "accepted")
                pending_cnt = sum(1 for m in matched if m.review_status == "pending")
                if not expected and not matched:
                    light = "na"
                elif accepted_cnt > 0:
                    light = "green"
                elif pending_cnt > 0:
                    light = "yellow"
                else:
                    light = "red"
                pdca_cells[phase] = {
                    "expected": expected,
                    "light": light,
                    "accepted": accepted_cnt,
                    "pending": pending_cnt,
                }

            missing_refs = [
                ph
                for ph in proj.placeholders
                if ph.status in {"missing", "requested"} and std.code in ph.referenced_requirement_codes
            ]
            open_findings = [
                f
                for f in proj.findings
                if f.status in {"open", "confirmed"}
                and (f.requirement_code == std.code or std.code in f.affected_requirement_codes)
            ]
            draft = next((d for d in proj.drafts if d.requirement_code == std.code), None)

            rows.append(
                {
                    "code": std.code,
                    "title": std.title,
                    "chapter_code": std.chapter_code,
                    "section_title": std.section_title,
                    "is_mandatory": std.is_mandatory,
                    "pdca": pdca_cells,
                    "total_edges": len(pls),
                    "missing_placeholders_count": len(missing_refs),
                    "open_findings_count": len(open_findings),
                    "draft_status": draft.human_status if draft else "none",
                    "needs_resync_from_mve": draft.needs_resync_from_mve if draft else False,
                }
            )

        orphan_artifacts = [
            {"artifact_id": a.artifact_id, "filename": a.filename, "role": a.deliverable_role}
            for a in proj.artifacts
            if a.deliverable_role != "self_assessment" and a.artifact_id not in linked_artifact_ids
        ]

        return {
            "project_id": project_id,
            "standards_count": len(rows),
            "rows": rows,
            "orphan_artifacts": orphan_artifacts,
        }

    def get_clause_ego_graph(self, project_id: str, clause_code: str) -> dict[str, Any]:
        """取得單一條款為中心之 1–2 跳焦點圖（Ego Graph）節點與邊（GRP-05）。"""
        proj = self.repo.get_project(project_id)
        if not proj:
            raise KeyError(f"找不到認證專案: {project_id}")
        proj_pack, _, _ = self._pack_for(proj)
        std = proj_pack.get_standard(clause_code)
        if not std:
            raise ValueError(f"找不到條款代碼: {clause_code}")

        art_map = {a.artifact_id: a for a in proj.artifacts}
        profile_map = {dp.artifact_id: dp for dp in proj.doc_profiles}

        nodes: list[dict[str, Any]] = [
            {
                "id": f"req:{clause_code}",
                "kind": "requirement",
                "label": f"{std.code} {std.title}",
                "expected_pdca": std.expected_pdca,
            }
        ]
        edges: list[dict[str, Any]] = []
        connected_art_ids: set[str] = set()

        for pl in proj.placements:
            if pl.requirement_code != clause_code:
                continue
            art = art_map.get(pl.artifact_id)
            if not art:
                continue
            dp = profile_map.get(pl.artifact_id)
            connected_art_ids.add(pl.artifact_id)
            nodes.append(
                {
                    "id": f"art:{art.artifact_id}",
                    "kind": "artifact",
                    "label": art.filename,
                    "pdca_role": dp.pdca_role if dp else "D",
                    "care_settings": dp.care_settings if dp else [],
                    "review_status": dp.review_status if dp else "pending",
                }
            )
            edges.append(
                {
                    "edge_id": pl.edge_id,
                    "subject_type": "artifact_requirement",
                    "source": f"art:{art.artifact_id}",
                    "target": f"req:{clause_code}",
                    "relation": f"addresses ({pl.coverage_level})",
                    "origin": pl.origin,
                    "review_status": pl.review_status,
                    "citations": pl.citations,
                }
            )

        for lk in proj.links:
            if lk.from_artifact_id in connected_art_ids and lk.to_artifact_id in connected_art_ids:
                edges.append(
                    {
                        "edge_id": lk.edge_id,
                        "subject_type": "artifact_link",
                        "source": f"art:{lk.from_artifact_id}",
                        "target": f"art:{lk.to_artifact_id}",
                        "relation": lk.relation,
                        "origin": lk.origin,
                        "review_status": lk.review_status,
                        "citations": lk.citations,
                    }
                )

        for ph in proj.placeholders:
            if clause_code in ph.referenced_requirement_codes:
                nodes.append(
                    {
                        "id": f"ph:{ph.placeholder_id}",
                        "kind": "placeholder",
                        "label": f"{ph.ref_key}（{ph.inferred_owner_unit}）",
                        "status": ph.status,
                    }
                )
                edges.append(
                    {
                        "edge_id": ph.placeholder_id,
                        "subject_type": "placeholder_reference",
                        "source": f"req:{clause_code}",
                        "target": f"ph:{ph.placeholder_id}",
                        "relation": "blocked_by_missing" if ph.status != "resolved" else "resolved_evidence",
                        "origin": "ai",
                        "review_status": "accepted" if ph.status == "resolved" else "pending",
                        "citations": [],
                    }
                )

        return {"clause_code": clause_code, "nodes": nodes, "edges": edges}

    def export_missing_requests_csv(self, project_id: str) -> bytes:
        """匯出跨單位佐證索取清單 CSV（含 UTF-8 BOM）。"""
        proj = self.repo.get_project(project_id)
        if not proj:
            raise KeyError(f"找不到認證專案: {project_id}")

        buf = io.StringIO()
        writer = csv.writer(buf)
        writer.writerow(["推論權責單位", "缺件類型", "引用編號或日期", "受影響條款", "目前狀態"])
        ordered = sorted(
            proj.placeholders,
            key=lambda p: (p.status == "resolved", p.inferred_owner_unit, p.ref_key),
        )
        for ph in ordered:
            writer.writerow(
                [
                    ph.inferred_owner_unit,
                    ph.ref_kind,
                    ph.ref_key,
                    ", ".join(ph.referenced_requirement_codes),
                    ph.status,
                ]
            )
        return ("\ufeff" + buf.getvalue()).encode("utf-8")
