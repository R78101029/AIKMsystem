# 資料模型設計 v2：疾病認證 Graph 與自評引擎

| 項目 | 內容 |
|---|---|
| 文件編號 | AIKM-DES-002 |
| 版次 | 0.1 |
| 狀態 | 草稿（現行活躍設計，對應 AIKM-REQ-002） |
| 日期 | 2026-12-05 |
| 依據 | [ADR-0024](../adr/0024-pivot-single-disease-cert-graph-engine.md)、[architecture-v2-disease-cert.md](../02-architecture/architecture-v2-disease-cert.md) |

> 原全院版資料模型待修清單（[data-model.md](data-model.md)）轉列長期願景。本設計**不修改 [`0001_knowledge_core.sql`](../../db/migrations/0001_knowledge_core.sql)**，而是直接復用其核心表，並於 Sprint 1 新增 `db/migrations/0002_disease_cert_v2.sql`。

## 1. 直接復用 `0001_knowledge_core.sql` 之核心表（無須重造）

| 既有資料表 | 在 v2 疾病認證引擎的用途 |
|---|---|
| `framework`、`framework_version`、`requirement` | 儲存疾病認證框架與條款樹，完整保留 `enforce_requirement_text_policy()` 著作權觸發器防線 |
| `artifact`、`artifact_version`、`chunk` | 邏輯文件、不可覆寫版本（SHA-256）、帶 `locator`（頁碼／投影片／表格位置）與 `vector(1024)` 切段 |
| `artifact_link`、`artifact_requirement` | 文件間 `P ↔ D ↔ C ↔ A` 連線，以及文件與條款的反推定位連線（帶 `origin` 與 `review_status`） |
| `finding` | 儲存圖譜一致性稽核發現（Find → Explain → Grade）與雙邊引用出處 |
| `prompt_template`、`ai_run`、`human_review` | 提示詞版本、每次模型呼叫完整留痕、人審微調與回流 |
| `golden_case`、`golden_eval` | 腎臟病認證黃金測試集與回歸評測結果 |
| `audit_log` | 不可竄改操作軌跡（`0002` 將補上資料庫層禁止 UPDATE／DELETE 保護） |
| `v_graph_edge` | 統一圖譜邊視圖（`0002` 擴充納入自評引用邊與定性關聯） |

## 2. 將於 `0002_disease_cert_v2.sql` 新增之 5 組精簡表

| 資料表 | 用途與關鍵欄位 | 對應需求 |
|---|---|---|
| `cert_project`、`cert_project_member` | 認證專案工作區（`id`、`tenant_id`、`framework_version_id`、`disease_code`、`name`、`status`）與 3–5 人專科團隊成員角色（`physician`／`case_manager`／`qc`） | `CERT-01`、`CERT-04` |
| `requirement_guide` | 醫點自撰之條款評核重點與常見佐證指引（`requirement_id`、`criteria_guide`、`typical_evidence`、`pdca_expectations`），與官方原文分離以守住 ADR-0003 | `CERT-02` |
| `doc_profile` | LLM 文件定性結果（`artifact_version_id`、`cert_project_id`、`pdca_role`［`P`/`D`/`C`/`A`］、`care_stage`、`period_label`、`summary`、`pii_masked_count`、`review_status`、`ai_run_id`） | `GRP-01`、`ING-04` |
| `graph_citation` | 補強 `artifact_requirement` 與 `artifact_link` 之細粒度頁碼出處（`edge_type`、`edge_id`、`chunk_id`、`page_or_slide`、`quote`、`coverage_level`［`full`/`partial`］） | `GRP-02`、`GRP-03` |
| `self_assessment_template`、`self_assessment_draft`、`self_assessment_citation` | 空白 `.docx` 自評表範本、表格欄位與條款對應（`row_index`、`cell_locator`）、各條款自評草稿內容、`missing_evidence_markers`（`【待補證據】` 清單）、段落內每句出處 `[佐證編號 p.頁碼]` 對應 `chunk_id`、`human_status` 與匯出版本 | `SA-01`～`SA-05` |

## 3. 補強防護（於 `0002` 一併實作）

- `audit_log` 新增資料庫層只增不改觸發器（阻擋 `UPDATE` 與 `DELETE`，落實 `NFRV-02`）。
- `artifact_requirement` 與 `artifact_link` 補上 `cert_project_id` 或透過 `artifact` 關聯專案，確保同一醫院同時開「腎臟病認證」與「腦中風認證」專案時圖譜互不干擾。
- 擴充 `v_graph_edge` 視圖，加入 `self_assessment_draft --[cites]--> chunk/artifact` 邊，達成從自評表一鍵反查全文圖譜出處。
