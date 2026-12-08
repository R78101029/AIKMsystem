"""PostgreSQL 16 + pgvector 持久化轉接器（純資料存取，不依賴 src.core）。"""

from __future__ import annotations

import json
import uuid
from typing import Any

import psycopg
from psycopg.rows import dict_row


def _format_pgvector(vec: list[float]) -> str:
    return "[" + ",".join(f"{v:.6f}" for v in vec) + "]"


class PgProjectStore:
    """封裝對 PostgreSQL `km` schema 之認證專案、圖譜、帳本、MVE 與自評讀寫操作。"""

    def __init__(self, database_url: str) -> None:
        self.database_url = database_url

    def _connect(self) -> psycopg.Connection[Any]:
        return psycopg.connect(self.database_url, row_factory=dict_row)

    def ensure_domain_pack_and_defaults(
        self,
        *,
        tenant_code: str,
        tenant_name: str,
        framework_code: str,
        framework_name: str,
        publisher: str,
        kind: str,
        text_policy: str,
        version_label: str,
        standards: list[dict[str, Any]],
    ) -> tuple[str, str, str, dict[str, str]]:
        """冪等確保預設租戶、內建儲存轉接器與領域套件條款存在，並回傳 code->requirement_id 映射。"""
        req_map: dict[str, str] = {}
        with self._connect() as conn:
            with conn.cursor() as cur:
                cur.execute("SET search_path = km, public")

                cur.execute("SELECT id FROM tenant WHERE code = %s", (tenant_code,))
                row = cur.fetchone()
                if row:
                    tenant_id = str(row["id"])
                else:
                    tenant_id = str(uuid.uuid4())
                    cur.execute(
                        "INSERT INTO tenant (id, code, name) VALUES (%s, %s, %s)",
                        (tenant_id, tenant_code, tenant_name),
                    )

                cur.execute(
                    "SELECT id FROM storage_connector WHERE tenant_id = %s AND kind = 'builtin' LIMIT 1",
                    (tenant_id,),
                )
                row = cur.fetchone()
                if row:
                    connector_id = str(row["id"])
                else:
                    connector_id = str(uuid.uuid4())
                    cur.execute(
                        "INSERT INTO storage_connector (id, tenant_id, kind, name) VALUES (%s, %s, 'builtin', '內建上傳')",
                        (connector_id, tenant_id),
                    )

                cur.execute(
                    "SELECT id FROM framework WHERE tenant_id IS NULL AND code = %s",
                    (framework_code,),
                )
                row = cur.fetchone()
                if row:
                    framework_id = str(row["id"])
                else:
                    framework_id = str(uuid.uuid4())
                    cur.execute(
                        """
                        INSERT INTO framework (id, tenant_id, code, name, publisher, kind, text_policy)
                        VALUES (%s, NULL, %s, %s, %s, %s, %s)
                        """,
                        (framework_id, framework_code, framework_name, publisher, kind, text_policy),
                    )

                cur.execute(
                    "SELECT id FROM framework_version WHERE framework_id = %s AND version_label = %s",
                    (framework_id, version_label),
                )
                row = cur.fetchone()
                if row:
                    fv_id = str(row["id"])
                else:
                    fv_id = str(uuid.uuid4())
                    cur.execute(
                        """
                        INSERT INTO framework_version (id, framework_id, version_label, status)
                        VALUES (%s, %s, %s, 'active')
                        """,
                        (fv_id, framework_id, version_label),
                    )

                chapter_ids: dict[str, str] = {}
                section_ids: dict[str, str] = {}
                for idx, std in enumerate(standards, start=1):
                    ch_code = std["chapter_code"]
                    if ch_code not in chapter_ids:
                        cur.execute(
                            "SELECT id FROM requirement WHERE framework_version_id = %s AND code = %s",
                            (fv_id, ch_code),
                        )
                        existing = cur.fetchone()
                        if existing:
                            chapter_ids[ch_code] = str(existing["id"])
                        else:
                            cid = str(uuid.uuid4())
                            cur.execute(
                                """
                                INSERT INTO requirement
                                    (id, framework_version_id, parent_id, code, kind, seq, title, summary, is_mandatory)
                                VALUES (%s, %s, NULL, %s, 'chapter', %s, %s, NULL, true)
                                """,
                                (cid, fv_id, ch_code, len(chapter_ids) + 1, std["chapter_title"]),
                            )
                            chapter_ids[ch_code] = cid

                    sec_code = std["section_code"]
                    if sec_code not in section_ids:
                        cur.execute(
                            "SELECT id FROM requirement WHERE framework_version_id = %s AND code = %s",
                            (fv_id, sec_code),
                        )
                        existing = cur.fetchone()
                        if existing:
                            section_ids[sec_code] = str(existing["id"])
                        else:
                            sid = str(uuid.uuid4())
                            cur.execute(
                                """
                                INSERT INTO requirement
                                    (id, framework_version_id, parent_id, code, kind, seq, title, summary, is_mandatory)
                                VALUES (%s, %s, %s, %s, 'section', %s, %s, NULL, true)
                                """,
                                (sid, fv_id, chapter_ids[ch_code], sec_code, len(section_ids) + 1, std["section_title"]),
                            )
                            section_ids[sec_code] = sid

                    cur.execute(
                        "SELECT id FROM requirement WHERE framework_version_id = %s AND code = %s",
                        (fv_id, std["code"]),
                    )
                    existing = cur.fetchone()
                    if existing:
                        req_id = str(existing["id"])
                    else:
                        req_id = str(uuid.uuid4())
                        cur.execute(
                            """
                            INSERT INTO requirement
                                (id, framework_version_id, parent_id, code, kind, seq, title, summary, is_mandatory)
                            VALUES (%s, %s, %s, %s, 'standard', %s, %s, %s, %s)
                            """,
                            (
                                req_id,
                                fv_id,
                                section_ids[sec_code],
                                std["code"],
                                idx,
                                std["title"],
                                std["criteria_guide"],
                                bool(std["is_mandatory"]),
                            ),
                        )
                    req_map[std["code"]] = req_id

                    cur.execute(
                        """
                        INSERT INTO requirement_guide
                            (requirement_id, criteria_guide, typical_evidence, expected_pdca,
                             expected_care_settings, cross_check_hints)
                        VALUES (%s, %s, %s::jsonb, %s::text[], %s::text[], %s::jsonb)
                        ON CONFLICT (requirement_id) DO NOTHING
                        """,
                        (
                            req_id,
                            std["criteria_guide"],
                            json.dumps(std.get("typical_evidence", []), ensure_ascii=False),
                            std.get("expected_pdca", []),
                            std.get("care_settings", []),
                            json.dumps(std.get("cross_check_hints", []), ensure_ascii=False),
                        ),
                    )
            conn.commit()
        return tenant_id, connector_id, fv_id, req_map

    def insert_project(
        self,
        *,
        project_id: str,
        tenant_id: str,
        framework_version_id: str,
        disease_code: str,
        code: str,
        name: str,
        data_cutoff_label: str,
        institutional_profile: dict[str, Any],
        page_limit_per_clause: int,
    ) -> None:
        with self._connect() as conn:
            with conn.cursor() as cur:
                cur.execute("SET search_path = km, public")
                cur.execute(
                    """
                    INSERT INTO cert_project
                        (id, tenant_id, framework_version_id, disease_code, code, name,
                         data_cutoff_label, institutional_profile, page_limit_per_clause, status)
                    VALUES (%s, %s, %s, %s, %s, %s, %s, %s::jsonb, %s, 'active')
                    """,
                    (
                        project_id,
                        tenant_id,
                        framework_version_id,
                        disease_code,
                        code,
                        name,
                        data_cutoff_label,
                        json.dumps(institutional_profile, ensure_ascii=False),
                        page_limit_per_clause,
                    ),
                )
                cur.execute(
                    """
                    INSERT INTO audit_log (tenant_id, actor_kind, action, entity_type, entity_id, diff)
                    VALUES (%s, 'system', 'project.created', 'cert_project', %s, %s::jsonb)
                    """,
                    (
                        tenant_id,
                        project_id,
                        json.dumps({"code": code, "disease_code": disease_code}, ensure_ascii=False),
                    ),
                )
            conn.commit()

    def fetch_projects(self, tenant_id: str) -> list[dict[str, Any]]:
        with self._connect() as conn:
            with conn.cursor() as cur:
                cur.execute("SET search_path = km, public")
                cur.execute(
                    """
                    SELECT p.id::text AS project_id, p.code, p.name, p.disease_code,
                           COALESCE(p.data_cutoff_label, '') AS data_cutoff_label,
                           p.institutional_profile, p.page_limit_per_clause, p.created_at,
                           count(par.id)::int AS artifacts_count
                      FROM cert_project p
                      LEFT JOIN project_artifact_role par ON par.cert_project_id = p.id
                     WHERE p.tenant_id = %s
                     GROUP BY p.id
                     ORDER BY p.created_at DESC
                    """,
                    (tenant_id,),
                )
                return list(cur.fetchall())

    def fetch_project_detail(self, project_id: str) -> dict[str, Any] | None:
        with self._connect() as conn:
            with conn.cursor() as cur:
                cur.execute("SET search_path = km, public")
                cur.execute(
                    """
                    SELECT id::text AS project_id, tenant_id::text, code, name, disease_code,
                           COALESCE(data_cutoff_label, '') AS data_cutoff_label,
                           institutional_profile, page_limit_per_clause, created_at
                      FROM cert_project
                     WHERE id = %s
                    """,
                    (project_id,),
                )
                proj = cur.fetchone()
                if not proj:
                    return None

                cur.execute(
                    """
                    SELECT a.id::text AS artifact_id, a.title AS filename, a.metadata,
                           par.deliverable_role, par.is_active_master, par.content_fingerprint,
                           par.created_at,
                           av.id::text AS artifact_version_id, av.content_sha256,
                           av.external_path, av.size_bytes, av.mime_type
                      FROM project_artifact_role par
                      JOIN artifact a ON a.id = par.artifact_id
                      JOIN LATERAL (
                          SELECT id, content_sha256, external_path, size_bytes, mime_type
                            FROM artifact_version
                           WHERE artifact_id = a.id
                           ORDER BY version_no DESC
                           LIMIT 1
                      ) av ON true
                     WHERE par.cert_project_id = %s
                     ORDER BY par.created_at ASC
                    """,
                    (project_id,),
                )
                artifacts = list(cur.fetchall())
                for art in artifacts:
                    cur.execute(
                        """
                        SELECT id::text AS chunk_id, seq, text AS masked_text, locator
                          FROM chunk
                         WHERE artifact_version_id = %s
                         ORDER BY seq ASC
                        """,
                        (art["artifact_version_id"],),
                    )
                    art["chunks"] = list(cur.fetchall())
                proj["artifacts"] = artifacts

                cur.execute(
                    """
                    SELECT dp.id::text AS profile_id, dp.artifact_version_id::text,
                           av.artifact_id::text, dp.pdca_role, COALESCE(dp.care_stage,'') AS care_stage,
                           dp.care_settings, dp.period_label, dp.last_substantive_revision_date::text,
                           COALESCE(dp.summary,'') AS summary, dp.pii_masked_count,
                           dp.review_status, dp.ai_run_id::text
                      FROM doc_profile dp
                      JOIN artifact_version av ON av.id = dp.artifact_version_id
                     WHERE dp.cert_project_id = %s
                     ORDER BY dp.created_at ASC
                    """,
                    (project_id,),
                )
                proj["doc_profiles"] = list(cur.fetchall())

                cur.execute(
                    """
                    SELECT ar.id::text AS edge_id, ar.artifact_id::text, r.code AS requirement_code,
                           ar.origin, ar.review_status
                      FROM artifact_requirement ar
                      JOIN requirement r ON r.id = ar.requirement_id
                     WHERE ar.cert_project_id = %s
                    """,
                    (project_id,),
                )
                placements = list(cur.fetchall())
                for pl in placements:
                    cur.execute(
                        """
                        SELECT chunk_id::text, page_or_slide, quote, coverage_level
                          FROM graph_citation
                         WHERE cert_project_id = %s AND edge_type = 'artifact_requirement' AND edge_id = %s
                        """,
                        (project_id, pl["edge_id"]),
                    )
                    cites = list(cur.fetchall())
                    pl["citations"] = cites
                    pl["coverage_level"] = cites[0]["coverage_level"] if cites else "partial"
                proj["placements"] = placements

                cur.execute(
                    """
                    SELECT id::text AS edge_id, from_artifact_id::text, to_artifact_id::text,
                           relation, origin, review_status
                      FROM artifact_link
                     WHERE cert_project_id = %s
                    """,
                    (project_id,),
                )
                links = list(cur.fetchall())
                for lk in links:
                    cur.execute(
                        """
                        SELECT chunk_id::text, page_or_slide, quote
                          FROM graph_citation
                         WHERE cert_project_id = %s AND edge_type = 'artifact_link' AND edge_id = %s
                        """,
                        (project_id, lk["edge_id"]),
                    )
                    lk["citations"] = list(cur.fetchall())
                proj["links"] = links

                cur.execute(
                    """
                    SELECT pr.id::text AS placeholder_id, pr.ref_kind, pr.ref_key,
                           COALESCE(pr.inferred_owner_unit,'') AS inferred_owner_unit,
                           pr.source_artifact_version_id::text, pr.source_chunk_id::text,
                           pr.resolved_artifact_id::text, pr.status,
                           COALESCE(
                               (SELECT array_agg(r.code ORDER BY r.code)
                                  FROM requirement r
                                 WHERE r.id = ANY(pr.referenced_requirement_ids)),
                               ARRAY[]::text[]
                           ) AS referenced_requirement_codes
                      FROM placeholder_reference pr
                     WHERE pr.cert_project_id = %s
                     ORDER BY pr.created_at ASC
                    """,
                    (project_id,),
                )
                proj["placeholders"] = list(cur.fetchall())

                cur.execute(
                    """
                    SELECT m.id::text AS fact_id, m.artifact_version_id::text,
                           r.code AS requirement_code, m.chunk_id::text,
                           m.fact_category, m.metric_key, m.care_setting,
                           m.numerator::float, m.denominator::float, m.value_numeric::float,
                           m.value_text, m.unit, m.threshold_text, m.period_label,
                           m.arithmetic_valid, m.review_status
                      FROM metric_fact_entry m
                      LEFT JOIN requirement r ON r.id = m.requirement_id
                     WHERE m.cert_project_id = %s
                     ORDER BY m.created_at ASC
                    """,
                    (project_id,),
                )
                proj["metrics"] = list(cur.fetchall())

                cur.execute(
                    """
                    SELECT f.id::text AS finding_id, f.source_type, f.kind,
                           r.code AS requirement_code, f.find_summary,
                           COALESCE(f.explanation,'') AS explanation,
                           f.grade, f.citations, f.status, f.ai_run_id::text,
                           COALESCE(
                               (SELECT array_agg(req.code ORDER BY req.code)
                                  FROM requirement req
                                 WHERE req.id = ANY(f.affected_requirement_ids)),
                               ARRAY[]::text[]
                           ) AS affected_requirement_codes
                      FROM finding f
                      LEFT JOIN requirement r ON r.id = f.requirement_id
                     WHERE f.cert_project_id = %s
                     ORDER BY f.created_at ASC
                    """,
                    (project_id,),
                )
                proj["findings"] = list(cur.fetchall())

                cur.execute(
                    """
                    SELECT id::text AS action_id, finding_id::text, title,
                           COALESCE(mve_spec,'') AS mve_spec, due_date::text, status,
                           verification_artifact_version_id::text, sync_draft_status
                      FROM action_item
                     WHERE cert_project_id = %s
                     ORDER BY created_at ASC
                    """,
                    (project_id,),
                )
                proj["actions"] = list(cur.fetchall())

                cur.execute(
                    """
                    SELECT sad.id::text AS draft_id, r.code AS requirement_code,
                           sad.mode, COALESCE(sad.baseline_text,'') AS baseline_text,
                           sad.draft_text, sad.missing_evidence_markers,
                           sad.rendered_page_count::float, sad.layout_gate_status,
                           sad.needs_resync_from_mve, sad.human_status, sad.export_version,
                           sad.ai_run_id::text
                      FROM self_assessment_draft sad
                      JOIN requirement r ON r.id = sad.requirement_id
                     WHERE sad.cert_project_id = %s
                     ORDER BY r.code ASC
                    """,
                    (project_id,),
                )
                drafts = list(cur.fetchall())
                for dr in drafts:
                    cur.execute(
                        """
                        SELECT chunk_id::text, citation_label, page_or_slide, quote_excerpt
                          FROM self_assessment_citation
                         WHERE draft_id = %s
                        """,
                        (dr["draft_id"],),
                    )
                    dr["citations"] = list(cur.fetchall())
                proj["drafts"] = drafts

                cur.execute(
                    """
                    SELECT emo.id::text AS media_id, av.artifact_id::text, emo.artifact_version_id::text,
                           a.title AS filename, par.deliverable_role, emo.media_path, emo.media_sha256,
                           emo.mime_type, emo.size_bytes, emo.clause_code, emo.locator, emo.caption_text,
                           emo.source_artifact_id::text, emo.binding_status
                      FROM embedded_media_object emo
                      JOIN artifact_version av ON av.id = emo.artifact_version_id
                      JOIN artifact a ON a.id = av.artifact_id
                      LEFT JOIN project_artifact_role par
                        ON par.cert_project_id = emo.cert_project_id AND par.artifact_id = a.id
                     WHERE emo.cert_project_id = %s
                     ORDER BY emo.created_at ASC
                    """,
                    (project_id,),
                )
                proj["embedded_media"] = list(cur.fetchall())

                cur.execute(
                    """
                    SELECT id::text AS tracer_id, journey_stage, target_role, weakness_trigger,
                           clause_codes, question_text, expected_evidence, remediation_tip,
                           citations, ai_run_id::text
                      FROM tracer_question
                     WHERE cert_project_id = %s
                     ORDER BY created_at ASC
                    """,
                    (project_id,),
                )
                proj["tracer_questions"] = list(cur.fetchall())

                cur.execute(
                    """
                    SELECT m.person_id::text, p.display_name, COALESCE(p.email, '') AS email,
                           m.project_role, m.joined_at
                      FROM cert_project_member m
                      JOIN person p ON p.id = m.person_id
                     WHERE m.cert_project_id = %s
                     ORDER BY m.joined_at ASC
                    """,
                    (project_id,),
                )
                proj["members"] = list(cur.fetchall())

                cur.execute(
                    """
                    SELECT al.id::text AS log_id, al.actor_kind,
                           COALESCE(p.display_name, al.actor_kind) AS actor_name,
                           al.action, al.entity_type, al.entity_id::text,
                           COALESCE(al.diff, '{}'::jsonb) AS diff, al.at
                      FROM audit_log al
                      LEFT JOIN person p ON p.id = al.actor_person_id
                     WHERE al.tenant_id = %s
                       AND (
                            (al.entity_type = 'cert_project' AND al.entity_id = %s::uuid)
                         OR (al.diff ->> 'cert_project_id' = %s)
                       )
                     ORDER BY al.at DESC
                     LIMIT 80
                    """,
                    (proj["tenant_id"], project_id, project_id),
                )
                proj["audit_logs"] = list(cur.fetchall())
                return proj

    def persist_ingested_artifact(
        self,
        *,
        tenant_id: str,
        connector_id: str,
        project_id: str,
        artifact_id: str,
        artifact_version_id: str,
        filename: str,
        artifact_kind: str,
        deliverable_role: str,
        will_activate: bool,
        mime_type: str,
        size_bytes: int,
        raw_sha256: str,
        blob_relative_path: str,
        content_fingerprint: str,
        metadata: dict[str, Any],
        chunks: list[dict[str, Any]],
    ) -> None:
        with self._connect() as conn:
            with conn.cursor() as cur:
                cur.execute("SET search_path = km, public")

                if will_activate:
                    cur.execute(
                        """
                        UPDATE project_artifact_role
                           SET is_active_master = false
                         WHERE cert_project_id = %s
                           AND deliverable_role = %s
                           AND is_active_master = true
                        """,
                        (project_id, deliverable_role),
                    )

                cur.execute(
                    """
                    INSERT INTO artifact (id, tenant_id, kind, title, status, metadata)
                    VALUES (%s, %s, %s, %s, 'active', %s::jsonb)
                    """,
                    (
                        artifact_id,
                        tenant_id,
                        artifact_kind,
                        filename,
                        json.dumps(metadata, ensure_ascii=False),
                    ),
                )

                cur.execute(
                    """
                    INSERT INTO artifact_version
                        (id, artifact_id, version_no, connector_id, external_id, external_path,
                         content_sha256, mime_type, size_bytes, source, extract_status)
                    VALUES (%s, %s, 1, %s, %s, %s, %s, %s, %s, 'upload', 'done')
                    """,
                    (
                        artifact_version_id,
                        artifact_id,
                        connector_id,
                        blob_relative_path,
                        blob_relative_path,
                        raw_sha256,
                        mime_type,
                        size_bytes,
                    ),
                )

                cur.execute(
                    """
                    INSERT INTO project_artifact_role
                        (cert_project_id, artifact_id, deliverable_role, is_active_master, content_fingerprint)
                    VALUES (%s, %s, %s, %s, %s)
                    """,
                    (project_id, artifact_id, deliverable_role, will_activate, content_fingerprint),
                )

                for ch in chunks:
                    vec = ch.get("embedding")
                    vec_str = _format_pgvector(vec) if vec is not None else None
                    cur.execute(
                        """
                        INSERT INTO chunk
                            (id, tenant_id, artifact_version_id, seq, text, locator, embedding, embedding_model)
                        VALUES (%s, %s, %s, %s, %s, %s::jsonb, %s::vector, %s)
                        """,
                        (
                            ch["chunk_id"],
                            tenant_id,
                            artifact_version_id,
                            ch["seq"],
                            ch["masked_text"],
                            json.dumps(ch["locator"], ensure_ascii=False),
                            vec_str,
                            ch.get("embedding_model"),
                        ),
                    )

                cur.execute(
                    """
                    INSERT INTO audit_log (tenant_id, actor_kind, action, entity_type, entity_id, diff)
                    VALUES (%s, 'system', 'artifact.ingested', 'artifact', %s, %s::jsonb)
                    """,
                    (
                        tenant_id,
                        artifact_id,
                        json.dumps(
                            {
                                "cert_project_id": project_id,
                                "filename": filename,
                                "deliverable_role": deliverable_role,
                                "is_active_master": will_activate,
                                "raw_sha256": raw_sha256,
                                "ssot_status": metadata.get("ssot_status"),
                                "total_pii_masked": metadata.get("total_pii_masked", 0),
                                "chunks_count": len(chunks),
                            },
                            ensure_ascii=False,
                        ),
                    ),
                )
            conn.commit()

    def save_ai_run(self, *, tenant_id: str, run: dict[str, Any]) -> None:
        with self._connect() as conn:
            with conn.cursor() as cur:
                cur.execute("SET search_path = km, public")
                cur.execute(
                    """
                    INSERT INTO ai_run
                        (id, tenant_id, task, model_provider, model_name, input_sha256,
                         input_ref, output, status, latency_ms, tokens_in, tokens_out)
                    VALUES (%s, %s, %s, %s, %s, %s, %s::jsonb, %s::jsonb, %s, %s, %s, %s)
                    ON CONFLICT (id) DO NOTHING
                    """,
                    (
                        run["ai_run_id"],
                        tenant_id,
                        run["task"],
                        run["model_provider"],
                        run["model_name"],
                        run["input_sha256"],
                        json.dumps({"prompt_version": run["prompt_version"]}, ensure_ascii=False),
                        json.dumps(run["output"], ensure_ascii=False),
                        run["status"],
                        run["latency_ms"],
                        run["tokens_in"],
                        run["tokens_out"],
                    ),
                )
            conn.commit()

    def upsert_doc_profile(self, *, project_id: str, profile: dict[str, Any]) -> None:
        with self._connect() as conn:
            with conn.cursor() as cur:
                cur.execute("SET search_path = km, public")
                cur.execute(
                    """
                    INSERT INTO doc_profile
                        (id, cert_project_id, artifact_version_id, pdca_role, care_stage,
                         care_settings, period_label, last_substantive_revision_date,
                         summary, pii_masked_count, review_status, ai_run_id)
                    VALUES (%s, %s, %s, %s, %s, %s::text[], %s, %s::date, %s, %s, %s, %s)
                    ON CONFLICT (cert_project_id, artifact_version_id) DO UPDATE
                       SET pdca_role = EXCLUDED.pdca_role,
                           care_stage = EXCLUDED.care_stage,
                           care_settings = EXCLUDED.care_settings,
                           period_label = EXCLUDED.period_label,
                           last_substantive_revision_date = EXCLUDED.last_substantive_revision_date,
                           summary = EXCLUDED.summary,
                           ai_run_id = EXCLUDED.ai_run_id
                    """,
                    (
                        profile["profile_id"],
                        project_id,
                        profile["artifact_version_id"],
                        profile["pdca_role"],
                        profile["care_stage"],
                        profile["care_settings"],
                        profile["period_label"],
                        profile["last_substantive_revision_date"],
                        profile["summary"],
                        profile["pii_masked_count"],
                        profile["review_status"],
                        profile["ai_run_id"],
                    ),
                )
            conn.commit()

    def upsert_placement(
        self, *, project_id: str, req_id: str, placement: dict[str, Any]
    ) -> None:
        with self._connect() as conn:
            with conn.cursor() as cur:
                cur.execute("SET search_path = km, public")
                cur.execute(
                    """
                    SELECT id::text FROM artifact_requirement
                     WHERE artifact_id = %s AND requirement_id = %s
                    """,
                    (placement["artifact_id"], req_id),
                )
                existing = cur.fetchone()
                if existing:
                    edge_id = existing["id"]
                    cur.execute(
                        """
                        UPDATE artifact_requirement
                           SET cert_project_id = %s, origin = %s, review_status = %s
                         WHERE id = %s
                        """,
                        (project_id, placement["origin"], placement["review_status"], edge_id),
                    )
                else:
                    edge_id = placement["edge_id"]
                    cur.execute(
                        """
                        INSERT INTO artifact_requirement
                            (id, cert_project_id, artifact_id, requirement_id, origin, review_status)
                        VALUES (%s, %s, %s, %s, %s, %s)
                        """,
                        (
                            edge_id,
                            project_id,
                            placement["artifact_id"],
                            req_id,
                            placement["origin"],
                            placement["review_status"],
                        ),
                    )

                cur.execute(
                    "DELETE FROM graph_citation WHERE cert_project_id = %s AND edge_type = 'artifact_requirement' AND edge_id = %s",
                    (project_id, edge_id),
                )
                for cite in placement.get("citations", []):
                    if not cite.get("chunk_id"):
                        continue
                    cur.execute(
                        """
                        INSERT INTO graph_citation
                            (cert_project_id, edge_type, edge_id, chunk_id, page_or_slide, quote, coverage_level)
                        VALUES (%s, 'artifact_requirement', %s, %s, %s, %s, %s)
                        """,
                        (
                            project_id,
                            edge_id,
                            cite["chunk_id"],
                            cite.get("page_or_slide", "p.1"),
                            cite.get("quote", ""),
                            placement.get("coverage_level", "partial"),
                        ),
                    )
            conn.commit()

    def upsert_artifact_link(self, *, project_id: str, link: dict[str, Any]) -> None:
        with self._connect() as conn:
            with conn.cursor() as cur:
                cur.execute("SET search_path = km, public")
                cur.execute(
                    """
                    SELECT id::text FROM artifact_link
                     WHERE from_artifact_id = %s AND to_artifact_id = %s AND relation = %s
                    """,
                    (link["from_artifact_id"], link["to_artifact_id"], link["relation"]),
                )
                existing = cur.fetchone()
                if existing:
                    edge_id = existing["id"]
                    cur.execute(
                        "UPDATE artifact_link SET cert_project_id = %s, origin = %s WHERE id = %s",
                        (project_id, link["origin"], edge_id),
                    )
                else:
                    edge_id = link["edge_id"]
                    cur.execute(
                        """
                        INSERT INTO artifact_link
                            (id, cert_project_id, from_artifact_id, to_artifact_id, relation, origin, review_status)
                        VALUES (%s, %s, %s, %s, %s, %s, %s)
                        """,
                        (
                            edge_id,
                            project_id,
                            link["from_artifact_id"],
                            link["to_artifact_id"],
                            link["relation"],
                            link["origin"],
                            link["review_status"],
                        ),
                    )

                for cite in link.get("citations", []):
                    if not cite.get("chunk_id"):
                        continue
                    cur.execute(
                        """
                        INSERT INTO graph_citation
                            (cert_project_id, edge_type, edge_id, chunk_id, page_or_slide, quote, coverage_level)
                        VALUES (%s, 'artifact_link', %s, %s, %s, %s, 'partial')
                        """,
                        (
                            project_id,
                            edge_id,
                            cite["chunk_id"],
                            cite.get("page_or_slide", "p.1"),
                            cite.get("quote", ""),
                        ),
                    )
            conn.commit()

    def upsert_placeholder(
        self, *, project_id: str, req_ids: list[str], ph: dict[str, Any]
    ) -> None:
        with self._connect() as conn:
            with conn.cursor() as cur:
                cur.execute("SET search_path = km, public")
                cur.execute(
                    """
                    INSERT INTO placeholder_reference
                        (id, cert_project_id, source_artifact_version_id, source_chunk_id,
                         referenced_requirement_ids, ref_kind, ref_key, inferred_owner_unit,
                         resolved_artifact_id, status)
                    VALUES (%s, %s, %s, %s, %s::uuid[], %s, %s, %s, %s, %s)
                    ON CONFLICT (cert_project_id, ref_kind, ref_key) DO UPDATE
                       SET referenced_requirement_ids = (
                               SELECT COALESCE(array_agg(DISTINCT x), ARRAY[]::uuid[])
                                 FROM unnest(placeholder_reference.referenced_requirement_ids || EXCLUDED.referenced_requirement_ids) AS x
                           ),
                           resolved_artifact_id = COALESCE(EXCLUDED.resolved_artifact_id, placeholder_reference.resolved_artifact_id),
                           status = CASE
                               WHEN EXCLUDED.status = 'resolved' THEN 'resolved'
                               ELSE placeholder_reference.status
                           END
                    """,
                    (
                        ph["placeholder_id"],
                        project_id,
                        ph.get("source_artifact_version_id"),
                        ph.get("source_chunk_id"),
                        req_ids,
                        ph["ref_kind"],
                        ph["ref_key"],
                        ph.get("inferred_owner_unit", ""),
                        ph.get("resolved_artifact_id"),
                        ph["status"],
                    ),
                )
            conn.commit()

    def replace_artifact_metrics(
        self, *, project_id: str, artifact_version_id: str, metrics: list[dict[str, Any]]
    ) -> None:
        with self._connect() as conn:
            with conn.cursor() as cur:
                cur.execute("SET search_path = km, public")
                cur.execute(
                    "DELETE FROM metric_fact_entry WHERE cert_project_id = %s AND artifact_version_id = %s",
                    (project_id, artifact_version_id),
                )
                for m in metrics:
                    cur.execute(
                        """
                        INSERT INTO metric_fact_entry
                            (id, cert_project_id, artifact_version_id, requirement_id, chunk_id,
                             fact_category, metric_key, care_setting, numerator, denominator,
                             value_numeric, value_text, unit, threshold_text, period_label,
                             arithmetic_valid, review_status)
                        VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                        """,
                        (
                            m["fact_id"],
                            project_id,
                            artifact_version_id,
                            m.get("requirement_id"),
                            m.get("chunk_id"),
                            m["fact_category"],
                            m["metric_key"],
                            m.get("care_setting"),
                            m.get("numerator"),
                            m.get("denominator"),
                            m.get("value_numeric"),
                            m.get("value_text"),
                            m.get("unit"),
                            m.get("threshold_text"),
                            m.get("period_label"),
                            m.get("arithmetic_valid"),
                            m.get("review_status", "pending"),
                        ),
                    )
            conn.commit()

    def save_finding(self, *, tenant_id: str, project_id: str, finding: dict[str, Any]) -> None:
        with self._connect() as conn:
            with conn.cursor() as cur:
                cur.execute("SET search_path = km, public")
                cur.execute(
                    """
                    INSERT INTO finding
                        (id, tenant_id, cert_project_id, source_type, kind, requirement_id,
                         affected_requirement_ids, find_summary, explanation, grade,
                         citations, ai_run_id, status)
                    VALUES (%s, %s, %s, %s, %s, %s, %s::uuid[], %s, %s, %s, %s::jsonb, %s, %s)
                    ON CONFLICT (id) DO UPDATE
                       SET status = EXCLUDED.status,
                           explanation = EXCLUDED.explanation
                    """,
                    (
                        finding["finding_id"],
                        tenant_id,
                        project_id,
                        finding["source_type"],
                        finding["kind"],
                        finding.get("requirement_id"),
                        finding.get("affected_requirement_ids", []),
                        finding["find_summary"],
                        finding["explanation"],
                        finding["grade"],
                        json.dumps(finding.get("citations", []), ensure_ascii=False),
                        finding.get("ai_run_id"),
                        finding["status"],
                    ),
                )
            conn.commit()

    def clear_ai_findings(self, *, project_id: str) -> None:
        with self._connect() as conn:
            with conn.cursor() as cur:
                cur.execute("SET search_path = km, public")
                cur.execute(
                    "DELETE FROM finding WHERE cert_project_id = %s AND source_type = 'ai_audit'",
                    (project_id,),
                )
            conn.commit()

    def save_action_item(self, *, tenant_id: str, project_id: str, action: dict[str, Any]) -> None:
        with self._connect() as conn:
            with conn.cursor() as cur:
                cur.execute("SET search_path = km, public")
                cur.execute(
                    """
                    INSERT INTO action_item
                        (id, tenant_id, cert_project_id, finding_id, title, mve_spec,
                         due_date, status, verification_artifact_version_id)
                    VALUES (%s, %s, %s, %s, %s, %s, %s::date, %s, %s)
                    ON CONFLICT (id) DO UPDATE
                       SET verification_artifact_version_id = EXCLUDED.verification_artifact_version_id,
                           status = EXCLUDED.status,
                           verified_at = CASE WHEN EXCLUDED.status = 'verified' THEN now() ELSE action_item.verified_at END
                    """,
                    (
                        action["action_id"],
                        tenant_id,
                        project_id,
                        action["finding_id"],
                        action["title"],
                        action["mve_spec"],
                        action.get("due_date"),
                        action["status"],
                        action.get("verification_artifact_version_id"),
                    ),
                )
            conn.commit()

    def upsert_self_assessment_draft(
        self, *, project_id: str, req_id: str, draft: dict[str, Any]
    ) -> None:
        with self._connect() as conn:
            with conn.cursor() as cur:
                cur.execute("SET search_path = km, public")
                cur.execute(
                    """
                    INSERT INTO self_assessment_draft
                        (id, cert_project_id, requirement_id, mode, baseline_text, draft_text,
                         missing_evidence_markers, rendered_page_count, layout_gate_status,
                         needs_resync_from_mve, human_status, export_version, ai_run_id)
                    VALUES (%s, %s, %s, %s, %s, %s, %s::jsonb, %s, %s, %s, %s, %s, %s)
                    ON CONFLICT (cert_project_id, requirement_id) DO UPDATE
                       SET mode = EXCLUDED.mode,
                           baseline_text = EXCLUDED.baseline_text,
                           draft_text = EXCLUDED.draft_text,
                           missing_evidence_markers = EXCLUDED.missing_evidence_markers,
                           rendered_page_count = EXCLUDED.rendered_page_count,
                           layout_gate_status = EXCLUDED.layout_gate_status,
                           needs_resync_from_mve = EXCLUDED.needs_resync_from_mve,
                           human_status = EXCLUDED.human_status,
                           export_version = EXCLUDED.export_version,
                           ai_run_id = EXCLUDED.ai_run_id,
                           updated_at = now()
                    RETURNING id::text
                    """,
                    (
                        draft["draft_id"],
                        project_id,
                        req_id,
                        draft["mode"],
                        draft["baseline_text"],
                        draft["draft_text"],
                        json.dumps(draft.get("missing_evidence_markers", []), ensure_ascii=False),
                        draft.get("rendered_page_count"),
                        draft.get("layout_gate_status", "pending"),
                        draft.get("needs_resync_from_mve", False),
                        draft.get("human_status", "draft"),
                        draft.get("export_version", 0),
                        draft.get("ai_run_id"),
                    ),
                )
                actual_draft_id = cur.fetchone()["id"]
                cur.execute("DELETE FROM self_assessment_citation WHERE draft_id = %s", (actual_draft_id,))
                for cite in draft.get("citations", []):
                    if not cite.get("chunk_id"):
                        continue
                    cur.execute(
                        """
                        INSERT INTO self_assessment_citation
                            (draft_id, chunk_id, citation_label, page_or_slide, quote_excerpt)
                        VALUES (%s, %s, %s, %s, %s)
                        """,
                        (
                            actual_draft_id,
                            cite["chunk_id"],
                            cite["citation_label"],
                            cite.get("page_or_slide", "p.1"),
                            cite.get("quote_excerpt", ""),
                        ),
                    )
            conn.commit()

    def record_human_review_and_audit(
        self,
        *,
        tenant_id: str,
        subject_type: str,
        subject_id: str,
        verdict: str,
        comment: str,
        new_review_status: str,
    ) -> None:
        with self._connect() as conn:
            with conn.cursor() as cur:
                cur.execute("SET search_path = km, public")
                # 若表內無 person，建立一名預設審核者供 human_review.reviewer_id 使用
                cur.execute("SELECT id FROM person WHERE tenant_id = %s LIMIT 1", (tenant_id,))
                prow = cur.fetchone()
                if prow:
                    reviewer_id = str(prow["id"])
                else:
                    reviewer_id = str(uuid.uuid4())
                    cur.execute(
                        "INSERT INTO person (id, tenant_id, display_name) VALUES (%s, %s, '認證團隊審核員')",
                        (reviewer_id, tenant_id),
                    )

                cur.execute(
                    """
                    INSERT INTO human_review
                        (tenant_id, subject_type, subject_id, verdict, comment, reviewer_id)
                    VALUES (%s, %s, %s, %s, %s, %s)
                    """,
                    (tenant_id, subject_type, subject_id, verdict, comment, reviewer_id),
                )

                if subject_type == "artifact_requirement":
                    cur.execute(
                        "UPDATE artifact_requirement SET review_status = %s WHERE id = %s",
                        (new_review_status, subject_id),
                    )
                elif subject_type == "artifact_link":
                    cur.execute(
                        "UPDATE artifact_link SET review_status = %s WHERE id = %s",
                        (new_review_status, subject_id),
                    )
                elif subject_type == "doc_profile":
                    cur.execute(
                        "UPDATE doc_profile SET review_status = %s WHERE id = %s",
                        (new_review_status, subject_id),
                    )

                cur.execute(
                    """
                    INSERT INTO audit_log (tenant_id, actor_kind, action, entity_type, entity_id, diff)
                    VALUES (%s, 'person', 'human_review.recorded', %s, %s, %s::jsonb)
                    """,
                    (
                        tenant_id,
                        subject_type,
                        subject_id,
                        json.dumps({"verdict": verdict, "review_status": new_review_status}, ensure_ascii=False),
                    ),
                )
            conn.commit()

    def replace_artifact_embedded_media(
        self, *, project_id: str, artifact_version_id: str, items: list[dict[str, Any]]
    ) -> None:
        with self._connect() as conn:
            with conn.cursor() as cur:
                cur.execute("SET search_path = km, public")
                cur.execute(
                    "DELETE FROM embedded_media_object WHERE cert_project_id = %s AND artifact_version_id = %s",
                    (project_id, artifact_version_id),
                )
                for item in items:
                    cur.execute(
                        """
                        INSERT INTO embedded_media_object
                            (id, cert_project_id, artifact_version_id, media_path, media_sha256,
                             mime_type, size_bytes, clause_code, locator, caption_text,
                             source_artifact_id, binding_status)
                        VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s::jsonb, %s, %s, %s)
                        """,
                        (
                            item["media_id"],
                            project_id,
                            artifact_version_id,
                            item["media_path"],
                            item["media_sha256"],
                            item["mime_type"],
                            item["size_bytes"],
                            item.get("clause_code"),
                            json.dumps(item.get("locator", {}), ensure_ascii=False),
                            item.get("caption_text", ""),
                            item.get("source_artifact_id"),
                            item.get("binding_status", "unbound_orphan"),
                        ),
                    )
            conn.commit()

    def update_embedded_media_binding(
        self,
        *,
        project_id: str,
        media_id: str,
        source_artifact_id: str | None,
        binding_status: str,
    ) -> None:
        with self._connect() as conn:
            with conn.cursor() as cur:
                cur.execute("SET search_path = km, public")
                cur.execute(
                    """
                    UPDATE embedded_media_object
                       SET source_artifact_id = %s,
                           binding_status = %s
                     WHERE id = %s AND cert_project_id = %s
                    """,
                    (source_artifact_id, binding_status, media_id, project_id),
                )
            conn.commit()

    def replace_tracer_questions(self, *, project_id: str, questions: list[dict[str, Any]]) -> None:
        with self._connect() as conn:
            with conn.cursor() as cur:
                cur.execute("SET search_path = km, public")
                cur.execute("DELETE FROM tracer_question WHERE cert_project_id = %s", (project_id,))
                for q in questions:
                    cur.execute(
                        """
                        INSERT INTO tracer_question
                            (id, cert_project_id, journey_stage, target_role, weakness_trigger,
                             clause_codes, question_text, expected_evidence, remediation_tip,
                             citations, ai_run_id)
                        VALUES (%s, %s, %s, %s, %s, %s::text[], %s, %s, %s, %s::jsonb, %s)
                        """,
                        (
                            q["tracer_id"],
                            project_id,
                            q["journey_stage"],
                            q["target_role"],
                            q["weakness_trigger"],
                            q.get("clause_codes", []),
                            q["question_text"],
                            q["expected_evidence"],
                            q["remediation_tip"],
                            json.dumps(q.get("citations", []), ensure_ascii=False),
                            q.get("ai_run_id"),
                        ),
                    )
            conn.commit()

    def upsert_project_member(
        self,
        *,
        tenant_id: str,
        project_id: str,
        person_id: str,
        display_name: str,
        email: str,
        project_role: str,
    ) -> str:
        with self._connect() as conn:
            with conn.cursor() as cur:
                cur.execute("SET search_path = km, public")
                actual_person_id = person_id
                if email:
                    cur.execute(
                        "SELECT id::text FROM person WHERE tenant_id = %s AND email = %s",
                        (tenant_id, email),
                    )
                    existing = cur.fetchone()
                    if existing:
                        actual_person_id = existing["id"]
                    else:
                        cur.execute(
                            "INSERT INTO person (id, tenant_id, display_name, email) VALUES (%s, %s, %s, %s)",
                            (actual_person_id, tenant_id, display_name, email),
                        )
                else:
                    cur.execute(
                        "INSERT INTO person (id, tenant_id, display_name) VALUES (%s, %s, %s)",
                        (actual_person_id, tenant_id, display_name),
                    )
                cur.execute(
                    """
                    INSERT INTO cert_project_member (cert_project_id, person_id, project_role)
                    VALUES (%s, %s, %s)
                    ON CONFLICT (cert_project_id, person_id) DO UPDATE
                       SET project_role = EXCLUDED.project_role
                    """,
                    (project_id, actual_person_id, project_role),
                )
            conn.commit()
        return actual_person_id

    def append_audit_log(
        self,
        *,
        tenant_id: str,
        project_id: str,
        actor_kind: str,
        action: str,
        entity_type: str,
        entity_id: str | None,
        diff: dict[str, Any],
    ) -> None:
        payload_diff = {**diff, "cert_project_id": project_id}
        with self._connect() as conn:
            with conn.cursor() as cur:
                cur.execute("SET search_path = km, public")
                cur.execute(
                    """
                    INSERT INTO audit_log (tenant_id, actor_kind, action, entity_type, entity_id, diff)
                    VALUES (%s, %s, %s, %s, %s, %s::jsonb)
                    """,
                    (
                        tenant_id,
                        actor_kind,
                        action,
                        entity_type,
                        entity_id,
                        json.dumps(payload_diff, ensure_ascii=False),
                    ),
                )
            conn.commit()

    def delete_project_for_test(self, project_id: str) -> None:
        """測試清理用：按外鍵順序刪除指定認證專案及關聯紀錄。"""
        with self._connect() as conn:
            with conn.cursor() as cur:
                cur.execute("SET search_path = km, public")
                cur.execute(
                    "SELECT artifact_id FROM project_artifact_role WHERE cert_project_id = %s",
                    (project_id,),
                )
                art_ids = [r["artifact_id"] for r in cur.fetchall()]
                cur.execute("DELETE FROM tracer_question WHERE cert_project_id = %s", (project_id,))
                cur.execute("DELETE FROM embedded_media_object WHERE cert_project_id = %s", (project_id,))
                cur.execute("DELETE FROM cert_project_member WHERE cert_project_id = %s", (project_id,))
                cur.execute("DELETE FROM action_item WHERE cert_project_id = %s", (project_id,))
                cur.execute("DELETE FROM finding WHERE cert_project_id = %s", (project_id,))
                cur.execute("DELETE FROM artifact_link WHERE cert_project_id = %s", (project_id,))
                cur.execute("DELETE FROM artifact_requirement WHERE cert_project_id = %s", (project_id,))
                cur.execute("DELETE FROM self_assessment_draft WHERE cert_project_id = %s", (project_id,))
                cur.execute("DELETE FROM cert_project WHERE id = %s", (project_id,))
                if art_ids:
                    cur.execute("DELETE FROM artifact_version WHERE artifact_id = ANY(%s::uuid[])", (art_ids,))
                    cur.execute("DELETE FROM artifact WHERE id = ANY(%s::uuid[])", (art_ids,))
            conn.commit()
