# 系統架構 v2：單一疾病認證（腎臟病）Graph 稽核與 Word 自評表引擎

| 項目 | 內容 |
|---|---|
| 文件編號 | AIKM-ARC-002 |
| 版次 | 0.1 |
| 狀態 | 草稿（現行活躍架構，對應 AIKM-REQ-002） |
| 日期 | 2026-12-05 |
| 依據 | ISO/IEC 29110 SI.3 架構設計；[ADR-0024](../adr/0024-pivot-single-disease-cert-graph-engine.md) |

> 原全院性六層架構文件（[architecture.md](architecture.md)）轉列長期願景；現行 MVP 採本文件之極簡四層架構。

## 1. 極簡四層架構

```
┌───────────────────────────────────────────────────────────────────────┐
│ ① 介面層（Web UI）                                                     │
│   · 文件拖拉上傳與去識別預覽      · 雙視圖 Graph（覆蓋矩陣＋局部焦點圖）   │
│   · 圖譜稽核發現與斷鏈清單        · 並排式 Word 自評編輯器與一鍵匯出       │
├───────────────────────────────────────────────────────────────────────┤
│ ② 核心引擎層（Core Engine）                                            │
│   · 解析與去識別管線（PDF/DOCX/PPTX/XLSX → 保留頁碼/投影片 locator）   │
│   · 反推定位與建圖（定性 P/D/C/A → 對應條款 → 跨文件建邊 → 人審鎖定）  │
│   · 圖譜深度稽核（缺口／PDCA 斷鏈／跨期缺漏／P-D 一致性／要素檢查）    │
│   · 自評表引擎（.docx 範本解析 → 撈取已確認 Graph 切段 → 回填匯出）    │
├───────────────────────────────────────────────────────────────────────┤
│ ③ AI 服務層（AI Service Layer，沿用 ADR-0005 / ADR-0006）              │
│   · 5 大任務介面（不直接呼叫模型） · OpenAI 相容轉接器（雲端／地端切換） │
│   · 提示詞版本管理 · 呼叫紀錄（ai_run）· CKD 黃金測試集評測（AISV-03）   │
├───────────────────────────────────────────────────────────────────────┤
│ ④ 資料與儲存層（Data & Storage）                                       │
│   · PostgreSQL 16 + pgvector + v_graph_edge（無須外部圖資料庫）        │
│   · 著作權強制防線（ADR-0003） · 本機/S3 SHA-256 去重檔案儲存          │
└───────────────────────────────────────────────────────────────────────┘
```

**分層呼叫紀律**：由上往下單向依賴；核心引擎只能呼叫 AI 服務層的任務介面，不得直接呼叫 LLM SDK。

## 2. Bottom-Up 資料流

```
空白 .docx 自評表範本 ──► 解析表格列與條款樹對照 ──┐
                                                    ▼
既有文件（PDF/Word/PPT/Excel）               認證標準框架 + Criteria Guide
        │                                           │
        ▼（保留頁碼切段 + 個資遮蔽 + 向量化）          │
    [chunk + embedding]                             │
        │                                           │
        ├──► [AI: profile_doc] ──► 文件定性（P/D/C/A、期間、照護階段）
        ├──► [AI: place_in_framework] ──► 判讀對應條款＋原文頁碼出處
        └──► [AI: link_documents] ──► 跨文件 P ↔ D ↔ C ↔ A 連線
                                        │
                                        ▼
                            人審確認／編修知識圖譜（Graph）
                                        │
                    ┌───────────────────┴───────────────────┐
                    ▼                                       ▼
          [AI: audit_consistency]                 [AI: draft_self_assessment]
       缺口、PDCA 斷鏈、P vs D/C 矛盾            撈取已確認切段＋數據，每句附 [佐證 p.X]
                    │                            缺證據標【待補證據】，絕不編造
                    ▼                                       │
             補件／改善清單                                 ▼
                                                並排式人審修訂 ──► 回填原 .docx 匯出
                                                                ＋ 條款佐證索引＋附件打包
```

## 3. 五大 AI 任務介面（`src/ai/tasks/`）

所有任務輸入僅傳遞必要切段與指引，輸出強制要求結構化 JSON 與原文出處參照（`chunk_id` / `page` / `quote`），預設狀態為待人審：

| 任務代號 | 功能 | 對應需求 |
|---|---|---|
| `profile_doc` | 判讀文件角色（P/D/C/A）、涵蓋期間、臨床照護階段與關鍵實體 | `GRP-01` |
| `place_in_framework` | 依條款結構與醫點自撰 `criteria_guide` 反推文件對應之認證條款與涵蓋程度 | `GRP-02` |
| `link_documents` | 推論文件間 `implements`／`evidences`／`improves` 關係，串起 PDCA 鏈 | `GRP-03` |
| `audit_consistency` | 沿 `P ↔ D/C` 連線比對規範與執行落差，產出 `Find → Explain → Grade` 與關鍵要素檢查 | `GAUD-02`、`GAUD-03` |
| `draft_self_assessment` | 依單一條款之已確認 Graph 證據撰寫自評段落，強制標記 `[佐證編號 p.X]` 與 `【待補證據】` | `SA-02` |

## 4. 技術選型（MVP M1）

| 層級 | 選型 | 說明 |
|---|---|---|
| 後端與 API | Python 3.12 + FastAPI | 文件解析與 AI 生態系完整，便於處理 Word/PPT/PDF |
| 文件解析與匯出 | `pymupdf` / `pdfplumber`、`python-docx`、`python-pptx`、`openpyxl` | 精準抽取頁碼／投影片／儲存格位置並原樣回填 `.docx` 表格 |
| 個資遮蔽 | 規則正則＋可選地端 NER | 遮蔽病歷號、身分證、姓名、電話（`ING-04`） |
| 資料庫與圖譜 | PostgreSQL 16 + `pgvector` + SQL 遞迴 CTE / `v_graph_edge` | 復用 `0001_knowledge_core.sql`，免除多資料庫維運負擔 |
| 前端介面 | Jinja2 / HTMX ＋ 輕量互動圖譜元件（如 Cytoscape.js 或 SVG Ego Graph） | 開發輕快，專注覆蓋矩陣、局部焦點圖與並排自評編輯器 |
| 模型連接 | OpenAI 相容介面（開發期可用雲端 API；院內可接 Ollama / vLLM 地端模型） | 遵守 `AISV-01` 與 `NFRV-01` |
