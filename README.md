# AIKMsystem · 疾病認證 Graph 稽核與自評表引擎

以**單一疾病照護品質認證（首波：腎臟病 CKD）**為切入點，專科團隊（3–5 人核心＋跨職類協作者）**無須取代既有 KM 或整合全院 IT**，開案即獲「應備文件盤點清單」，上傳散落文件後由 LLM 反推定位、建立知識圖譜（Graph），並完成兩大核心工作與現場備詢：

1. **沿 Graph 深度稽核與分職類催件**：依評核起訖區間抓出條款缺口、PDCA 斷鏈、跨期連續性缺漏與現行版辦法／紀錄一致性矛盾（必附原文頁碼出處），並一鍵產出分職類催件清單。
2. **零幻覺 Word（`.docx`）自評表撰寫與訪查 1 秒調閱**：支援內建或匯入空白 `.docx` 自評表範本，依已確認 Graph 證據撰寫附 `[EV-xxx p.頁碼]` 之自評草稿與等級建議、補件僅局部 Diff 不覆蓋定稿，定稿後回填原 `.docx` 表格、去重打包 `.zip`，並支援實地訪查現場 1 秒跳轉原頁。

## 目前階段：v2 規格定版（`v1.0`），準備進入 Sprint 1 實作（[ADR-0024](docs/adr/0024-pivot-single-disease-cert-graph-engine.md)）

| 文件 | 內容 |
|---|---|
| **[需求規格書 v2（現行 MVP）](docs/01-requirements/requirements-v2-disease-cert.md)** | `AIKM-REQ-002`（v1.0）：**30 條**精簡需求（**M1 28 條**［24 M / 4 S］、**M2 2 條**［2 S］） |
| **[使用情境 UC-V2-01](docs/01-requirements/use-cases/UC-V2-01-ckd-cert-workflow.md)** | 腎臟病（CKD）認證端到端 6 階段使用者旅程與邊界處理 |
| **[系統架構 v2（現行 MVP）](docs/02-architecture/architecture-v2-disease-cert.md)** | `AIKM-ARC-002`（v0.2）：極簡四層架構、Bottom-Up 資料流、**6 大 AI 任務** |
| **[資料模型設計 v2（現行 MVP）](docs/03-design/data-model-v2-disease-cert.md)** | `AIKM-DES-002`（v0.2）：復用 `0001` 核心表＋`0002` 5 組精簡表設計 |
| **[腎臟病認證領域套件骨架](domain_packs/healthcare/ckd-cert/README.md)** | `DEMO-CKD-CERT` 4 大構面、12 項示範基準與自撰評核指引 |
| [專案計畫](docs/00-project/project-plan.md) | 6 週 3-Sprint 路線與風險（v0.6） |
| [架構決策紀錄](docs/adr/README.md) | ADR-0001～0024 |
| [討論紀錄](docs/discussions/) | 依日期整理（含 [2026-12-05 架構轉向](docs/discussions/2026-12-05-pivot-disease-cert-graph-engine.md)、[2026-12-06 使用者旅程檢視](docs/discussions/2026-12-06-v2-user-journey-review.md)） |
| [開發程序](docs/09-quality/development-process.md) | ISO/IEC 29110 |
| [資料夾結構](docs/02-architecture/repository-structure.md) | 程式庫結構說明 |
| [對外溝通紀錄](docs/00-project/communications/README.md) | 示意頁與互動 Demo 存檔 |
| [全院性 KM 規劃（長期願景／已暫緩）](docs/01-requirements/requirements.md) | 原 `AIKM-REQ-001`（168 條），保留待疾病認證跑通後重估 |

## 快速驗證資料模型（`0001` 核心底座）

需要本機已安裝 PostgreSQL 16 與 pgvector：

```bash
./tools/db-test-local.sh
```

使用 Docker 的方式見[部署文件](docs/06-deployment/deployment.md)。

## 里程碑（[ADR-0024](docs/adr/0024-pivot-single-disease-cert-graph-engine.md)）

| 階段 | 時程 | 內容 |
|---|---|---|
| Sprint 1 | 第 1–2 週 | `0002` 資料模型＋開箱盤點＋`ckd-cert` 匯入＋FastAPI 骨架＋多格式解析（純影像頁偵測／輕量 OCR、團隊白名單去識別、新舊版偵測、跨職類簡易收件 `ING-05`） |
| Sprint 2 | 第 3–4 週 | LLM 定性、反推定位與建圖＋CKD 黃金測試集評測＋覆蓋矩陣主視圖（高信心批次確認＋按需 Ego Graph） |
| Sprint 3 | 第 5–6 週 | 圖譜稽核與分職類催件＋M1 輕量模擬委員追問（`GAUD-04`）＋`.docx` 局部 Diff 自評編輯、統一主編號去重 `.zip` 與訪查 1 秒原頁調閱（`SA-06`） |
| M2 | 試用回饋後 | 進階複雜版面 OCR 與指標圖表多模態擷取（`ING-03`）、多疾病領域套件擴充（`CERT-03`）、全旅程 Tracer 壓力測試 |
| V（長期願景） | 待重估 | 全院性 KM 覆蓋層與既有 KM 串連（見 `AIKM-REQ-001`） |
