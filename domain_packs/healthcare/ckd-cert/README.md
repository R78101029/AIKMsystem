# 醫療領域套件：慢性腎臟病（CKD）照護品質認證（示範骨架）

| 項目 | 內容 |
|---|---|
| 套件代碼 | `healthcare/ckd-cert` |
| 版次 | 0.1（示範結構） |
| 日期 | 2026-12-05 |
| 對應原則 | [ADR-0003](../../../docs/adr/0003-copyright-enforced-in-db.md)、[ADR-0013](../../../docs/adr/0013-industry-neutral-domain-packs.md)、[ADR-0024](../../../docs/adr/0024-pivot-single-disease-cert-graph-engine.md) |

## 用途

提供腎臟病照護品質認證（CKD）專案開案時之預設框架結構、自撰評核指引（`criteria_guide`）與典型佐證類型，協助 LLM 在使用者上傳既有文件時，精準進行 Bottom-Up 條款反推定位（`GRP-02`）與 PDCA 斷鏈稽核（`GAUD-01`）。

## 著作權與合規界線（必守）

- `framework.example.yaml` 固定宣告 `text_policy: summary`。
- **嚴禁貼入任何外部機構受著作權保護之認證條文全文與官方評分說明原文**。
- 本套件僅包含公開可辨識之構面架構命名，以及由專案自撰之評核重點指引（`criteria_guide`）與典型文件型態（`typical_evidence`）。取得正式授權後，始得於機構授權環境另行匯入正式版條文。

## 檔案說明

- [`framework.example.yaml`](framework.example.yaml)：示範用 CKD 認證 4 大構面、12 項示範基準項目與 PDCA 佐證指引。
