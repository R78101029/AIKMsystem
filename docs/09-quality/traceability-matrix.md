# 需求追溯矩陣

| 項目 | 內容 |
|---|---|
| 版次 | 0.4 |
| 日期 | 2026-12-06 |
| 狀態 | 基準（對應 `AIKM-REQ-002` v1.0，Sprint 1 實作已進場）。依 [ADR-0024](../adr/0024-pivot-single-disease-cert-graph-engine.md) 以 v2 為現行追溯主表 |

每條需求都要追溯到：決策（ADR）→ 設計 → 程式 → 測試。之後各欄由開發過程補上，必要時改以腳本產生。

## v2 現行活躍：單一疾病認證（CKD）M1（`AIKM-REQ-002` v1.0，共 28 條）

| 需求 | ADR | 設計 | 程式 | 測試 |
|---|---|---|---|---|
| CERT-01、04 | 0002、0024 | data-model-v2 §2、UC-V2-01 Stage 0 | db/0001＋0002；`src/core/{domain_pack_loader,auth,service,repository}.py`；`src/api/app.py` | smoke #8；`tests/test_{domain_pack_loader,api_sprint1,postgres_integration}.py` |
| CERT-02 | 0003、0024 | data-model-v2 §2 | db/0001＋0002；`src/core/domain_pack_loader.py` | smoke #1、#6；`tests/test_{domain_pack_loader,postgres_integration}.py` |
| ING-01、02、04、05 | 0004、0024 | arch-v2 §2、data-model-v2 §1～2、UC-V2-01 Stage 1 | db/0002；`src/adapters/{parsers,ocr_adapter,local_storage}.py`；`src/core/{pii_masker,version_detector,service}.py`；`src/api/app.py` | `tests/test_{parsers,pii_masker,version_detector,api_sprint1,postgres_integration}.py` |
| GRP-01～05 | 0001、0006、0024 | arch-v2 §2～3、data-model-v2 §2、UC-V2-01 Stage 2 | db/0001＋0002 `v_graph_edge`（Sprint 2 接續 `src/` 建圖） | smoke #3、#10 |
| GAUD-01～04 | 0006、0024 | arch-v2 §2～3、data-model-v2 §1～2、UC-V2-01 Stage 3/5 | db/0001＋0002 `surveyor_qa_item`（Sprint 3 實作） | |
| SA-01～06 | 0006、0024 | arch-v2 §2～3、data-model-v2 §2～3、UC-V2-01 Stage 4/5 | db/0002；`src/adapters/parsers.py`（預設 `.docx` 範本）；`EV-xxx` 主編號（Sprint 3 擴充） | smoke #9、#10；`tests/test_parsers.py` |
| AISV-01～03 | 0005、0006、0024 | arch-v2 §3、data-model-v2 §1 | db/0001＋0002；`src/ai/interfaces.py`（Sprint 2 接續） | |
| NFRV-01～03 | 0003、0007、0024 | data-model-v2 §3 | db/0002 `audit_log_immutable`；`pyproject.toml`；`.github/workflows/ci.yml` | smoke #7；`tests/test_postgres_integration.py` |

---

## v1 長期願景（已暫緩）：原 MVP-0（`AIKM-REQ-001`）

| 需求 | ADR | 設計 | 程式 | 測試 |
|---|---|---|---|---|
| ORG-01、02、14 | 0010、0020 | | | |
| ORG-06a | 0011 | | | |
| FW-01、03 | 0002 | data-model §1 | db/0001 | smoke #2 |
| FW-02 | 0003 | data-model §1 | db/0001 | smoke #1 |
| SPEC-01～03 | 0001、0002 | data-model §2 | db/0001 | smoke #2 |
| SPEC-07、08 | 0020 | data-model v0.2 #15、#17；UC-01 | | |
| TASK-01～05、11 | 0001、0015、0020 | UC-02 | | |
| DOC-01～03、07 | 0004 | data-model §3 | db/0001（部分） | |
| BOOT-01～04 | 0014、0019、0020 | | | eval/boot02-extraction（技術驗證） |
| CLS-01、02、CMP-01～02、CON-01、MAP-01 | 0005、0006 | UC-02 | | |
| REV-01、02、05 | 0006、0016、0020 | data-model §6 | db/0001（部分） | |
| DASH-01～03、06 | 0001、0016 | data-model §4 | db/0001（部分） | smoke #3 |
| AIS-01、02、05～07 | 0005、0006 | data-model §6 | db/0001（部分） | |
| AUD-01 | — | data-model | db/0001 | |
| NFR-05、08、09、11、12 | 0004～0007、0020 | | | |

說明：`db/0001` 是資料模型 v0.1 草稿，將依 v0.2（28 項修訂，含 ADR-0020～0023 與 UC-02／03 調整）透過 `db/migrations/0002_*.sql` 補齊。屆時並依 SRS v1.0 擴充補齊 MVP-1a／1b 追溯表。
