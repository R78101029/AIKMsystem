# `src/adapters/` 轉接器層

- **職責**：封裝外部檔案格式解析、純影像掃描頁輕量 OCR、不可覆寫檔案儲存（ADR-0004）與 PostgreSQL 16 + pgvector 連線。
- **對外介面**：
  - `models.py`：`ParsedChunk`、`ParseResult`
  - `ocr_adapter.py`：`OcrAdapter` 介面與 `LocalOcrAdapter`（優先 `rapidocr_onnxruntime` / `tesseract`，缺席時安全回傳 `None` 供 `ING-02` 標記待補摘要）
  - `parsers.py`：`parse_document`（支援 `.pdf`、`.docx`、`.pptx`、`.xlsx`、`.md`/`.txt`）與 `build_default_self_assessment_docx`
  - `local_storage.py`：`StorageAdapter` 與 `LocalStorageAdapter`（依 SHA-256 去重並只增不覆寫）
  - `db.py`：`get_connection`（設定 `search_path = km, public`）
- **依賴**：標準庫、檔案解析套件與 `psycopg`，不依賴 `core/` 或 `api/`。
- **對應需求**：`ING-01`、`ING-02`、`SA-01`、`NFRV-01`。
