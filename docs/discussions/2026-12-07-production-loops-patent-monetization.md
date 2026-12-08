| 欄位 | 內容 |
|---|---|
| 文件編號 | AIKM-DSC-20261207 |
| 版次 | v1.0 |
| 狀態 | 已完成 |
| 日期 | 2026-12-07 |
| 主題 | 4-Loop 產品化加固、紅隊缺陷修復與專利／商業定型紀錄 |

# 實戰迭代討論與工程精進紀錄（2026-12-07）

## 1. 迭代背景

完成 Sprint 1 核心攝取與資料庫基礎建設後，系統進行了連續四個工程迭代迴圈（Loop 1～4），目標將專案從原型推升至「無外部雲端依賴可上線運作、具明確商業價值與發明專利主張」之完整平台。

## 2. 四個迭代迴圈產出與發現之關鍵缺陷修復

| 迭代迴圈 | 核心交付模組 | 驗證過程捕獲並修復之真實系統缺陷 |
|---|---|---|
| **Loop 1：雙向圖譜與 MVE 閉環** | [`src/ai/gateway.py`](file:///e:/CodeProject/AIKMsystem/src/ai/gateway.py)、[`src/core/graph_engine.py`](file:///e:/CodeProject/AIKMsystem/src/core/graph_engine.py)、[`src/core/mve_tracker.py`](file:///e:/CodeProject/AIKMsystem/src/core/mve_tracker.py)、[`src/adapters/pg_repository.py`](file:///e:/CodeProject/AIKMsystem/src/adapters/pg_repository.py) | 實作 `pg_repository.py` 完整寫讀與測後孤兒資料清除（配合 `0002_disease_cert_v2.sql` 補上 `ON DELETE CASCADE`），並以 `test_loop1_graph_and_mve.py` 驗證真實 PostgreSQL 16 往返無誤。 |
| **Loop 2：帳本稽核、雙模式編譯與專卷匯出** | [`src/core/audit_engine.py`](file:///e:/CodeProject/AIKMsystem/src/core/audit_engine.py)、[`src/core/sa_compiler.py`](file:///e:/CodeProject/AIKMsystem/src/core/sa_compiler.py)、[`src/adapters/docx_exporter.py`](file:///e:/CodeProject/AIKMsystem/src/adapters/docx_exporter.py)、[`src/adapters/pdf_binder.py`](file:///e:/CodeProject/AIKMsystem/src/adapters/pdf_binder.py) | 修正 `pypdf` 舊版書籤參數警告（改以具名參數 `title=...`, `page_number=...` 傳遞），實現 zero-warning 專卷與 `word/comments.xml` 乾淨剝除匯出。 |
| **Loop 3：零 CDN 離線 Web UI、REST API 與商業 ROI** | [`src/web/templates/index.html`](file:///e:/CodeProject/AIKMsystem/src/web/templates/index.html)、[`src/api/app.py`](file:///e:/CodeProject/AIKMsystem/src/api/app.py)、[`src/core/entitlement.py`](file:///e:/CodeProject/AIKMsystem/src/core/entitlement.py)、[`src/core/demo_seeder.py`](file:///e:/CodeProject/AIKMsystem/src/core/demo_seeder.py) | 構築六大互動分頁（含前端原生 SVG Ego Graph、並排原文引用反白修訂器、一鍵高擬真示範沙盒、商業 ROI 試算模態框），確保無任何外部 CDN 腳本依賴。 |
| **Loop 4：黃金評測、紅隊 E2E、生產容器與專利** | [`eval/ckd-v2-golden/`](file:///e:/CodeProject/AIKMsystem/eval/ckd-v2-golden/evaluate.py)、[`tests/test_loop4_redteam_e2e.py`](file:///e:/CodeProject/AIKMsystem/tests/test_loop4_redteam_e2e.py)、[`deploy/Dockerfile`](file:///e:/CodeProject/AIKMsystem/deploy/Dockerfile)、[`deploy/docker-compose.prod.yml`](file:///e:/CodeProject/AIKMsystem/deploy/docker-compose.prod.yml) | **修復兩大深層程式缺陷**：<br>1. **中文斷詞召回率問題**：原 `[\u4e00-\u9fff]{2,4}` 貪婪分詞導致無顯式條號文件定位召回率僅 46.67%（7/15），重構為滑動雙字元詞彙（Bigram）匹配後躍升至 **100.00%（15/15）**。<br>2. **重跑建圖覆蓋人審狀態（ADR-0006 違規風險）**：紅隊測試揭露再次呼叫 `GraphEngine.build_project_graph` 會將已人工確認（`accepted`）的佐證覆蓋回 `pending`，導致專卷清冊失漏；已修復為保留既有人審確認與手動邊狀態。 |

## 3. 決議與後續產品方向

1. 透過 [`docs/00-project/patent-and-monetization.md`](file:///e:/CodeProject/AIKMsystem/docs/00-project/patent-and-monetization.md) 確立四大專利技術揭露與三階層定價模型（`trial` / `department_pro` / `hospital_enterprise`）。
2. 下階段即可於完全保留現行核心程式碼與資料庫結構前提下，擴充心衰竭、腦中風與急性心肌梗塞 Domain Pack，複製商業交付成果。
