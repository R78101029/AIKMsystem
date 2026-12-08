# `src/ai` — AI 服務層（任務介面、模型轉接器與向量嵌入）

## 職責
- 依據 [ADR-0005](../../docs/adr/0005-ai-task-interface.md) 與 [ADR-0006](../../docs/adr/0006-ai-suggest-human-review.md)，提供任務導向的型別化介面（7 大 AI 任務），完全隔離底層模型廠商 SDK。
- 所有 AI 輸出模型皆強制要求原文出處欄位（`chunk_id`、`page_or_slide`、`quote`），預設為待人審。

## 對外公開介面
- `gateway.AiTaskGateway`、`gateway.DeterministicClinicalAiEngine`：雙模 AI 服務閘道（遠端 OpenAI 相容端點＋純離線確定性混合引擎）與 `ai_run` 遙測留痕。
- `tasks.MaskedChunkPayload`：強制 AI 任務輸入僅能使用去識別後之文本。
- `tasks.TASK_NAMES`：v2.1 七大任務常數。
- `tasks.SourceCitation` 與 7 大任務 Pydantic I/O 模型（`ProfileDocOutput`、`PlaceInFrameworkOutput`、`LinkDocumentsOutput`、`ExtractReferencesAndMetricsOutput`、`AuditConsistencyOutput`、`AuditClaimsOutput`、`DraftSelfAssessmentOutput`）。
- `tasks.EmbeddingGateway` 與 `tasks.DeterministicHashEmbeddingGateway`（1024 維，供離線開發測試使用，對齊 `ADR-0018`）。

## 依賴模組
- 僅依賴 Pydantic 與標準函式庫，不直接讀取業務資料表或呼叫業務流程。

## 對應需求
- `AISV-01`、`AISV-02`、`GRP-01`～`06`、`GAUD-01`～`05`、`SA-02`
