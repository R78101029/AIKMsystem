#!/usr/bin/env python3
"""CKD 疾病認證 v2.1 知識圖譜與零幻覺編譯黃金評測（AISV-03、NFRV-03）。

用法：
    python eval/ckd-v2-golden/evaluate.py [--assert-thresholds] [--json]
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
import tempfile
import uuid
from pathlib import Path
from typing import Any

ROOT_DIR = Path(__file__).resolve().parents[2]
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from src.adapters.storage import LocalContentAddressedStorage
from src.ai.gateway import AiTaskGateway
from src.ai.tasks import MaskedChunkPayload
from src.core.audit_engine import AuditEngine
from src.core.domain_pack import load_domain_pack, load_domain_pack_registry
from src.core.graph_engine import GraphEngine
from src.core.ingestion import InMemoryProjectRepository
from src.core.models import (
    ArtifactPlacementRecord,
    CertProjectRecord,
    IngestedArtifactRecord,
    StoredBlob,
    StoredChunkRecord,
)
from src.core.sa_compiler import SelfAssessmentCompiler
from src.core.ssot_diff import SsotEvaluation
from src.core.triangulation_engine import MasterTriangulationEngine


def _make_synthetic_artifact(
    *,
    filename: str,
    role: str,
    text: str,
    clause_codes: list[str] | None = None,
    is_master: bool = False,
) -> IngestedArtifactRecord:
    sha = hashlib.sha256(f"{filename}:{text}".encode("utf-8")).hexdigest()
    lines = [ln.strip() for ln in text.splitlines() if ln.strip()] or [text.strip()]
    chunks: list[StoredChunkRecord] = []
    for idx, line in enumerate(lines):
        line_codes = [c for c in (clause_codes or []) if c in line]
        if not line_codes and clause_codes:
            line_codes = clause_codes[:1]
        chunks.append(
            StoredChunkRecord(
                seq=idx,
                masked_text=line,
                locator={
                    "kind": "eval_synthetic",
                    "page": 1,
                    "clause_code": line_codes[0] if line_codes else None,
                    "clause_codes": line_codes,
                },
                pii_masked_count=0,
                chunk_id=str(uuid.uuid4()),
            )
        )
    return IngestedArtifactRecord(
        artifact_id=str(uuid.uuid4()),
        filename=filename,
        deliverable_role=role,  # type: ignore[arg-type]
        is_active_master=is_master,
        blob=StoredBlob(
            sha256=sha,
            size_bytes=len(text.encode("utf-8")),
            relative_path=f"eval/{sha}",
            deduplicated=False,
        ),
        content_fingerprint=sha[:16],
        ssot_evaluation=SsotEvaluation(
            status="new_master" if is_master else "new_version",
            warning=None,
            matched_artifact_id=None,
            matched_filename=None,
        ),
        total_pii_masked=0,
        pii_counts_by_type={},
        detected_clauses=clause_codes or [],
        docx_comments=[],
        embedded_media_count=0,
        chunks=chunks,
        artifact_version_id=str(uuid.uuid4()),
    )


def evaluate_suite(cases_path: Path) -> dict[str, Any]:
    data = json.loads(cases_path.read_text(encoding="utf-8"))
    registry = load_domain_pack_registry(
        ROOT_DIR / "domain_packs" / "healthcare" / "ckd-cert" / "framework.example.yaml"
    )
    pack = registry.default_pack
    hf_pack = registry.resolve("HF")
    gw = AiTaskGateway()

    standards_dicts = [
        {
            "code": s.code,
            "title": s.title,
            "criteria_guide": s.criteria_guide,
            "typical_evidence": s.typical_evidence,
        }
        for s in pack.standards
    ]
    valid_codes = {s.code for s in pack.standards}

    # 1. Placement Top-3 Recall
    plc_details = []
    plc_hits = 0
    for case in data["placement_cases"]:
        chunk = MaskedChunkPayload(
            chunk_id=str(uuid.uuid4()),
            masked_text=case["text"],
            locator={"page": 1, "clause_codes": [c for c in valid_codes if c in case["text"]]},
        )
        out, _ = gw.run_place_in_framework(chunks=[chunk], standards=standards_dicts, top_k=3)
        predicted = [p.requirement_code for p in out.placements]
        ok = bool(set(predicted) & set(case["expected_top3_any"]))
        if ok:
            plc_hits += 1
        plc_details.append({"id": case["id"], "predicted": predicted, "expected_any": case["expected_top3_any"], "pass": ok})

    # 2. Dangling Ref & Cosmetic SOP Revision Filter Recall
    ref_details = []
    ref_checks = 0
    ref_hits = 0
    for case in data["dangling_ref_cases"]:
        chunk = MaskedChunkPayload(
            chunk_id=str(uuid.uuid4()),
            masked_text=case["text"],
            locator={"page": 1, "clause_code": case["clause_code"]},
        )
        if "expected_refs" in case:
            out, _ = gw.run_extract_references_and_metrics(chunks=[chunk], valid_clause_codes=valid_codes)
            got = {(r.ref_kind, r.ref_key) for r in out.references}
            for exp in case["expected_refs"]:
                ref_checks += 1
                matched = (exp["ref_kind"], exp["ref_key"]) in got
                if matched:
                    ref_hits += 1
                ref_details.append({"id": case["id"], "expected": exp, "pass": matched})
        if "expected_substantive_revision_date" in case:
            ref_checks += 1
            prof, _ = gw.run_profile_doc(filename=case["filename"], chunks=[chunk])
            matched = prof.last_substantive_revision_date == case["expected_substantive_revision_date"]
            if matched:
                ref_hits += 1
            ref_details.append(
                {
                    "id": case["id"],
                    "expected_date": case["expected_substantive_revision_date"],
                    "got_date": prof.last_substantive_revision_date,
                    "pass": matched,
                }
            )

    # 3. Conflict / Audit Recall (透過真實 GraphEngine + AuditEngine 端對端評測)
    aud_details = []
    aud_hits = 0
    for case in data["conflict_cases"]:
        repo = InMemoryProjectRepository()
        proj = CertProjectRecord(
            project_id=str(uuid.uuid4()),
            code=f"EVAL-{case['id']}",
            name=case["name"],
            disease_code="ckd",
            data_cutoff_label="115年1-9月",
            institutional_profile=case["institutional_profile"],
        )
        repo.create_project(proj)
        for doc_spec in case["docs"]:
            art = _make_synthetic_artifact(
                filename=doc_spec["filename"],
                role=doc_spec["role"],
                text=doc_spec["text"],
                clause_codes=doc_spec["clause_codes"],
                is_master=doc_spec.get("is_master", False),
            )
            repo.save_ingested_artifact(
                proj.project_id,
                art,
                activate_master=bool(doc_spec.get("is_master", False)),
            )

        graph = GraphEngine(repo=repo, domain_pack=pack, ai_gateway=gw)
        graph.build_project_graph(proj.project_id)

        auditor = AuditEngine(repo=repo, domain_pack=pack, ai_gateway=gw)
        auditor.run_project_audit(proj.project_id)
        updated_proj = repo.get_project(proj.project_id)
        found_kinds = {f.kind for f in (updated_proj.findings if updated_proj else [])}
        ok = case["expected_audit_kind"] in found_kinds
        if ok:
            aud_hits += 1
        aud_details.append(
            {
                "id": case["id"],
                "expected": case["expected_audit_kind"],
                "found": sorted(found_kinds),
                "pass": ok,
            }
        )

    # 4. Citation Faithfulness & Zero-Hallucination
    faith_details = []
    faith_hits = 0
    with tempfile.TemporaryDirectory() as tmp_dir:
        storage = LocalContentAddressedStorage(Path(tmp_dir))
        for case in data["faithfulness_cases"]:
            repo = InMemoryProjectRepository()
            proj = CertProjectRecord(
                project_id=str(uuid.uuid4()),
                code=f"EVAL-{case['id']}",
                name=case["id"],
                disease_code="ckd",
                data_cutoff_label="115年1-9月",
                institutional_profile={"provides_kidney_transplant": False, "care_settings": ["hd"]},
            )
            repo.create_project(proj)

            for doc_spec in case["source_docs"]:
                art = _make_synthetic_artifact(
                    filename=doc_spec["filename"],
                    role=doc_spec["role"],
                    text=doc_spec["text"],
                    clause_codes=[case["clause_code"]],
                    is_master=doc_spec.get("is_master", False),
                )
                repo.save_ingested_artifact(
                    proj.project_id,
                    art,
                    activate_master=bool(doc_spec.get("is_master", False)),
                )
                repo.upsert_placement(
                    proj.project_id,
                    ArtifactPlacementRecord(
                        edge_id=str(uuid.uuid4()),
                        artifact_id=art.artifact_id,
                        requirement_code=case["clause_code"],
                        coverage_level="full",
                        rationale="golden-eval",
                        origin="manual",
                        review_status="accepted",
                    ),
                )

            compiler = SelfAssessmentCompiler(repo=repo, storage=storage, domain_pack=pack, ai_gateway=gw)
            draft = compiler.compile_clause_draft(
                project_id=proj.project_id,
                clause_code=case["clause_code"],
                mode=case["mode"],
            )
            ungrounded = compiler._check_numeric_faithfulness(
                draft.draft_text,
                [str(c.get("quote") or "") for c in draft.citations]
                + [ch.masked_text for a in (repo.get_project(proj.project_id) or proj).artifacts for ch in a.chunks],
            )
            ok = len(ungrounded) == 0
            if case.get("expect_missing_marker"):
                ok = ok and len(draft.missing_evidence_markers) > 0
            for forbidden in case.get("forbidden_ungrounded_pcts", []):
                if forbidden in draft.draft_text:
                    ok = False
            if ok:
                faith_hits += 1
            faith_details.append(
                {
                    "id": case["id"],
                    "ungrounded_claims": ungrounded,
                    "missing_markers": len(draft.missing_evidence_markers),
                    "pass": ok,
                }
            )

    # 5. M2 跨主檔三方校對（GAUD-06）
    tri_details = []
    tri_hits = 0
    for case in data.get("triangulation_cases", []):
        repo = InMemoryProjectRepository()
        proj = CertProjectRecord(
            project_id=str(uuid.uuid4()),
            code=f"EVAL-{case['id']}",
            name=case["name"],
            disease_code=case.get("disease_code", "CKD"),
            data_cutoff_label="115年1-9月",
            institutional_profile={"provides_kidney_transplant": False, "care_settings": ["outpatient", "hd"]},
        )
        repo.create_project(proj)
        for doc_spec in case["docs"]:
            art = _make_synthetic_artifact(
                filename=doc_spec["filename"],
                role=doc_spec["role"],
                text=doc_spec["text"],
                clause_codes=doc_spec["clause_codes"],
                is_master=doc_spec.get("is_master", False),
            )
            repo.save_ingested_artifact(
                proj.project_id, art, activate_master=bool(doc_spec.get("is_master", False))
            )

        graph = GraphEngine(repo=repo, domain_pack=pack, ai_gateway=gw, pack_registry=registry)
        graph.build_project_graph(proj.project_id)
        triangulator = MasterTriangulationEngine(
            repo=repo, domain_pack=pack, ai_gateway=gw, pack_registry=registry
        )
        tri_res = triangulator.run_triangulation(proj.project_id)
        target_items = tri_res.get(case["expect_field"], [])
        ok = len(target_items) >= 1
        if ok:
            tri_hits += 1
        tri_details.append({"id": case["id"], "expect_field": case["expect_field"], "found_count": len(target_items), "pass": ok})

    # 6. M2 多病種心衰竭（HF）條款定位 Top-3 召回率（CERT-03）
    hf_standards_dicts = [
        {
            "code": s.code,
            "title": s.title,
            "criteria_guide": s.criteria_guide,
            "typical_evidence": s.typical_evidence,
        }
        for s in hf_pack.standards
    ]
    hf_valid_codes = {s.code for s in hf_pack.standards}
    hf_details = []
    hf_hits = 0
    for case in data.get("hf_placement_cases", []):
        chunk = MaskedChunkPayload(
            chunk_id=str(uuid.uuid4()),
            masked_text=case["text"],
            locator={"page": 1, "clause_codes": [c for c in hf_valid_codes if c in case["text"]]},
        )
        out, _ = gw.run_place_in_framework(chunks=[chunk], standards=hf_standards_dicts, top_k=3)
        predicted = [p.requirement_code for p in out.placements]
        ok = bool(set(predicted) & set(case["expected_top3_any"]))
        if ok:
            hf_hits += 1
        hf_details.append({"id": case["id"], "predicted": predicted, "expected_any": case["expected_top3_any"], "pass": ok})

    summary = {
        "suite": data["suite"],
        "metrics": {
            "placement_top3_recall": round(plc_hits / len(data["placement_cases"]), 4),
            "dangling_ref_recall": round(ref_hits / max(1, ref_checks), 4),
            "conflict_recall": round(aud_hits / len(data["conflict_cases"]), 4),
            "citation_faithfulness": round(faith_hits / len(data["faithfulness_cases"]), 4),
            "triangulation_recall": round(tri_hits / max(1, len(data.get("triangulation_cases", []))), 4),
            "multidisease_hf_placement_recall": round(hf_hits / max(1, len(data.get("hf_placement_cases", []))), 4),
        },
        "counts": {
            "placement": f"{plc_hits}/{len(data['placement_cases'])}",
            "dangling_ref": f"{ref_hits}/{ref_checks}",
            "conflict": f"{aud_hits}/{len(data['conflict_cases'])}",
            "faithfulness": f"{faith_hits}/{len(data['faithfulness_cases'])}",
            "triangulation": f"{tri_hits}/{len(data.get('triangulation_cases', []))}",
            "hf_placement": f"{hf_hits}/{len(data.get('hf_placement_cases', []))}",
        },
        "thresholds": data["thresholds"],
        "details": {
            "placement": plc_details,
            "dangling_ref": ref_details,
            "conflict": aud_details,
            "faithfulness": faith_details,
            "triangulation": tri_details,
            "hf_placement": hf_details,
        },
    }
    return summary


def main() -> int:
    parser = argparse.ArgumentParser(description="Evaluate CKD v2.1 golden suite.")
    parser.add_argument("--cases", default=str(Path(__file__).with_name("cases.json")))
    parser.add_argument("--assert-thresholds", action="store_true")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()

    report = evaluate_suite(Path(args.cases))
    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        print(f"=== CKD v2.1 Golden Evaluation ({report['suite']}) ===")
        for k, v in report["metrics"].items():
            th = report["thresholds"][k]
            status = "PASS" if v >= th else "FAIL"
            print(f"- {k}: {v:.2%} (threshold >= {th:.2%}) [{status}]")
        print(f"Counts: {report['counts']}")

    if args.assert_thresholds:
        failed = [k for k, th in report["thresholds"].items() if report["metrics"][k] < th]
        if failed:
            print(f"FAILED thresholds: {failed}", file=sys.stderr)
            return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
