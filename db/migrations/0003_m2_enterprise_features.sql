-- =====================================================================
-- 0003_m2_enterprise_features.sql
-- v2.2 M2 企業強化與多病種能力遷移腳本（ING-03/05、GAUD-04/06、CERT-03）
-- 原則：絕不修改 0001_knowledge_core.sql 與 0002_disease_cert_v2.sql。
-- =====================================================================

BEGIN;

SET search_path = km, public;

-- ---------------------------------------------------------------------
-- 1. 擴充 ai_run.task CHECK 約束以容納 Tracer 與跨主檔三方校對任務
-- ---------------------------------------------------------------------
DO $$
DECLARE
    c record;
BEGIN
    FOR c IN
        SELECT conname
          FROM pg_constraint
         WHERE contype = 'c'
           AND connamespace = 'km'::regnamespace
           AND conrelid = 'km.ai_run'::regclass
           AND pg_get_constraintdef(oid) LIKE '%task%'
    LOOP
        EXECUTE format('ALTER TABLE km.ai_run DROP CONSTRAINT %I', c.conname);
    END LOOP;
END $$;

ALTER TABLE ai_run
    ADD CONSTRAINT ai_run_task_check CHECK (
        task IN (
            'embed','classify','completeness','consistency','crosswalk','gap','change_impact','extract',
            'profile_doc','place_in_framework','link_documents','extract_references_and_metrics',
            'audit_consistency','audit_self_assessment_claims','draft_self_assessment',
            'triangulate_masters','simulate_tracer'
        )
    );

-- ---------------------------------------------------------------------
-- 2. 內嵌截圖與圖表原檔密碼學溯源追蹤（ING-05）
-- ---------------------------------------------------------------------
CREATE TABLE embedded_media_object (
    id                   uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    cert_project_id      uuid NOT NULL REFERENCES cert_project(id) ON DELETE CASCADE,
    artifact_version_id  uuid NOT NULL REFERENCES artifact_version(id) ON DELETE CASCADE,
    media_path           text NOT NULL,
    media_sha256         text NOT NULL,
    mime_type            text NOT NULL DEFAULT 'image/png',
    size_bytes           int NOT NULL DEFAULT 0 CHECK (size_bytes >= 0),
    clause_code          text,
    locator              jsonb NOT NULL DEFAULT '{}'::jsonb,
    caption_text         text NOT NULL DEFAULT '',
    source_artifact_id   uuid REFERENCES artifact(id) ON DELETE SET NULL,
    binding_status       text NOT NULL DEFAULT 'unbound_orphan'
                         CHECK (binding_status IN ('unbound_orphan','auto_bound','manual_bound','exempt')),
    created_at           timestamptz NOT NULL DEFAULT now()
);

CREATE INDEX embedded_media_project_sha_idx
    ON embedded_media_object (cert_project_id, media_sha256);

-- ---------------------------------------------------------------------
-- 3. 模擬評鑑委員 Tracer 壓力測試追問（GAUD-04）
-- ---------------------------------------------------------------------
CREATE TABLE tracer_question (
    id                 uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    cert_project_id    uuid NOT NULL REFERENCES cert_project(id) ON DELETE CASCADE,
    journey_stage      text NOT NULL,
    target_role        text NOT NULL CHECK (target_role IN ('physician','case_manager','nurse','pharmacist_dietitian','qc')),
    weakness_trigger   text NOT NULL,
    clause_codes       text[] NOT NULL DEFAULT '{}'::text[],
    question_text      text NOT NULL,
    expected_evidence  text NOT NULL,
    remediation_tip    text NOT NULL,
    citations          jsonb NOT NULL DEFAULT '[]'::jsonb,
    ai_run_id          uuid REFERENCES ai_run(id),
    created_at         timestamptz NOT NULL DEFAULT now()
);

-- ---------------------------------------------------------------------
-- 4. 擴充 v_graph_edge 暴露截圖原檔溯源邊（維持 5 欄相容）
-- ---------------------------------------------------------------------
CREATE OR REPLACE VIEW v_graph_edge AS
    SELECT 'requirement'::text AS src_type, r.parent_id AS src_id,
           'requirement'::text AS dst_type, r.id AS dst_id, 'contains'::text AS relation
      FROM requirement r WHERE r.parent_id IS NOT NULL
UNION ALL
    SELECT 'requirement', c.source_requirement_id, 'requirement', c.target_requirement_id,
           'crosswalk:' || c.relation
      FROM crosswalk c WHERE c.review_status <> 'rejected'
UNION ALL
    SELECT 'requirement', l.from_requirement_id, 'requirement', l.to_requirement_id,
           'lineage:' || l.change_type
      FROM requirement_lineage l
     WHERE l.from_requirement_id IS NOT NULL AND l.to_requirement_id IS NOT NULL
UNION ALL
    SELECT 'requirement', res.requirement_id, 'evidence_spec', res.evidence_spec_id, 'requires_evidence'
      FROM requirement_evidence_spec res
UNION ALL
    SELECT 'artifact', ar.artifact_id, 'requirement', ar.requirement_id, 'addresses'
      FROM artifact_requirement ar WHERE ar.review_status <> 'rejected'
UNION ALL
    SELECT 'artifact', al.from_artifact_id, 'artifact', al.to_artifact_id, al.relation
      FROM artifact_link al WHERE al.review_status <> 'rejected'
UNION ALL
    SELECT 'artifact_version', ei.artifact_version_id, 'evidence_spec', ei.evidence_spec_id, 'evidences'
      FROM evidence_item ei WHERE ei.status <> 'rejected'
UNION ALL
    SELECT 'self_assessment_draft', sac.draft_id, 'artifact', av.artifact_id, 'cites'
      FROM self_assessment_citation sac
      JOIN chunk ch ON ch.id = sac.chunk_id
      JOIN artifact_version av ON av.id = ch.artifact_version_id
UNION ALL
    SELECT 'artifact_version', pr.source_artifact_version_id, 'placeholder_reference', pr.id, 'references_missing'
      FROM placeholder_reference pr
     WHERE pr.status <> 'dismissed' AND pr.source_artifact_version_id IS NOT NULL
UNION ALL
    SELECT 'requirement', req_id, 'placeholder_reference', pr.id, 'blocked_by_missing'
      FROM placeholder_reference pr
      CROSS JOIN LATERAL unnest(pr.referenced_requirement_ids) AS req_id
     WHERE pr.status <> 'dismissed'
UNION ALL
    SELECT 'finding', ai.finding_id, 'action_item', ai.id, 'tracks_mve'
      FROM action_item ai
     WHERE ai.finding_id IS NOT NULL
UNION ALL
    SELECT 'artifact_version', emo.artifact_version_id, 'artifact', emo.source_artifact_id, 'embeds_from_source'
      FROM embedded_media_object emo
     WHERE emo.source_artifact_id IS NOT NULL
       AND emo.binding_status IN ('auto_bound', 'manual_bound');

COMMIT;
