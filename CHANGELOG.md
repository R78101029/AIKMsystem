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
- 2026-12-06 使用者旅程檢視討論紀錄（`docs/discussions/2026-12-06-v2-user-journey-review.md`）與腎臟病認證工作流使用情境 `UC-V2-01`（`docs/01-requirements/use-cases/UC-V2-01-ckd-cert-workflow.md`）
- 需求規格書 v2 `1.0`（`AIKM-REQ-002` 納入 8 項使用者旅程修訂，共 30 條：`M1=28`［24 M / 4 S］、`M2=2`［2 S］；新增 `ING-05` 跨職類簡易收件與 `SA-06` 實地訪查 1 秒原頁調閱，並將輕量模擬追問 `GAUD-04` 提前至 M1）
- Sprint 1 資料庫遷移與 CKD 示範資料（`db/migrations/0002_disease_cert_v2.sql`、`db/seed/0002_demo_ckd_cert.sql`，擴充 `db/tests/smoke.sql` 第 6–10 項驗證）
- Sprint 1 程式碼底座（`pyproject.toml`、`src/adapters/` 多格式解析＋純影像頁偵測／輕量 OCR 與不可覆寫本地儲存、`src/core/` 領域套件載入與開箱盤點、病人個資遮蔽＋團隊白名單保護、高相似新舊版 SOP 偵測、專案團隊帳密登入與 `ING-05` 簡易收件連結、`src/ai/interfaces.py` 六大任務介面、`src/api/` FastAPI 端點）
- 合成 CKD 多格式測試產生器（`tools/generate_ckd_demo_fixtures.py`）與完整 `pytest` 單元／API／PostgreSQL 整合測試（`tests/`，共 14 項測試）

### 變更
- 文件依 ISO/IEC 29110 生命週期重整至 `docs/00-project` ～ `docs/09-quality`
- `docker-compose.yml` 移至 `deploy/docker-compose.dev.yml`；`scripts/` 改名為 `tools/`
- 需求追溯矩陣與資料夾結構文件（v0.3）同步更新；CI（`.github/workflows/ci.yml`）擴充驗證 v2 SRS 與 CKD 領域套件
- 原全院性需求規格（`AIKM-REQ-001`）、架構（`AIKM-ARC-001`）與資料模型修訂清單（`AIKM-DES-001`）保留並標示為暫緩長期願景
- 系統架構 v2（`AIKM-ARC-002 v0.2`，擴充為 6 大 AI 任務）、資料模型設計 v2（`AIKM-DES-002 v0.2`）、專案計畫（`v0.6`）、需求追溯矩陣（`v0.3`）與 `README.md` 同步對齊 `AIKM-REQ-002 v1.0`
- CI（`.github/workflows/ci.yml`）擴充執行 Sprint 1 `pytest` 與 live PostgreSQL 16 整合測試；`docs/02-architecture/repository-structure.md`（v0.4）與 `docs/09-quality/traceability-matrix.md`（v0.4）同步 Sprint 1 實作追溯

### 備註
- `db/migrations/0001_knowledge_core.sql` 與 `db/seed/0001_demo.sql` 維持不變；`0002_disease_cert_v2.sql` 透過擴充表組、`v_graph_edge` 與 `audit_log_immutable` 觸發器無縫延伸核心底座
