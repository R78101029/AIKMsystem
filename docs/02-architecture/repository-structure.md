# 程式庫資料夾結構

| 項目 | 內容 |
|---|---|
| 版次 | 1.1 |
| 狀態 | 已確認（2026-12-08 納入 Loop 5 M1＋M2 完整企業版雙病種架構） |
| 日期 | 2026-12-08 |

標示 ✅ 的資料夾已經建立；標示 ⏳ 的資料夾在開始實作時才建立，避免出現空資料夾。

```
AIKMsystem/
├── README.md                    專案入口
├── CHANGELOG.md            ✅   版本變更紀錄
├── CLAUDE.md                    AI 助手協作規則
├── pyproject.toml          ✅   Python 套件與 pytest 設定
│
├── docs/                   ✅   文件（依 ISO/IEC 29110 生命週期編號）
│   ├── 00-project/              專案計畫、交接摘要、合規檢核表、專利揭露與商業藍圖（`patent-and-monetization.md`）
│   ├── 01-requirements/         需求規格書（現行活躍 v2：requirements-v2-disease-cert.md；長期願景 v1：requirements.md）
│   ├── 02-architecture/         系統架構（現行活躍 v2：architecture-v2-disease-cert.md；長期願景 v1：architecture.md）
│   ├── 03-design/               資料模型設計（現行活躍 v2：data-model-v2-disease-cert.md）
│   ├── 04-test/                 測試計畫、測試報告、黃金測試集說明
│   ├── 05-release/              各版本發行說明
│   ├── 06-deployment/           安裝、升級、備份還原、導入檢核表
│   ├── 07-user/                 使用者手冊、教育訓練教材
│   ├── 08-security/             資安、個資、威脅分析、SBOM
│   ├── 09-quality/              開發程序、需求追溯矩陣、審查紀錄
│   ├── adr/                     架構決策紀錄（ADR-0001～0025）
│   └── discussions/             討論紀錄（依日期命名）
│
├── src/                    ✅   程式碼（v2.1 四層完整產品架構）
│   ├── core/                    疾病認證核心：設定、多病種領域套件登錄、個資遮蔽、SSOT Diff、攝取與截圖溯源、雙向圖譜、帳本稽核、三方主檔校對、Tracer 模擬器、MVE、自評編譯、商業 ROI 與示範生成器
│   ├── ai/                      AI 服務層：七大任務介面（含 HF／CKD 雙病種指標與圖表數據解析）、OpenAI 相容＋離線引擎與 `AiRunTelemetry`
│   ├── adapters/                內容定址儲存、多格式＋OOXML 圖表＋可插拔 OCR 解析、PG16 持久化（`0001..0003`）、`docx` 清稿匯出與書籤 PDF 專卷合成
│   ├── api/                     FastAPI REST API（多病種框架、CKD/HF 一鍵示範、三方校對、截圖綁定、Tracer、團隊成員、Audit Log 與匯出）
│   └── web/                     純離線零 CDN 八分頁互動工作台（含跨主檔三方對照、截圖 SHA-256 溯源與委員 Tracer 模擬看板）
│
├── domain_packs/           ✅   領域套件（內容資產，有獨立的版本）
│   └── healthcare/
│       ├── ckd-cert/            慢性腎臟病認證 39 條示範骨架（text_policy=summary）
│       └── hf-cert/             心衰竭認證 24 條示範骨架（text_policy=summary）
│
├── db/                     ✅   資料庫遷移腳本、示範資料、SQL 測試
├── eval/                   ✅   AI 黃金測試集（`boot02-extraction/` ＋ `ckd-v2-golden/` 100% 合成臨床評測）
├── tests/                  ✅   單元測試／紅隊對抗 E2E／實機 PostgreSQL 整合測試（`test_loop1..4`）
├── deploy/                 ✅   開發（`docker-compose.dev.yml`）與純離線正式（`Dockerfile`、`docker-compose.prod.yml`）容器設定
├── tools/                  ✅   開發輔助腳本
└── .github/                ✅   PR 範本、Issue 範本、CI 工作流程（`.github/workflows/ci.yml`）
```

## 規則

- **每個模組資料夾都要有 README**，說明：這個模組做什麼、對外提供哪些介面、依賴哪些模組、對應哪些需求編號。
- 模組之間只能透過公開介面互相呼叫，不可以讀取別的模組的內部資料表。
- 領域套件與程式碼分開：內容資產有自己的版本號與授權問題。
- **不可以進入程式庫的東西**：合約、報價、院方的真實資料、密鑰。`data/`、`private/`、`.env` 已經列在 `.gitignore`。
