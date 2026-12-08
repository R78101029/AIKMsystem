# AIKMsystem · 疾病認證雙向 Graph 稽核與自評表引擎

以**單一疾病照護品質認證（首波：腎臟病 CKD）**為切入點，專科團隊（3–5 人）**無須取代既有 KM 或整合全院 IT**，採**雙模式並重（空白從零起草 ＆ 既有自評表／計畫書／SOP 體檢）**，建立雙向知識圖譜（Graph）並完成兩大核心工作：

1. **沿 Graph 深度稽核與閉環**：自動抓出條款缺口、場域不對稱、PDCA 斷鏈、懸空引用（跨單位索取清單）、自評表跨條文指標帳本矛盾，並追蹤前次認證與預評缺失最短可交物（`MVE`）。
2. **零幻覺 Word（`.docx`）修訂與專卷 PDF 匯出**：依已確認之 Graph 證據撰寫或增量修訂附 `[佐證編號 p.頁碼]` 之自評草稿，缺證據標註 `【待補證據】`，經每條 ≤ 2 頁渲染排版閘門後一鍵回填 `.docx` 並組裝逐條佐證專卷 PDF（`X.X.X_佐證.pdf`）。

## 目前階段：v2.2 Loop 1–5（M1＋M2 企業旗艦雙病種版本全數完成，[ADR-0024](docs/adr/0024-pivot-single-disease-cert-graph-engine.md)、[ADR-0025](docs/adr/0025-dual-mode-bidirectional-graph-and-ledger.md)）

| 文件 | 內容 |
|---|---|
| **[需求規格書 v2（現行 MVP）](docs/01-requirements/requirements-v2-disease-cert.md)** | `AIKM-REQ-002` v1.1-draft：33 條精簡需求（M1 28 條、M2 5 條） |
| **[系統架構 v2（現行 MVP）](docs/02-architecture/architecture-v2-disease-cert.md)** | `AIKM-ARC-002` v0.2：極簡四層架構、雙模式雙向資料流、7 大 AI 任務 |
| **[資料模型設計 v2（現行 MVP）](docs/03-design/data-model-v2-disease-cert.md)** | `AIKM-DES-002` v0.2：復用 `0001` 核心表＋`0002` 疾病認證與帳本／佔位／MVE 設計 |
| **[腎臟病認證領域套件骨架](domain_packs/healthcare/ckd-cert/README.md)** | `DEMO-CKD-CERT` 3 大章、10 小節、39 項基準代碼（`text_policy=summary`） |
| **[心衰竭認證領域套件骨架](domain_packs/healthcare/hf-cert/README.md)** | `DEMO-HF-CERT` 3 大章、9 小節、24 項基準代碼（`text_policy=summary`） |
| [專案計畫](docs/00-project/project-plan.md) | 6 週 3-Sprint 路線與風險（v0.6） |
| [架構決策紀錄](docs/adr/README.md) | ADR-0001～0025 |
| [討論紀錄](docs/discussions/) | 依日期整理（含 [2026-12-06 CKD 實戰對齊紀錄](docs/discussions/2026-12-06-ckd-field-alignment-v2-1.md)） |
| [開發程序](docs/09-quality/development-process.md) | ISO/IEC 29110 |
| [資料夾結構](docs/02-architecture/repository-structure.md) | 程式庫結構說明 |
| [對外溝通紀錄](docs/00-project/communications/README.md) | 示意頁與互動 Demo 存檔 |
| **[專利揭露與商業變現藍圖](docs/00-project/patent-and-monetization.md)** | `AIKM-BIZ-001` v1.0：四大發明專利技術揭露與三階層授權 ROI 定價 |
| **[CKD v2.1 黃金評測報告](docs/04-test/ckd-v2-golden-eval-2026-12-07.md)** | `AIKM-TST-002`：定位／懸空引用／衝突稽核／零幻覺 100% 評測報告 |
| [全院性 KM 規劃（長期願景／已暫緩）](docs/01-requirements/requirements.md) | 原 `AIKM-REQ-001`（168 條），保留待疾病認證跑通後重估 |

## 快速驗證資料模型（`0001` 核心底座）

需要本機已安裝 PostgreSQL 16 與 pgvector：

```bash
./tools/db-test-local.sh
```

使用 Docker 的方式見[部署文件](docs/06-deployment/deployment.md)。

## 里程碑（[ADR-0024](docs/adr/0024-pivot-single-disease-cert-graph-engine.md) ／ [ADR-0025](docs/adr/0025-dual-mode-bidirectional-graph-and-ledger.md)）

| 階段 | 狀態 | 內容 |
|---|---|---|
| Sprint 1（基礎設施） | ✅ 已完成 | `0002` 資料模型＋39 條 `ckd-cert`＋FastAPI＋PDF/DOCX/PPTX/XLSX 解析、SSOT Diff 與表頭感知個資遮蔽 |
| Loop 1–2（圖譜與編譯） | ✅ 已完成 | 雙向建圖（含懸空引用自動消解＋PDCA 鏈結）、假修訂過濾、指標帳本深度稽核、MVE 閉環與 ≤2 頁乾淨 `.docx`/書籤 PDF 專卷匯出 |
| Loop 3–4（上線與商業化） | ✅ 已完成 | 純離線互動 UI＋SVG Ego Graph、一鍵示範沙盒、商業 ROI 計量、離線 Docker 正式環境與專利商業文件 |
| Loop 5（M2 企業全達標） | ✅ 已完成 | 雙病種 `ckd-cert`＋`hf-cert`、OOXML 圖表與掃描 OCR（`ING-03`）、截圖 SHA-256 溯源（`ING-05`）、三方主檔校對（`GAUD-06`）、委員 Tracer 模擬（`GAUD-04`）、8 分頁 UI 與 6 維度 100% 黃金評測 |
| V（長期願景） | 待重估 | 全院性 KM 覆蓋層與既有 KM 串連（見 `AIKM-REQ-001`） |
