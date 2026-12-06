# `src/ai/` AI 服務層（ADR-0005）

- **職責**：定義與模型供應商解耦之 **六大 AI 任務介面**（`profile_doc`、`place_in_framework`、`link_documents`、`audit_consistency`、`mock_surveyor_qa`、`draft_self_assessment`）與 OpenAI 相容端點設定（支援雲端與院內地端 Ollama／vLLM 切換）。
- **對外介面**：`interfaces.py`（任務 Protocol 與設定模型）。具體實作與黃金測試集評測將於 Sprint 2 補齊。
- **依賴**：僅依賴標準庫與設定物件，不夾帶寫死之醫療文字或密鑰。
- **對應需求**：`AISV-01`、`AISV-02`、`AISV-03`、`GRP-01`～`03`、`GAUD-02`～`04`、`SA-02`～`03`。
