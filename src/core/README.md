# `src/core/` 核心引擎層

- **職責**：疾病認證專案工作區（`CERT-01`/`04`）、領域套件載入與著作權檢查（`CERT-02`、ADR-0003）、病人必遮＋團隊白名單雙軌去識別（`ING-04`）、新舊版規章相似度偵測（`ING-01`）、文件入庫與跨職類收件（`ING-01`/`02`/`05`），以及資料存取抽象（`PostgresRepository` / `InMemoryRepository`）。
- **對外介面**：`CertWorkspaceService`、`DomainPackLoader`、`PiiMasker`、`detect_similar_versions`、`WorkspaceRepository`。
- **依賴**：僅依賴 `src/adapters/`（不直接呼叫外部 LLM SDK，不寫死任何醫療專有名詞）。
- **對應需求**：`CERT-01`、`CERT-02`、`CERT-04`、`ING-01`、`ING-02`、`ING-04`、`ING-05`、`NFRV-02`。
