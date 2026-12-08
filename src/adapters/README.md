# `src/adapters` — 外部儲存與多格式文件解析轉接器

## 職責
- 依據四層架構（[AIKM-ARC-002](../../docs/02-architecture/architecture-v2-disease-cert.md)）位於底層轉接器，負責將實體檔案 I/O 與第三方文件格式解析庫（`pymupdf`、`python-docx`、`python-pptx`、`openpyxl`）與核心業務邏輯隔離。
- 不直接存取資料庫或呼叫 LLM。

## 對外公開介面
- `storage.LocalContentAddressedStorage`：以 SHA-256 寫入不可變證據與主檔副本（落實 `ADR-0004`、`ING-01`）。
- `parsers.parse_document_bytes(filename, content)`：解析 `.pdf`、`.docx`（含合併儲存格去重與註解）、`.pptx`、`.xlsx`、`.csv`、`.md`/`.txt`，回傳保留表頭與頁碼 `locator` 之 `ParsedDocument`。
- `pg_repository.PgProjectStore`：PostgreSQL 16 + `pgvector` 資料存取轉接器（寫入專案、文件、圖譜、帳本、MVE、自評草稿、向量與 `audit_log`）。
- `pdf_binder.py`：A4 12pt 物理版面頁數計算、LibreOffice 渲染橋接與帶書籤專卷 PDF 合成。
- `docx_exporter.py`：`.docx` 原樣回填、XML 審閱註解剝除與佐證 `.zip` 打包。

## 依賴模組
- 僅依賴標準函式庫、`psycopg` 與文件解析套件，不依賴 `src/core`、`src/ai`、`src/api`、`src/web`。

## 對應需求
- `ING-01`、`ING-02`、`SA-01`、`SA-04`
