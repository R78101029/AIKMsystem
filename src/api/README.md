# `src/api/` Web API 介面層

- **職責**：透過 FastAPI 提供認證專案建立與應備盤點、領域套件匯入、白名單設定、成員登入、跨職類簡易收件連結（`ING-05`）、文件批次上傳／入庫、新舊版生命週期設定與純影像頁手動摘要補充等 HTTP 端點。
- **對外介面**：`create_app(service)`、`schemas.py`。
- **依賴**：僅呼叫 `src/core/`（透過 `CertWorkspaceService`）。
- **對應需求**：`CERT-01`、`CERT-02`、`CERT-04`、`ING-01`、`ING-02`、`ING-04`、`ING-05`。
