# `src/` 程式碼模組總覽

依據 `AIKM-ARC-002 v0.2`（[系統架構 v2](../docs/02-architecture/architecture-v2-disease-cert.md)）採極簡四層架構與嚴格由上往下單向依賴：

1. [`api/`](api/README.md) — Web API 介面層（FastAPI 路由與 Pydantic schema）
2. [`core/`](core/README.md) — 核心引擎層（開案盤點、雙軌去識別、新舊版偵測、入庫流程編排、資料庫與記憶體儲存庫）
3. [`ai/`](ai/README.md) — AI 服務層（六大任務介面與 OpenAI 相容轉接器定義，ADR-0005）
4. [`adapters/`](adapters/README.md) — 儲存與解析轉接器層（PDF/DOCX/PPTX/XLSX/MD 解析、影像頁輕量 OCR、SHA-256 不可覆寫儲存、PostgreSQL 連線）

- **禁止**核心層寫死醫療病種或專有名詞（一律從 `domain_packs/` 匯入，ADR-0013）。
- **禁止**應用／核心層直接呼叫外部 LLM SDK，一律經由 `ai/` 介面。
