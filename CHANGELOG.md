# 變更紀錄

格式參考 [Keep a Changelog](https://keepachangelog.com/zh-TW/1.1.0/)，版本號採語意化版本。

## [未發行]

### 新增
- 需求規格書 v0.1（`docs/01-requirements/requirements.md`）
- 架構決策紀錄 ADR-0001～0019
- 2026-11-03 需求與架構討論紀錄
- 專案計畫、開發程序（ISO/IEC 29110）、需求追溯矩陣、導入檢核表
- 架構文件 v0.2（六層架構，新增 Agent 編排層）
- PR 範本、需求變更 Issue 範本
- 對外溝通紀錄：2026-11-03 給文管中心與資訊室的系統示意頁（`docs/00-project/communications/`）
- 市場與競品分析 v0.1（內部文件）、競品搜尋討論紀錄
- BOOT-02 技術驗證：模擬辦法、提示詞 v1、評分腳本、標準答案、兩次盲測結果與報告（AIKM-TST-001）
- 使用情境 UC-01 導入建置；需求規格書 v0.3
- 使用情境 UC-02 日常繳交；政策島視覺化參考討論；需求規格書 v0.4
- 交接文件 HANDOFF.md（交給 Antigravity）；2026-12-05 討論紀錄（ISO 概念化提案、投資簡報）
- ADR-0020（五階段重切：Phase 0、MVP-0 瘦身、MVP-1a／1b 拆分）、ADR-0021（ISO 概念骨架與分期啟用）；修訂 ADR-0019 狀態
- 需求規格書 v0.5（依 ADR-0020 重標 `0`/`1a`/`1b`/`P` 階段、納入 6 條 ISO 需求、整併第 6 節為單一待決清單）
- 專案計畫 v0.3（五階段路線、Gate 1／Gate 2、Spike #2 與風險 #9）
- UC-01／UC-02 v0.2（確認預設做法並對齊 MVP-0 簡化範圍）
- 重新分析與階段重規劃討論紀錄（`docs/discussions/2026-12-05-replan-and-phase-restructure.md`）
- GitHub Actions CI（`.github/workflows/ci.yml`：PostgreSQL 16 + pgvector 冒煙測試、BOOT-02 評分與 SRS 檢查）與遠端 `main` 分支
- ADR-0022（二層人審分流與風險分層抽樣）、ADR-0023（既有 KM 共存串連架構：三層同步轉接器＋瀏覽器擴充側邊欄）
- 使用情境 UC-03 品管審核與稽核 v0.1（`docs/01-requirements/use-cases/UC-03-qc-review-and-audit.md`）
- 需求規格書 v0.6（`REV-04` 與 `DCT-12` 提前至 1a、新增 `REV-06` 與 `INT-01～04`）、系統架構 v0.3、專案計畫 v0.4、討論紀錄 `2026-12-05-review-tiers-external-km-uc03.md`
- 全流程互動式可執行 Demo 存檔（`docs/00-project/communications/2026-12-05-interactive-demo.html`：涵蓋辦法抽取、Browser Extension 側邊欄、二層人審分流、PDCA 閉環、CSV 匯出與著作權防線測試）
- ADR-0024（產品聚焦轉向：單一疾病認證腎臟病 CKD Graph 稽核與 Word 自評表引擎）；將 ADR-0020／0022／0023 標記為暫緩（長期願景）
- 需求規格書 v2（`docs/01-requirements/requirements-v2-disease-cert.md`，`AIKM-REQ-002`：28 條精簡需求 `M1=25`、`M2=3`）、系統架構 v2（`architecture-v2-disease-cert.md`）、資料模型設計 v2（`data-model-v2-disease-cert.md`）
- 慢性腎臟病（CKD）認證領域套件骨架（`domain_packs/healthcare/ckd-cert/README.md` 與 `framework.example.yaml`，遵守 `text_policy=summary`）
- 專案計畫 v0.5（6 週 3-Sprint MVP 路線）與架構轉向討論紀錄（`docs/discussions/2026-12-05-pivot-disease-cert-graph-engine.md`）
- ADR-0025（雙模式自評引擎、雙向知識建圖與指標帳本 v2.1 實戰對齊）與討論紀錄（`docs/discussions/2026-12-06-ckd-field-alignment-v2-1.md`）
- 需求規格書 v2 升版至 `1.1-draft`（33 條需求：`M1=28`、`M2=5`；納入 `GRP-06`、`GAUD-05～07`、`ING-05`）、系統架構 v2（v0.2，7 大 AI 任務）、資料模型設計 v2（v0.2）
- 慢性腎臟病（CKD）認證領域套件擴充為 3 大章、10 小節、39 項示範基準代碼骨架（`1.1.1`～`3.3.5`，嚴守 `text_policy=summary`）
- **Sprint 1 實作**：
  - 新增 `db/migrations/0002_disease_cert_v2.sql`（專案／SSOT 單一主檔索引、佔位節點、指標帳本、雙模式自評草稿、`audit_log` 只增不改及 MVE 重審觸發器、擴充 `v_graph_edge`）
  - 新增 `db/seed/0002_ckd_cert_demo.sql`（匯入 39 條 `DEMO-CKD-CERT` 示範結構與模擬專案資料）並擴充 `db/tests/smoke.sql`（#6～#10）
  - 新增 `pyproject.toml` 與 `src/` 四層模組骨架（`adapters` 內容定址儲存與 PDF/DOCX/PPTX/XLSX/CSV/MD 解析、`core` 領域套件載入／台灣醫療個資遮蔽／SSOT 零差異防呆／攝取服務、`ai` 七大任務型別介面、`api` FastAPI 端點、`web` 輕量展示頁）
  - 新增模擬 CKD 測試資料工廠與 `tests/` 自動化測試套件（`test_domain_pack_and_seed`、`test_parsers_locators`、`test_pii_masker`、`test_ssot_diff`、`test_api_ingest`、`test_pg_integration`），並整合至 `.github/workflows/ci.yml`
  - **Sprint 1 加固**：補齊 `PostgresProjectRepository` / `PgProjectStore` 實機持久化（含 1024 維 `chunk.embedding` 與 `audit_log` 寫入）、`.docx` 水平／垂直合併儲存格去重、表頭感知表格個資遮蔽、依領域套件過濾合法條款、多條文 `placeholder_reference` 與 `blocked_by_missing` 圖譜邊，並同步更新 `docs/06-deployment/deployment.md`（v0.2）與 `HANDOFF.md`（v2.0）
- **v2.1 Loop 1–4 完整可上線強化與商業化定型**：
  - **Loop 1**：雙模 AI 閘道（`src/ai/gateway.py`：OpenAI 相容＋離線確定性混合引擎，含中文雙字元 Bigram 條款定位優化）、雙向圖譜引擎（`src/core/graph_engine.py`：PDCA 定性與假修訂過濾、人審邊狀態重建保留、懸空引用自動消解）與預評 MVE 閉環追蹤（`src/core/mve_tracker.py`）
  - **Loop 2**：跨條文指標帳本與深度稽核引擎（`src/core/audit_engine.py`）、零幻覺雙模式自評編譯器與物理 ≤ 2 頁閘門（`src/core/sa_compiler.py`）、乾淨 `.docx` 註解剝除匯出（`src/adapters/docx_exporter.py`）及限納入 `accepted` 佐證之書籤 PDF 專卷合成器（`src/adapters/pdf_binder.py`）
  - **Loop 3**：純離線零 CDN 六分頁互動 Web UI（`src/web/templates/index.html`：全景矩陣＋原生 SVG Ego Graph＋並排引文反白編輯器）、REST API 全端點（`src/api/app.py`）、商業階層 ROI 與準備度計量（`src/core/entitlement.py`）及一鍵 CKD 示範沙盒生成器（`src/core/demo_seeder.py`）
  - **Loop 4**：合成 CKD v2.1 黃金評測集與報告（`eval/ckd-v2-golden/`、`docs/04-test/ckd-v2-golden-eval-2026-12-07.md`）、紅隊對抗與實機 PostgreSQL 端對端測試（`tests/test_loop4_redteam_e2e.py`）、純離線生產容器堆疊（`deploy/Dockerfile`、`deploy/docker-compose.prod.yml`）及發明專利揭露與商業變現藍圖（`docs/00-project/patent-and-monetization.md`）
- **v2.2 Loop 5（M1＋M2 全部 33/33 需求企業旗艦版本）**：
  - **多病種認證框架（`CERT-03`）**：新增心衰竭 24 條示範框架（`domain_packs/healthcare/hf-cert/`、`db/seed/0003_hf_cert_demo.sql`）與 `DomainPackRegistry` 熱插拔支援，`CKD` 與 `HF` 同庫並存、共用圖譜／稽核／專卷引擎。
  - **OOXML 圖表＋掃描 OCR＋截圖密碼學溯源（`ING-03`、`ING-05`）**：直接擷取 `.pptx`/`.docx` `<c:chart>` 數值序列、偵測純影像掃描 PDF ＋可插拔 OCR 掛勾，並透過 `0003` `embedded_media_object` 與 `v_graph_edge.embeds_from_source` 實現內嵌截圖 SHA-256 自動綁定與孤兒截圖預警。
  - **跨主檔三方校對與模擬委員 Tracer（`GAUD-06`、`GAUD-04`、`CERT-04`）**：實作 `MasterTriangulationEngine`（自評×計畫×簡報圖表數值、閾值及 `eGFR`/`LVEF` 口徑漂移）與 `TracerSimulator`（分角色現場追問），升級零 CDN Web UI 為 **8 分頁工作台**，擴充黃金評測至 **6 維度 100% PASS**，並同步 Patent v1.1 與 100% SRS 追溯矩陣。

### 變更
- 文件依 ISO/IEC 29110 生命週期重整至 `docs/00-project` ～ `docs/09-quality`
- `docker-compose.yml` 移至 `deploy/docker-compose.dev.yml`；`scripts/` 改名為 `tools/`
- 需求追溯矩陣與資料夾結構文件（v0.3）同步更新；CI（`.github/workflows/ci.yml`）擴充驗證 v2 SRS 與 CKD 領域套件
- 原全院性需求規格（`AIKM-REQ-001`）、架構（`AIKM-ARC-001`）與資料模型修訂清單（`AIKM-DES-001`）保留並標示為暫緩長期願景

### 備註
- `db/migrations/0001_knowledge_core.sql` 維持不變；Sprint 1 將新增 `db/migrations/0002_disease_cert_v2.sql` 復用既有核心表並補上疾病認證專案與 Word 自評表支援
