# 討論紀錄：架構轉向——單一疾病認證（腎臟病）Graph 稽核與 Word 自評表引擎

| 項目 | 內容 |
|---|---|
| 日期 | 2026-12-05（台北時間） |
| 形式 | 專案負責人與 AI 助手（Antigravity）的對話 |
| 產出 | [ADR-0024](../adr/0024-pivot-single-disease-cert-graph-engine.md)、[需求規格書 v2（AIKM-REQ-002）](../01-requirements/requirements-v2-disease-cert.md)、[系統架構 v2](../02-architecture/architecture-v2-disease-cert.md)、[資料模型設計 v2](../03-design/data-model-v2-disease-cert.md)、[腎臟病領域套件骨架](../../domain_packs/healthcare/ckd-cert/README.md)、[專案計畫 v0.5](../00-project/project-plan.md) |

## 1. 轉向原因與負責人決定

- **痛點盤點**：先前的全院性 KM 覆蓋層與既有 KM 整合方案牽涉資訊室、文管中心、既有系統合約與跨部門權限管理（需求達 168 條），實務導入過於複雜。
- **負責人指示**：
  1. 重新設計整體架構，先從**單一疾病認證**開始，且**暫不考慮取代或整合院內既有 KM**；
  2. 改為倒置資料流：讓使用者直接上傳文件，由 LLM 判讀文件在整個評鑑／認證體系的位置並建立類似 **Graph** 的架構；
  3. 核心聚焦於**稽核（找缺口、PDCA 斷鏈、一致性矛盾）**與**撰寫自評表**；
  4. 第一個目標疾病認證：**腎臟病（CKD）**；自評表匯出格式：**Word（`.docx`）**；程式庫採 **ADR-0024 ＋ v2 精簡規格**銜接，原全院規劃保留並標記為長期願景。

## 2. 關鍵架構設計定案

1. **極簡四層架構**：介面層 → 核心引擎層（解析去識別、反推定位建圖、圖譜稽核、`.docx` 自評表引擎）→ AI 服務層（5 大任務介面＋OpenAI 相容轉接器＋黃金測試集）→ 資料層（沿用 PostgreSQL 16 + pgvector + `v_graph_edge`，不引進外部圖資料庫）。
2. **Graph 呈現與人審**：採「全景覆蓋矩陣（條款 × P/D/C/A）＋ 局部焦點圖（Ego Graph）」避免毛線球；所有 AI 連線與定性均附原文頁碼出處並預設待審。
3. **零幻覺 Word 自評表**：支援匯入空白 `.docx` 自評表範本，依已確認 Graph 證據撰寫草稿，每句強制標記 `[佐證編號 p.頁碼]`，證據不足標註 `【待補證據】`，定稿後回填原 `.docx` 表格並附佐證清單。
4. **知識資產保留**：既有 [0001_knowledge_core.sql](../../db/migrations/0001_knowledge_core.sql)、[ADR-0003](../adr/0003-copyright-enforced-in-db.md)（著作權防線）與 [ADR-0005](../adr/0005-ai-task-interface.md)／[0006](../adr/0006-ai-suggest-human-review.md)（AI 留痕與人審）全部直接復用；CKD 領域套件以自撰 `criteria_guide` 解決抽象條款定位問題。

## 3. 後續推進路線（6 週 3-Sprint）

- **Sprint 1（第 1–2 週）**：`0002_disease_cert_v2.sql`、CKD 示範資料匯入、FastAPI 骨架、PDF/DOCX/PPTX/XLSX 解析與個資遮蔽管線。
- **Sprint 2（第 3–4 週）**：LLM 反推定位與建圖、覆蓋矩陣＋Ego Graph UI、CKD 黃金測試集評測。
- **Sprint 3（第 5–6 週）**：圖譜缺口與 P-D 一致性稽核、空白 `.docx` 解析與並排自評編輯器、回填匯出 `.docx` 與佐證打包。
