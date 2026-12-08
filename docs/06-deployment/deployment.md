# 部署與開發環境文件

| 項目 | 內容 |
|---|---|
| 文件編號 | AIKM-OPS-001 |
| 版次 | 1.0 |
| 狀態 | 定稿（v2.1 離線正式版就緒） |
| 日期 | 2026-12-07 |

> 目標：任何接手的工程師只看這份文件就能把資料庫、FastAPI 後端與測試環境架起來。每次架構變動都要同步更新。

## 1. 目前狀態（v2.1 Loop 1–4 全功能完成）
- **資料庫層**：PostgreSQL 16 + `pgvector`（`0001_knowledge_core.sql` ＋ `0002_disease_cert_v2.sql`＋ `0001`/`0002` seed 與 `smoke.sql`）。
- **應用層**：Python 3.11+ FastAPI 完整後端與零 CDN 離線 6 分頁 Web UI（`src/adapters`、`src/core`、`src/ai`、`src/api`、`src/web`），整合雙向知識圖譜、假修訂過濾、跨條文指標帳本稽核、預評 MVE 閉環連動、零幻覺自評編譯器、物理 ≤ 2 頁閘門、乾淨 `.docx` 與帶書籤 `X.X.X_佐證.pdf` / `.zip` 匯出、一鍵 CKD 示範沙盒與商業 ROI 計量。

## 2. 環境需求
- Python 3.11 以上（建議搭配 `.venv`）
- PostgreSQL 16 + pgvector 0.6 以上
- Docker 與 Docker Compose（或本機安裝 `postgresql-16` 與 `postgresql-16-pgvector`）

## 3. 資料庫啟動與驗證（Docker）

```bash
cp .env.example .env
make db-up
make db-migrate
make db-seed
make db-test
```

（seed 只能套用一次；要從零重建可使用 `make db-reset`，或手動執行 `docker compose -f deploy/docker-compose.dev.yml --env-file .env down -v` 後重跑。）

Windows PowerShell 若未安裝 `make`，可直接透過 `docker compose -f deploy/docker-compose.dev.yml --env-file .env exec -T db psql -v ON_ERROR_STOP=1 -U km -d km -f /db/...` 依序套用 `migrations/*.sql`、`seed/*.sql` 與 `tests/smoke.sql`。

不使用 Docker（Linux 本機已安裝 PostgreSQL 16 與 pgvector）：

```bash
./tools/db-test-local.sh
```

## 4. Python 應用與測試啟動

```bash
python -m venv .venv
# Windows: .venv\Scripts\activate  |  Linux/macOS: source .venv/bin/activate
pip install -e ".[dev]"

# 執行單元測試與 API 整合測試
pytest -v

# 連同實機 Docker PostgreSQL 跑持久化整合測試
# Windows PowerShell: $env:AIKM_TEST_DATABASE_URL="postgresql://km:change_me@localhost:5432/km"
AIKM_TEST_DATABASE_URL=postgresql://km:change_me@localhost:5432/km pytest -v

# 啟動 FastAPI 開發伺服器（瀏覽器開啟 http://127.0.0.1:8000）
uvicorn src.api.app:app --reload
```

## 5. 資料庫遷移規則
- 檔案放 `db/migrations/`，以四位數字遞增命名：`0002_xxx.sql`
- **已合併到主線的 migration 不得修改，只能新增**（`0001_knowledge_core.sql` 嚴禁修改）
- 每個 migration 包在 `BEGIN; … COMMIT;` 內
- `db/seed/` 只放虛構示範資料，不得含真實院內資料或受著作權保護的條文

## 6. 院內地端純離線正式部署（`deploy/docker-compose.prod.yml`）
- **一鍵容器化正式 stack**：已提供 [`deploy/Dockerfile`](../../deploy/Dockerfile)（Python 3.12-slim + LibreOffice Headless + `fonts-noto-cjk` 繁體中文字體，非 root `aikm` 使用者與 `/health` 探針）與 [`deploy/docker-compose.prod.yml`](../../deploy/docker-compose.prod.yml)（`pgvector/pgvector:pg16` + 持久化 `pgdata_prod` / `aikm_blobs_prod` 磁碟區）。
- **啟動方式**（務必先複製 `.env.example` 為 `.env` 並更換正式密碼）：
  ```bash
  docker compose -f deploy/docker-compose.prod.yml --env-file .env up -d --build
  ```
- **備份與安全**：每日 `pg_dump` + WAL 歸檔及 blob volume 快照；密鑰一律透過 `.env` 或秘密管理注入；`AIKM_ENABLE_REMOTE_LLM=false` 可於完全無網際網路環境運行確定性引擎，或透過 `AIKM_LLM_BASE_URL` 指向院內 Ollama／vLLM 端點。
