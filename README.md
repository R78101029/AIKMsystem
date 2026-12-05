# AIKMsystem · 評鑑導向 KM＋AI 稽核系統

醫療機構「標準框架導向」的知識管理與 AI 稽核覆蓋層。

- 以**條款**為錨點，以**證據規格**為翻譯層，把「辦法（P）→ 應產生的紀錄（D/C）→ 實際紀錄」串起來。
- AI 負責歸類、要素完整性檢查，以及辦法與紀錄的一致性稽核。
- 輸出燈號、準備度與一鍵佐證清單。
- 導入時，由 Agent 從辦法中自動整理出文件架構，取代逐單位訪談。

痛點在 **D（執行）與 C（查核）**，不是 P（寫規章）。

## 目前階段：需求分析

> **接手者請先讀 [HANDOFF.md](HANDOFF.md)**（2026-12-05 交接給 Antigravity）。

| 文件 | 內容 |
|---|---|
| [需求規格書](docs/01-requirements/requirements.md) | 角色、功能需求、非功能需求（REQ 編號） |
| [系統架構](docs/02-architecture/architecture.md) | 六層架構、轉接器、模組 |
| [架構決策紀錄](docs/adr/README.md) | ADR-0001～0023 |
| [專案計畫](docs/00-project/project-plan.md) | 五階段規劃、雙軌閘門、下一步、風險 |
| [市場與競品分析](docs/00-project/market-analysis.md) | 台灣同類產品、差異化、法規趨勢（內部文件） |
| [討論紀錄](docs/discussions/) | 依日期整理 |
| [開發程序](docs/09-quality/development-process.md) | ISO/IEC 29110 |
| [資料夾結構](docs/02-architecture/repository-structure.md) | 程式庫結構說明 |
| [交接摘要](docs/00-project/handoff.md) | 專案起點 |
| [對外溝通紀錄](docs/00-project/communications/README.md) | 給院內單位的說明資料存檔（含系統示意頁） |

## 快速驗證資料模型（v0.1 草稿）

需要本機已安裝 PostgreSQL 16 與 pgvector：

```bash
./tools/db-test-local.sh
```

使用 Docker 的方式見[部署文件](docs/06-deployment/deployment.md)。

## 里程碑（[ADR-0020](docs/adr/0020-phased-delivery-mvp-restructure.md)）

| 階段 | 工作量 | 內容 |
|---|---|---|
| Phase 0 | 2–3 週 | UC-04～05 定版 SRS v1.0（UC-03 已初稿）、Spike #2（`BOOT-02` 髒格式＋首次 `CLS`/`CMP`/`CON` 盲測＋地端基線）、資料模型 v0.2 |
| MVP-0 | 約 2 人月 | 瘦身主線（50 條）：匯入辦法 → 證據規格 → 單位任務 → 上傳 → AI 檢查與一致性稽核 → 人審 → 燈號 → 佐證清單，模擬資料 |
| MVP-1a | 約 3.5–4.5 人月 | 試點上線版（74 條）：D/C 覆蓋層、O365／既有 KM 共存與擴充側邊欄、OIDC、不可變副本、主管認可＋二層分流抽樣、外部／輕量文管、ISO 降噪 |
| MVP-1b | 約 3–4 人月 | 文管與 ISO 深化（31 條）：完整內建文管、公文生效、差異化 CAPA 與管審報告、監控 Agent 週報、OCR、全院地圖 |
| 產品版 | 待重估 | 多租戶、跨框架對應、AD/LDAP、憑證簽章、人工內稽計畫、其他轉接器（13 條） |
