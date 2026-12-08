# ADR-0025 雙模式自評引擎、雙向知識建圖與指標帳本（v2.1 實戰對齊）

| 項目 | 內容 |
|---|---|
| 狀態 | 已採納 |
| 日期 | 2026-12-06 |
| 相關需求 | AIKM-REQ-002 v1.1-draft（`CERT-01`、`ING-01/05`、`GRP-01/06`、`GAUD-01/02/05/06/07`、`SA-01/02/04/05`） |
| 擴充／修訂 | 擴充 [ADR-0024](0024-pivot-single-disease-cert-graph-engine.md)；保留所有既有核心原則（ADR-0001～0009、0013、0016、0018） |
| 討論來源 | [2026-12-06 CKD 實戰歷程對齊討論紀錄](../discussions/2026-12-06-ckd-field-alignment-v2-1.md) |

## 背景

1. [ADR-0024](0024-pivot-single-disease-cert-graph-engine.md) 確立了「單一疾病認證、Bottom-Up 建圖與 Word 自評表引擎」的產品方向，但原假設偏重從空白範本由下而上產生自評初稿（Greenfield）。
2. 經檢視真實慢性腎臟病（CKD）認證準備歷程後發現，專科團隊進入系統時通常已具備既有自評表草稿、品質計畫書、簡報與大量單位 SOP，且實務最大痛點在於：**跨條文數字矛盾與算術錯置**、**外部院級 SOP 與未歸檔會議日期之懸空引用**、**多照護場域（門診／HD／PD／病房／重症）不對稱與 SOP 假修訂**、**預評缺失閉環脫節**，以及**每條 ≤ 2 頁限制與委員查證 PDF 專卷組裝**。

## 決策

在維持 [architecture-v2-disease-cert.md](../02-architecture/architecture-v2-disease-cert.md) 極簡四層架構之前提下，納入以下五項核心設計擴充：

1. **雙模式自評引擎（Greenfield + Brownfield）與 SSOT 防呆**：
   - `SA` 引擎同時支援「匯入空白 `.docx` 從零起草」及「匯入團隊既有自評表 `.docx`、計畫書 `.docx`、簡報 `.pptx` 與 SOP 清冊進行段落級增量修訂（Diff）」。
   - 對標記為現行主檔（`is_active_master = true`）之交付文件提供 SHA-256 與純文字結構比對，若新上傳版與現行版實質內容零差異則發出防呆警示。
2. **雙向知識建圖（Bidirectional Graph）與懸空引用清單**：
   - 在 Bottom-Up（上傳佐證 → 定位條款）之外，新增 Top-Down 引用抽取（`GRP-06`）：解析既有自評表／計畫書內文引用之 `SOP 編號`、`辦法名稱` 與 `會議／演練日期`。
   - 凡無法在已上傳 `Artifact` 命中者，自動建立 `Placeholder / Ghost Node`（待索取佔位節點），依編號前綴推論權責單位，一鍵匯出「跨單位佐證索取清單」。
3. **標準事實與指標帳本（Canonical Fact & Metric Ledger）**：
   - **M1（`GAUD-05`）**：專注「自評表 `.docx` 內部跨條文核對」，抽取正文與內嵌表格中之機構服務邊界、人力／設備／床位／收案數與品質指標（分子、分母、閾值、期間），執行算術驗算與跨條文／截止點（`Data Cutoff`）矛盾檢核。
   - **M2（`GAUD-06`）**：擴展至「簡報 `.pptx` × 品質計畫書 `.docx` × 自評表 `.docx`」跨交付主檔一致性交叉校對，並補齊內嵌截圖原檔溯源（`ING-05`）。M1 資料層預留 `deliverable_role` 欄位以平滑銜接。
4. **前次認證與預評缺失 MVE 閉環追蹤（M1 納入）**：
   - 擴充 `finding` 與 `action_item` 支援匯入前次認證建議與預評委員缺失（`GAUD-07`），設定負責人、到期日、最短可交物（`MVE`）與受影響條款；佐證上傳並確認後，自動標記對應自評表條文為「待同步更新」。
5. **排版閘門與逐條合併佐證專卷 PDF（`SA-04`／`SA-05`）**：
   - `SA-04` 匯出前自動檢查並清理殘留註解與未填佔位符，並透過渲染管線（Headless LibreOffice）檢驗每條實際頁數是否符合上限（預設 ≤ 2 頁）。
   - `SA-05` 升級為 M1 必要需求，支援依「該條自評表渲染頁 ＋ 依 Graph 引用順序抽取之佐證原檔頁」合併產出含書籤之逐條專卷 PDF（`X.X.X_佐證.pdf`）與 `.zip` 清冊打包。

## 理由

- **貼合團隊真實工作起點**：多數準備再認證或已寫過初稿的團隊需要的是「幫我抓矛盾、盤缺件、合並佐證 PDF 與壓在 2 頁內」，雙模式讓團隊從第 1 天即獲得顯著降負。
- **控制 M1 範圍不膨脹**：將跨簡報／計畫書三方校對與截圖多模態溯源明確切至 M2，避免 M1 開發週期失控，同時藉 `MVE` 與指標帳本直接解決預評後最痛的閉環問題。

## 影響

- 修訂 [requirements-v2-disease-cert.md](../01-requirements/requirements-v2-disease-cert.md) 至 `1.1-draft`（總計 33 條需求：`M1` 28 條、`M2` 5 條）。
- 修訂 [architecture-v2-disease-cert.md](../02-architecture/architecture-v2-disease-cert.md)（v0.2）與 [data-model-v2-disease-cert.md](../03-design/data-model-v2-disease-cert.md)（v0.2），在 `0002_disease_cert_v2.sql` 設計中納入 `placeholder_reference`、`metric_fact_entry` 等欄位與資料表，仍不修改 `0001_knowledge_core.sql`。
- 將 [framework.example.yaml](../../domain_packs/healthcare/ckd-cert/framework.example.yaml) 擴充為 3 章 10 節 39 條（`1.1.1`～`3.3.5`）完整示範架構，並持續嚴守 `text_policy: summary` 著作權防線。
