# `src/core` — 疾病認證核心業務邏輯層

## 職責
- 依據四層架構（[AIKM-ARC-002](../../docs/02-architecture/architecture-v2-disease-cert.md)）承接上層 API／Web 請求，編排領域套件載入、台灣醫療個資遮蔽、SSOT 主檔實質差異比對與文件攝取流程。
- **嚴禁**在此層寫死特定醫院名稱或外部官方條文原文（`ADR-0003`、`ADR-0013`）。

## 對外公開介面
- `config.Settings`：環境變數設定載入。
- `domain_pack.load_domain_pack(path)`：載入並驗證領域套件（強制檢查著作權防線）。
- `pii_masker.mask_pii(text)`、`pii_masker.mask_chunk_pii(text, locator)`：偵測並遮蔽表頭感知欄位及具標籤之身分證字號（檢查碼驗證）、病歷號、電話與病人姓名。
- `ssot_diff.evaluate_ssot_status(...)`：檢出二進位重複與「改名未改內容」零差異警示，管理唯一 `is_active_master`。
- `owner_inference.infer_owner_unit(ref_key, custom_rules)`：依引用代碼前綴推論權責單位。
- `ingestion.IngestionService`、`ingestion.PostgresProjectRepository`、`ingestion.InMemoryProjectRepository`、`ingestion.build_ingestion_service`：專案建置、多格式攝取與核心組裝工廠。

## 依賴模組
- `src/adapters`（檔案儲存與格式解析）
- `src/ai`（僅透過抽象任務／嵌入介面呼叫，不直接依賴 LLM SDK）

## 對應需求
- `CERT-01`、`CERT-02`、`CERT-04`、`ING-01`、`ING-02`、`ING-04`、`GRP-06`、`SA-04`
