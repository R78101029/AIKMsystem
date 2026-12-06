# AIKMsystem · 疾病認證 Graph 稽核與自評表引擎

以**單一疾病照護品質認證（首波：腎臟病 CKD）**為切入點，專科團隊（3–5 人）**無須取代既有 KM 或整合全院 IT**，直接上傳既有文件，由 LLM 反推定位、建立知識圖譜（Graph），並完成兩大核心工作：

1. **沿 Graph 深度稽核**：自動抓出條款缺口、PDCA 斷鏈、跨期缺漏與辦法／紀錄一致性矛盾（必附原文頁碼出處）。
2. **零幻覺 Word（`.docx`）自評表撰寫**：匯入空白 `.docx` 自評表範本，依已確認之 Graph 證據撰寫附 `[佐證編號 p.頁碼]` 之自評草稿，證據不足標註 `【待補證據】`，定稿後一鍵回填原 `.docx` 表格並打包佐證清單。

## 目前階段：v2 設計定案，準備進入 Sprint 1 實作（[ADR-0024](docs/adr/0024-pivot-single-disease-cert-graph-engine.md)）

| 文件 | 內容 |
|---|---|
| **[需求規格書 v2（現行 MVP）](docs/01-requirements/requirements-v2-disease-cert.md)** | `AIKM-REQ-002`：28 條精簡需求（M1 25 條、M2 3 條） |
| **[系統架構 v2（現行 MVP）](docs/02-architecture/architecture-v2-disease-cert.md)** | `AIKM-ARC-002`：極簡四層架構、Bottom-Up 資料流、5 大 AI 任務 |
| **[資料模型設計 v2（現行 MVP）](docs/03-design/data-model-v2-disease-cert.md)** | `AIKM-DES-002`：復用 `0001` 核心表＋`0002` 5 組精簡表設計 |
| **[腎臟病認證領域套件骨架](domain_packs/healthcare/ckd-cert/README.md)** | `DEMO-CKD-CERT` 4 大構面、12 項示範基準與自撰評核指引 |
| [專案計畫](docs/00-project/project-plan.md) | 6 週 3-Sprint 路線與風險（v0.5） |
| [架構決策紀錄](docs/adr/README.md) | ADR-0001～0024 |
| [討論紀錄](docs/discussions/) | 依日期整理（含 [2026-12-05 架構轉向紀錄](docs/discussions/2026-12-05-pivot-disease-cert-graph-engine.md)） |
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
| Sprint 1 | 第 1–2 週 | `0002` 資料模型＋`ckd-cert` 匯入＋FastAPI 骨架＋PDF/DOCX/PPTX/XLSX 解析與個資遮蔽 |
| Sprint 2 | 第 3–4 週 | LLM 定性、反推定位與建圖＋CKD 黃金測試集評測＋覆蓋矩陣與 Ego Graph 編修介面 |
| Sprint 3 | 第 5–6 週 | 圖譜稽核（缺口／PDCA 斷鏈／P-D 一致性）＋空白 `.docx` 解析、零幻覺自評草稿、並排審修與回填匯出 |
| M2 | 試用回饋後 | 掃描 OCR 與圖表擷取（`ING-03`）、模擬委員 Tracer 追問（`GAUD-04`）、多疾病領域套件擴充（`CERT-03`） |
| V（長期願景） | 待重估 | 全院性 KM 覆蓋層與既有 KM 串連（見 `AIKM-REQ-001`） |
