"""跨三大交付主檔（自評表 .docx × 品質計畫書 × 成果簡報 .pptx）三方交叉校對引擎（GAUD-06）。"""

from __future__ import annotations

import re
import uuid
from typing import Any

from src.ai.gateway import AiTaskGateway
from src.ai.tasks import TriangulateMastersOutput
from src.core.domain_pack import DomainPack, DomainPackRegistry
from src.core.ingestion import ProjectRepository
from src.core.models import AiRunRecord, CertProjectRecord, IngestedArtifactRecord, MetricFactRecord

_CRITERIA_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    ("eGFR 收案／轉銜閾值", re.compile(r"eGFR\s*([<>≤≥≦≧]=?)\s*(\d+(?:\.\d+)?)", re.IGNORECASE)),
    ("LVEF 分型閾值", re.compile(r"LVEF\s*([<>≤≥≦≧]=?)\s*(\d+(?:\.\d+)?%?)", re.IGNORECASE)),
    ("CKD 納入分期定義", re.compile(r"Stage\s*([1-5][ab]?(?:\s*[-–~至]\s*[1-5][ab]?)?)", re.IGNORECASE)),
]


class MasterTriangulationEngine:
    """自動比對現行自評表、品質計畫書與成果簡報間之指標數據、閾值、收案標準與條款雙向缺漏。"""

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

    @staticmethod
    def _pick_master(proj: CertProjectRecord, role: str) -> IngestedArtifactRecord | None:
        active = next(
            (a for a in proj.artifacts if a.deliverable_role == role and a.is_active_master),
            None,
        )
        if active:
            return active
        return next((a for a in proj.artifacts if a.deliverable_role == role), None)

    def run_triangulation(self, project_id: str, *, record_telemetry: bool = True) -> dict[str, Any]:
        proj = self.repo.get_project(project_id)
        if not proj:
            raise KeyError(f"找不到認證專案: {project_id}")

        pack = self._pack_for(proj)
        sa_art = self._pick_master(proj, "self_assessment")
        plan_art = self._pick_master(proj, "plan")
        ppt_art = self._pick_master(proj, "presentation")

        masters_map = {
            "self_assessment": sa_art,
            "plan": plan_art,
            "presentation": ppt_art,
        }
        ver_to_role: dict[str, str] = {
            art.artifact_version_id: role
            for role, art in masters_map.items()
            if art is not None and art.artifact_version_id
        }

        # 1. 三方指標矩陣比對（含 OOXML 圖表抽取之指標）
        by_key: dict[str, dict[str, list[MetricFactRecord]]] = {}
        for m in proj.metrics:
            if m.metric_key in {"data_cutoff_period", "unnamed_metric"}:
                continue
            role = ver_to_role.get(m.artifact_version_id)
            if not role:
                continue
            by_key.setdefault(m.metric_key, {}).setdefault(role, []).append(m)

        metrics_matrix: list[dict[str, Any]] = []
        discrepancies: list[dict[str, Any]] = []

        for metric_key in sorted(by_key.keys()):
            per_role = by_key[metric_key]
            row_cells: dict[str, Any] = {}
            numeric_vals: dict[str, float] = {}
            thresh_vals: dict[str, str] = {}
            periods: dict[str, str] = {}
            cites: list[dict[str, Any]] = []

            for role in ("self_assessment", "plan", "presentation"):
                items = per_role.get(role, [])
                if not items:
                    row_cells[role] = None
                    continue
                chosen = items[-1]
                row_cells[role] = {
                    "value": chosen.value_text or (str(chosen.value_numeric) if chosen.value_numeric is not None else ""),
                    "threshold": chosen.threshold_text,
                    "period": chosen.period_label,
                    "clause": chosen.requirement_code,
                    "quote": chosen.source_quote[:110],
                }
                if chosen.value_numeric is not None and chosen.fact_category != "threshold":
                    numeric_vals[role] = round(chosen.value_numeric, 2)
                if chosen.threshold_text:
                    thresh_vals[role] = re.sub(r"\s+", "", chosen.threshold_text).replace("≧", ">=").replace("≦", "<=")
                if chosen.period_label:
                    periods[role] = chosen.period_label
                art_obj = masters_map[role]
                cites.append(
                    {
                        "chunk_id": chosen.chunk_id or "",
                        "page_or_slide": f"{art_obj.filename if art_obj else role} {chosen.page_or_slide}",
                        "quote": chosen.source_quote[:110],
                    }
                )

            val_conflict = len(set(numeric_vals.values())) > 1
            thresh_conflict = len(set(thresh_vals.values())) > 1
            has_conflict = val_conflict or thresh_conflict
            conflict_reasons: list[str] = []
            if val_conflict:
                detail = " vs ".join(f"{r}={v}" for r, v in numeric_vals.items())
                conflict_reasons.append(f"實績數值不一致（{detail}）")
            if thresh_conflict:
                detail = " vs ".join(f"{r}={t}" for r, t in thresh_vals.items())
                conflict_reasons.append(f"目標閾值不一致（{detail}）")

            metrics_matrix.append(
                {
                    "metric_key": metric_key,
                    "self_assessment": row_cells.get("self_assessment"),
                    "plan": row_cells.get("plan"),
                    "presentation": row_cells.get("presentation"),
                    "status": "conflict" if has_conflict else ("aligned" if len(per_role) >= 2 else "single_source"),
                    "conflict_reason": "；".join(conflict_reasons),
                }
            )
            if has_conflict:
                discrepancies.append(
                    {
                        "kind": "metric_triangulation_conflict",
                        "metric_key": metric_key,
                        "summary": f"三大主檔指標「{metric_key}」跨檔不一致：{'；'.join(conflict_reasons)}",
                        "grade": "critical" if val_conflict else "major",
                        "affected_clauses": sorted(
                            {
                                item.requirement_code
                                for role_items in per_role.values()
                                for item in role_items
                                if item.requirement_code
                            }
                        ),
                        "citations": cites,
                    }
                )

        # 2. 收案／分期臨床定義基準漂移（如 eGFR<60 vs eGFR<45）
        criteria_drifts: list[dict[str, Any]] = []
        for label, pat in _CRITERIA_PATTERNS:
            found_by_role: dict[str, tuple[str, str]] = {}
            for role, art in masters_map.items():
                if not art:
                    continue
                for ch in art.chunks:
                    m = pat.search(ch.masked_text)
                    if m:
                        norm = re.sub(r"\s+", "", m.group(0)).upper()
                        found_by_role[role] = (norm, ch.masked_text[:110])
                        break
            if len({v[0] for v in found_by_role.values()}) > 1:
                summary_vals = " vs ".join(f"{r}: {v[0]}" for r, v in found_by_role.items())
                criteria_drifts.append(
                    {
                        "criterion": label,
                        "values_by_role": {r: v[0] for r, v in found_by_role.items()},
                        "summary": f"三大主檔「{label}」收案定義矛盾（{summary_vals}）",
                        "citations": [
                            {
                                "chunk_id": "",
                                "page_or_slide": masters_map[r].filename if masters_map[r] else r,
                                "quote": v[1],
                            }
                            for r, v in found_by_role.items()
                        ],
                    }
                )

        # 3. 雙向條款內容缺漏（簡報或計畫書有亮點條款，但自評表完全未提及）
        sa_clauses = set(sa_art.detected_clauses) if sa_art else set()
        sa_clauses.update(d.requirement_code for d in proj.drafts)
        coverage_gaps: list[dict[str, Any]] = []
        for role_label, other_art in (("presentation", ppt_art), ("plan", plan_art)):
            if not other_art:
                continue
            for code in sorted(set(other_art.detected_clauses) - sa_clauses):
                std = pack.get_standard(code)
                if not std:
                    continue
                coverage_gaps.append(
                    {
                        "source_role": role_label,
                        "source_filename": other_art.filename,
                        "clause_code": code,
                        "clause_title": std.title,
                        "summary": f"{other_art.filename} 已呈現條款 {code}（{std.title}），但現行自評表尚未納入敘述",
                    }
                )

        if record_telemetry:
            tel = self.ai_gateway.record_audit_telemetry(
                task="triangulate_masters",
                input_summary={
                    "project_id": project_id,
                    "masters": {r: (a.filename if a else None) for r, a in masters_map.items()},
                },
                output_model=TriangulateMastersOutput(
                    discrepancies_count=len(discrepancies),
                    criteria_drifts_count=len(criteria_drifts),
                    coverage_gaps_count=len(coverage_gaps),
                ),
            )
            self.repo.save_ai_run(
                project_id,
                AiRunRecord(
                    ai_run_id=tel.ai_run_id,
                    task="triangulate_masters",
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

        return {
            "project_id": project_id,
            "masters": {
                role: (
                    {
                        "artifact_id": art.artifact_id,
                        "filename": art.filename,
                        "is_active_master": art.is_active_master,
                        "detected_clauses": art.detected_clauses,
                    }
                    if art
                    else None
                )
                for role, art in masters_map.items()
            },
            "metrics_matrix": metrics_matrix,
            "discrepancies": discrepancies,
            "criteria_drifts": criteria_drifts,
            "coverage_gaps": coverage_gaps,
        }
