# 醫療領域套件：慢性腎臟病（CKD）照護品質認證（示範骨架）

| 項目 | 內容 |
|---|---|
| 套件代碼 | `healthcare/ckd-cert` |
| 版次 | 0.2（3 章 10 節 39 條示範結構） |
| 日期 | 2026-12-06 |
| 對應原則 | [ADR-0003](../../../docs/adr/0003-copyright-enforced-in-db.md)、[ADR-0013](../../../docs/adr/0013-industry-neutral-domain-packs.md)、[ADR-0024](../../../docs/adr/0024-pivot-single-disease-cert-graph-engine.md)、[ADR-0025](../../../docs/adr/0025-dual-mode-bidirectional-graph-and-ledger.md) |

## 用途

提供慢性腎臟病（CKD）照護品質認證專案開案時之 **3 大章、10 小節、39 項基準代碼（`1.1.1`～`3.3.5`）** 預設框架結構、自撰評核指引（`criteria_guide`）、照護場域期望（`care_settings`）、典型佐證類型與跨條文核對提示（`cross_check_hints`），支援：

1. Bottom-Up 文件反推條款定位（`GRP-02`）與場域對稱性稽核（`GAUD-01`）；
2. Top-Down 既有自評表懸空引用抽取（`GRP-06`）；
3. 自評表內部跨條文事實與指標帳本交叉檢核（`GAUD-05`）。

## 著作權與合規界線（必守）

- `framework.example.yaml` 固定宣告 `text_policy: summary`。
- **嚴禁貼入任何外部機構受著作權保護之認證條文全文與官方評分說明原文**。
- 本套件僅包含公開可辨識之構面架構編碼，以及由專案自撰之評核重點指引（`criteria_guide`）與典型文件型態（`typical_evidence`）。取得正式授權後，始得於機構授權環境另行匯入正式版條文。

## 檔案說明

- [`framework.example.yaml`](framework.example.yaml)：CKD 認證 3 大章、10 小節、39 項示範基準代碼與 PDCA／場域／跨條文核對指引。
