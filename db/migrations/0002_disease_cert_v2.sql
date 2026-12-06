-- =====================================================================
-- 0002_disease_cert_v2.sql
-- v2 單一疾病認證（腎臟病 CKD）Graph 稽核與 Word 自評表引擎擴充模型
--
-- 依據：
--   - ADR-0024（產品聚焦單一疾病認證 Graph 引擎）
--   - AIKM-DES-002 v0.2（docs/03-design/data-model-v2-disease-cert.md）
--   - AIKM-REQ-002 v1.0（CERT-01/02/04、ING-01/02/04/05、GRP-01~05、
--                        GAUD-01~04、SA-01~06、AISV-01~03、NFRV-01~03）
-- 原則：不修改 0001_knowledge_core.sql，直接復用其核心表並透過擴充補強防護。
-- =====================================================================

BEGIN;
SET search_path = km, public;

-- ---------------------------------------------------------------------
-- 0. 擴充 0001 核心表之 CHECK 約束與隔離欄位（相容既有 0001_demo.sql）
-- ---------------------------------------------------------------------
ALTER TABLE ai_run DROP CONSTRAINT IF EXISTS ai_run_task_check;
ALTER TABLE ai_run ADD CONSTRAINT ai_run_task_check
    CHECK (task IN (
        'embed','classify','completeness','consistency',
        'crosswalk','gap','change_impact','extract',
        'profile_doc','place_in_framework','link_documents',
        'audit_consistency','mock_surveyor_qa','draft_self_assessment'
    ));

ALTER TABLE artifact_link DROP CONSTRAINT IF EXISTS artifact_link_relation_check;
ALTER TABLE artifact_link ADD CONSTRAINT artifact_link_relation_check
    CHECK (relation IN ('cites','implements','supersedes','uses_form','evidences','improves'));

ALTER TABLE human_review DROP CONSTRAINT IF EXISTS human_review_subject_type_check;
ALTER TABLE human_review ADD CONSTRAINT human_review_subject_type_check
    CHECK (subject_type IN (
        'evidence_item','element_check','finding',
        'crosswalk','change_impact','artifact_requirement',
        'doc_profile','graph_citation','self_assessment_draft'
    ));

-- NFRV-02：audit_log 只增不改，於資料庫層阻擋任何 UPDATE 與 DELETE
CREATE OR REPLACE FUNCTION prevent_audit_log_mutation() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    RAISE EXCEPTION 'audit_log is append-only; % is forbidden (NFRV-02)', TG_OP
        USING ERRCODE = 'restrict_violation';
END $$;

DROP TRIGGER IF EXISTS audit_log_immutable ON audit_log;
CREATE TRIGGER audit_log_immutable
    BEFORE UPDATE OR DELETE ON audit_log
    FOR EACH STATEMENT EXECUTE FUNCTION prevent_audit_log_mutation();

-- ---------------------------------------------------------------------
-- 1. 認證專案工作區、成員與跨職類免登入簡易收件連結
-- ---------------------------------------------------------------------
CREATE TABLE cert_project (
    id                    uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id             uuid NOT NULL REFERENCES tenant(id),
    framework_version_id  uuid NOT NULL REFERENCES framework_version(id),
    disease_code          text NOT NULL,
    name                  text NOT NULL,
    eval_period_start     date NOT NULL,
    eval_period_end       date NOT NULL,
    team_whitelist        jsonb NOT NULL DEFAULT '[]'::jsonb,
    default_template_id   uuid,
    status                text NOT NULL DEFAULT 'active'
                          CHECK (status IN ('draft','active','submitted','archived')),
    created_at            timestamptz NOT NULL DEFAULT now(),
    CHECK (eval_period_end >= eval_period_start)
);
CREATE INDEX cert_project_tenant_idx ON cert_project(tenant_id, disease_code);

CREATE TABLE cert_project_member (
    project_id     uuid NOT NULL REFERENCES cert_project(id) ON DELETE CASCADE,
    person_id      uuid NOT NULL REFERENCES person(id),
    member_role    text NOT NULL
                   CHECK (member_role IN ('physician','case_manager','qc','admin','collaborator')),
    password_hash  text,
    created_at     timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (project_id, person_id)
);

-- ING-05：跨職類免複雜登入之簡易收件連結
CREATE TABLE project_upload_link (
    id                uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    project_id        uuid NOT NULL REFERENCES cert_project(id) ON DELETE CASCADE,
    token_hash        text NOT NULL UNIQUE,
    label             text NOT NULL,
    contributor_role  text NOT NULL,
    created_by        uuid REFERENCES person(id),
    expires_at        timestamptz,
    is_active         boolean NOT NULL DEFAULT true,
    created_at        timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX project_upload_link_proj_idx ON project_upload_link(project_id, is_active);

-- ---------------------------------------------------------------------
-- 2. 自撰條款評核重點與常見佐證指引（與官方原文分離以守住 ADR-0003）
-- ---------------------------------------------------------------------
CREATE TABLE requirement_guide (
    id                  uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    requirement_id      uuid NOT NULL UNIQUE REFERENCES requirement(id) ON DELETE CASCADE,
    criteria_guide      text NOT NULL,
    typical_evidence    jsonb NOT NULL DEFAULT '[]'::jsonb,
    pdca_expectations   jsonb NOT NULL DEFAULT '[]'::jsonb,
    default_word_limit  int NOT NULL DEFAULT 500 CHECK (default_word_limit > 0),
    created_at          timestamptz NOT NULL DEFAULT now()
);

-- ---------------------------------------------------------------------
-- 3. 文件定性、版本生命週期、掃描頁狀態與統一佐證主編號
-- ---------------------------------------------------------------------
CREATE TABLE doc_profile (
    id                      uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    cert_project_id         uuid NOT NULL REFERENCES cert_project(id) ON DELETE CASCADE,
    artifact_version_id     uuid NOT NULL REFERENCES artifact_version(id) ON DELETE CASCADE,
    pdca_role               text NOT NULL DEFAULT 'P'
                            CHECK (pdca_role IN ('P','D','C','A','unclassified')),
    care_stage              text,
    period_label            text,
    version_lifecycle       text NOT NULL DEFAULT 'active'
                            CHECK (version_lifecycle IN ('active','historical','draft')),
    supersedes_artifact_id  uuid REFERENCES artifact(id),
    has_image_only_pages    boolean NOT NULL DEFAULT false,
    image_page_numbers      jsonb NOT NULL DEFAULT '[]'::jsonb,
    ocr_status              text NOT NULL DEFAULT 'not_needed'
                            CHECK (ocr_status IN ('not_needed','ocr_done','needs_manual_summary','manual_summarized')),
    contributor_role        text,
    upload_link_id          uuid REFERENCES project_upload_link(id),
    primary_evidence_code   text,
    summary                 text,
    pii_masked_count        int NOT NULL DEFAULT 0 CHECK (pii_masked_count >= 0),
    review_status           text NOT NULL DEFAULT 'pending'
                            CHECK (review_status IN ('pending','accepted','rejected')),
    ai_run_id               uuid REFERENCES ai_run(id),
    created_at              timestamptz NOT NULL DEFAULT now(),
    UNIQUE (cert_project_id, artifact_version_id)
);

CREATE UNIQUE INDEX doc_profile_project_ev_code_uidx
    ON doc_profile(cert_project_id, primary_evidence_code)
    WHERE primary_evidence_code IS NOT NULL;
CREATE INDEX doc_profile_project_lifecycle_idx
    ON doc_profile(cert_project_id, version_lifecycle, pdca_role);

-- 補強 artifact_link 與 artifact_requirement 的多專案隔離與批次人審欄位
ALTER TABLE artifact_link
    ADD COLUMN IF NOT EXISTS cert_project_id uuid REFERENCES cert_project(id) ON DELETE CASCADE,
    ADD COLUMN IF NOT EXISTS confidence numeric(4,3) CHECK (confidence BETWEEN 0 AND 1),
    ADD COLUMN IF NOT EXISTS origin text NOT NULL DEFAULT 'manual' CHECK (origin IN ('manual','ai')),
    ADD COLUMN IF NOT EXISTS review_status text NOT NULL DEFAULT 'pending' CHECK (review_status IN ('pending','accepted','rejected'));

ALTER TABLE artifact_requirement
    ADD COLUMN IF NOT EXISTS cert_project_id uuid REFERENCES cert_project(id) ON DELETE CASCADE,
    ADD COLUMN IF NOT EXISTS confidence numeric(4,3) CHECK (confidence BETWEEN 0 AND 1),
    ADD COLUMN IF NOT EXISTS coverage_level text CHECK (coverage_level IN ('full','partial')),
    ADD COLUMN IF NOT EXISTS batch_reviewed_by uuid REFERENCES person(id),
    ADD COLUMN IF NOT EXISTS batch_reviewed_at timestamptz;

-- ---------------------------------------------------------------------
-- 4. 細粒度圖譜出處與信心批次確認（GRP-02/03/04）
-- ---------------------------------------------------------------------
CREATE TABLE graph_citation (
    id                     uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    cert_project_id        uuid NOT NULL REFERENCES cert_project(id) ON DELETE CASCADE,
    edge_type              text NOT NULL CHECK (edge_type IN ('artifact_requirement','artifact_link')),
    source_artifact_id     uuid NOT NULL REFERENCES artifact(id),
    target_requirement_id  uuid REFERENCES requirement(id),
    target_artifact_id     uuid REFERENCES artifact(id),
    chunk_id               uuid REFERENCES chunk(id),
    page_or_slide          int CHECK (page_or_slide IS NULL OR page_or_slide > 0),
    quote                  text NOT NULL,
    coverage_level         text CHECK (coverage_level IN ('full','partial')),
    confidence             numeric(4,3) NOT NULL DEFAULT 0.000 CHECK (confidence BETWEEN 0 AND 1),
    review_status          text NOT NULL DEFAULT 'pending'
                           CHECK (review_status IN ('pending','accepted','rejected')),
    batch_reviewed_by      uuid REFERENCES person(id),
    batch_reviewed_at      timestamptz,
    ai_run_id              uuid REFERENCES ai_run(id),
    created_at             timestamptz NOT NULL DEFAULT now(),
    CHECK (
        (edge_type = 'artifact_requirement' AND target_requirement_id IS NOT NULL) OR
        (edge_type = 'artifact_link' AND target_artifact_id IS NOT NULL)
    )
);
CREATE INDEX graph_citation_project_conf_idx
    ON graph_citation(cert_project_id, review_status, confidence DESC);

-- ---------------------------------------------------------------------
-- 5. Word 自評表範本、草稿局部 Diff、出處索引（1秒調閱）與委員模擬追問
-- ---------------------------------------------------------------------
CREATE TABLE self_assessment_template (
    id                  uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    cert_project_id     uuid NOT NULL REFERENCES cert_project(id) ON DELETE CASCADE,
    name                text NOT NULL,
    is_builtin_default  boolean NOT NULL DEFAULT false,
    storage_path        text,
    column_mapping      jsonb NOT NULL DEFAULT '{}'::jsonb,
    created_at          timestamptz NOT NULL DEFAULT now()
);

ALTER TABLE cert_project
    ADD CONSTRAINT cert_project_default_template_fk
    FOREIGN KEY (default_template_id) REFERENCES self_assessment_template(id);

CREATE TABLE self_assessment_draft (
    id                        uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    cert_project_id           uuid NOT NULL REFERENCES cert_project(id) ON DELETE CASCADE,
    requirement_id            uuid NOT NULL REFERENCES requirement(id),
    template_id               uuid REFERENCES self_assessment_template(id),
    version_no                int NOT NULL DEFAULT 1 CHECK (version_no > 0),
    draft_markdown            text NOT NULL,
    self_rating_grade         text,
    self_rating_rationale     text,
    word_limit                int NOT NULL DEFAULT 500 CHECK (word_limit > 0),
    human_locked_spans        jsonb NOT NULL DEFAULT '[]'::jsonb,
    pending_patch_diff        jsonb,
    missing_evidence_markers  jsonb NOT NULL DEFAULT '[]'::jsonb,
    human_status              text NOT NULL DEFAULT 'draft'
                              CHECK (human_status IN ('draft','reviewing','finalized')),
    ai_run_id                 uuid REFERENCES ai_run(id),
    updated_by                uuid REFERENCES person(id),
    updated_at                timestamptz NOT NULL DEFAULT now(),
    UNIQUE (cert_project_id, requirement_id, version_no)
);

-- SA-06：實地訪查唯讀 1 秒原頁直跳索引表
CREATE TABLE self_assessment_citation (
    id                   uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    draft_id             uuid NOT NULL REFERENCES self_assessment_draft(id) ON DELETE CASCADE,
    chunk_id             uuid REFERENCES chunk(id),
    artifact_version_id  uuid NOT NULL REFERENCES artifact_version(id),
    evidence_code        text NOT NULL,
    page_or_slide        int CHECK (page_or_slide IS NULL OR page_or_slide > 0),
    quote                text NOT NULL,
    created_at           timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX sa_citation_draft_code_idx
    ON self_assessment_citation(draft_id, evidence_code, page_or_slide);

-- GAUD-04（M1 輕量版）：每條 3 題模擬委員現場追問與建議應答
CREATE TABLE surveyor_qa_item (
    id                  uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    cert_project_id     uuid NOT NULL REFERENCES cert_project(id) ON DELETE CASCADE,
    requirement_id      uuid NOT NULL REFERENCES requirement(id),
    question_no         int NOT NULL CHECK (question_no > 0),
    question            text NOT NULL,
    weakness_basis      text,
    suggested_response  text NOT NULL,
    source_citations    jsonb NOT NULL DEFAULT '[]'::jsonb,
    ai_run_id           uuid REFERENCES ai_run(id),
    created_at          timestamptz NOT NULL DEFAULT now(),
    UNIQUE (cert_project_id, requirement_id, question_no)
);

-- ---------------------------------------------------------------------
-- 6. 擴充圖譜視圖 v_graph_edge：加入自評引用邊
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
    SELECT 'self_assessment_draft', sac.draft_id, 'artifact_version', sac.artifact_version_id, 'cites'
      FROM self_assessment_citation sac;

COMMIT;
