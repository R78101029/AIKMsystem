| 欄位 | 內容 |
|---|---|
| 文件編號 | AIKM-BIZ-001 |
| 版次 | v1.1 |
| 狀態 | 定稿（含 Loop 5 三方校對、截圖密碼學溯源、Tracer 模擬與雙病種就緒） |
| 日期 | 2026-12-08 |
| 適用範圍 | 中華民國／PCT 發明專利佈局建議書與醫療 SaaS／地端商業化藍圖 |

# AIKMsystem 發明專利技術揭露與商業變現藍圖

---

## 第一部：核心發明專利技術揭露書草案（Patent Disclosure）

### 1. 技術領域與先前技術痛點（Prior Art Gap）

醫療機構申請疾病照護品質認證（如 CKD、急性心肌梗塞、腦中風、心衰竭或醫院評鑑）時，臨床團隊需同時整理數十份 Word 自評表（`.docx`）、成果簡報（`.pptx`）、品質指標試算表（`.xlsx`）與跨科室標準作業規範（SOP `.pdf`/`.docx`）。現行通用型生成式 AI（LLM RAG）與傳統文件管理系統存在四大結構性缺陷：

1. **單向檢索無法發現缺件**：傳統向量檢索僅回答「現有文件像哪一條」，無法反向指出自評表正文提及「SOP-NUR-012」或「115/08/28 演練」時，佐證池中是否真正存在該檔案。
2. **純語意比對遺漏臨床邏輯矛盾**：通用 LLM 無法在數十條文之間建立統一指標口徑，常放任分子大於分母、Data Cutoff 期別漂移（前條寫 1–6 月、後條寫 1–9 月），或被「已檢視，內容仍適用」之假修訂紀錄蒙蔽，誤判老舊 SOP 仍為最新實質修訂。
3. **自由生成導致幻覺與退件風險**：LLM 編寫自評段落時容易捏造「100% 達標」或超出審查委員每條 2 頁 A4 物理限制，且 `.docx` 殘留內部討論註解或將未經人工確認的證據納入查證專卷，違反醫療評鑑資安與稽核規範。
4. **病歷個資外洩顧慮**：醫療文件混雜病人身分證字號、就醫日期與護理師／主治醫師名單，粗暴正則遮蔽易誤殺臨床團隊名單或漏網身分證檢查碼。

### 2. 本系統四大核心技術特徵與專利申請標的

```mermaid
flowchart LR
  IN["多元文件攝取<br/>.docx/.pptx/.xlsx/.pdf"] --> PII["表頭感知雙層 PII 遮蔽<br/>src/core/pii_masker.py"]
  PII --> BI{"雙向知識圖譜引擎<br/>src/core/graph_engine.py"}
  BI -->|Bottom-Up 條款定位＋PDCA 串鏈| MAT["39 條矩陣與 Ego Graph"]
  BI -->|Top-Down 懸空引用抽出＋SHA-256 自動消解| PH["跨單位缺件索取佔位節點"]
  BI -->|標準指標事實抽出| LED["標準事實帳本 ＋ 假修訂過濾<br/>src/core/audit_engine.py"]
  PRES["預評委員意見 ＋ MVE<br/>src/core/mve_tracker.py"] -->|驗證完成觸發髒旗標| COMP["零幻覺 ＋ 物理頁數閘門編譯器<br/>src/core/sa_compiler.py"]
  LED --> COMP
  MAT --> COMP
  COMP -->|嚴格限 accepted 佐證 ADR-0015| OUT["純淨 .docx ＋ 帶書籤專卷 .pdf / .zip"]
```

#### 技術特徵 A：雙向醫療評鑑知識圖譜與懸空引用自動消解系統
- **實作對應**：[`GraphEngine`](file:///e:/CodeProject/AIKMsystem/src/core/graph_engine.py)、[`infer_owner_unit`](file:///e:/CodeProject/AIKMsystem/src/core/owner_inference.py)、[`AiTaskGateway`](file:///e:/CodeProject/AIKMsystem/src/ai/gateway.py)
- **創新機制**：
  1. **Bottom-Up 正向建圖**：以中文雙字元滑動詞彙（Bigram）與雜湊語意向量混合評分將佐證定位至條款（`place_in_framework`），並依同條款內 `P -> D -> C -> A -> P` 角色自動推論邏輯鍊結，同時於圖譜重建（`build_project_graph`）時保留先前經人審確認（`accepted`／`rejected`）或手動覆寫（`manual`）邊狀態。
  2. **Top-Down 反向懸空佔位與自動消解**：從主自評表切段抽取正規化引用鍵（`sop_code`、`drill_date`、`meeting_date`），於佐證池比對未命中時自動生成 `placeholder_reference` 佔位節點並推斷責任單位；後續任一跨單位檔案透過內容尋址（SHA-256）上傳時即時比對消解（`auto_resolve_placeholders`）並轉為 `resolved`。

#### 技術特徵 B：跨條文標準指標帳本與假修訂過濾之雙邊溯源稽核方法
- **實作對應**：[`AuditEngine`](file:///e:/CodeProject/AIKMsystem/src/core/audit_engine.py)、[`DeterministicClinicalAiEngine`](file:///e:/CodeProject/AIKMsystem/src/ai/gateway.py)
- **創新機制**：
  1. **正規化指標帳本（Canonical Metric Fact Ledger）**：將分散於 Word 跨頁合併儲存格（含 XML `<w:vMerge>` 與記憶體參考去重）及正文敘述中之分數／百分比正規化至 `metric_key`（如 `critical_value_response_rate`），同步檢驗「分子 > 分母」、「重算百分比誤差 > 0.3%」與跨條文 Data Cutoff 期別漂移，並輸出附雙邊原句引用之 `critical`／`major` 稽核發現。
  2. **假修訂（Cosmetic Revision）過濾與實質修訂齡偵測**：剖析 SOP 修訂紀錄表時主動剔除「已檢視／內容仍適用／格式調整／病患改病人」等形式展延列，僅採計具實質更動之日期，藉此精準揪出實質逾三年未更新之高風險規範。
  3. **機構服務邊界與多場域對稱性稽核**：比對 `institutional_profile`（如不提供腎臟移植手術卻未載明「評估後轉介」之矛盾敘述）及跨照護場域（如門診、`hd`、`pd`、`ward`）之風險評估與演練對稱缺口。

#### 技術特徵 C：預評意見最短可交物（MVE）閉環連動自評草稿同步機制
- **實作對應**：[`MveTracker`](file:///e:/CodeProject/AIKMsystem/src/core/mve_tracker.py)、[`SelfAssessmentCompiler`](file:///e:/CodeProject/AIKMsystem/src/core/sa_compiler.py)
- **創新機制**：
  將外部認證或預評委員意見（`previous_cert`／`presurvey`）拆解為「最短可交物規格（MVE Spec）」與目標條款群組；當團隊上傳對應佐證並執行 `verify_mve_action` 完成版本綁定後，系統自動跨表傳播髒旗標（`needs_resync_from_mve = true`）至受影響之自評條款草稿，強迫編譯流程重整最新驗證證據後方可解除鎖定並匯出完稿。

#### 技術特徵 D：表頭感知個資遮蔽、零幻覺數值守門與 A4 物理頁數專卷編譯器
- **實作對應**：[`pii_masker.py`](file:///e:/CodeProject/AIKMsystem/src/core/pii_masker.py)、[`docx_exporter.py`](file:///e:/CodeProject/AIKMsystem/src/adapters/docx_exporter.py)、[`pdf_binder.py`](file:///e:/CodeProject/AIKMsystem/src/adapters/pdf_binder.py)
- **創新機制**：
  1. **表頭感知雙層 PII 遮蔽**：於呼叫 AI 閘道前，結合台灣身分證字號模 10（Modulo-10）檢查碼驗證與表格欄位語意豁免機制——對「病人／病歷號」欄嚴格去識別，對「醫師／護理師／營養師／藥師／團隊成員」欄保留醫事人員資訊以利團隊職責盤點。
  2. **零幻覺數值守門與缺失明確標記**：對自評草稿進行百分比正規表達式掃描，確保 100% 數值可回溯至已驗證引用切段；無證據條款強制寫入 `【待補證據：...】` 警示，嚴禁猜測數值。
  3. **物理版面閘門與乾淨專卷輸出**：以實際 A4 12pt 中文字寬折行算頁（或無頭 LibreOffice 轉檔）檢驗 `<= 2.0` 頁門檻，匯出 `.docx` 時自動於 XML 層級完全剝除 `word/comments.xml` 與 `<w:commentReference>` 並附加《佐證對照索引表》，同時確保專卷 PDF（`X.X.X_佐證.pdf`）與總卷（`CKD_評鑑查證總卷.pdf`）僅納入 `review_status == "accepted"` 之佐證（`ADR-0015`）。

#### 技術特徵 E：跨三大交付主檔三方校對與 OOXML 圖表數值帳本正規化（`GAUD-06`＋`ING-03`）
- **實作對應**：[`MasterTriangulationEngine`](file:///e:/CodeProject/AIKMsystem/src/core/triangulation_engine.py)、[`parsers.py`](file:///e:/CodeProject/AIKMsystem/src/adapters/parsers.py)（`_extract_chart_xml_summary`）
- **創新機制**：直接於二進位 OOXML 壓縮包解析 `.pptx`／`.docx` 內嵌之 `<c:chart>` DrawingML XML 圖表類別與數值序列並正規化入帳，與年度品質計畫書及自評表構成「三方交叉矩陣」，自動檢出圖表成效 vs 自評文字落差（如 `84.5%` vs `91.1%`）、目標閾值漂移（`>=80%` vs `>=85%`）、臨床收案門檻漂移（`eGFR<45` vs `<60`、`LVEF<=40%` vs `<=35%`）與跨檔漏寫條款；另整合純影像掃描 PDF 頁偵測與可插拔地端 OCR 掛勾。

#### 技術特徵 F：條款感知之內嵌截圖 SHA-256 密碼學原檔溯源方法（`ING-05`）
- **實作對應**：[`parsers.py`](file:///e:/CodeProject/AIKMsystem/src/adapters/parsers.py)、[`ingestion.py`](file:///e:/CodeProject/AIKMsystem/src/core/ingestion.py)（`auto_bind_embedded_media`）、[`db/migrations/0003_m2_enterprise_features.sql`](file:///e:/CodeProject/AIKMsystem/db/migrations/0003_m2_enterprise_features.sql)（`embedded_media_object` ＆ `v_graph_edge.embeds_from_source`）
- **創新機制**：解析 `.docx`／`.pptx`／`.pdf` 時依文件閱讀順序精準繫結內嵌圖片之 SHA-256 雜湊與所屬條款代碼；任一團隊後續上傳 `.png`/`.jpg` 原始圖檔或佐證時即時自動密碼學消解綁定（`auto_bound`），未綁定之孤兒截圖自動觸發實地查證風險警示並支援人工綁定或豁免審核留痕。

#### 技術特徵 G：圖譜弱點驅動之分角色模擬評鑑委員 Tracer 追問生成器（`GAUD-04`）
- **實作對應**：[`TracerSimulator`](file:///e:/CodeProject/AIKMsystem/src/core/tracer_engine.py)
- **創新機制**：非盲目由 LLM 泛泛提問，而是讀取活圖譜中的跨主檔矛盾、未消解佔位缺件、孤兒截圖、實質逾三年未修訂 SOP、待閉環 MVE 與疾病別核心臨床路徑（CKD Pre-ESRD/SDM 或 HF GDMT 四大支柱／14 日轉銜），精準指派受訪角色（`physician` / `case_manager` / `nurse` / `pharmacist_dietitian` / `qc`）生成附期待佐證與備戰對策之實地壓力測試題。

### 3. 先前技術比較與請求項骨架（Claims Skeleton）

| 比較維度 | 傳統醫院 KMS／雲端硬碟 | 通用型 LLM RAG 助理 | AIKMsystem 本發明技術 |
|---|---|---|---|
| **條文對應方向** | 人工建資料夾手動歸檔 | 單向問答檢索 | **雙向建圖**（佐證定位＋自評懸空引用自動佔位消解） |
| **跨文件矛盾查核** | 人工逐頁比對 Word 表格 | 易遺漏或出現算術幻覺 | **標準指標帳本 ＋ 跨條期別漂移 ＋ 假修訂過濾** |
| **預評改善閉環** | Excel 人工登記進度 | 無狀態追蹤能力 | **MVE 驗證綁定版本 ＋ 自評草稿自動髒旗標重編譯** |
| **送件合規與版面** | 人工轉 PDF 加書籤與删註解 | 無法控制 A4 頁數與註解殘留 | **≤2 頁物理閘門 ＋ XML 註解剝除 ＋ ADR-0015 專卷合成** |

#### 獨立項請求項骨架（Claim 1 — 系統方法發明）
> 一種自動化醫療品質認證稽核與雙模式文件編譯方法，係由電腦系統執行下列步驟：
> (a) 接收異質臨床認證文件並透過表頭感知雙層個資遮蔽單元保留醫事團隊欄位同時去識別病患敏感資訊；
> (b) 經由雙向知識圖譜引擎同時執行正向條款定位及 PDCA 關聯建立，並反向從主自評文件抽取未見於佐證池之規範編號或日期為佔位節點，於後續匹配文件上傳時自動轉為已消解狀態；
> (c) 將文件內數據正規化至跨條文指標帳本執行分子分母算術驗算、統計截止點漂移及排除形式檢視字樣後之 SOP 實質修訂齡稽核；以及
> (d) 當接收外部預評意見對應之最短可交物驗證版本後，觸發受影響條款自評草稿之重編譯旗標，並透過零幻覺數值守門、A4 物理頁數閘門及限納入已人審確認佐證之書籤 PDF 合成器產出可送審專卷。

#### 附屬項延伸方向（Dependent Claims 2–5）
- **請求項 2**：依請求項 1，針對 Word 表格跨列垂直合併儲存格（`<w:vMerge>`）之表頭繼承與記憶體參考去重解析方法。
- **請求項 3**：依請求項 1，自動剝除 `.docx` 內 `word/comments.xml` 與審閱標籤並同步附加條款佐證索引附錄表之清稿方法。
- **請求項 4**：依請求項 1，依據機構組態檔（如移植手術提供權限及照護場域清單）偵測無該服務宣稱及多場域佐證不對稱缺口之方法。
- **請求項 5**：依請求項 1，完全離線計算客觀準備度（覆蓋率、定稿合規率與扣分項）及量化節省臨床工時 ROI 指標之方法。
- **請求項 6**：一種跨交付主檔一致性三方校對方法，解析簡報或文書之 OOXML 圖表 XML 序列數值並與計畫書、自評表進行跨檔指標實績、目標閾值與臨床收案定義（`eGFR` / `LVEF`）漂移比對。
- **請求項 7**：一種認證文件內嵌截圖之密碼學溯源驗證方法，萃取嵌入式影像之 SHA-256 並於佐證池上傳匹配圖檔時自動於圖譜邊視圖建立原檔溯源連線，同時阻擋未溯源孤兒截圖。
- **請求項 8**：一種基於活圖譜弱點之模擬評鑑委員追蹤（Tracer）提問生成方法，依據未閉環 MVE、跨檔矛盾與疾病領域套件之臨床路徑生成分角色壓力測試腳本。

---

## 第二部：商業變現模式與產品化藍圖（Monetization & GTM）

### 1. 目標客群痛點與價值主張

台灣各層級醫院（醫學中心、區域醫院、地區醫院）每年均面臨多項疾病照護品質認證及醫院評鑑。每次認證籌備往往耗費腎臟科醫師、個管師、透析護理長與品管專員數百小時進行跨科室催件、統一口徑與印製上千頁查證專卷，且現場仍常因「數字前後打架」或「註解未刪」失分。AIKMsystem 將原本依賴人工經驗之高壓文書工程，產品化為 **「1 小時見效、零外部資料外洩、純離線可稽核」** 之臨床評鑑智能工作台。

### 2. 三階層商業授權與定價架構（對應 [`src/core/entitlement.py`](file:///e:/CodeProject/AIKMsystem/src/core/entitlement.py)）

| 授權層級（`tier`） | 目標客群 | 建議年費定價（NTD） | 核心權限與商業誘因 |
|---|---|---|---|
| **`trial` 單專案沙盒試用版** | 單一臨床專科團隊（14 天體驗） | 免費（NT$ 0） | 匯入既有自評表草稿與 10 份以內佐證，立即產出跨條文矛盾與缺件清單，製造「發現隱藏失分點」的強烈採購推力。 |
| **`department_pro` 專科認證專業版** | 單一疾病認證團隊（如 CKD／心衰／中風中心） | **NT$ 120,000 / 年** | 最多 3 個認證工作區、完整雙向圖譜、MVE 預評閉環、≤2 頁物理閘門、純淨 `.docx`＋書籤 `.pdf`/`.zip` 一鍵匯出與本機 Ollama/vLLM 支援。 |
| **`hospital_enterprise` 全院多病種地端旗艦版** | 區域醫院以上之品管中心／醫品部／教學醫院體系 | **NT$ 480,000 / 年**（含首年架構導入） | 最多 99 個跨專科工作區、全離線 Docker/PG16 地端機櫃部署（不連外網）、多病種 Domain Pack 解鎖與院內 AD／SSO 擴充介面。 |

### 3. 量化 ROI 商業說服指標

系統內建 [`compute_project_roi_and_readiness`](file:///e:/CodeProject/AIKMsystem/src/core/entitlement.py) 即時換算採購投資報酬：
- **省工時模型**：$\text{Saved Hours} = 0.4 \times N_{\text{docs}} + 1.2 \times N_{\text{conflicts}} + 0.8 \times N_{\text{missing\_refs}} + 1.0 \times N_{\text{drafts}}$。
- **單次認證實證效益**：單一 39 條疾病認證專案平均盤點 40～80 份文件、提前攔截 5～12 處跨條文矛盾並自動化彙編 39 條自評與書籤專卷，可為醫師與個管師節省 **80–150 小時** 高階臨床文書工時；對院方而言，單單避免 1 次評鑑不通過或補評成本，即遠超 `department_pro` 年費。

### 4. 領域包（Domain Pack）水平複製路線圖（`N+1` 邊際成本擴張）

本架構嚴格將核心引擎與規範條文抽離為 [`domain_packs/`](file:///e:/CodeProject/AIKMsystem/domain_packs/healthcare/ckd-cert/framework.example.yaml) YAML 配置（遵守 ADR-0003 `text_policy: summary` 零版權侵權設計）：
1. **Phase 1（已雙病種實機驗證就緒）**：慢性腎臟病（[`ckd-cert`](file:///e:/CodeProject/AIKMsystem/domain_packs/healthcare/ckd-cert/framework.example.yaml)，39 條）與**心衰竭（[`hf-cert`](file:///e:/CodeProject/AIKMsystem/domain_packs/healthcare/hf-cert/framework.example.yaml)，24 條）**已完成領域套件熱插拔、雙病種示範工作區與黃金評測驗證，共用同一套零改動核心圖譜與編譯器。
2. **Phase 2（2027 Q1–Q2）**：急性心肌梗塞（AMI）、腦中風（Stroke）、糖尿病（DM）、慢性阻塞性肺病（COPD）擴充包。
3. **Phase 3（2027 H2）**：醫院評鑑（醫療組／護理組／品管安組）與跨院區集團多租戶品質儀表板。
