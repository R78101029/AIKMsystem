# 資料模型設計 v2：疾病認證 Graph 與自評引擎

| 項目 | 內容 |
|---|---|
| 文件編號 | AIKM-DES-002 |
| 版次 | 0.2 |
| 狀態 | 草稿（現行活躍設計，對應 AIKM-REQ-002 v1.1-draft） |
| 日期 | 2026-12-06 |
| 依據 | [ADR-0024](../adr/0024-pivot-single-disease-cert-graph-engine.md)；[ADR-0025](../adr/0025-dual-mode-bidirectional-graph-and-ledger.md)；[architecture-v2-disease-cert.md](../02-architecture/architecture-v2-disease-cert.md) |

> 原全院版資料模型待修清單（[data-model.md](data-model.md)）轉列長期願景。本設計**不修改 [`0001_knowledge_core.sql`](../../db/migrations/0001_knowledge_core.sql)**，而是直接復用其核心表，並於 Sprint 1 新增 `db/migrations/0002_disease_cert_v2.sql`。

## 1. 直接復用 `0001_knowledge_core.sql` 之核心表（無須重造）

| 既有資料表 | 在 v2.1 疾病認證引擎的用途 |
|---|---|
| `framework`、`framework_version`、`requirement` | 儲存疾病認證框架與 39 條款樹，完整保留 `enforce_requirement_text_policy()` 著作權觸發器防線 |
| `artifact`、`artifact_version`、`chunk` | 邏輯文件、不可覆寫版本（SHA-256）、帶 `locator`（頁碼／投影片／表格位置）與 `vector(1024)` 切段 |
| `artifact_link`、`artifact_requirement` | 文件間 `P ↔ D ↔ C ↔ A` 連線，以及文件與條款的反推定位連線（帶 `origin` 與 `review_status`） |
| `finding` | 儲存圖譜一致性稽核發現、跨條文帳本矛盾，以及匯入之前次認證／預評意見（見第 2 節擴充） |
| `action_item` | 改善行動追蹤，支援預評最短可交物（`MVE`）與受影響條款連動（見第 2 節擴充） |
| `prompt_template`、`ai_run`、`human_review` | 提示詞版本、每次模型呼叫完整留痕、人審微調與回流 |
| `golden_case`、`golden_eval` | 腎臟病認證黃金測試集與回歸評測結果 |
| `audit_log` | 不可竄改操作軌跡（`0002` 將補上資料庫層禁止 UPDATE／DELETE 保護） |
| `v_graph_edge` | 統一圖譜邊視圖（`0002` 擴充納入自評引用邊、佔位引用邊與 MVE 關聯） |

## 2. 將於 `0002_disease_cert_v2.sql` 新增與擴充之資料結構

### 2.1 新增核心資料表（共 7 組）

| 資料表 | 用途與關鍵欄位 | 對應需求 |
|---|---|---|
| `cert_project`、`cert_project_member` | 認證專案工作區（`id`、`tenant_id`、`framework_version_id`、`disease_code`、`name`、`data_cutoff_label`［統計截止點］、`institutional_profile jsonb`［服務邊界與場域清單］、`page_limit_per_clause`［預設 2］、`status`）與專科團隊成員（`physician`／`case_manager`／`qc`） | `CERT-01`、`CERT-04` |
| `requirement_guide` | 自撰條款評核重點與常見佐證指引（`requirement_id`、`criteria_guide`、`typical_evidence`、`expected_pdca`、`expected_care_settings`、`cross_check_hints`），與官方原文分離以守住 ADR-0003 | `CERT-02` |
| `project_artifact_role` | 綁定文件於專案內之角色（`cert_project_id`、`artifact_id`、`deliverable_role`［`self_assessment`／`plan`／`presentation`／`sop_registry`／`evidence`］、`is_active_master`［SSOT 現行主檔鎖定］、`content_fingerprint`［純文字雜湊供實質 Diff 偵測］） | `ING-01`、`GAUD-06`（M2） |
| `doc_profile` | LLM 文件定性結果（`artifact_version_id`、`cert_project_id`、`pdca_role`［`P`/`D`/`C`/`A`］、`care_stage`、`care_settings text[]`［門診／HD／PD／病房／重症］、`period_label`、`last_substantive_revision_date`、`summary`、`pii_masked_count`、`review_status`、`ai_run_id`） | `GRP-01`、`ING-04` |
| `graph_citation` | 補強 `artifact_requirement` 與 `artifact_link` 之細粒度頁碼出處（`edge_type`、`edge_id`、`chunk_id`、`page_or_slide`、`quote`、`coverage_level`［`full`/`partial`］） | `GRP-02`、`GRP-03` |
| `placeholder_reference` | 雙向建圖之懸空引用待索取節點（`cert_project_id`、`source_artifact_version_id`、`source_chunk_id`、`referenced_requirement_ids uuid[]`［支援單一缺件跨多條引用］、`ref_kind`［`sop_code`/`policy`/`meeting_date`/`drill_date`/`figure`］、`ref_key`、`inferred_owner_unit`［依前綴推論權責單位］、`resolved_artifact_id`、`status`［`missing`/`requested`/`resolved`/`dismissed`］） | `GRP-06` |
| `metric_fact_entry` | 標準事實與指標帳本（`cert_project_id`、`artifact_version_id`、`requirement_id`、`chunk_id`、`fact_category`［`staffing`/`capacity`/`volume`/`indicator`/`threshold`/`cutoff`］、`metric_key`、`numerator`、`denominator`、`value_numeric`、`value_text`、`unit`、`threshold_text`、`period_label`、`arithmetic_valid`、`review_status`） | `GAUD-05`、`GAUD-06`（M2） |
| `self_assessment_template`、`self_assessment_draft`、`self_assessment_citation` | `.docx` 範本或既有自評表、`mode`（`from_blank`/`incremental_revise`）、表格欄位與條款對應（`row_index`、`cell_locator`）、各條款自評草稿與 Diff 建議、`missing_evidence_markers`、段落出處 `[佐證編號 p.頁碼]` 對應 `chunk_id`、`rendered_page_count`、`layout_gate_status`（`pass`/`over_limit`/`has_comments`）、`needs_resync_from_mve` | `SA-01`～`SA-05` |

### 2.2 擴充既有 `0001` 表欄位（以 `ALTER TABLE` 增量擴充）

- **`finding`**：新增 `cert_project_id`、`source_type`（`ai_audit` / `previous_cert` / `presurvey`）與 `affected_requirement_ids uuid[]`，支援匯入前次認證意見與預評缺失。
- **`action_item`**：新增 `cert_project_id`、`mve_spec`（最短可交物規格）與 `sync_draft_status`（`none` / `pending_draft_update` / `synced`），當 `verification_evidence_id` 確認到位時，自動標記對應 `self_assessment_draft.needs_resync_from_mve = true`。

## 3. 補強防護（於 `0002` 一併實作）

- `audit_log` 新增資料庫層只增不改觸發器（阻擋 `UPDATE` 與 `DELETE`，落實 `NFRV-02`）。
- `artifact_requirement` 與 `artifact_link` 補上 `cert_project_id` 或透過 `project_artifact_role` 隔離專案，確保同一醫院同時開「腎臟病認證」與「腦中風認證」專案時圖譜互不干擾。
- 擴充 `v_graph_edge` 視圖，納入 `self_assessment_draft --[cites]--> chunk/artifact`、`source_artifact --[references_missing]--> placeholder_reference` 及 `finding --[tracks_mve]--> action_item` 邊，支援全鏈路反查。
