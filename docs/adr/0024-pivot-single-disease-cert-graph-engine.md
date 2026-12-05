# ADR-0024 產品聚焦轉向：單一疾病認證（腎臟病）Graph 稽核與 Word 自評表引擎

| 項目 | 內容 |
|---|---|
| 狀態 | 已採納 |
| 日期 | 2026-12-05 |
| 相關需求 | AIKM-REQ-002（CERT-*、ING-*、GRP-*、GAUD-*、SA-*、AISV-*、NFRV-*） |
| 取代／修訂 | 暫緩全院 KM 覆蓋層規劃（[ADR-0010](0010-membership-permission.md)、[0012](0012-document-control-modes.md)、[0014](0014-agent-layer.md)、[0015](0015-workflow-enforced-linkage.md)、[0020](0020-phased-delivery-mvp-restructure.md)、[0022](0022-two-tier-review-and-sampling.md)、[0023](0023-external-km-coexistence-and-extension.md) 轉列長期願景 Phase 2+）；保留核心原則 ADR-0001～0009、0013、0016、0018 |
| 討論來源 | [2026-12-05 架構轉向：單一疾病認證 Graph 稽核與自評引擎](../discussions/2026-12-05-pivot-disease-cert-graph-engine.md) |

## 背景
1. 全院性 KM 覆蓋層整合牽涉資訊室、文管中心、既有商業 KM 合約、多單位成員關係與組織導入（[AIKM-REQ-001](../01-requirements/requirements.md) 已累積至 168 條需求），導入摩擦與協調成本過高。
2. 經審視互動 Demo 與實務落地路徑後，決定轉為先從高痛點、單一團隊即可獨立試用的切入點起步，不急於取代既有 KM。

## 決策
1. **首波聚焦單一疾病照護品質認證——腎臟病（慢性腎臟病照護品質認證，CKD）**：
   - 服務對象為 3–5 人專科認證團隊（主責醫師、個管師／護理師、品管人員）。
   - **不取代既有 KM、不綁定全院 IT 或 O365 串連**；原檔留存於團隊原本位置，本系統專注「稽核」與「自評表撰寫」。
2. **倒置資料流（Bottom-Up 上傳 → LLM 定位 → 建構知識圖譜）**：
   - 使用者批次拖拉上傳既有認證文件（`.pdf`、`.docx`、`.pptx`、`.xlsx`、`.md`），解析並保留頁碼／投影片位置與進行去識別化遮蔽。
   - 由 LLM 判讀文件角色（P 規章與路徑／D 執行紀錄／C 品質指標／A 改善專案）、反推文件在認證條款樹中的位置（一檔可跨多條），並連結跨文件 `P ↔ D ↔ C ↔ A` 關聯，形成附原文出處與人審狀態的 **知識圖譜（Graph）**。
3. **兩大核心輸出**：
   - **沿 Graph 深度稽核**：條款缺口、PDCA 斷鏈、跨期連續性缺漏、P vs D/C 一致性矛盾（Find → Explain → Grade）、關鍵紀錄要素檢查，以及模擬評鑑委員追蹤追問（Tracer，M2）。
   - **零幻覺 Word（`.docx`）自評表撰寫**：支援匯入空白 `.docx` 自評表範本，依 Graph 中已確認之切段與數據撰寫草稿，每句關鍵敘述必掛 `[佐證編號 p.頁碼]`，證據不足明確標註 `【待補證據：……】`，審修定稿後保留原表格格式回填匯出 `.docx` 並附佐證對照清單。
4. **技術延續與精簡四層架構**：
   - 沿用 PostgreSQL 16 + pgvector + `v_graph_edge`（不引入額外圖資料庫）、[ADR-0003](0003-copyright-enforced-in-db.md) 著作權防線與 [ADR-0005](0005-ai-task-interface.md)／[ADR-0006](0006-ai-suggest-human-review.md) AI 留痕與人審原則。
   - 系統收斂為極簡四層：介面層 → 核心引擎層 → AI 服務層 → 資料層（見 [architecture-v2-disease-cert.md](../02-architecture/architecture-v2-disease-cert.md)）。

## 理由
- 避開全院跨部門政治與 IT 整合瓶頸，讓單一專科團隊在 1 小時內上傳文件即可獲得稽核缺口與自評初稿。
- 核心需求從 168 條精煉至 **28 條**（`M1` 25 條、`M2` 3 條），開發週期壓縮為 4–6 週，先以真實腎臟病認證情境跑出產品價值，成熟後再橫向擴展至心衰、腦中風等認證並評估是否重啟全院願景。

## 影響
- 新增精簡版需求規格書 [requirements-v2-disease-cert.md](../01-requirements/requirements-v2-disease-cert.md)（`AIKM-REQ-002`）作為現行 MVP 基準；原有 [requirements.md](../01-requirements/requirements.md)（`AIKM-REQ-001`）標記為暫緩（長期願景）但完整保留。
- 新增腎臟病認證領域套件示範骨架 `domain_packs/healthcare/ckd-cert/`。
- 後續資料庫遷移 `0002` 改以精簡的 `0002_disease_cert_v2.sql` 實作（復用 `0001_knowledge_core.sql` 核心表，不修改 `0001`）。
