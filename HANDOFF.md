# 交接與專案現況總覽（AIKM 專案）

| 項目 | 內容 |
|---|---|
| 文件編號 | AIKM-PM-003 |
| 版次 | 2.2 |
| 日期 | 2026-12-08 |
| 現行活躍架構 | v2.2 多病種疾病認證（CKD ＋ HF）雙向 Graph、跨主檔三方校對與 Word 自評表企業平台（[ADR-0024](docs/adr/0024-pivot-single-disease-cert-graph-engine.md)、[ADR-0025](docs/adr/0025-dual-mode-bidirectional-graph-and-ledger.md)） |
| 專案負責人 | 醫點（本專案所有架構與規格決策由負責人拍板） |

---

## 0. 三十秒摘要

- **定位轉向（v2 → v2.1）**：依 [ADR-0024](docs/adr/0024-pivot-single-disease-cert-graph-engine.md) 與 [ADR-0025](docs/adr/0025-dual-mode-bidirectional-graph-and-ledger.md)，現階段**不整合全院既有 KM、不綁定全院 IT**，聚焦服務 3–5 人專科認證團隊（首波：**慢性腎臟病 CKD 照護品質認證**），並**雙模式並重**（支援空白 `.docx` 從零起草，及直接吃進既有自評表／計畫書／簡報／SOP 進行體檢糾錯與專卷 PDF 組裝）。
- **目前進度**：**v2.2 Loop 1–5（M1＋M2 全部 33/33 需求 100% 完成並通過實機驗證）**：除既有 M1 雙向知識圖譜、假修訂過濾與 ≤2 頁乾淨專卷輸出外，已於 Loop 5 完成心衰竭（`hf-cert` 24 條）多病種熱插拔、`0003` 遷移與 `v_graph_edge.embeds_from_source`、OOXML `<c:chart>` 圖表解析＋掃描 PDF OCR 掛勾、內嵌截圖 SHA-256 原檔溯源、自評×計畫×簡報三方交叉校對、分角色模擬委員 Tracer 壓力測試、團隊權限與不可竄改稽核軌跡、零 CDN **8 分頁 Web UI**，以及 **6 維度 100% 通過**之黃金評測（[`eval/ckd-v2-golden/`](eval/ckd-v2-golden/evaluate.py)）。
- **原全院性規劃（`AIKM-REQ-001`）**：暫緩列為長期願景（Phase 2+），完整文件保留於 `docs/01-requirements/requirements.md` 與 `docs/02-architecture/architecture.md`。

## 1. 必讀文件索引

| 順序 | 檔案 | 說明 |
|---|---|---|
| 1 | [CLAUDE.md](CLAUDE.md) | 專案最高開發紀律與合規紅線（所有 AI 助手必守） |
| 2 | [requirements-v2-disease-cert.md](docs/01-requirements/requirements-v2-disease-cert.md) | `AIKM-REQ-002` v1.1-draft：33 條需求（`M1` 28 條、`M2` 5 條） |
| 3 | [architecture-v2-disease-cert.md](docs/02-architecture/architecture-v2-disease-cert.md) | `AIKM-ARC-002` v0.2：極簡四層架構、雙模式雙向資料流、7 大 AI 任務 |
| 4 | [data-model-v2-disease-cert.md](docs/03-design/data-model-v2-disease-cert.md) | `AIKM-DES-002` v0.2：復用 `0001` 核心表＋`0002` 疾病認證擴充設計 |
| 5 | [ADR 清單](docs/adr/README.md) | ADR-0001～0025（含 v2.1 雙模式與指標帳本決策） |
| 6 | [討論紀錄](docs/discussions/) | 各輪重要決策與實戰對齊脈絡（最新：`2026-12-06-ckd-field-alignment-v2-1.md`） |
| 7 | [project-plan.md](docs/00-project/project-plan.md) | 6 週 3-Sprint 路線與風險控管（v0.6） |
| 9 | [patent-and-monetization.md](docs/00-project/patent-and-monetization.md) | `AIKM-BIZ-001` v1.0：四大發明專利技術揭露書草案與三階層商業變現藍圖 |
| 10 | [ckd-v2-golden-eval-2026-12-07.md](docs/04-test/ckd-v2-golden-eval-2026-12-07.md) | `AIKM-TST-002`：CKD v2.1 黃金評測報告（100% 通過門檻） |

## 2. Sprint 1 已完成交付清單

- **資料庫層**：
  - `db/migrations/0001_knowledge_core.sql`（維持零更動）
  - `db/migrations/0002_disease_cert_v2.sql`（專案區、`requirement_guide`、SSOT 單一主檔索引、`doc_profile`、多條文 `placeholder_reference`、`metric_fact_entry`、雙模式 `self_assessment_*`、`audit_log` 只增不改觸發器、MVE 自動標記待重審觸發器、擴充 `v_graph_edge`）
  - `db/seed/0002_ckd_cert_demo.sql`（匯入 3 大章 10 小節 39 項 `DEMO-CKD-CERT` 示範結構，嚴守 `text_policy = 'summary'`）
  - `db/tests/smoke.sql`（#1～#10 實機冒煙測試全數通過）
- **應用層（`src/`）**：
  - `src/adapters/`：內容定址 SHA-256 不可變儲存（`storage.py`）、多格式解析含 `.docx` 合併格去重／殘留註解／表頭擷取（`parsers.py`）、PostgreSQL 16 + pgvector 持久化（`pg_repository.py`）
  - `src/core/`：環境設定（`config.py`）、領域套件載入與著作權檢查（`domain_pack.py`）、表頭感知＋台灣身分證檢查碼個資遮蔽（`pii_masker.py`）、SSOT 零差異防呆（`ssot_diff.py`）、代碼前綴權責推論（`owner_inference.py`）、核心組裝與攝取服務（`ingestion.py`）
  - `src/ai/`：七大任務 Pydantic 介面、`MaskedChunkPayload` 隔離界線與 1024 維向量閘道（`tasks.py`）
  - `src/api/` 與 `src/web/`：FastAPI REST 端點與 Jinja2 39 條示範展示頁
- **自動化測試與 CI**：
  - `tests/`：模擬 CKD 測試工廠＋單元／API／實機 PostgreSQL 持久化整合測試
  - `.github/workflows/ci.yml`：涵蓋 `pgvector/pgvector:pg16` 冒煙測試、DB 整合測試、`pytest`、SRS 規則與領域套件著作權檢查

## 3. 已完成 5-Loop 交付與商業擴展準備

1. **Loop 1–5 工程交付完成（33/33 M1＋M2 需求全達標）**：涵蓋雙病種（`ckd-cert` 39 條 ＋ `hf-cert` 24 條）、雙向知識圖譜、跨主檔三方校對（`GAUD-06`）、OOXML 圖表＋可插拔 OCR（`ING-03`）、內嵌截圖密碼學原檔溯源（`ING-05`）、模擬評鑑委員 Tracer 壓力測試（`GAUD-04`）、專案團隊成員與稽核軌跡（`CERT-04`、`NFRV-02`）、乾淨 `.docx`＋書籤專卷 PDF/ZIP 匯出、純離線 8 分頁 Web UI 與正式容器堆疊（`deploy/docker-compose.prod.yml`）。
2. **後續推廣與更多病種擴充**：可依 [patent-and-monetization.md](docs/00-project/patent-and-monetization.md)（v1.1，七項專利技術特徵）推進專利申請，並以零核心程式碼修改方式新增 AMI、Stroke、DM 等 `domain_packs/`。

## 4. 不可違反的開發紅線（摘自 `CLAUDE.md`）

- 呼叫方向嚴守由上往下：`web / api -> core -> ai / adapters`；`api` 與 `web` 不得直接呼叫 `adapters` 或 `ai`。
- 已合併之資料庫遷移（`0001_knowledge_core.sql`）不可修改；`non-full` 框架絕不可存入官方條文原文（`body_text` 必為 `NULL`）。
- 原檔不搬家；所有 AI 判斷必附出處並只接受去識別後切段（`MaskedChunkPayload`）；真實院內資料、密鑰與合約絕不進入程式庫。
