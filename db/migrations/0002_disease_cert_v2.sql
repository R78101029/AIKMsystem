-- =====================================================================
-- 0002_disease_cert_v2.sql
-- 單一疾病認證（v2.1）資料底座遷移腳本
-- 依據：ADR-0024、ADR-0025、docs/03-design/data-model-v2-disease-cert.md (v0.2)
-- 原則：不修改 0001_knowledge_core.sql，所有擴充以增量遷移與觸發器完成。
-- =====================================================================

BEGIN;

SET search_path = km, public;

-- ---------------------------------------------------------------------
-- 1. 認證專案工作區與專科團隊（CERT-01、CERT-04）
-- ---------------------------------------------------------------------
CREATE TABLE cert_project (
    id                      uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id               uuid NOT NULL REFERENCES tenant(id),
    framework_version_id    uuid NOT NULL REFERENCES framework_version(id),
    disease_code            text NOT NULL,
    code                    text NOT NULL,
    name                    text NOT NULL,
    data_cutoff_label       text,
    institutional_profile   jsonb NOT NULL DEFAULT '{}'::jsonb,
    page_limit_per_clause   int NOT NULL DEFAULT 2 CHECK (page_limit_per_clause > 0),
    status                  text NOT NULL DEFAULT 'active'
                            CHECK (status IN ('draft','active','archived')),
    created_at              timestamptz NOT NULL DEFAULT now(),
    UNIQUE (tenant_id, code)
);

CREATE TABLE cert_project_member (
    cert_project_id  uuid NOT NULL REFERENCES cert_project(id) ON DELETE CASCADE,
    person_id        uuid NOT NULL REFERENCES person(id),
    project_role     text NOT NULL CHECK (project_role IN ('physician','case_manager','qc','admin')),
    joined_at        timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (cert_project_id, person_id)
);

-- 自撰評核重點指引（與官方原文分離，守住 ADR-0003）
CREATE TABLE requirement_guide (
    requirement_id          uuid PRIMARY KEY REFERENCES requirement(id) ON DELETE CASCADE,
    criteria_guide          text NOT NULL,
    typical_evidence        jsonb NOT NULL DEFAULT '[]'::jsonb,
    expected_pdca           text[] NOT NULL DEFAULT '{}'::text[],
    expected_care_settings  text[] NOT NULL DEFAULT '{}'::text[],
    cross_check_hints       jsonb NOT NULL DEFAULT '[]'::jsonb,
    updated_at              timestamptz NOT NULL DEFAULT now()
);

-- ---------------------------------------------------------------------
-- 2. 擴充 0001 核心表約束與欄位（不修改 0001 檔案）
-- ---------------------------------------------------------------------
-- 安全移除既有 CHECK 約束並重建（避免自動命名差異）
DO $$
DECLARE
    c record;
BEGIN
    FOR c IN
        SELECT conname, conrelid::regclass AS tbl
          FROM pg_constraint
         WHERE contype = 'c'
           AND connamespace = 'km'::regnamespace
           AND (
                (conrelid = 'km.ai_run'::regclass AND pg_get_constraintdef(oid) LIKE '%task%')
             OR (conrelid = 'km.artifact_link'::regclass AND pg_get_constraintdef(oid) LIKE '%relation%')
             OR (conrelid = 'km.finding'::regclass AND pg_get_constraintdef(oid) LIKE '%kind%')
             OR (conrelid = 'km.action_item'::regclass AND pg_get_constraintdef(oid) LIKE '%verification_evidence_id%')
             OR (conrelid = 'km.human_review'::regclass AND pg_get_constraintdef(oid) LIKE '%subject_type%')
           )
    LOOP
        EXECUTE format('ALTER TABLE %s DROP CONSTRAINT %I', c.tbl, c.conname);
    END LOOP;
END $$;

ALTER TABLE ai_run
    ADD CONSTRAINT ai_run_task_check CHECK (
        task IN (
            'embed','classify','completeness','consistency','crosswalk','gap','change_impact','extract',
            'profile_doc','place_in_framework','link_documents','extract_references_and_metrics',
            'audit_consistency','audit_self_assessment_claims','draft_self_assessment'
        )
    );

ALTER TABLE artifact_link
    ADD COLUMN id uuid NOT NULL DEFAULT gen_random_uuid() UNIQUE,
    ADD COLUMN cert_project_id uuid REFERENCES cert_project(id) ON DELETE CASCADE,
    ADD COLUMN origin text NOT NULL DEFAULT 'manual' CHECK (origin IN ('manual','ai')),
    ADD COLUMN review_status text NOT NULL DEFAULT 'pending' CHECK (review_status IN ('pending','accepted','rejected')),
    ADD CONSTRAINT artifact_link_relation_check CHECK (
        relation IN ('cites','implements','supersedes','uses_form','evidences','improves')
    );

ALTER TABLE artifact_requirement
    ADD COLUMN id uuid NOT NULL DEFAULT gen_random_uuid() UNIQUE,
    ADD COLUMN cert_project_id uuid REFERENCES cert_project(id) ON DELETE CASCADE;

ALTER TABLE finding
    ADD COLUMN cert_project_id uuid REFERENCES cert_project(id) ON DELETE CASCADE,
    ADD COLUMN source_type text NOT NULL DEFAULT 'ai_audit'
        CHECK (source_type IN ('ai_audit','previous_cert','presurvey')),
    ADD COLUMN affected_requirement_ids uuid[] NOT NULL DEFAULT '{}'::uuid[],
    ADD CONSTRAINT finding_kind_check CHECK (
        kind IN ('consistency','completeness','gap','change_impact','ledger_conflict','symmetry_gap','external_review')
    );

ALTER TABLE action_item
    ADD COLUMN cert_project_id uuid REFERENCES cert_project(id) ON DELETE CASCADE,
    ADD COLUMN mve_spec text,
    ADD COLUMN verification_artifact_version_id uuid REFERENCES artifact_version(id),
    ADD COLUMN sync_draft_status text NOT NULL DEFAULT 'none'
        CHECK (sync_draft_status IN ('none','pending_draft_update','synced')),
    ADD CONSTRAINT action_item_verified_evidence_check CHECK (
        status <> 'verified'
        OR verification_evidence_id IS NOT NULL
        OR verification_artifact_version_id IS NOT NULL
    );

ALTER TABLE human_review
    ADD CONSTRAINT human_review_subject_type_check CHECK (
        subject_type IN (
            'evidence_item','element_check','finding','crosswalk','change_impact','artifact_requirement',
            'doc_profile','artifact_link','placeholder_reference','metric_fact_entry','self_assessment_draft'
        )
    );

-- ---------------------------------------------------------------------
-- 3. 專案文件角色與 SSOT 鎖定（ING-01）
-- ---------------------------------------------------------------------
CREATE TABLE project_artifact_role (
    id                   uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    cert_project_id      uuid NOT NULL REFERENCES cert_project(id) ON DELETE CASCADE,
    artifact_id          uuid NOT NULL REFERENCES artifact(id) ON DELETE CASCADE,
    deliverable_role     text NOT NULL
                         CHECK (deliverable_role IN ('self_assessment','plan','presentation','sop_registry','evidence')),
    is_active_master     boolean NOT NULL DEFAULT false,
    content_fingerprint  text,
    created_at           timestamptz NOT NULL DEFAULT now(),
    UNIQUE (cert_project_id, artifact_id)
);

-- 強制同一認證專案中，每種交付主檔同一時間只能有一份現行主檔 (SSOT)
CREATE UNIQUE INDEX project_active_master_singleton_idx
    ON project_artifact_role (cert_project_id, deliverable_role)
    WHERE is_active_master = true
      AND deliverable_role IN ('self_assessment','plan','presentation','sop_registry');

-- ---------------------------------------------------------------------
-- 4. 文件定性、頁碼出處與雙向佔位節點（GRP-01～06）
-- ---------------------------------------------------------------------
CREATE TABLE doc_profile (
    id                              uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    cert_project_id                 uuid NOT NULL REFERENCES cert_project(id) ON DELETE CASCADE,
    artifact_version_id             uuid NOT NULL REFERENCES artifact_version(id) ON DELETE CASCADE,
    pdca_role                       text NOT NULL CHECK (pdca_role IN ('P','D','C','A')),
    care_stage                      text,
    care_settings                   text[] NOT NULL DEFAULT '{}'::text[],
    period_label                    text,
    last_substantive_revision_date  date,
    summary                         text,
    pii_masked_count                int NOT NULL DEFAULT 0 CHECK (pii_masked_count >= 0),
    review_status                   text NOT NULL DEFAULT 'pending'
                                    CHECK (review_status IN ('pending','accepted','rejected')),
    ai_run_id                       uuid REFERENCES ai_run(id),
    reviewed_by                     uuid REFERENCES person(id),
    reviewed_at                     timestamptz,
    created_at                      timestamptz NOT NULL DEFAULT now(),
    UNIQUE (cert_project_id, artifact_version_id)
);

CREATE TABLE graph_citation (
    id              uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    cert_project_id uuid NOT NULL REFERENCES cert_project(id) ON DELETE CASCADE,
    edge_type       text NOT NULL CHECK (edge_type IN ('artifact_requirement','artifact_link')),
    edge_id         uuid NOT NULL,
    chunk_id        uuid NOT NULL REFERENCES chunk(id) ON DELETE CASCADE,
    page_or_slide   text,
    quote           text NOT NULL,
    coverage_level  text NOT NULL DEFAULT 'partial' CHECK (coverage_level IN ('full','partial')),
    created_at      timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX graph_citation_edge_idx ON graph_citation (edge_type, edge_id);

-- 雙向建圖：未命中的外部 SOP 編號、辦法與會議/演練日期佔位節點（GRP-06）
CREATE TABLE placeholder_reference (
    id                          uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    cert_project_id             uuid NOT NULL REFERENCES cert_project(id) ON DELETE CASCADE,
    source_artifact_version_id  uuid REFERENCES artifact_version(id) ON DELETE SET NULL,
    source_chunk_id             uuid REFERENCES chunk(id) ON DELETE SET NULL,
    referenced_requirement_ids  uuid[] NOT NULL DEFAULT '{}'::uuid[],
    ref_kind                    text NOT NULL
                                CHECK (ref_kind IN ('sop_code','policy','meeting_date','drill_date','figure')),
    ref_key                     text NOT NULL,
    inferred_owner_unit         text,
    resolved_artifact_id        uuid REFERENCES artifact(id) ON DELETE SET NULL,
    status                      text NOT NULL DEFAULT 'missing'
                                CHECK (status IN ('missing','requested','resolved','dismissed')),
    created_at                  timestamptz NOT NULL DEFAULT now(),
    UNIQUE (cert_project_id, ref_kind, ref_key)
);
CREATE INDEX placeholder_ref_reqs_gin_idx ON placeholder_reference USING gin (referenced_requirement_ids);

-- ---------------------------------------------------------------------
-- 5. 標準事實與指標帳本（GAUD-05 / M2 GAUD-06）
-- ---------------------------------------------------------------------
CREATE TABLE metric_fact_entry (
    id                   uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    cert_project_id      uuid NOT NULL REFERENCES cert_project(id) ON DELETE CASCADE,
    artifact_version_id  uuid NOT NULL REFERENCES artifact_version(id) ON DELETE CASCADE,
    requirement_id       uuid REFERENCES requirement(id) ON DELETE SET NULL,
    chunk_id             uuid REFERENCES chunk(id) ON DELETE SET NULL,
    fact_category        text NOT NULL
                         CHECK (fact_category IN ('staffing','capacity','volume','indicator','threshold','cutoff')),
    metric_key           text NOT NULL,
    care_setting         text,
    numerator            numeric,
    denominator          numeric,
    value_numeric        numeric,
    value_text           text,
    unit                 text,
    threshold_text       text,
    period_label         text,
    arithmetic_valid     boolean,
    review_status        text NOT NULL DEFAULT 'pending'
                         CHECK (review_status IN ('pending','accepted','rejected')),
    ai_run_id            uuid REFERENCES ai_run(id),
    created_at           timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX metric_fact_project_key_idx ON metric_fact_entry (cert_project_id, metric_key);

-- ---------------------------------------------------------------------
-- 6. 雙模式 Word 自評表與佐證引用（SA-01～SA-05）
-- ---------------------------------------------------------------------
CREATE TABLE self_assessment_template (
    id                   uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    cert_project_id      uuid NOT NULL REFERENCES cert_project(id) ON DELETE CASCADE,
    artifact_version_id  uuid REFERENCES artifact_version(id) ON DELETE SET NULL,
    name                 text NOT NULL,
    clause_mapping       jsonb NOT NULL DEFAULT '{}'::jsonb,
    created_at           timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE self_assessment_draft (
    id                        uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    cert_project_id           uuid NOT NULL REFERENCES cert_project(id) ON DELETE CASCADE,
    template_id               uuid REFERENCES self_assessment_template(id) ON DELETE SET NULL,
    requirement_id            uuid NOT NULL REFERENCES requirement(id),
    mode                      text NOT NULL DEFAULT 'from_blank'
                              CHECK (mode IN ('from_blank','incremental_revise')),
    row_index                 int,
    cell_locator              jsonb NOT NULL DEFAULT '{}'::jsonb,
    baseline_text             text,
    draft_text                text NOT NULL DEFAULT '',
    missing_evidence_markers  jsonb NOT NULL DEFAULT '[]'::jsonb,
    rendered_page_count       numeric(4,2),
    layout_gate_status        text NOT NULL DEFAULT 'pending'
                              CHECK (layout_gate_status IN ('pending','pass','over_limit','has_comments')),
    needs_resync_from_mve     boolean NOT NULL DEFAULT false,
    human_status              text NOT NULL DEFAULT 'draft'
                              CHECK (human_status IN ('draft','in_review','approved','exported')),
    export_version            int NOT NULL DEFAULT 0,
    ai_run_id                 uuid REFERENCES ai_run(id),
    reviewed_by               uuid REFERENCES person(id),
    reviewed_at               timestamptz,
    updated_at                timestamptz NOT NULL DEFAULT now(),
    UNIQUE (cert_project_id, requirement_id)
);

CREATE TABLE self_assessment_citation (
    id              uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    draft_id        uuid NOT NULL REFERENCES self_assessment_draft(id) ON DELETE CASCADE,
    chunk_id        uuid NOT NULL REFERENCES chunk(id) ON DELETE CASCADE,
    citation_label  text NOT NULL,
    page_or_slide   text,
    quote_excerpt   text,
    created_at      timestamptz NOT NULL DEFAULT now()
);

-- ---------------------------------------------------------------------
-- 7. 資料庫層合規與閉環觸發器（NFRV-02、GAUD-07）
-- ---------------------------------------------------------------------
-- 7.1 audit_log 只增不改防護
CREATE FUNCTION prevent_audit_log_mutation() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    RAISE EXCEPTION 'audit_log is append-only (% is forbidden)', TG_OP
        USING ERRCODE = 'check_violation';
END $$;

CREATE TRIGGER audit_log_immutable
    BEFORE UPDATE OR DELETE ON audit_log
    FOR EACH ROW EXECUTE FUNCTION prevent_audit_log_mutation();

-- 7.2 預評 MVE 改善驗證後，標記待同步自評草稿
CREATE FUNCTION mark_mve_sync_pending() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    IF NEW.status IN ('done','verified')
       AND OLD.status IS DISTINCT FROM NEW.status
       AND NEW.finding_id IS NOT NULL THEN
        IF EXISTS (
            SELECT 1 FROM finding f
             WHERE f.id = NEW.finding_id
               AND cardinality(f.affected_requirement_ids) > 0
        ) THEN
            NEW.sync_draft_status := 'pending_draft_update';
        END IF;
    END IF;
    RETURN NEW;
END $$;

CREATE TRIGGER action_item_mve_before_update
    BEFORE UPDATE OF status, verification_evidence_id, verification_artifact_version_id ON action_item
    FOR EACH ROW EXECUTE FUNCTION mark_mve_sync_pending();

CREATE FUNCTION propagate_mve_resync_to_drafts() RETURNS trigger
LANGUAGE plpgsql AS $$
DECLARE
    target_project_id uuid;
    req_ids uuid[];
BEGIN
    IF NEW.status IN ('done','verified')
       AND OLD.status IS DISTINCT FROM NEW.status
       AND NEW.finding_id IS NOT NULL THEN
        SELECT COALESCE(NEW.cert_project_id, f.cert_project_id), f.affected_requirement_ids
          INTO target_project_id, req_ids
          FROM finding f
         WHERE f.id = NEW.finding_id;

        IF target_project_id IS NOT NULL AND req_ids IS NOT NULL AND cardinality(req_ids) > 0 THEN
            UPDATE self_assessment_draft
               SET needs_resync_from_mve = true,
                   updated_at = now()
             WHERE cert_project_id = target_project_id
               AND requirement_id = ANY(req_ids);
        END IF;
    END IF;
    RETURN NEW;
END $$;

CREATE TRIGGER action_item_mve_resync_drafts
    AFTER UPDATE OF status, verification_evidence_id, verification_artifact_version_id ON action_item
    FOR EACH ROW EXECUTE FUNCTION propagate_mve_resync_to_drafts();

-- ---------------------------------------------------------------------
-- 8. 擴充圖譜邊視圖 v_graph_edge（維持既有 5 欄相容性）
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
     WHERE ai.finding_id IS NOT NULL;

COMMIT;
