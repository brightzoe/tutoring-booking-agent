# 失败复盘证据说明（开发早期留档）

`a3_round_bug.jsonl` 记录的是 2026-12-29 14:45（日志内 `logged_at` 时间戳）A3 首次失败运行的轨迹，用于支撑报告 3.3 的失败复盘。它**不是**最终清洁重跑的通过证据；修复后 A3 的正式运行证据见 `../e2e/A3.txt` 与 `../e2e/A3.jsonl`。

## 脱敏与保留范围

- 仅收录这一条失败运行的轨迹，不公开其它无关调试日志。
- 原第 1 行 `memory_injected` 中 `preference_file`、`conversation_file` 原为本机绝对路径（含旧项目目录名），此处替换为项目相对路径（`data/runtime/memories/...`）。
- 其余所有事件字段（`logged_at`、`content`、`tool_calls`、`result`、`rounds`、`state_rev`、`final_answer` 等）与原运行日志逐字段一致，未改写任何模型输出或状态数值。

## 复核要点（可按行对照）

1. 第 2 次决策 `complete_lesson` 预演后，第 7 行 `confirmation_result` 为 `approved: true`、`result.ok: true`、`state_rev: 1`，余额返回 `used_minutes: 110`、`available_minutes: 490` —— 消课已真实提交成功。
2. 第 3 次决策 `get_student_balance` 正常返回 `available_minutes: 490`、`bookable_sessions: 8`。
3. 第 10 行第 4 次 `model_response`：`tool_calls` 为 `[]`（模型已不再调用工具），但 `content` 为 `""`。
4. 第 11 行 `turn_end` 记录 `rounds: 4`、`state_rev: 1`（`max_rounds` 为 8，并未跑满 8 轮），但第 12 行 `final_answer` 输出了「本轮达到最大决策轮数，任务尚未完全结束；未得到最终答复前不会继续写入。」

## 原因与修复对应

- 原因：继承自实验 16 的 `tool_client.py` 当时对非空 `content` 执行 `repair_json(content)`，把中文自然语言最终答复处理成空串；旧循环未用独立标志区分正常完成与轮数耗尽，把空答复落入了兜底文案。
- 修复：`src/inherit/llm/tool_client.py` 移除对 `content` 的 `repair_json`，只保留工具调用提取；`src/agents/tutoring/tutor_agent.py` 用 `completed` 标志区分正常结束与轮数耗尽。
- 复测结果见 `../e2e/summary.txt` 与 `../e2e/A3.txt`：修复后第 4 轮返回完整中文答复，端到端 16 项通过。
