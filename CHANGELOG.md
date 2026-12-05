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

### 變更
- 文件依 ISO/IEC 29110 生命週期重整至 `docs/00-project` ～ `docs/09-quality`
- `docker-compose.yml` 移至 `deploy/docker-compose.dev.yml`；`scripts/` 改名為 `tools/`
- 需求追溯矩陣與資料夾結構文件（v0.2）同步對齊 ADR-0020／0023

### 備註
- 資料模型仍為 v0.1 草稿，v0.2 的修訂項目已擴充至 28 項（列於 `docs/03-design/data-model.md`），待 UC-04～05 定稿後一次實作 `0002` migration
