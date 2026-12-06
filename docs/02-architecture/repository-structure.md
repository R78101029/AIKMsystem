# 程式庫資料夾結構

| 項目 | 內容 |
|---|---|
| 版次 | 0.4 |
| 狀態 | 已確認（2026-12-06 Sprint 1 建立 `src/` 與 `tests/`） |
| 日期 | 2026-12-06 |

標示 ✅ 的資料夾已經建立；標示 ⏳ 的資料夾在開始實作時才建立，避免出現空資料夾。

```
AIKMsystem/
├── README.md                    專案入口
├── CHANGELOG.md            ✅   版本變更紀錄
├── CLAUDE.md                    AI 助手協作規則
├── pyproject.toml               Python 套件與 pytest 設定
│
├── docs/                   ✅   文件（依 ISO/IEC 29110 生命週期編號）
│   ├── 00-project/              專案計畫、交接摘要、合規檢核表
│   ├── 01-requirements/         需求規格書（現行活躍 v2：requirements-v2-disease-cert.md；長期願景 v1：requirements.md）
│   ├── 02-architecture/         系統架構（現行活躍 v2：architecture-v2-disease-cert.md；長期願景 v1：architecture.md）
│   ├── 03-design/               資料模型設計（現行活躍 v2：data-model-v2-disease-cert.md）
│   ├── 04-test/                 測試計畫、測試報告、黃金測試集說明
│   ├── 05-release/              各版本發行說明
│   ├── 06-deployment/           安裝、升級、備份還原、導入檢核表
│   ├── 07-user/                 使用者手冊、教育訓練教材
│   ├── 08-security/             資安、個資、威脅分析、SBOM
│   ├── 09-quality/              開發程序、需求追溯矩陣、審查紀錄
│   ├── adr/                     架構決策紀錄（ADR-0001～0024）
│   └── discussions/             討論紀錄（依日期命名）
│
├── src/                    ✅   程式碼（Sprint 1 四層底座已建置）
│   ├── core/                    疾病認證核心：開案盤點、白名單去識別、新舊版偵測、入庫編排與儲存庫
│   ├── ai/                      AI 服務層：六大任務介面、OpenAI 相容端點設定（Sprint 2 接續實作）
│   ├── adapters/                檔案儲存、PDF/DOCX/PPTX/XLSX/MD 解析、輕量 OCR 與 Postgres 連線
│   ├── api/                     FastAPI 介面
│   └── web/                     輕量介面（⏳ Sprint 2 建置：覆蓋矩陣、Ego Graph、並排自評編輯器）
│
├── domain_packs/           ✅   領域套件（內容資產，有獨立的版本）
│   └── healthcare/
│       └── ckd-cert/            慢性腎臟病認證示範骨架（text_policy=summary，自撰評核指引）
│
├── db/                     ✅   資料庫遷移腳本、示範資料、SQL 測試
├── eval/                   ✅   AI 黃金測試集（只放去識別化資料或模擬資料）與評測腳本
├── tests/                  ✅   單元測試／API 測試／PostgreSQL 整合測試
├── deploy/                 ✅   容器設定、安裝腳本、環境範本
├── tools/                  ✅   開發輔助腳本與合成 CKD 測試資料產生器
└── .github/                ✅   PR 範本、Issue 範本、CI 工作流程（`.github/workflows/ci.yml`）
```

## 規則

- **每個模組資料夾都要有 README**，說明：這個模組做什麼、對外提供哪些介面、依賴哪些模組、對應哪些需求編號。
- 模組之間只能透過公開介面互相呼叫，不可以讀取別的模組的內部資料表。
- 領域套件與程式碼分開：內容資產有自己的版本號與授權問題。
- **不可以進入程式庫的東西**：合約、報價、院方的真實資料、密鑰。`data/`、`private/`、`.env` 已經列在 `.gitignore`。
