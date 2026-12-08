# 需求追溯矩陣

| 項目 | 內容 |
|---|---|
| 版次 | 1.1 |
| 日期 | 2026-12-08 |
| 狀態 | 已驗證（M1＋M2 全部 33/33 條需求 100% 完成實作與黃金集驗證） |

每條需求都要追溯到：決策（ADR）→ 設計 → 程式 → 測試。之後各欄由開發過程補上，必要時改以腳本產生。

## v2 現行活躍：單一疾病認證（CKD）M1＋M2（`AIKM-REQ-002` v1.1-draft）

| 需求 | ADR | 設計 | 程式 | 測試 |
|---|---|---|---|---|
| CERT-01、04 | 0002、0024、0025 | data-model-v2 §2.1 | `db/0001+0002`、`src/core/domain_pack.py`、`src/adapters/pg_repository.py`、`src/core/ingestion.py`、`src/api/app.py` | `tests/test_domain_pack_and_seed.py`、`tests/test_loop5_m2_enterprise.py` |
| CERT-02 | 0003、0024 | data-model-v2 §2.1 | `db/0001+0002`、`src/core/domain_pack.py` | smoke #1/#6/#11、`tests/test_domain_pack_and_seed.py` |
| CERT-03（M2） | 0013、0024 | data-model-v2 §2.1 | `domain_packs/healthcare/hf-cert/`、`db/0003_hf_cert_demo.sql`、`DomainPackRegistry`、`PostgresProjectRepository` | smoke #11、`eval/ckd-v2-golden/`、`tests/test_loop5_m2_enterprise.py` |
| ING-01、02、04 | 0004、0024、0025 | arch-v2 §2、data-model-v2 §1/§2.1 | `db/0002`、`src/adapters/storage.py`、`src/adapters/parsers.py`、`src/adapters/pg_repository.py`、`src/core/pii_masker.py`、`src/core/ssot_diff.py`、`src/core/ingestion.py` | smoke #8、`tests/test_parsers_locators.py`、`tests/test_pii_masker.py`、`tests/test_ssot_diff.py`、`tests/test_api_ingest.py`、`tests/test_pg_integration.py` |
| ING-03、05（M2） | 0024、0025 | arch-v2 §4 | `db/0003` `embedded_media_object`、`src/adapters/parsers.py`（OOXML 圖表＋掃描 OCR＋SHA-256）、`src/core/ingestion.py` | smoke #12、`tests/test_loop5_m2_enterprise.py` |
| GRP-01～05 | 0001、0006、0024、0025 | arch-v2 §2～3、data-model-v2 §2.1 | `db/0001+0002`、`src/ai/gateway.py`、`src/core/graph_engine.py` | smoke #3/#10、`tests/test_loop1_graph_and_mve.py`、`eval/ckd-v2-golden/` |
| GRP-06 | 0025 | arch-v2 §2～3、data-model-v2 §2.1 | `db/0002` `placeholder_reference`、`src/core/owner_inference.py`、`src/core/graph_engine.py` | smoke #10、`tests/test_loop1_graph_and_mve.py`、`tests/test_loop4_redteam_e2e.py` |
| GAUD-01～03 | 0006、0024、0025 | arch-v2 §3、data-model-v2 §1/§2.1 | `db/0001+0002`、`src/core/audit_engine.py` | `tests/test_loop2_audit_and_export.py`、`eval/ckd-v2-golden/` |
| GAUD-05 | 0025 | arch-v2 §2～3、data-model-v2 §2.1 | `db/0002` `metric_fact_entry`、`src/core/audit_engine.py` | `tests/test_loop2_audit_and_export.py`、`eval/ckd-v2-golden/` |
| GAUD-07 | 0025 | arch-v2 §2、data-model-v2 §2.2 | `db/0002` `trg_mve_resync_draft`、`src/core/mve_tracker.py` | smoke #9、`tests/test_loop1_graph_and_mve.py`、`tests/test_loop4_redteam_e2e.py` |
| GAUD-04、06（M2） | 0024、0025 | arch-v2 §3、data-model-v2 §2.1 | `db/0003` `tracer_question`、`src/core/tracer_engine.py`、`src/core/triangulation_engine.py` | smoke #13、`eval/ckd-v2-golden/`、`tests/test_loop5_m2_enterprise.py` |
| SA-01～05 | 0006、0024、0025 | arch-v2 §2～4、data-model-v2 §2.1 | `src/core/sa_compiler.py`、`src/adapters/docx_exporter.py`、`src/adapters/pdf_binder.py` | `tests/test_loop2_audit_and_export.py`、`tests/test_loop4_redteam_e2e.py` |
| AISV-01～03 | 0005、0006、0024 | arch-v2 §3、data-model-v2 §1 | `src/ai/gateway.py`、`eval/ckd-v2-golden/evaluate.py` | `eval/ckd-v2-golden/evaluate.py --assert-thresholds`、`AIKM-TST-002` |
| NFRV-01～03 | 0003、0007、0024、0025 | arch-v2 §4、data-model-v2 §3 | `db/0002` `audit_log_immutable`、`src/core/entitlement.py`、`deploy/Dockerfile` | smoke #7、`tests/test_loop4_redteam_e2e.py`、`eval/ckd-v2-golden/` |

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

說明：`db/0001` 是資料模型 v0.1 草稿；`db/0002_disease_cert_v2.sql` 已於 Sprint 1 實作 v2.1 疾病認證結構並納入 `smoke.sql` 驗證。
