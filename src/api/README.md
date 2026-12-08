# `src/api` — FastAPI REST 介面層

## 職責
- 依據 [AIKM-ARC-002](../../docs/02-architecture/architecture-v2-disease-cert.md) 位於介面層，負責 HTTP 請求驗證、序列化與路由分派，並掛載 `src/web` 頁面路由。
- 不直接存取檔案解析庫或資料庫，一律透過 `src/core` 服務操作。

## 對外公開介面
- `app.create_app(settings=None, repo=None)`：建立 FastAPI 應用程式。
- 端點：`/health`、`/api/v1/domain-packs/ckd-cert`、`/api/v1/demo/bootstrap`、`/api/v1/projects`（含 `/ingest`、`/graph/*`、`/placeholders/*`、`/audit`、`/mve/*`、`/drafts/*`、`/export/*`）。

## 依賴模組
- `src/core`
- `src/web`

## 對應需求
- `CERT-01`、`CERT-04`、`ING-01`、`ING-02`、`ING-04`、`NFRV-01`
