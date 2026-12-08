-- 資料模型冒煙測試：需先套用 migrations 與 seed。任何失敗會 RAISE 並以非零結束。
\set ON_ERROR_STOP on
SET search_path = km, public;

-- 1. 著作權防線：structure_only 框架不得寫入原文
DO $$
BEGIN
    BEGIN
        UPDATE requirement SET body_text = '任何原文'
         WHERE id = '00000000-0000-0000-0012-000000000003';
        RAISE EXCEPTION 'FAIL: structure_only framework accepted body_text';
    EXCEPTION WHEN check_violation THEN
        RAISE NOTICE 'ok: text_policy trigger blocks body_text';
    END;
END $$;

-- 2. 跨框架：同一證據規格同時滿足兩個框架的條款
DO $$
DECLARE n int;
BEGIN
    SELECT count(DISTINCT fv.framework_id) INTO n
      FROM requirement_evidence_spec res
      JOIN requirement r ON r.id = res.requirement_id
      JOIN framework_version fv ON fv.id = r.framework_version_id
     WHERE res.evidence_spec_id = '00000000-0000-0000-0020-000000000001';
    IF n <> 2 THEN RAISE EXCEPTION 'FAIL: expected 2 frameworks, got %', n; END IF;
    RAISE NOTICE 'ok: one evidence spec serves % frameworks', n;
END $$;

-- 3. 關係圖視圖可查詢，且包含 crosswalk 與 evidences 邊
DO $$
DECLARE n int;
BEGIN
    SELECT count(*) INTO n FROM v_graph_edge
     WHERE relation IN ('crosswalk:partial','evidences','requires_evidence','addresses','contains');
    IF n < 5 THEN RAISE EXCEPTION 'FAIL: graph edges too few: %', n; END IF;
    RAISE NOTICE 'ok: v_graph_edge returns % edges', n;
END $$;

-- 4. PDCA：未附驗證證據的改善行動不得標為 verified
DO $$
BEGIN
    BEGIN
        INSERT INTO action_item (tenant_id, title, status)
        VALUES ('00000000-0000-0000-0000-000000000001', 'test', 'verified');
        RAISE EXCEPTION 'FAIL: verified action without evidence accepted';
    EXCEPTION WHEN check_violation THEN
        RAISE NOTICE 'ok: action_item requires verification evidence';
    END;
END $$;

-- 5. pgvector：寫入 1024 維向量並做餘弦相似度查詢
DO $$
DECLARE d float8;
BEGIN
    INSERT INTO chunk (tenant_id, artifact_version_id, seq, text, embedding, embedding_model)
    SELECT '00000000-0000-0000-0000-000000000001', '00000000-0000-0000-0032-000000000002',
           999, 'smoke', array_fill(0.1::real, ARRAY[1024])::vector, 'smoke';
    SELECT embedding <=> array_fill(0.1::real, ARRAY[1024])::vector INTO d
      FROM chunk WHERE seq = 999;
    IF d > 1e-6 THEN RAISE EXCEPTION 'FAIL: cosine distance %', d; END IF;
    DELETE FROM chunk WHERE seq = 999;
    RAISE NOTICE 'ok: pgvector cosine search works';
END $$;

-- 6. v2.1：DEMO-CKD-CERT 具備 39 項基準，且 summary 框架禁止寫入 body_text
DO $$
DECLARE n int;
BEGIN
    SELECT count(*) INTO n
      FROM requirement r
      JOIN framework_version fv ON fv.id = r.framework_version_id
      JOIN framework f ON f.id = fv.framework_id
     WHERE f.code = 'DEMO-CKD-CERT' AND r.kind = 'standard';
    IF n <> 39 THEN
        RAISE EXCEPTION 'FAIL: expected 39 CKD standards, got %', n;
    END IF;

    BEGIN
        UPDATE requirement SET body_text = '任何官方原文'
         WHERE id = '00000000-0000-0000-0102-000000000111';
        RAISE EXCEPTION 'FAIL: summary framework accepted body_text';
    EXCEPTION WHEN check_violation THEN
        RAISE NOTICE 'ok: 39 CKD standards loaded and summary text_policy blocks body_text';
    END;
END $$;

-- 7. v2.1：audit_log 只增不改（UPDATE / DELETE 必遭阻擋）
DO $$
DECLARE log_id bigint;
BEGIN
    INSERT INTO audit_log (tenant_id, actor_kind, action, entity_type)
    VALUES ('00000000-0000-0000-0000-000000000001', 'system', 'smoke_insert', 'cert_project')
    RETURNING id INTO log_id;

    BEGIN
        UPDATE audit_log SET action = 'tampered' WHERE id = log_id;
        RAISE EXCEPTION 'FAIL: audit_log allowed UPDATE';
    EXCEPTION WHEN check_violation THEN
        NULL;
    END;

    BEGIN
        DELETE FROM audit_log WHERE id = log_id;
        RAISE EXCEPTION 'FAIL: audit_log allowed DELETE';
    EXCEPTION WHEN check_violation THEN
        RAISE NOTICE 'ok: audit_log is append-only (UPDATE/DELETE blocked)';
    END;
END $$;

-- 8. v2.1：同一專案同一種交付主檔禁止雙份 is_active_master = true (SSOT)
DO $$
BEGIN
    INSERT INTO artifact (id, tenant_id, kind, title)
    VALUES ('00000000-0000-0000-0201-000000000099',
            '00000000-0000-0000-0000-000000000001', 'report', '重複主檔測試');

    BEGIN
        INSERT INTO project_artifact_role (cert_project_id, artifact_id, deliverable_role, is_active_master)
        VALUES ('00000000-0000-0000-0200-000000000001',
                '00000000-0000-0000-0201-000000000099', 'self_assessment', true);
        RAISE EXCEPTION 'FAIL: duplicate active master accepted';
    EXCEPTION WHEN unique_violation THEN
        RAISE NOTICE 'ok: SSOT singleton enforces single active master per deliverable_role';
    END;

    DELETE FROM artifact WHERE id = '00000000-0000-0000-0201-000000000099';
END $$;

-- 9. v2.1：預評 MVE 驗證完成後自動觸發受影響自評草稿 needs_resync_from_mve = true
DO $$
DECLARE
    resync_flag boolean;
    sync_stat text;
BEGIN
    UPDATE action_item
       SET verification_artifact_version_id = '00000000-0000-0000-0202-000000000003',
           status = 'verified',
           verified_at = now()
     WHERE id = '00000000-0000-0000-0206-000000000001';

    SELECT needs_resync_from_mve INTO resync_flag
      FROM self_assessment_draft
     WHERE id = '00000000-0000-0000-0207-000000000001';

    SELECT sync_draft_status INTO sync_stat
      FROM action_item
     WHERE id = '00000000-0000-0000-0206-000000000001';

    IF resync_flag IS DISTINCT FROM true OR sync_stat <> 'pending_draft_update' THEN
        RAISE EXCEPTION 'FAIL: MVE resync trigger failed (resync=%, sync_stat=%)', resync_flag, sync_stat;
    END IF;
    RAISE NOTICE 'ok: MVE verification flagged affected self_assessment_draft for resync';
END $$;

-- 10. v2.1：v_graph_edge 包含 cites、references_missing、blocked_by_missing（跨多條）與 tracks_mve 邊
DO $$
DECLARE
    n int;
    blocked_cnt int;
BEGIN
    SELECT count(DISTINCT relation) INTO n
      FROM v_graph_edge
     WHERE relation IN ('cites', 'references_missing', 'blocked_by_missing', 'tracks_mve');
    IF n <> 4 THEN
        RAISE EXCEPTION 'FAIL: expected 4 v2 graph edge types, got %', n;
    END IF;

    SELECT count(*) INTO blocked_cnt
      FROM v_graph_edge
     WHERE relation = 'blocked_by_missing'
       AND dst_id = '00000000-0000-0000-0204-000000000001';
    IF blocked_cnt <> 2 THEN
        RAISE EXCEPTION 'FAIL: expected 2 blocked_by_missing edges for multi-clause placeholder, got %', blocked_cnt;
    END IF;
    RAISE NOTICE 'ok: v_graph_edge exposes v2.1 citation, multi-clause placeholder, and MVE edges';
END $$;

-- 11. M2：DEMO-HF-CERT 具備 24 項基準，且 summary 框架禁止寫入 body_text
DO $$
DECLARE n int;
BEGIN
    SELECT count(*) INTO n
      FROM requirement r
      JOIN framework_version fv ON fv.id = r.framework_version_id
      JOIN framework f ON f.id = fv.framework_id
     WHERE f.code = 'DEMO-HF-CERT' AND r.kind = 'standard';
    IF n <> 24 THEN
        RAISE EXCEPTION 'FAIL: expected 24 HF standards, got %', n;
    END IF;

    BEGIN
        UPDATE requirement SET body_text = '任何心衰官方原文'
         WHERE id = '00000000-0000-0000-0302-000000000111';
        RAISE EXCEPTION 'FAIL: summary HF framework accepted body_text';
    EXCEPTION WHEN check_violation THEN
        RAISE NOTICE 'ok: 24 HF standards loaded and summary text_policy blocks body_text';
    END;
END $$;

-- 12. M2：v_graph_edge 暴露內嵌截圖原檔溯源邊 embeds_from_source
DO $$
DECLARE n int;
BEGIN
    SELECT count(*) INTO n FROM v_graph_edge WHERE relation = 'embeds_from_source';
    IF n < 1 THEN
        RAISE EXCEPTION 'FAIL: expected >=1 embeds_from_source edge, got %', n;
    END IF;
    RAISE NOTICE 'ok: v_graph_edge exposes % embeds_from_source edges', n;
END $$;

-- 13. M2：ai_run 接受 simulate_tracer 與 triangulate_masters 任務類型
DO $$
DECLARE r1 uuid := gen_random_uuid();
        r2 uuid := gen_random_uuid();
BEGIN
    INSERT INTO ai_run (id, tenant_id, task, model_provider, model_name, input_sha256, output, status)
    VALUES
      (r1, '00000000-0000-0000-0000-000000000001', 'simulate_tracer', 'deterministic', 'local', 'abc', '{}'::jsonb, 'ok'),
      (r2, '00000000-0000-0000-0000-000000000001', 'triangulate_masters', 'deterministic', 'local', 'def', '{}'::jsonb, 'ok');
    DELETE FROM ai_run WHERE id IN (r1, r2);
    RAISE NOTICE 'ok: ai_run accepts simulate_tracer and triangulate_masters';
END $$;

\echo 'ALL SMOKE TESTS PASSED'
