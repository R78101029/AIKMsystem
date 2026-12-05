# 需求追溯矩陣

| 項目 | 內容 |
|---|---|
| 版次 | 0.2 |
| 日期 | 2026-12-05 |
| 狀態 | 草稿。依 [ADR-0024](../adr/0024-pivot-single-disease-cert-graph-engine.md) 改以 v2（`AIKM-REQ-002`）為現行追溯主表 |

每條需求都要追溯到：決策（ADR）→ 設計 → 程式 → 測試。之後各欄由開發過程補上，必要時改以腳本產生。

## v2 現行活躍：單一疾病認證（CKD）M1（`AIKM-REQ-002`）

| 需求 | ADR | 設計 | 程式 | 測試 |
|---|---|---|---|---|
| CERT-01、04 | 0002、0024 | data-model-v2 §2 | db/0001＋0002（待實作） | |
| CERT-02 | 0003、0024 | data-model-v2 §2 | db/0001 | smoke #1 |
| ING-01、02、04 | 0004、0024 | arch-v2 §2、data-model-v2 §1 | | |
| GRP-01～05 | 0001、0006、0024 | arch-v2 §2～3、data-model-v2 §2 | db/0001 `v_graph_edge` | smoke #3 |
| GAUD-01～03 | 0006、0024 | arch-v2 §3、data-model-v2 §1 | db/0001 | |
| SA-01～05 | 0006、0024 | arch-v2 §2～3、data-model-v2 §2 | | |
| AISV-01～03 | 0005、0006、0024 | arch-v2 §3、data-model-v2 §1 | db/0001 | |
| NFRV-01～03 | 0003、0007、0024 | data-model-v2 §3 | | |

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
