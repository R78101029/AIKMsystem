# 系統架構 v2：單一疾病認證（腎臟病）Graph 稽核與 Word 自評表引擎

| 項目 | 內容 |
|---|---|
| 文件編號 | AIKM-ARC-002 |
| 版次 | 0.2 |
| 狀態 | 草稿（現行活躍架構，對應 AIKM-REQ-002 v1.1-draft） |
| 日期 | 2026-12-06 |
| 依據 | ISO/IEC 29110 SI.3 架構設計；[ADR-0024](../adr/0024-pivot-single-disease-cert-graph-engine.md)；[ADR-0025](../adr/0025-dual-mode-bidirectional-graph-and-ledger.md) |

> 原全院性六層架構文件（[architecture.md](architecture.md)）轉列長期願景；現行 MVP 採本文件之極簡四層架構。

## 1. 極簡四層架構

```
┌───────────────────────────────────────────────────────────────────────┐
│ ① 介面層（Web UI）                                                     │
│   · 雙模式上傳與 SSOT 鎖定／去識別預覽 · 雙視圖 Graph（矩陣＋焦點圖）     │
│   · 跨條文指標帳本／懸空索取清單／預評 MVE 看板 · 並排編輯器與專卷匯出     │
├───────────────────────────────────────────────────────────────────────┤
│ ② 核心引擎層（Core Engine）                                            │
│   · 解析、SSOT Diff 與去識別管線（PDF/DOCX/PPTX/XLSX → 保留 locator）    │
│   · 雙向建圖引擎（Bottom-Up 佐證定位 ＋ Top-Down 引用抽取與佔位清單）     │
│   · 圖譜深度稽核（缺口／場域對稱／指標帳本／P-D 一致性／MVE 閉環連動）    │
│   · 雙模式自評與專卷引擎（空白或既有 .docx → 頁數閘門 → 逐條佐證 PDF）    │
├───────────────────────────────────────────────────────────────────────┤
│ ③ AI 服務層（AI Service Layer，沿用 ADR-0005 / ADR-0006）              │
│   · 7 大任務介面（不直接呼叫模型） · OpenAI 相容轉接器（雲端／地端切換） │
│   · 提示詞版本管理 · 呼叫紀錄（ai_run）· CKD 黃金測試集評測（AISV-03）   │
├───────────────────────────────────────────────────────────────────────┤
│ ④ 資料與儲存層（Data & Storage）                                       │
│   · PostgreSQL 16 + pgvector + v_graph_edge（無須外部圖資料庫）        │
│   · 著作權強制防線（ADR-0003） · 本機/S3 SHA-256 去重檔案儲存          │
└───────────────────────────────────────────────────────────────────────┘
```

**分層呼叫紀律**：由上往下單向依賴；核心引擎只能呼叫 AI 服務層的任務介面，不得直接呼叫 LLM SDK。

## 2. 雙模式與雙向建圖資料流（v2.1）

```
模式 A：空白 .docx 範本 ──┐
                          ├──► 解析條款樹與現有段落 ──► 專案邊界＋Data Cutoff
模式 B：既有自評表 .docx ─┤
        (+計畫書/簡報參考) │    ┌──► [AI: extract_references_and_metrics]
                          ▼    │       ├──► 懸空 SOP/會議日期 ──► Placeholder 跨單位索取清單
既有佐證 (SOP/會議/指標)       │       └──► 數據/閾值/分母 ──► 指標帳本 (Metric Ledger)
        │                      │
        ▼（保留 locator + 個資遮蔽 + SSOT Diff）
    [chunk + embedding]
        │
        ├──► [AI: profile_doc] ──► P/D/C/A、場域(care_settings)、實質修訂日
        ├──► [AI: place_in_framework] ──► 對應 39 條位置＋原文頁碼出處
        └──► [AI: link_documents] ──► 跨文件 P ↔ D ↔ C ↔ A 連線
                                        │
                                        ▼
        前次認證/預評意見 ──► MVE 閉環看板 ◄──► 人審確認／編修知識圖譜（Graph）
                                        │
                    ┌───────────────────┴───────────────────┐
                    ▼                                       ▼
      [AI: audit_consistency]                 [AI: draft_self_assessment]
      [AI: audit_self_assessment_claims]       空白起草 / 既有段落 Diff 修訂
       缺口/斷鏈/場域不對稱/                    附 [佐證 p.X] 或【待補證據】
       自評內部跨條文矛盾 & 算術錯                    │
                    │                                 ▼
                    ▼                        並排審修 ──► LibreOffice 頁數閘門(≤2p)
            補件／索取／修訂待辦                        ├──► 回填 .docx + 索引
                                                       └──► pypdf 逐條合併 X.X.X_佐證.pdf
```

## 3. 七大 AI 任務介面（`src/ai/tasks/`）

所有任務輸入僅傳遞必要切段與指引，輸出強制要求結構化 JSON 與原文出處參照（`chunk_id` / `page` / `quote`），預設狀態為待人審：

| 任務代號 | 功能 | 對應需求 |
|---|---|---|
| `profile_doc` | 判讀文件角色（P/D/C/A）、涵蓋期間、照護階段、照護場域（`care_settings`）與最後實質修訂日 | `GRP-01` |
| `place_in_framework` | 依條款結構與自撰 `criteria_guide` 反推文件對應之 39 條認證基準與涵蓋程度 | `GRP-02` |
| `link_documents` | 推論文件間 `implements`／`evidences`／`improves` 關係，串起 PDCA 鏈 | `GRP-03` |
| `extract_references_and_metrics` | 從既有自評表與計畫書抽取引用之 SOP 編號／會議日期（建構佔位節點），及數據／指標分子分母與期間（入帳指標帳本） | `GRP-06`、`GAUD-05` |
| `audit_consistency` | 沿 `P ↔ D/C` 連線比對規範與執行落差、機構邊界與多場域對稱性，產出 `Find → Explain → Grade` 與關鍵要素檢查 | `GAUD-01`～`GAUD-03` |
| `audit_self_assessment_claims` | M1 檢核自評表 `.docx` 內部跨條文數字矛盾、分子分母算術加總與 Data Cutoff 不一致（M2 擴充跨簡報／計畫書三方校對） | `GAUD-05`（M2 擴充 `GAUD-06`） |
| `draft_self_assessment` | 依單一條款之已確認 Graph 證據與指標帳本產出空白草稿或既有段落 Diff 修訂建議，強制標記 `[佐證編號 p.X]` 與 `【待補證據】` | `SA-02` |

## 4. 技術選型（MVP M1）

| 層級 | 選型 | 說明 |
|---|---|---|
| 後端與 API | Python 3.12 + FastAPI | 文件解析與 AI 生態系完整，便於處理 Word/PPT/PDF |
| 文件解析與匯出 | `pymupdf` / `pdfplumber`、`python-docx`、`python-pptx`、`openpyxl`、`pypdf` | 精準抽取頁碼／投影片／儲存格位置、原樣回填 `.docx` 表格，並依頁碼合併帶書籤之逐條 `X.X.X_佐證.pdf` |
| 排版渲染閘門 | Headless LibreOffice（`soffice --headless --convert-to pdf`） | 於匯出前轉渲染 PDF，實測每條實際頁數（≤ 2 頁閘門）並供給專卷合成使用 |
| 個資遮蔽 | 規則正則＋可選地端 NER | 遮蔽病歷號、身分證、姓名、電話（`ING-04`） |
| 資料庫與圖譜 | PostgreSQL 16 + `pgvector` + SQL 遞迴 CTE / `v_graph_edge` | 復用 `0001_knowledge_core.sql`，免除多資料庫維運負擔 |
| 前端介面 | Jinja2 / HTMX ＋ 輕量互動圖譜元件（如 Cytoscape.js 或 SVG Ego Graph） | 開發輕快，專注覆蓋矩陣、焦點圖、指標帳本、MVE 看板與並排自評編輯器 |
| 模型連接 | OpenAI 相容介面（開發期可用雲端 API；院內可接 Ollama / vLLM 地端模型） | 遵守 `AISV-01` 與 `NFRV-01` |
